"""Arranque del servidor dentro de la app de Android (ver servidor/android)."""
import os

_running = []


def start(data_dir: str, app_dir: str):
    os.environ["DATA_DIR"] = data_dir
    os.environ["APP_DIR"] = app_dir
    os.environ["CENTRAL_SIN_CLAVE"] = "1"
    import arranque
    http, https = arranque.servers()
    _running[:] = [s for s in (http, https) if s]
    http.run()


def stop():
    for s in _running:
        s.should_exit = True


def ips() -> str:
    import arranque
    return " o ".join(f"{ip}:{arranque.PORT}" for ip in arranque.addresses()) or "sin red Wi-Fi"
