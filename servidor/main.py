"""Pedidos y faltantes - servidor local (SQLite + archivos en disco)."""
import asyncio, hashlib, hmac, ipaddress, json, os, re, secrets, shutil, sqlite3, tempfile, time, uuid, zipfile
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
try:
    from pydantic import field_validator
except ImportError:   # Android trae pydantic 1
    from pydantic import validator as field_validator

BASE = Path(__file__).parent
RES = Path(os.getenv("APP_DIR") or BASE)   # schema.sql y web/
DATA = Path(os.getenv("DATA_DIR", str(BASE / "data")))
UPLOADS = DATA / "uploads"
UPLOADS.mkdir(parents=True, exist_ok=True)
DB = str(DATA / "app.db")
BACKUPS = DATA / "backups"
# 1: en la computadora central se entra sin usuario y con todos los permisos.
CENTRAL_OPEN = os.getenv("CENTRAL_SIN_CLAVE", "1") == "1"

PERMS = {
    "faltantes": "Avisar faltantes de stock",
    "local": "Revisar stock en el local",
    "deposito": "Revisar en depósito",
    "proveedor": "Armar y enviar pedidos al proveedor",
    "recibir": "Marcar mercadería recibida",
    "facturas": "Facturas de proveedores",
    "aprobar": "Aprobar o rechazar consultas",
    "pedidos": "Crear y editar pedidos de clientes",
    "estados": "Cambiar estado de pedidos de clientes",
    "clientes": "Crear clientes y subclientes",
    "historial": "Ver historial",
    "config": "Configuración",
    "notif_faltantes": "Recibir avisos de faltantes",
    "notif_compras": "Recibir avisos de pedidos a proveedores y aprobaciones",
}
ALL = [p for p in PERMS if not p.startswith("notif_")]
# (nombre, permisos, acceso total, no editable)
DEFAULT_ROLES = (
    ("Desarrollador", ALL, 1, 1),
    ("Jefe", ALL + ["notif_compras"], 1, 0),
    ("Caja", ["faltantes", "local", "recibir", "facturas"], 0, 0),
    ("Repositor", ["faltantes", "local", "deposito", "proveedor", "facturas", "notif_faltantes"], 0, 0),
)
ALLOWED_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".xlsx", ".xls", ".docx", ".csv", ".txt"}
MAX_UPLOAD = 25 * 1024 * 1024
VERSION = int(time.time())
LINKS: dict = {}      # enlace temporal -> (ruta, nombre para descargar, vence)
FAILS: dict = {}      # ip -> [intentos fallidos, desde]


# ---------- Base ----------
@contextmanager
def tx():
    """Una transacción por operación: o se guarda todo o nada."""
    c = sqlite3.connect(DB, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    try:
        with c:
            yield c
    finally:
        c.close()

def rows(c, sql, args=()):
    return [dict(x) for x in c.execute(sql, args).fetchall()]

def one(c, table, rid, msg="No existe"):
    r = c.execute(f"SELECT * FROM {table} WHERE id=?", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, msg)
    return dict(r)

def insert(c, table, **kw):
    return c.execute(f"INSERT INTO {table}({','.join(kw)}) VALUES({','.join('?' * len(kw))})", list(kw.values())).lastrowid

def update(c, table, rid, **kw):
    c.execute(f"UPDATE {table} SET {','.join(k + '=?' for k in kw)} WHERE id=?", [*kw.values(), rid])

def now(c):
    return c.execute("SELECT datetime('now')").fetchone()[0]

def setting(c, key):
    return c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0]


# ---------- Usuarios y permisos ----------
def hash_pass(p: str, salt: Optional[bytes] = None, method: Optional[str] = None) -> str:
    salt = salt or secrets.token_bytes(16)
    method = method or ("s" if hasattr(hashlib, "scrypt") else "p")
    if method == "s":
        return salt.hex() + "$" + hashlib.scrypt(p.encode(), salt=salt, n=2 ** 14, r=8, p=1).hex()
    return salt.hex() + "$p" + hashlib.pbkdf2_hmac("sha256", p.encode(), salt, 300_000).hex()

