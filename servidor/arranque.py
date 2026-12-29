"""Lo que comparten el servidor de escritorio y el de Android: HTTP, HTTPS y los avisos de la central."""
import socket
import threading
import time

import uvicorn

import tls

PORT, TLS_PORT = 8000, 8443


def local_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))   # no envía nada; solo elige la interfaz
            return s.getsockname()[0]
        except OSError:
            return "?"


def addresses() -> list:
    """Todas las IP de la computadora (red del local y, si la hay, la Wi-Fi que ella misma crea)."""
    found = {local_ip()}
    try:
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return sorted(ip for ip in found if ip != "?" and not ip.startswith("127."))


def servers():
    """Devuelve el servidor HTTP (sin arrancar) y deja el HTTPS corriendo aparte."""
    import main
    http = uvicorn.Server(uvicorn.Config(main.app, host="0.0.0.0", port=PORT))
    try:
        files = tls.ensure(main.DATA / "tls", addresses())
        if files:
            https = uvicorn.Server(uvicorn.Config(main.app, host="0.0.0.0", port=TLS_PORT, lifespan="off",
                                                  ssl_certfile=str(files[0]), ssl_keyfile=str(files[1])))
            threading.Thread(target=run_https, args=(https,), daemon=True).start()
            return http, https
    except Exception as e:   # sin HTTPS la app sigue funcionando
        print("No se pudo activar HTTPS:", e)
    return http, None


def run_https(server):
    try:
        server.run()
    except (OSError, SystemExit) as e:
        print("No se pudo activar HTTPS:", e)


def watch_notices(show):
    """Avisa en la central lo que hacen los demás equipos, sin necesidad de tener el navegador abierto."""
    def loop():
        import main
        last = -1
        while True:
            try:
                found = main.notices_for(sorted(main.PERMS), last)
                last = found["last"]
                for n in found["notices"]:
                    show(n["title"], n["body"])
            except Exception as e:   # la base todavía no está lista
                print("avisos:", e)
            time.sleep(5)
    threading.Thread(target=loop, daemon=True).start()
