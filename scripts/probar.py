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
    ok(C.get("/api/me").status_code==403,"sin cabecera propia se rechaza")
    ok(client("127.0.0.1","evil.com").get("/api/me",headers=H).status_code==401,"host ajeno no es central")
    ok(C.get("/api/me",headers={**H,"X-Forwarded-For":"1.2.3.4"}).status_code==401,"detras de proxy no es central")
    ok(lan.get("/api/me",headers=H).status_code==401,"LAN sin usuario se rechaza")
    mk=lambda u,perms,red=False: P("/users",json={"username":u,"name":u,"password":"secreta1","perms":perms,"admin_red":red}).json()["id"]
    mk("repo",["faltantes"]); mk("jefe",[],True); mk("comp",["proveedor","recibir","aprobar"])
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
    mk("sinap",["proveedor"]); sinap=login(lan,"sinap")
    q=P("/requests",json={"description":"Z","route":"proveedor","quantity":1}).json()["id"]
    so3=lan.post("/api/supplier-orders",headers=sinap,json={"request_ids":[q],"supplier_id":s1}).json()["id"]
    ok(lan.post(f"/api/supplier-orders/{so3}/status?status=enviado",headers=sinap).status_code==400,"sin aprobacion no se envia")
    lan.post("/api/approvals",headers=sinap,json={"request_ids":[q]})
    lan.post(f"/api/requests/{q}/decide",headers=comp,json={"decision":"aprobado","quantity":1,"comment":"dale"})
    ok(lan.post(f"/api/supplier-orders/{so3}/status?status=enviado",headers=sinap).status_code==200,"aprobado se envia")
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
print("fallas:",ok.bad)
sys.exit(1 if ok.bad else 0)
