"""Arranque del servidor instalado (ejecutable): datos en la carpeta del usuario y navegador abierto."""
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

PORT = 8000
URL = f"http://localhost:{PORT}"


def data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.getenv("LOCALAPPDATA", str(Path.home())))
        return base / "PedidosServidor"
    base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "pedidos-servidor"


def load_config(folder: Path):
    config = folder / "config.env"
    if not config.exists():
        config.write_text("# 1 = en esta computadora se entra sin usuario y con todos los permisos.\n"
                          "CENTRAL_SIN_CLAVE=1\n", encoding="utf-8")
    for line in config.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip())


def busy() -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def local_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))   # no envía nada; solo elige la interfaz
            return s.getsockname()[0]
        except OSError:
            return "?"


def main():
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    load_config(folder)
    os.environ.setdefault("DATA_DIR", str(folder / "data"))
    show = "--sin-navegador" not in sys.argv
    if busy():   # ya está abierto: solo mostrarlo
        if show:
            webbrowser.open(URL)
        return
    import uvicorn
    from main import app
    print(f"Pedidos y faltantes - servidor\n  En esta computadora: {URL}\n"
          f"  En los clientes:     {local_ip()}:{PORT}\n  Datos: {os.environ['DATA_DIR']}\n"
          "  Dejá esta ventana abierta. Para apagar el servidor, cerrala.\n", flush=True)
    if show:
        threading.Timer(2, webbrowser.open, [URL]).start()
    uvicorn.run(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