def check_pass(p: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    return hmac.compare_digest(hash_pass(p, bytes.fromhex(salt), "p" if digest.startswith("p") else "s"), stored)

def is_central(req: Request) -> bool:
    """Navegador abierto en la misma máquina que el servidor, sin proxy en el medio."""
    ip = req.client.host if req.client else ""
    return (ip in ("127.0.0.1", "::1")
            and req.url.hostname in ("localhost", "127.0.0.1", "::1")
            and "x-forwarded-for" not in req.headers)

def is_lan(req: Request) -> bool:
    try:
        ip = ipaddress.ip_address(req.client.host)
    except (ValueError, AttributeError):
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    nets = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fc00::/7", "fe80::/10")
    return "x-forwarded-for" not in req.headers and any(ip in ipaddress.ip_network(n) for n in nets)

def token_hash(t: str) -> str:
    return hashlib.sha256(t.encode()).hexdigest()

def actor(req: Request) -> dict:
    # La cabecera propia impide que otra página web abierta en la central use la API.
    if req.headers.get("x-app") != "1":
        raise HTTPException(403, "Pedido no permitido")
    central = is_central(req)
    token = req.headers.get("x-token")
    if token:
        with tx() as c:
            u = c.execute("""SELECT u.*, r.perms role_perms, r.admin role_admin, r.name role FROM sessions s
                             JOIN users u ON u.id=s.user_id LEFT JOIN roles r ON r.id=u.role_id
                             WHERE s.token=? AND s.expires_at>datetime('now') AND u.active=1""", (token_hash(token),)).fetchone()
        if not u:
            raise HTTPException(401, "La sesión venció, volvé a ingresar")
        admin = bool(u["role_admin"]) and (central or is_lan(req))
        perms = set(json.loads(u["role_perms"] or "[]"))
        return {"id": u["id"], "name": u["name"], "role": u["role"], "admin": admin, "central": central,
                "perms": perms | set(ALL) if admin else perms}
    if central:
        with tx() as c:
            no_admin = not c.execute("SELECT 1 FROM users u JOIN roles r ON r.id=u.role_id WHERE r.admin=1 AND u.active=1").fetchone()
        if CENTRAL_OPEN or no_admin:
            return {"id": None, "name": "Computadora central", "admin": True, "central": True, "role": None, "perms": set(PERMS)}
    raise HTTPException(401, "Ingresá con tu usuario")

def need(*perms):
    """Alcanza con tener uno de los permisos indicados."""
    def dep(a: dict = Depends(actor)):
        if perms and not a["perms"] & set(perms):
            raise HTTPException(403, "No tenés permiso: " + " / ".join(PERMS[p] for p in perms))
        return a
    return dep

def admin_only(a: dict = Depends(actor)):
    if not a["admin"]:
        raise HTTPException(403, "Solo desde la computadora central o con un usuario con acceso total en la red local")
    return a

def require(a, *perms):
    need(*perms)(a)


# ---------- Modelos ----------
def clean(v):
    return (v.strip() or None) if isinstance(v, str) else v

class Product(BaseModel):
    description: str = Field(max_length=200)
    brand: Optional[str] = Field(None, max_length=100)
    specs: Optional[str] = Field(None, max_length=300)
    quantity: Optional[int] = Field(None, ge=1, le=1_000_000)

    @field_validator("description")
    def not_blank(cls, v):
        if not v.strip():
            raise ValueError("Falta el producto")
        return v.strip()

class ItemIn(Product):
    missing_quantity: Optional[int] = Field(0, ge=0, le=1_000_000)

class ReqIn(Product):
    route: str = "local"

class LineIn(Product):
    supplier_id: Optional[int] = None

class Login(BaseModel):
    username: str
    password: str

class UserIn(BaseModel):
    username: str
    name: str
    password: Optional[str] = None
    role_id: int
    active: bool = True

class RoleIn(BaseModel):
    name: str
    perms: list[str] = []
    admin: bool = False

class CustomerIn(BaseModel):
    name: str
    customer_number: Optional[str] = None
    kind: str = "persona"
    phone: Optional[str] = None

class NameIn(BaseModel):
    name: str
    contact: Optional[str] = None

class OrderIn(BaseModel):
    customer_id: Optional[int] = None
    subclient: Optional[str] = None
    notes: Optional[str] = None
    quick: bool = False
    items: list[ItemIn] = []

class Ask(BaseModel):
    request_ids: list[int]
    question: Optional[str] = None

class Decision(BaseModel):
    decision: str
    quantity: Optional[int] = Field(None, ge=1)
    comment: Optional[str] = None

class SupOrderIn(BaseModel):
    request_ids: list[int] = []
    supplier_id: Optional[int] = None
    notes: Optional[str] = None

class SupplierChange(BaseModel):
    supplier_id: Optional[int] = None

class Receive(BaseModel):
    quantity: Optional[int] = Field(None, ge=1)

class Settings(BaseModel):
    history_retention_days: int = Field(ge=0, le=36500)
    approval_required: bool


# ---------- Mantenimiento ----------
def remove_files(names):
    for n in names:
        if n:
            try:
                (UPLOADS / Path(n).name).unlink()
            except OSError:
                pass

def purge():
    with tx() as c:
        days = int(setting(c, "history_retention_days"))
        c.execute("DELETE FROM sessions WHERE expires_at<datetime('now')")
        c.execute("DELETE FROM notices WHERE created_at<datetime('now','-30 days')")
        c.execute("DELETE FROM ops WHERE created_at<datetime('now','-90 days')")
        if days <= 0:
            return
        old = "closed_at IS NOT NULL AND closed_at < datetime('now',?)"
        a = (f"-{days} days",)
        files = [r[0] for r in c.execute(f"SELECT invoice_file FROM orders WHERE {old}", a)]
        files += [r[0] for r in c.execute(f"SELECT file FROM invoices WHERE supplier_order_id IN (SELECT id FROM supplier_orders WHERE {old})", a)]
        files += [r[0] for r in c.execute(f"SELECT file FROM photos WHERE request_id IN (SELECT id FROM requests WHERE {old})", a)]
        for t in ("requests", "orders", "supplier_orders"):
            c.execute(f"DELETE FROM {t} WHERE {old}", a)
        # Una foto puede estar compartida con una línea copiada que sigue abierta.
        used = {r[0] for r in c.execute("SELECT file FROM photos")}
    remove_files(f for f in files if f not in used)

def migrate(path):
    """Crea la base o actualiza la de una versión anterior (también la de un respaldo viejo)."""
    schema = (RES / "schema.sql").read_text(encoding="utf-8")
    c = sqlite3.connect(path, timeout=30)
    try:
        def columns(t):
            return [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
        old = bool(columns("users")) and "role_id" not in columns("users")
        c.execute("PRAGMA foreign_keys = OFF")
        with c:
            table = c.execute("SELECT sql FROM sqlite_master WHERE name='requests'").fetchone()
            if table and "pendiente_local" not in table[0]:
                # SQLite no deja cambiar un CHECK: se rehace la tabla con los estados nuevos.
                new = re.search(r"CREATE TABLE IF NOT EXISTS requests \(.*?\);", schema, re.S).group(0)
                c.execute(new.replace("IF NOT EXISTS requests", "requests_new"))
                cols = ",".join(columns("requests"))
                c.execute(f"INSERT INTO requests_new({cols}) SELECT {cols} FROM requests")
                c.execute("DROP TABLE requests")
                c.execute("ALTER TABLE requests_new RENAME TO requests")
            if columns("supplier_orders") and "asked" not in columns("supplier_orders"):
                c.execute("ALTER TABLE supplier_orders ADD COLUMN printed INTEGER NOT NULL DEFAULT 0")
                c.execute("ALTER TABLE supplier_orders ADD COLUMN asked INTEGER NOT NULL DEFAULT 0")
            if old:
                c.execute("ALTER TABLE users ADD COLUMN role_id INTEGER REFERENCES roles(id)")
        c.executescript(schema)
        with c:
            if not c.execute("SELECT 1 FROM roles").fetchone():
                for name, perms, admin, fixed in DEFAULT_ROLES:
                    c.execute("INSERT INTO roles(name,perms,admin,fixed) VALUES(?,?,?,?)", (name, json.dumps(perms), admin, fixed))
            if old:
                ids = dict(c.execute("SELECT name,id FROM roles"))
                for uid, admin, perms in c.execute("SELECT id,admin_red,perms FROM users").fetchall():
                    p = set(json.loads(perms))
                    role = "Jefe" if admin else "Repositor" if p & {"deposito", "proveedor"} else "Caja"
                    c.execute("UPDATE users SET role_id=? WHERE id=?", (ids[role], uid))
                # Ahora la aprobación se pide solo cuando hay dudas.
                c.execute("UPDATE settings SET value='0' WHERE key='approval_required'")
    finally:
        c.close()

@asynccontextmanager
async def lifespan(app):
    migrate(DB)
    with tx() as c:
        c.execute("PRAGMA journal_mode=WAL")

    async def loop():
        while True:
            try:
                purge()
            except Exception as e:
                print("purge error:", e)
            await asyncio.sleep(86400)
    t = asyncio.create_task(loop())
    yield
    t.cancel()

app = FastAPI(lifespan=lifespan, title="Pedidos y faltantes")
api = APIRouter(prefix="/api")

@app.middleware("http")
async def track_changes(request: Request, call_next):
    global VERSION
    op = request.headers.get("x-op-id", "")[:64] if request.method != "GET" else ""
    if op:
        try:   # la respuesta guardada solo se entrega a alguien identificado
            actor(request)
        except HTTPException as e:
            return JSONResponse({"detail": e.detail}, status_code=e.status_code)
        with tx() as c:
            done = c.execute("SELECT response FROM ops WHERE id=?", (op,)).fetchone()
        if done:
            return Response(done[0], media_type="application/json")
    resp = await call_next(request)
    if op and resp.status_code < 300:
        data = b"".join([chunk async for chunk in resp.body_iterator])
        with tx() as c:
            c.execute("INSERT OR IGNORE INTO ops(id,response) VALUES(?,?)", (op, data.decode()))
        resp = Response(data, resp.status_code, media_type="application/json")
    if request.method != "GET" and resp.status_code < 300 and not request.url.path.endswith(("/login", "/logout", "/link")):
        VERSION += 1
    resp.headers["X-Content-Type-Options"] = "nosniff"
    if not request.url.path.startswith("/d/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp

@app.exception_handler(sqlite3.IntegrityError)
async def integrity(request, exc):
    return JSONResponse({"detail": "Ese dato ya existe o está en uso"}, status_code=400)


# ---------- Sesión y usuarios ----------
@api.post("/login")
def login(b: Login, req: Request):
    if req.headers.get("x-app") != "1":
        raise HTTPException(403)
    ip = req.client.host
    n, since = FAILS.get(ip, (0, time.time()))
    if time.time() - since > 300:
        n, since = 0, time.time()
    if n >= 8:
        raise HTTPException(429, "Demasiados intentos, esperá 5 minutos")
    with tx() as c:
        u = c.execute("SELECT * FROM users WHERE username=? AND active=1", (b.username.strip(),)).fetchone()
        if not u or not check_pass(b.password, u["pass_hash"]):
            FAILS[ip] = (n + 1, since)
            raise HTTPException(400, "Usuario o clave incorrectos")
        t = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions VALUES(?,?,datetime('now','+30 days'))", (token_hash(t), u["id"]))
    FAILS.pop(ip, None)
    return {"token": t}

@api.post("/logout")
def logout(req: Request):
    with tx() as c:
        c.execute("DELETE FROM sessions WHERE token=?", (token_hash(req.headers.get("x-token", "")),))
    return {"ok": True}

@api.get("/me")
def me(a: dict = Depends(actor)):
    with tx() as c:
        approval = setting(c, "approval_required") == "1"
    data = {**a, "perms": sorted(a["perms"]), "approval_required": approval}
    if a["central"]:   # solo la central muestra la dirección para los demás equipos
        from arranque import PORT, addresses
        data["addresses"] = [f"{ip}:{PORT}" for ip in addresses()]
    return data

@api.get("/version")
def version(a: dict = Depends(actor)):
    return {"v": VERSION}

def notify(c, perm, title, body, a):
    insert(c, "notices", perm=perm, title=title, body=body, author=a["id"])

def label(r):
    q = r["quantity"]
    return " ".join(x for x in (r["description"], r["brand"], f"x {q}" if q else None) if x)

def notices_for(perms, after, author=None):
    marks = ",".join("?" * len(perms)) or "''"
    with tx() as c:
        last = c.execute("SELECT COALESCE(MAX(id),0) FROM notices").fetchone()[0]
        found = [] if after < 0 else rows(c, f"""SELECT id,title,body FROM notices WHERE id>? AND perm IN ({marks})
                    AND author IS NOT ? ORDER BY id DESC LIMIT 10""", (after, *perms, author))
    return {"last": last, "notices": found[::-1]}

@api.get("/notices")
def notices(after: int = -1, a: dict = Depends(actor)):
    return notices_for(sorted(a["perms"]), after, a["id"])

@api.get("/users", dependencies=[Depends(admin_only)])
def users():
    with tx() as c:
        us = rows(c, "SELECT id,username,name,role_id,active FROM users ORDER BY name")
        rs = rows(c, "SELECT * FROM roles ORDER BY id")
    return {"perms": PERMS, "users": us, "roles": [{**r, "perms": json.loads(r["perms"])} for r in rs]}

def role_fields(b: RoleIn):
    if not b.name.strip():
        raise HTTPException(400, "Falta el nombre del rol")
    return dict(name=b.name.strip(), admin=int(b.admin), perms=json.dumps([p for p in b.perms if p in PERMS]))

def editable_role(c, rid):
    if one(c, "roles", rid, "Ese rol no existe")["fixed"]:
        raise HTTPException(400, "El rol de desarrollador no se cambia")

@api.post("/roles", dependencies=[Depends(admin_only)])
def new_role(b: RoleIn):
    with tx() as c:
        return {"id": insert(c, "roles", **role_fields(b))}

@api.put("/roles/{rid}", dependencies=[Depends(admin_only)])
def edit_role(rid: int, b: RoleIn):
    with tx() as c:
        editable_role(c, rid)
        update(c, "roles", rid, **role_fields(b))
    return {"ok": True}

@api.delete("/roles/{rid}", dependencies=[Depends(admin_only)])
def del_role(rid: int):
    with tx() as c:
        editable_role(c, rid)
        if c.execute("SELECT 1 FROM users WHERE role_id=?", (rid,)).fetchone():
            raise HTTPException(400, "Hay usuarios con ese rol")
        c.execute("DELETE FROM roles WHERE id=?", (rid,))
    return {"ok": True}

def user_fields(c, b: UserIn):
    if not b.username.strip() or not b.name.strip():
        raise HTTPException(400, "Completá usuario y nombre")
    if b.password is not None and b.password != "" and len(b.password) < 6:
        raise HTTPException(400, "La clave necesita al menos 6 caracteres")
    one(c, "roles", b.role_id, "Elegí un rol")
    d = dict(username=b.username.strip(), name=b.name.strip(), role_id=b.role_id, active=int(b.active))
    if b.password:
        d["pass_hash"] = hash_pass(b.password)
    return d

@api.post("/users", dependencies=[Depends(admin_only)])
def new_user(b: UserIn):
    if not b.password:
        raise HTTPException(400, "Falta la clave")
    with tx() as c:
        return {"id": insert(c, "users", **user_fields(c, b))}

@api.put("/users/{uid}", dependencies=[Depends(admin_only)])
def edit_user(uid: int, b: UserIn):
    with tx() as c:
        one(c, "users", uid)
        d = user_fields(c, b)
        update(c, "users", uid, **d)
        if "pass_hash" in d or not b.active:
            c.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
    return {"ok": True}

@api.delete("/users/{uid}", dependencies=[Depends(admin_only)])
def del_user(uid: int):
    with tx() as c:
        c.execute("DELETE FROM users WHERE id=?", (uid,))
    return {"ok": True}


# ---------- Clientes, subclientes y proveedores ----------
def customer_fields(b: CustomerIn):
    if not b.name.strip() or b.kind not in ("persona", "sociedad"):
        raise HTTPException(400, "Completá el nombre del cliente")
    return dict(name=b.name.strip(), customer_number=clean(b.customer_number), kind=b.kind, phone=clean(b.phone))

@api.get("/customers", dependencies=[Depends(need("clientes", "pedidos", "estados"))])
def customers():
    with tx() as c:
        cs = rows(c, "SELECT * FROM customers ORDER BY name")
        subs = rows(c, "SELECT * FROM subclients ORDER BY name")
    for x in cs:
        x["subclients"] = [s for s in subs if s["customer_id"] == x["id"]]
    return cs

@api.post("/customers", dependencies=[Depends(need("clientes"))])
def new_customer(b: CustomerIn):
    with tx() as c:
        return {"id": insert(c, "customers", **customer_fields(b))}

@api.put("/customers/{cid}", dependencies=[Depends(need("clientes"))])
def edit_customer(cid: int, b: CustomerIn):
    with tx() as c:
        if one(c, "customers", cid)["customer_number"] == "MOSTRADOR":
            raise HTTPException(400, "El cliente de mostrador no se edita")
        update(c, "customers", cid, **customer_fields(b))
    return {"ok": True}

@api.delete("/customers/{cid}", dependencies=[Depends(need("clientes"))])
def del_customer(cid: int):
    with tx() as c:
        if one(c, "customers", cid)["customer_number"] == "MOSTRADOR":
            raise HTTPException(400, "El cliente de mostrador no se borra")
        if c.execute("SELECT 1 FROM orders WHERE customer_id=?", (cid,)).fetchone():
            raise HTTPException(400, "Tiene pedidos cargados o en el historial")
        c.execute("DELETE FROM customers WHERE id=?", (cid,))
    return {"ok": True}

@api.post("/customers/{cid}/subclients", dependencies=[Depends(need("clientes"))])
def new_sub(cid: int, b: NameIn):
    if not b.name.strip():
        raise HTTPException(400, "Falta el nombre")
    with tx() as c:
        one(c, "customers", cid)
        return {"id": insert(c, "subclients", customer_id=cid, name=b.name.strip())}

@api.delete("/subclients/{sid}", dependencies=[Depends(need("clientes"))])
def del_sub(sid: int):
    with tx() as c:
        c.execute("DELETE FROM subclients WHERE id=?", (sid,))
    return {"ok": True}

@api.get("/suppliers", dependencies=[Depends(need("proveedor", "recibir", "facturas"))])
def suppliers():
    with tx() as c:
        return rows(c, "SELECT * FROM suppliers ORDER BY name")

@api.post("/suppliers", dependencies=[Depends(need("proveedor"))])
def new_supplier(b: NameIn):
    if not b.name.strip():
        raise HTTPException(400, "Falta el nombre del proveedor")
    with tx() as c:
        return {"id": insert(c, "suppliers", name=b.name.strip(), contact=clean(b.contact))}


# ---------- Faltantes ----------
# Quién puede editar o eliminar un faltante según la etapa en que está.
STAGE_PERMS = {"pendiente_local": ("faltantes", "local"),
               "pendiente_deposito": ("faltantes", "deposito"),
               "pendiente_proveedor": ("faltantes", "proveedor"),
               "en_pedido": ("proveedor",)}

def open_request(c, rid):
    r = one(c, "requests", rid, "Ese faltante ya no existe")
    if r["closed_at"]:
        raise HTTPException(400, "Ese faltante ya está cerrado")
    return r

def with_photos(c, reqs):
    ph = {}
    for p in c.execute("SELECT request_id,file FROM photos"):
        ph.setdefault(p[0], []).append(p[1])
    for r in reqs:
        r["photos"] = ph.get(r["id"], [])
    return reqs

def item_supplied(c, item_id):
    """El producto del cliente ya está disponible: pasa a pendiente de guardado."""
    if item_id and not c.execute("SELECT 1 FROM requests WHERE item_id=? AND closed_at IS NULL", (item_id,)).fetchone():
        c.execute("UPDATE items SET status='pendiente_guardado', missing_quantity=0 WHERE id=? AND status='faltante_stock'", (item_id,))

def close_request(c, r, status, a):
    update(c, "requests", r["id"], status=status, closed_at=now(c), closed_by=a["name"])
    if status in ("resuelto_local", "resuelto_deposito", "recibido"):
        item_supplied(c, r["item_id"])

@api.get("/requests")
def list_requests(a: dict = Depends(actor)):
    with tx() as c:
        rs = with_photos(c, rows(c, "SELECT * FROM requests WHERE closed_at IS NULL ORDER BY created_at DESC, id DESC"))
        stats = {}
        # Uso por marca en 90 días: faltantes sueltos + productos pedidos por clientes.
        for brand, q in c.execute("""SELECT brand, quantity FROM requests WHERE item_id IS NULL AND status NOT IN ('anulado','rechazado') AND created_at>=datetime('now','-90 days')
              UNION ALL SELECT i.brand, i.quantity FROM items i JOIN orders o ON o.id=i.order_id WHERE o.status!='anulado' AND o.created_at>=datetime('now','-90 days')"""):
            if brand:
                s = stats.setdefault(brand.strip().lower(), [0, 0])
                s[0] += 1
                s[1] += q or 0
    for r in rs:
        r["brand_times"], r["brand_units"] = stats.get((r["brand"] or "").strip().lower(), (0, 0))
    return rs

def to_approval(c, r, question, a):
    if r["status"] == "en_pedido":
        update(c, "requests", r["id"], approval="pendiente", answer=None, answered_by=None, question=question)
    else:
        update(c, "requests", r["id"], status="pendiente_proveedor", approval="pendiente", answer=None,
               answered_by=None, question=question)
    notify(c, "notif_compras", "Aprobación pendiente", label(r), a)

@api.post("/requests")
def new_request(b: ReqIn, a: dict = Depends(need("faltantes"))):
    if b.route not in ("local", "deposito", "proveedor", "aprobacion"):
        raise HTTPException(400)
    with tx() as c:
        status = "pendiente_proveedor" if b.route == "aprobacion" else "pendiente_" + b.route
        rid = insert(c, "requests", description=b.description, brand=clean(b.brand), specs=clean(b.specs),
                     quantity=b.quantity, status=status, created_by=a["name"])
        r = one(c, "requests", rid)
        notify(c, "notif_faltantes", "Faltante de stock", label(r), a)
        if b.route == "aprobacion":
            to_approval(c, r, "¿Hacemos el pedido de este producto?", a)
    return {"id": rid}

@api.post("/requests/{rid}/local")
def local_check(rid: int, found: bool, a: dict = Depends(need("local"))):
    with tx() as c:
        r = open_request(c, rid)
        if r["status"] != "pendiente_local":
            raise HTTPException(400, "Ya fue revisado")
        if found:
            close_request(c, r, "resuelto_local", a)
        else:
            update(c, "requests", rid, status="pendiente_deposito")
            notify(c, "notif_faltantes", "Buscar en depósito", label(r), a)
    return {"ok": True}

def changes_order(old, b: Product):
    """Cambió el producto o subió la cantidad: la aprobación anterior ya no vale."""
    return ((old["description"], old["brand"], old["specs"]) != (b.description, clean(b.brand), clean(b.specs))
            or (old["quantity"] != b.quantity and (b.quantity is None or old["quantity"] is None or b.quantity > old["quantity"])))

@api.put("/requests/{rid}")
def edit_request(rid: int, b: Product, a: dict = Depends(actor)):
    with tx() as c:
        r = open_request(c, rid)
        require(a, *STAGE_PERMS[r["status"]])
        d = dict(description=b.description, brand=clean(b.brand), specs=clean(b.specs), quantity=b.quantity)
        if r["approval"] and changes_order(r, b) and "aprobar" not in a["perms"]:
            d["approval"] = None
        update(c, "requests", rid, **d)
    return {"ok": True}

@api.delete("/requests/{rid}")
def delete_request(rid: int, a: dict = Depends(actor)):
    with tx() as c:
        r = open_request(c, rid)
        require(a, *STAGE_PERMS[r["status"]])
        close_request(c, r, "anulado", a)
    return {"ok": True}

@api.post("/requests/{rid}/restore")
def restore_request(rid: int, a: dict = Depends(actor)):
    with tx() as c:
        r = one(c, "requests", rid)
        if r["status"] not in ("anulado", "rechazado", "resuelto_local", "resuelto_deposito"):
            raise HTTPException(400, "Ese faltante no se puede reabrir")
        status = {"resuelto_local": "pendiente_local", "resuelto_deposito": "pendiente_deposito"}.get(r["status"], "pendiente_proveedor")
        require(a, *STAGE_PERMS[status])
        update(c, "requests", rid, status=status, closed_at=None, closed_by=None, supplier_order_id=None, approval=None)
    return {"ok": True}

@api.post("/requests/{rid}/deposit")
def deposit(rid: int, found: bool, a: dict = Depends(need("deposito"))):
    with tx() as c:
        r = open_request(c, rid)
        if r["status"] != "pendiente_deposito":
            raise HTTPException(400, "Ya fue revisado")
        if found:
            close_request(c, r, "resuelto_deposito", a)
        else:
            update(c, "requests", rid, status="pendiente_proveedor")
    return {"ok": True}

@api.post("/approvals")
def ask(b: Ask, a: dict = Depends(need("faltantes", "proveedor", "local"))):
    with tx() as c:
        for rid in b.request_ids:
            r = open_request(c, rid)
            if r["approval"] not in ("pendiente", "aprobado"):
                to_approval(c, r, clean(b.question) or "¿Hacemos el pedido de este producto?", a)
    return {"ok": True}

@api.post("/requests/{rid}/decide")
def decide(rid: int, b: Decision, a: dict = Depends(need("aprobar"))):
    if b.decision not in ("aprobado", "rechazado"):
        raise HTTPException(400)
    with tx() as c:
        r = open_request(c, rid)
        if r["approval"] != "pendiente":
            raise HTTPException(400, "Esa consulta ya fue respondida")
        update(c, "requests", rid, approval=b.decision, answer=clean(b.comment), answered_by=a["name"])
        if b.decision == "rechazado":
            close_request(c, r, "rechazado", a)
        else:
            update(c, "requests", rid, quantity=b.quantity)
            if r["status"] != "en_pedido":   # aprobado: pasa solo a los pedidos a proveedor
                update(c, "requests", rid, status="en_pedido", supplier_order_id=order_for(c, None, a))
                notify(c, "notif_compras", "Pedido a proveedor", label(r) + " (aprobado)", a)
    return {"ok": True}


# ---------- Pedidos a proveedores ----------
def open_sup_order(c, sid):
    o = one(c, "supplier_orders", sid, "Ese pedido ya no existe")
    if o["closed_at"]:
        raise HTTPException(400, "Ese pedido ya está cerrado")
    return o

def other_order(c, supplier_id, current, a):
    sid = order_for(c, supplier_id, a)
    if sid == current:
        raise HTTPException(400, "Elegí un proveedor distinto al de este pedido")
    return sid

def order_for(c, supplier_id, a):
    """Pedido pendiente (sin enviar) de ese proveedor, o uno nuevo."""
    if supplier_id is not None:
        one(c, "suppliers", supplier_id, "Proveedor inexistente")
    r = c.execute("SELECT id FROM supplier_orders WHERE status='pendiente' AND closed_at IS NULL AND supplier_id IS ?", (supplier_id,)).fetchone()
    return r[0] if r else insert(c, "supplier_orders", supplier_id=supplier_id, created_by=a["name"])

@api.get("/supplier-orders", dependencies=[Depends(need("proveedor", "recibir", "facturas"))])
def supplier_orders(a: dict = Depends(actor)):
    with tx() as c:
        os_ = rows(c, """SELECT o.*, s.name supplier FROM supplier_orders o LEFT JOIN suppliers s ON s.id=o.supplier_id
                         WHERE o.closed_at IS NULL ORDER BY o.created_at DESC, o.id DESC""")
        lines = with_photos(c, rows(c, "SELECT * FROM requests WHERE status='en_pedido' ORDER BY id"))
        inv = rows(c, "SELECT * FROM invoices ORDER BY id") if "facturas" in a["perms"] else []
    for o in os_:
        o["lines"] = [x for x in lines if x["supplier_order_id"] == o["id"]]
        o["invoices"] = [x for x in inv if x["supplier_order_id"] == o["id"]]
    return os_

@api.post("/supplier-orders")
def new_sup_order(b: SupOrderIn, a: dict = Depends(need("proveedor"))):
    with tx() as c:
        sid = order_for(c, b.supplier_id, a)
        for rid in b.request_ids:
            if open_request(c, rid)["status"] != "pendiente_proveedor":
                raise HTTPException(400, "Uno de los productos ya no está pendiente")
            update(c, "requests", rid, status="en_pedido", supplier_order_id=sid)
        if b.request_ids:
            notify(c, "notif_compras", "Pedido a proveedor", f"{a['name']} agregó {len(b.request_ids)} producto(s) al pedido #{sid}", a)
        if clean(b.notes):
            update(c, "supplier_orders", sid, notes=clean(b.notes))
    return {"id": sid}

@api.put("/supplier-orders/{sid}/supplier")
def set_supplier(sid: int, b: SupplierChange, a: dict = Depends(need("proveedor"))):
    with tx() as c:
        open_sup_order(c, sid)
        if b.supplier_id is not None:
            one(c, "suppliers", b.supplier_id, "Proveedor inexistente")
        update(c, "supplier_orders", sid, supplier_id=b.supplier_id)
    return {"ok": True}

@api.post("/supplier-orders/{sid}/lines")
def add_line(sid: int, b: Product, a: dict = Depends(need("proveedor"))):
    with tx() as c:
        open_sup_order(c, sid)
        return {"id": insert(c, "requests", description=b.description, brand=clean(b.brand), specs=clean(b.specs),
                             quantity=b.quantity, status="en_pedido", supplier_order_id=sid, created_by=a["name"],
                             approval="aprobado" if "aprobar" in a["perms"] else None)}

@api.post("/requests/{rid}/move")
def move_line(rid: int, b: SupplierChange, a: dict = Depends(need("proveedor"))):
    with tx() as c:
        r = open_request(c, rid)
        if r["status"] != "en_pedido":
            raise HTTPException(400, "El producto no está en un pedido")
        update(c, "requests", rid, supplier_order_id=other_order(c, b.supplier_id, r["supplier_order_id"], a))
    return {"ok": True}

@api.post("/requests/{rid}/copy")
def copy_line(rid: int, b: LineIn, a: dict = Depends(need("proveedor"))):
    """Mismo producto pedido también a otro proveedor."""
    with tx() as c:
        r = open_request(c, rid)
        if r["status"] != "en_pedido":
            raise HTTPException(400, "El producto no está en un pedido")
        keep = r["approval"] if "aprobar" in a["perms"] or not changes_order(r, b) else None
        nid = insert(c, "requests", description=b.description, brand=clean(b.brand), specs=clean(b.specs),
                     quantity=b.quantity, status="en_pedido", item_id=r["item_id"], approval=keep,
                     supplier_order_id=other_order(c, b.supplier_id, r["supplier_order_id"], a), created_by=a["name"])
        c.execute("INSERT INTO photos(request_id,file) SELECT ?,file FROM photos WHERE request_id=?", (nid, rid))
    return {"id": nid}

@api.post("/requests/{rid}/unorder")
def unorder(rid: int, a: dict = Depends(need("proveedor"))):
    with tx() as c:
        if open_request(c, rid)["status"] != "en_pedido":
            raise HTTPException(400)
        update(c, "requests", rid, status="pendiente_proveedor", supplier_order_id=None)
    return {"ok": True}

def check_sendable(c, o, a):
    if not o["supplier_id"]:
        raise HTTPException(400, "Primero asignale un proveedor al pedido")
    lines = rows(c, "SELECT * FROM requests WHERE supplier_order_id=? AND status='en_pedido'", (o["id"],))
    if not lines:
        raise HTTPException(400, "El pedido no tiene productos")
    if setting(c, "approval_required") == "1":
        missing = [x["description"] for x in lines if x["approval"] != "aprobado"]
        if missing and "aprobar" not in a["perms"]:
            raise HTTPException(400, "Falta aprobación para: " + ", ".join(missing))
        for x in lines:
            if x["approval"] != "aprobado":
                update(c, "requests", x["id"], approval="aprobado", answered_by=a["name"])

def finish_if_empty(c, sid):
    if not c.execute("SELECT 1 FROM requests WHERE supplier_order_id=? AND status='en_pedido'", (sid,)).fetchone():
        update(c, "supplier_orders", sid, status="recibido", closed_at=now(c))

def excel_orders(c):
    os_ = rows(c, """SELECT o.id, o.status, o.printed, o.asked, s.name supplier FROM supplier_orders o
                     LEFT JOIN suppliers s ON s.id=o.supplier_id WHERE o.closed_at IS NULL ORDER BY o.id""")
    lines = rows(c, "SELECT * FROM requests WHERE status='en_pedido' ORDER BY id")
    for o in os_:
        o["lines"] = [x for x in lines if x["supplier_order_id"] == o["id"]]
    return [o for o in os_ if o["lines"]]

@api.get("/supplier-excel", dependencies=[Depends(need("proveedor"))])
def excel_info():
    with tx() as c:
        return [{k: v for k, v in o.items() if k != "lines"} for o in excel_orders(c)]

class ExcelIn(BaseModel):
    asked: Optional[list[int]] = None   # None: no se preguntó, queda como estaba

@api.post("/supplier-excel", dependencies=[Depends(need("proveedor"))])
def excel_emit(b: ExcelIn):
    import excel
    with tx() as c:
        orders = excel_orders(c)
        if not orders:
            raise HTTPException(400, "No hay productos en pedidos a proveedores")
        for o in orders:
            if b.asked is not None and o["printed"]:
                o["asked"] = int(o["id"] in b.asked)
            update(c, "supplier_orders", o["id"], printed=1, asked=o["asked"])
        path = DATA / "excel" / "pedidos-proveedores.xlsx"
        excel.write(path, orders)
    return {"url": temp_link(path, f"pedidos-proveedores-{datetime.now():%Y-%m-%d}.xlsx")}

@api.post("/supplier-orders/{sid}/status")
def sup_status(sid: int, status: str, a: dict = Depends(actor)):
    if status not in ("pendiente", "enviado", "recibido"):
        raise HTTPException(400)
    require(a, "recibir" if status == "recibido" else "proveedor")
    with tx() as c:
        o = open_sup_order(c, sid)
        if status != "pendiente" and o["status"] == "pendiente":
            check_sendable(c, o, a)
        if status == "recibido":
            for r in rows(c, "SELECT * FROM requests WHERE supplier_order_id=? AND status='en_pedido'", (sid,)):
                close_request(c, r, "recibido", a)
            finish_if_empty(c, sid)
        else:
            update(c, "supplier_orders", sid, status=status)
            if status == "enviado":
                notify(c, "notif_compras", "Pedido enviado", f"Pedido #{sid} enviado al proveedor", a)
    return {"ok": True}

@api.post("/requests/{rid}/receive")
def receive(rid: int, b: Receive, a: dict = Depends(need("recibir"))):
    with tx() as c:
        r = open_request(c, rid)
        if r["status"] != "en_pedido":
            raise HTTPException(400)
        o = open_sup_order(c, r["supplier_order_id"])
        if o["status"] == "pendiente":
            raise HTTPException(400, "El pedido todavía no figura como enviado")
        if b.quantity and r["quantity"] and b.quantity < r["quantity"]:
            insert(c, "requests", description=r["description"], brand=r["brand"], specs=r["specs"], quantity=b.quantity,
                   status="recibido", supplier_order_id=o["id"], created_by=r["created_by"], closed_by=a["name"], closed_at=now(c))
            update(c, "requests", rid, quantity=r["quantity"] - b.quantity)
        else:
            if b.quantity:
                update(c, "requests", rid, quantity=b.quantity)
            close_request(c, r, "recibido", a)
            finish_if_empty(c, o["id"])
    return {"ok": True}

@api.delete("/supplier-orders/{sid}")
def delete_sup_order(sid: int, keep: bool = True, a: dict = Depends(need("proveedor"))):
    """keep=true devuelve los productos a pendientes; false los elimina."""
    with tx() as c:
        open_sup_order(c, sid)
        for r in rows(c, "SELECT * FROM requests WHERE supplier_order_id=? AND status='en_pedido'", (sid,)):
            if keep:
                update(c, "requests", r["id"], status="pendiente_proveedor", supplier_order_id=None)
            else:
                close_request(c, r, "anulado", a)
        update(c, "supplier_orders", sid, status="anulado", closed_at=now(c))
    return {"ok": True}


# ---------- Pedidos de clientes ----------
ORD_SQL = "SELECT o.*, c.name customer, c.customer_number, c.kind FROM orders o JOIN customers c ON c.id=o.customer_id"

def open_order(c, oid):
    o = one(c, "orders", oid, "Ese pedido ya no existe")
    if o["closed_at"]:
        raise HTTPException(400, "Ese pedido ya está cerrado")
    return o

def sync_item_request(c, iid, a):
    """Mantiene un solo faltante abierto por producto del cliente, nunca duplicado."""
    it = one(c, "items", iid)
    reqs = rows(c, "SELECT * FROM requests WHERE item_id=? AND closed_at IS NULL", (iid,))
    if it["status"] != "faltante_stock":
        for r in reqs:
            if r["status"] != "en_pedido":
                close_request(c, r, "anulado", a)
        return
    qty = it["missing_quantity"] or it["quantity"] if it["missing_quantity"] is not None else None
    d = dict(description=it["description"], brand=it["brand"], specs=it["specs"], quantity=qty)
    if not reqs:
        insert(c, "requests", **d, status="pendiente_deposito", item_id=iid, created_by=a["name"])
    for r in reqs:
        if r["status"] != "en_pedido":
            update(c, "requests", r["id"], **d, approval=None)

def item_fields(b: ItemIn):
    return dict(description=b.description, brand=clean(b.brand), specs=clean(b.specs),
                quantity=b.quantity, missing_quantity=b.missing_quantity)

def create_item(c, oid, b, a):
    missing = b.missing_quantity is None or b.missing_quantity > 0
    iid = insert(c, "items", order_id=oid, **item_fields(b), status="faltante_stock" if missing else "pendiente_guardado")
    sync_item_request(c, iid, a)
    return iid

@api.get("/orders", dependencies=[Depends(need("pedidos", "estados"))])
def orders():
    with tx() as c:
        os_ = rows(c, ORD_SQL + " WHERE o.closed_at IS NULL ORDER BY (o.order_type='al_momento') DESC, o.created_at DESC, o.id DESC")
        items = rows(c, "SELECT * FROM items ORDER BY id")
    for o in os_:
        o["items"] = [i for i in items if i["order_id"] == o["id"]]
    return os_

@api.post("/orders")
def new_order(b: OrderIn, a: dict = Depends(need("pedidos"))):
    if b.quick and not b.items:
        raise HTTPException(400, "Agregá al menos un producto")
    with tx() as c:
        cid = b.customer_id
        if not cid:
            if not b.quick:
                raise HTTPException(400, "Elegí un cliente")
            cid = c.execute("SELECT id FROM customers WHERE customer_number='MOSTRADOR'").fetchone()[0]
        one(c, "customers", cid, "Cliente inexistente")
        oid = insert(c, "orders", customer_id=cid, subclient=clean(b.subclient), notes=clean(b.notes),
                     order_type="al_momento" if b.quick else "programado", created_by=a["name"])
        for it in b.items:
            create_item(c, oid, it, a)
    return {"id": oid}

@api.post("/orders/{oid}/status")
def order_status(oid: int, status: str, a: dict = Depends(need("estados"))):
    if status not in ("pendiente_armado", "armado", "entregado"):
        raise HTTPException(400)
    with tx() as c:
        open_order(c, oid)
        update(c, "orders", oid, status=status, closed_at=now(c) if status == "entregado" else None)
    return {"ok": True}

@api.post("/orders/{oid}/restore")
def restore_order(oid: int, a: dict = Depends(actor)):
    with tx() as c:
        o = one(c, "orders", oid)
        if not o["closed_at"]:
            raise HTTPException(400, "El pedido ya está abierto")
        require(a, "pedidos" if o["status"] == "anulado" else "estados")
        update(c, "orders", oid, status="armado" if o["status"] == "entregado" else "pendiente_armado", closed_at=None)
        if o["status"] == "anulado":
            for i in rows(c, "SELECT id FROM items WHERE order_id=?", (oid,)):
                sync_item_request(c, i["id"], a)
    return {"ok": True}

@api.delete("/orders/{oid}")
def delete_order(oid: int, a: dict = Depends(need("pedidos"))):
    with tx() as c:
        open_order(c, oid)
        for r in rows(c, "SELECT r.* FROM requests r JOIN items i ON i.id=r.item_id WHERE i.order_id=? AND r.closed_at IS NULL AND r.status!='en_pedido'", (oid,)):
            close_request(c, r, "anulado", a)
        update(c, "orders", oid, status="anulado", closed_at=now(c))
    return {"ok": True}

@api.post("/orders/{oid}/items")
def add_item(oid: int, b: ItemIn, a: dict = Depends(need("pedidos"))):
    with tx() as c:
        open_order(c, oid)
        return {"id": create_item(c, oid, b, a)}

@api.put("/items/{iid}")
def edit_item(iid: int, b: ItemIn, a: dict = Depends(need("pedidos"))):
    with tx() as c:
        it = one(c, "items", iid)
        open_order(c, it["order_id"])
        d = item_fields(b)
        missing = b.missing_quantity is None or b.missing_quantity > 0
        if missing:
            d["status"] = "faltante_stock"
        elif it["missing_quantity"] != 0 and it["status"] == "faltante_stock":
            d["status"] = "pendiente_guardado"
        if any(it[k] != v for k, v in d.items()):
            update(c, "items", iid, **d)
            sync_item_request(c, iid, a)
    return {"ok": True}

@api.post("/items/{iid}/status")
def item_status(iid: int, status: str, a: dict = Depends(need("pedidos", "estados"))):
    if status not in ("pendiente_guardado", "en_pedido", "faltante_stock"):
        raise HTTPException(400)
    with tx() as c:
        it = one(c, "items", iid)
        open_order(c, it["order_id"])
        d = {"status": status}
        if status != "faltante_stock":
            d["missing_quantity"] = 0
        elif it["missing_quantity"] == 0:
            d["missing_quantity"] = it["quantity"]
        update(c, "items", iid, **d)
        sync_item_request(c, iid, a)
    return {"ok": True}

@api.delete("/items/{iid}")
def delete_item(iid: int, a: dict = Depends(need("pedidos"))):
    with tx() as c:
        it = one(c, "items", iid)
        open_order(c, it["order_id"])
        for r in rows(c, "SELECT * FROM requests WHERE item_id=? AND closed_at IS NULL AND status!='en_pedido'", (iid,)):
            close_request(c, r, "anulado", a)
        c.execute("DELETE FROM items WHERE id=?", (iid,))
    return {"ok": True}


# ---------- Historial y configuración ----------
@api.get("/history", dependencies=[Depends(need("historial"))])
def history():
    with tx() as c:
        co = rows(c, ORD_SQL + " WHERE o.status='entregado' AND o.closed_at IS NOT NULL ORDER BY o.closed_at DESC")
        items = rows(c, "SELECT i.* FROM items i JOIN orders o ON o.id=i.order_id WHERE o.closed_at IS NOT NULL")
        so = rows(c, """SELECT o.*, s.name supplier FROM supplier_orders o LEFT JOIN suppliers s ON s.id=o.supplier_id
                        WHERE o.status='recibido' ORDER BY o.closed_at DESC""")
        lines = rows(c, "SELECT * FROM requests WHERE supplier_order_id IS NOT NULL AND status='recibido'")
        inv = rows(c, "SELECT * FROM invoices")
        rq = rows(c, "SELECT * FROM requests WHERE status IN ('recibido','resuelto_local','resuelto_deposito') ORDER BY closed_at DESC, id DESC")
    for o in co:
        o["items"] = [i for i in items if i["order_id"] == o["id"]]
    for o in so:
        o["lines"] = [x for x in lines if x["supplier_order_id"] == o["id"]]
        o["invoices"] = [x for x in inv if x["supplier_order_id"] == o["id"]]
    return {"orders": co, "supplier_orders": so, "requests": rq}

@api.get("/settings", dependencies=[Depends(need("config"))])
def get_settings():
    with tx() as c:
        return {"history_retention_days": int(setting(c, "history_retention_days")),
                "approval_required": setting(c, "approval_required") == "1"}

@api.put("/settings", dependencies=[Depends(need("config"))])
def put_settings(b: Settings):
    with tx() as c:
        c.execute("UPDATE settings SET value=? WHERE key='history_retention_days'", (str(b.history_retention_days),))
        c.execute("UPDATE settings SET value=? WHERE key='approval_required'", ("1" if b.approval_required else "0",))
    purge()
    return {"ok": True}


# ---------- Archivos ----------
def save_file(f: UploadFile, images_only=False) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(f.filename or "archivo").name)[-80:]
    ext = Path(safe).suffix.lower()
    if ext not in ALLOWED_EXT or (images_only and ext not in (".jpg", ".jpeg", ".png", ".webp")):
        raise HTTPException(400, "Tipo de archivo no permitido")
    data = f.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "El archivo supera los 25 MB")
    name = f"{uuid.uuid4().hex}_{safe}"
    (UPLOADS / name).write_bytes(data)
    return name

@api.post("/orders/{oid}/invoice", dependencies=[Depends(need("pedidos"))])
def order_invoice(oid: int, file: UploadFile = File(...)):
    with tx() as c:
        old = open_order(c, oid)["invoice_file"]
        update(c, "orders", oid, invoice_file=save_file(file))
    remove_files([old])
    return {"ok": True}

@api.post("/supplier-orders/{sid}/invoices", dependencies=[Depends(need("facturas"))])
def sup_invoice(sid: int, number: Optional[str] = None, file: UploadFile = File(...)):
    with tx() as c:
        one(c, "supplier_orders", sid)
        return {"id": insert(c, "invoices", supplier_order_id=sid, number=clean(number), file=save_file(file))}

@api.post("/requests/{rid}/photos", dependencies=[Depends(need("faltantes", "local", "proveedor", "deposito"))])
def add_photo(rid: int, file: UploadFile = File(...)):
    with tx() as c:
        open_request(c, rid)
        return {"id": insert(c, "photos", request_id=rid, file=save_file(file, images_only=True))}

def temp_link(path: Path, filename: str) -> str:
    for k, (_, _, exp) in list(LINKS.items()):
        if exp < time.time():
            LINKS.pop(k, None)
    t = secrets.token_urlsafe(24)
    LINKS[t] = (path, filename, time.time() + 300)
    return "/d/" + t

@api.post("/files/{name}/link")
def file_link(name: str, a: dict = Depends(actor)):
    with tx() as c:
        if c.execute("SELECT 1 FROM invoices WHERE file=?", (name,)).fetchone():
            require(a, "facturas")
        elif c.execute("SELECT 1 FROM orders WHERE invoice_file=?", (name,)).fetchone():
            require(a, "pedidos", "estados", "historial")
        elif not c.execute("SELECT 1 FROM photos WHERE file=?", (name,)).fetchone():
            raise HTTPException(404, "Archivo no encontrado")
    return {"url": temp_link(UPLOADS / Path(name).name, name.split("_", 1)[1])}

@app.get("/d/{token}")
def download(token: str):
    p, filename, exp = LINKS.get(token, (UPLOADS, "", 0))
    if exp < time.time() or not p.is_file():
        raise HTTPException(404, "El enlace venció")
    inline = p.suffix.lower() in (".pdf", ".jpg", ".jpeg", ".png", ".webp")
    return FileResponse(p, filename=filename, content_disposition_type="inline" if inline else "attachment")


# ---------- Respaldo y cambio de computadora ----------
UPLOAD_NAME = re.compile(r"[0-9a-f]{32}_[A-Za-z0-9._-]+")
TABLES = ("roles", "users", "sessions", "customers", "subclients", "suppliers", "orders", "items",
          "supplier_orders", "requests", "photos", "invoices", "settings")

def make_backup(prefix="respaldo") -> Path:
    """Un .zip con la base (copia consistente, aun con gente usando la app) y los archivos."""
    BACKUPS.mkdir(exist_ok=True)
    out = BACKUPS / f"{prefix}-{time.strftime('%Y-%m-%d_%H-%M-%S')}-{secrets.token_hex(2)}.zip"
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        copy = Path(tmp) / "app.db"
        src, dst = sqlite3.connect(DB, timeout=15), sqlite3.connect(copy)
        try:
            src.backup(dst)
            dst.execute("DELETE FROM sessions")   # las sesiones abiertas no viajan
            dst.commit()
            dst.execute("VACUUM")
        finally:
            src.close()
            dst.close()
        part = Path(tmp) / "respaldo.zip"
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json", json.dumps({"app": "pedidos-faltantes", "format": 1}))
            z.write(copy, "app.db")
            for f in UPLOADS.iterdir():
                if f.is_file() and UPLOAD_NAME.fullmatch(f.name):
                    z.write(f, "uploads/" + f.name)
        part.replace(out)
    # Se guardan los últimos 10 de cada tipo.
    for old in sorted(BACKUPS.glob(prefix + "-*.zip"), key=lambda p: p.stat().st_mtime)[:-10]:
        old.unlink()
    return out

def check_database(path: Path):
    """La base del respaldo tiene que ser de esta app y estar sana."""
    ref = sqlite3.connect(":memory:")
    new = sqlite3.connect(path)
    try:
        ref.executescript((RES / "schema.sql").read_text(encoding="utf-8"))
        if new.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or new.execute("PRAGMA foreign_key_check").fetchone():
            raise HTTPException(400, "El respaldo está dañado")
        if new.execute("SELECT 1 FROM sqlite_master WHERE type IN ('trigger','view')").fetchone():
            raise HTTPException(400, "El respaldo no es válido")
        for t in TABLES:
            cols = lambda c: {r[1] for r in c.execute(f"PRAGMA table_info({t})")}
            if not cols(ref) <= cols(new):
                raise HTTPException(400, "El respaldo es de una versión incompatible")
    finally:
        ref.close()
        new.close()

@api.post("/backup", dependencies=[Depends(admin_only)])
def backup():
    p = make_backup()
    return {"url": temp_link(p, p.name), "name": p.name, "size": p.stat().st_size}

@api.post("/restore", dependencies=[Depends(admin_only)])
def restore(file: UploadFile = File(...)):
    """Reemplaza TODOS los datos por los del respaldo. Primero valida y guarda una copia de lo actual."""
    with tempfile.TemporaryDirectory(dir=DATA) as tmp:
        tmp = Path(tmp)
        try:
            with zipfile.ZipFile(file.file) as z:
                if json.loads(z.read("manifest.json")).get("app") != "pedidos-faltantes":
                    raise HTTPException(400, "Ese .zip no es un respaldo de esta app")
                if sum(i.file_size for i in z.infolist()) > shutil.disk_usage(DATA).free // 2:
                    raise HTTPException(400, "No hay espacio suficiente en el disco")
                (tmp / "app.db").write_bytes(z.read("app.db"))
                (tmp / "uploads").mkdir()
                for i in z.infolist():
                    folder, _, name = i.filename.partition("/")
                    # Solo nombres generados por la app: nada de rutas ni de tipos no permitidos.
                    if folder == "uploads" and UPLOAD_NAME.fullmatch(name) and Path(name).suffix.lower() in ALLOWED_EXT:
                        (tmp / "uploads" / name).write_bytes(z.read(i))
            migrate(tmp / "app.db")   # un respaldo de una versión anterior se actualiza
            check_database(tmp / "app.db")
        except (zipfile.BadZipFile, KeyError, ValueError, sqlite3.DatabaseError):
            raise HTTPException(400, "El archivo no es un respaldo válido o está dañado")
        previous = make_backup("antes-de-restaurar")
        restored = list((tmp / "uploads").iterdir())
        for f in restored:
            shutil.copyfile(f, UPLOADS / f.name)
        src, dst = sqlite3.connect(tmp / "app.db"), sqlite3.connect(DB, timeout=30)
        try:
            src.backup(dst)
        finally:
            src.close()
            dst.close()
        names = {f.name for f in restored}
        for f in UPLOADS.iterdir():
            if f.is_file() and f.name not in names:
                f.unlink()     # siguen guardados en la copia "antes-de-restaurar"
    LINKS.clear()
    return {"ok": True, "previous": previous.name}


@app.get("/ca.crt")
def certificate():
    """Certificado del local: se instala una vez en iPhone o PC para usar la web sin conexión y con avisos."""
    path = DATA / "tls" / "ca.crt"
    if not path.is_file():
        raise HTTPException(404, "Este servidor no tiene HTTPS")
    return FileResponse(path, media_type="application/x-x509-ca-cert", filename="pedidos-local.crt")

app.include_router(api)
app.mount("/", StaticFiles(directory=str(RES / "web"), html=True), name="web")
