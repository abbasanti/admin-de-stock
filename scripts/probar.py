import os, sys, tempfile
os.environ["DATA_DIR"]=tempfile.mkdtemp(); sys.path.append(str(__import__("pathlib").Path(__file__).resolve().parent.parent / "servidor"))
from fastapi.testclient import TestClient
import main
def client(ip, host="localhost"):
    return TestClient(main.app, client=(ip, 5000), base_url=f"http://{host}", raise_server_exceptions=False)
def ok(cond, msg):
    print(("OK   " if cond else "FALLA"), msg)
    if not cond: ok.bad += 1
ok.bad=0
H={"X-App":"1"}
with client("127.0.0.1") as C:
    lan=client("192.168.1.20","192.168.1.5:8000"); ts=client("100.80.1.2","100.90.0.1:8000")
    P=lambda u,**k: C.post("/api"+u,headers=H,**k); G=lambda u: C.get("/api"+u,headers=H).json()
    ok(C.get("/api/me",headers=H).json()["admin"],"central sin clave es admin")
    ok("addresses" in C.get("/api/me",headers=H).json(),"la central ve su IP")
    ok(C.get("/api/me").status_code==403,"sin cabecera propia se rechaza")
    ok(client("127.0.0.1","evil.com").get("/api/me",headers=H).status_code==401,"host ajeno no es central")
    ok(C.get("/api/me",headers={**H,"X-Forwarded-For":"1.2.3.4"}).status_code==401,"detras de proxy no es central")
    ok(lan.get("/api/me",headers=H).status_code==401,"LAN sin usuario se rechaza")
    R={r["name"]:r["id"] for r in G("/users")["roles"]}
    ok(list(R)==["Desarrollador","Jefe","Caja","Repositor"],"cuatro roles iniciales")
    mk=lambda u,role: P("/users",json={"username":u,"name":u,"password":"secreta1","role_id":R[role]}).json()["id"]
    R["Comprador"]=P("/roles",json={"name":"Comprador","perms":["proveedor","recibir","aprobar"]}).json()["id"]
    R["Solo avisa"]=P("/roles",json={"name":"Solo avisa","perms":["faltantes"]}).json()["id"]
    R["Sin aprobar"]=P("/roles",json={"name":"Sin aprobar","perms":["proveedor"]}).json()["id"]
    mk("repo","Solo avisa"); mk("jefe","Jefe"); mk("comp","Comprador"); mk("caja","Caja"); mk("rep","Repositor")
    ok(C.put(f"/api/roles/{R['Desarrollador']}",headers=H,json={"name":"x"}).status_code==400,"desarrollador no se edita")
    def login(cl,u): return {**H,"X-Token":cl.post("/api/login",headers=H,json={"username":u,"password":"secreta1"}).json()["token"]}
    repo=login(lan,"repo"); comp=login(lan,"comp")
    jl=login(lan,"jefe"); jt=login(ts,"jefe")
    ok(lan.get("/api/me",headers=jl).json()["admin"],"usuario total en LAN es admin")
    ok(not ts.get("/api/me",headers=jt).json()["admin"],"el mismo por Tailscale no es admin")
    ok(lan.get("/api/users",headers=jl).status_code==200 and ts.get("/api/users",headers=jt).status_code==403,"gestion de usuarios solo en local")
    ok(lan.get("/api/users",headers=repo).status_code==403,"repositor no gestiona usuarios")
    r=lan.post("/api/requests",headers=repo,json={"description":"Termica","brand":"ABB","quantity":None,"route":"deposito"}); rid=r.json()["id"]
    ok(r.status_code==200 and G("/requests")[0]["quantity"] is None,"cantidad desconocida")
    ok(P("/requests",json={"description":"x","quantity":-3}).status_code==422,"cantidad negativa rechazada")
    ok(P("/requests",json={"description":"  "}).status_code==422,"producto vacio rechazado")
    ok(lan.post("/api/supplier-orders",headers=repo,json={"request_ids":[rid]}).status_code==403,"repositor no arma pedidos")
    P(f"/requests/{rid}/deposit?found=false")
    low=P("/requests",json={"description":"Poco","route":"proveedor","quantity":2}).json()["id"]
    so=lan.post("/api/supplier-orders",headers=comp,json={"request_ids":[rid,low]}).json()["id"]
    ok(lan.delete(f"/api/requests/{rid}",headers=repo).status_code==403,"repositor no elimina lo que ya esta en pedido")
    ok(lan.post(f"/api/supplier-orders/{so}/status?status=enviado",headers=comp).status_code==400,"no se envia sin proveedor")
    s1=P("/suppliers",json={"name":"Uno"}).json()["id"]; s2=P("/suppliers",json={"name":"Dos"}).json()["id"]
    ok(P("/suppliers",json={"name":"uno"}).status_code==400,"proveedor duplicado")
    lan.put(f"/api/supplier-orders/{so}/supplier",headers=comp,json={"supplier_id":s1})
    ok(lan.post(f"/api/requests/{low}/move",headers=comp,json={"supplier_id":s2}).status_code==200,"mover a otro proveedor")
    lan.post(f"/api/requests/{rid}/copy",headers=comp,json={"description":"Termica","brand":"ABB","quantity":4,"supplier_id":s2})
    lan.put(f"/api/requests/{rid}",headers=comp,json={"description":"Termica C20","brand":"ABB","quantity":10})
    nl=lan.post(f"/api/supplier-orders/{so}/lines",headers=comp,json={"description":"Cable","quantity":None}).json()["id"]
    os_={o["id"]:o for o in G("/supplier-orders")}
    ok(len(os_)==2 and len(os_[so]["lines"])==2,"dos pedidos con sus productos")
    ok(lan.post(f"/api/supplier-orders/{so}/status?status=enviado",headers=comp).status_code==200,"enviar (aprobador)")
    lan.post(f"/api/requests/{rid}/receive",headers=comp,json={"quantity":6})
    left=[l for o in G("/supplier-orders") for l in o["lines"] if l["id"]==rid][0]
    ok(left["quantity"]==4,"recepcion parcial deja el resto")
    lan.post(f"/api/supplier-orders/{so}/status?status=recibido",headers=comp)
    ok(so not in [o["id"] for o in G("/supplier-orders")],"pedido recibido se cierra")
    # aprobacion obligatoria
    mk("sinap","Sin aprobar"); sinap=login(lan,"sinap")
    C.put("/api/settings",headers=H,json={"history_retention_days":0,"approval_required":True})
    q=P("/requests",json={"description":"Z","route":"proveedor","quantity":1}).json()["id"]
    so3=lan.post("/api/supplier-orders",headers=sinap,json={"request_ids":[q],"supplier_id":s1}).json()["id"]
    ok(lan.post(f"/api/supplier-orders/{so3}/status?status=enviado",headers=sinap).status_code==400,"sin aprobacion no se envia")
    lan.post("/api/approvals",headers=sinap,json={"request_ids":[q]})
    lan.post(f"/api/requests/{q}/decide",headers=comp,json={"decision":"aprobado","quantity":1,"comment":"dale"})
    ok(lan.post(f"/api/supplier-orders/{so3}/status?status=enviado",headers=sinap).status_code==200,"aprobado se envia")
    # roles, stock del local, aprobacion y avisos
    caja=login(lan,"caja"); rep=login(lan,"rep"); jefe=login(lan,"jefe")
    base=lan.get("/api/notices",headers=rep).json()["last"]
    x=lan.post("/api/requests",headers=caja,json={"description":"Ficha"}).json()["id"]
    ok([n["body"] for n in lan.get(f"/api/notices?after={base}",headers=rep).json()["notices"]]==["Ficha"],"caja avisa al repositor")
    ok(not lan.get(f"/api/notices?after={base}",headers=caja).json()["notices"],"sin aviso para quien lo hizo")
    ok(lan.post(f"/api/requests/{x}/local?found=false",headers=rep).status_code==200,"no hay en el local")
    lan.post(f"/api/requests/{x}/deposit?found=false",headers=rep)
    lan.post("/api/approvals",headers=rep,json={"request_ids":[x]})
    ok(any(n["title"]=="Aprobación pendiente" for n in lan.get(f"/api/notices?after={base}",headers=jefe).json()["notices"]),"el jefe recibe la consulta")
    ok(lan.post(f"/api/requests/{x}/decide",headers=rep,json={"decision":"aprobado"}).status_code==403,"repositor no aprueba")
    lan.post(f"/api/requests/{x}/decide",headers=jefe,json={"decision":"aprobado","quantity":3})
    ok(any(l["id"]==x for o in G("/supplier-orders") for l in o["lines"]),"aprobado pasa a pedidos a proveedor")
    ok(lan.post(f"/api/requests/{x}/receive",headers=rep,json={}).status_code==403,"repositor no confirma llegada")
    d=P("/requests",json={"description":"Borrado"}).json()["id"]; C.delete(f"/api/requests/{d}",headers=H)
    ok("Borrado" not in [r["description"] for r in G("/history")["requests"]],"historial sin eliminados")
    op={**H,"X-Op-Id":"abc123"}
    one_=C.post("/api/requests",headers=op,json={"description":"Offline"}).json(); two=C.post("/api/requests",headers=op,json={"description":"Offline"}).json()
    ok(one_==two and [r["description"] for r in G("/requests")].count("Offline")==1,"reenvio sin conexion no duplica")
    ok(lan.post("/api/requests",headers={"X-App":"1","X-Op-Id":"abc123"},json={"description":"y"}).status_code==401,"reenvio exige sesion")
    # Excel de pedidos a proveedores
    import io, openpyxl
    def excel(asked=None):
        r=P("/supplier-excel",json={"asked":asked}).json()
        return [x for x in openpyxl.load_workbook(io.BytesIO(C.get(r["url"]).content)).active.iter_rows(min_row=3,values_only=True)]
    sup=P("/suppliers",json={"name":"=Electro"}).json()["id"]
    e1=P("/requests",json={"description":"Llave","quantity":4,"route":"proveedor"}).json()["id"]
    P("/supplier-orders",json={"request_ids":[e1],"supplier_id":sup})
    first=excel(); row=[x for x in first if x[2]=="Llave"][0]
    ok(row[0]=="=Electro" and row[5]==4 and row[7]=="NO","excel con proveedor y cantidad")
    info=G("/supplier-excel"); ok(all(o["printed"] for o in info),"recuerda lo ya emitido")
    mine=[o["id"] for o in info if o["supplier"]=="=Electro"]
    sup2=P("/suppliers",json={"name":"Otro"}).json()["id"]
    e2=P("/requests",json={"description":"Caño","route":"proveedor"}).json()["id"]
    P("/supplier-orders",json={"request_ids":[e2],"supplier_id":sup2})
    second={x[2]:x[7] for x in excel(mine)}
    ok(second["Llave"]=="SÍ" and second["Caño"]=="NO","marca lo ya pedido y suma el proveedor nuevo")
    ok({x[2]:x[7] for x in excel()}["Llave"]=="SÍ","la marca se conserva")
    # pedidos de clientes
    cid=P("/customers",json={"name":"ACME","customer_number":"10","kind":"sociedad"}).json()["id"]
    ok(P(f"/customers/{cid}/subclients",json={"name":"Obra"}).status_code==200 and G("/customers")[0]["subclients"],"subcliente por cliente")
    oid=P("/orders",json={"customer_id":cid,"subclient":"Obra","items":[{"description":"Disyuntor","quantity":2,"missing_quantity":1}]}).json()["id"]
    iid=G("/orders")[0]["items"][0]["id"]
    P(f"/items/{iid}/status?status=faltante_stock")
    mine=[r for r in G("/requests") if r["item_id"]==iid]; ok(len(mine)==1,"faltante no se duplica")
    P(f"/requests/{mine[0]['id']}/deposit?found=true")
    ok(G("/orders")[0]["items"][0]["status"]=="pendiente_guardado","al encontrarlo se actualiza el producto")
    oid2=P("/orders",json={"quick":True,"items":[{"description":"Q","missing_quantity":None}]}).json()["id"]
    ok([r for r in G("/requests") if r["description"]=="Q"][0]["quantity"] is None,"pedido rapido con faltante desconocido")
    ok(C.delete(f"/api/orders/{oid2}",headers=H).status_code==200 and not [r for r in G("/requests") if r["description"]=="Q"],"eliminar pedido anula faltante")
    ok(P(f"/orders/{oid2}/restore").status_code==200 and [r for r in G("/requests") if r["description"]=="Q"],"reabrir pedido")
    P(f"/orders/{oid}/status?status=entregado")
    h=G("/history"); ok(h["orders"] and h["supplier_orders"] and h["requests"],"historial")
    ok(P(f"/orders/{oid2}/invoice",files={"file":("x.html",b"<script>",'text/html')}).status_code==400,"no se suben HTML")
    P(f"/orders/{oid2}/invoice",files={"file":("f.pdf",b"%PDF-1.4",'application/pdf')})
    name=[o for o in G("/orders") if o["id"]==oid2][0]["invoice_file"]
    ok(lan.post(f"/api/files/{name}/link",headers=repo).status_code==403,"repositor no abre facturas")
    u=P(f"/files/{name}/link").json()["url"]; ok(lan.get(u).content==b"%PDF-1.4","descarga por enlace temporal")
    ok(C.put("/api/settings",headers=H,json={"history_retention_days":30,"approval_required":False}).status_code==200,"config")
# base de la versión anterior
import sqlite3, subprocess
old=subprocess.run(["git","show","main:servidor/schema.sql"],capture_output=True,text=True,cwd=str(__import__("pathlib").Path(__file__).parent)).stdout
if old and "role_id" not in old:
    path=tempfile.mktemp(); c=sqlite3.connect(path); c.executescript(old)
    c.execute("INSERT INTO users(username,name,pass_hash,admin_red) VALUES('j','J','a$b',1)")
    c.execute("INSERT INTO requests(description,status) VALUES('viejo','pendiente_proveedor')")
    c.execute("INSERT INTO photos(request_id,file) VALUES(1,'f')"); c.commit(); c.close()
    main.migrate(path); main.check_database(path); c=sqlite3.connect(path)
    ok(c.execute("SELECT r.name FROM users u JOIN roles r ON r.id=u.role_id").fetchone()[0]=="Jefe" and c.execute("SELECT COUNT(*) FROM photos").fetchone()[0]==1,"migra la base anterior")
print("fallas:",ok.bad)
sys.exit(1 if ok.bad else 0)
