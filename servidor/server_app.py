"""Arranque del servidor instalado (ejecutable): datos en la carpeta del usuario y navegador abierto."""
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import actualizar
import inicio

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


def addresses() -> list:
    """Todas las IP de la computadora (red del local y, si la hay, la Wi-Fi que ella misma crea)."""
    found = {local_ip()}
    try:
        found.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return sorted(ip for ip in found if ip != "?" and not ip.startswith("127."))


def notify(text: str):
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "Pedidos (servidor)", text])
    else:
        print(text, flush=True)


def stop(folder: Path):
    """Linux: cierra el servidor que esté corriendo."""
    try:
        pid = int((folder / "servidor.pid").read_text())
        if b"pedidos-servidor" in Path(f"/proc/{pid}/cmdline").read_bytes():
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError):
        pass


def update_linux(folder: Path):
    found = actualizar.check()
    if not found:
        notify(f"No hay versiones nuevas (tenés la {actualizar.current()}).")
        return
    try:
        from main import make_backup
        make_backup("antes-de-actualizar")
        if not actualizar.install(actualizar.download(found[1])):
            notify("No se instaló la actualización.")
            return
    except OSError as e:
        notify(f"No se pudo actualizar: {e}")
        return
    stop(folder)
    for _ in range(50):
        if not busy():
            break
        time.sleep(0.2)
    subprocess.Popen(["pedidos-servidor", "--segundo-plano"], start_new_session=True,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    notify(f"Actualizado a la versión {found[0]}.")


def tray(server):
    """Ícono junto al reloj de Windows."""
    import pystray
    from PIL import Image

    pending = []

    def update(icon, _item):
        try:
            from main import make_backup
            make_backup("antes-de-actualizar")
            actualizar.install(actualizar.download(pending[0][1]))
        except OSError as e:
            icon.notify(f"No se pudo actualizar: {e}")

    def look(icon):
        icon.visible = True
        told = None
        while True:
            found = actualizar.check()
            if found:
                pending[:] = [found]
                icon.update_menu()
                if told != found[0]:
                    told = found[0]
                    icon.notify(f"Hay una versión nueva ({told}). Clic derecho en este ícono para instalarla.")
            time.sleep(6 * 3600)

    def quit_app(icon, _item):
        server.should_exit = True
        icon.stop()

    icon_path = Path(getattr(sys, "_MEIPASS", ".")) / "icon.ico"
    menu = pystray.Menu(
        pystray.MenuItem("Abrir", lambda: webbrowser.open(URL), default=True),
        pystray.MenuItem("Para los clientes: " + " o ".join(f"{ip}:{PORT}" for ip in addresses()),
                         None, enabled=False),
        pystray.MenuItem("Iniciar con Windows", lambda: inicio.set_enabled(not inicio.enabled()),
                         checked=lambda _i: inicio.enabled()),
        pystray.MenuItem(lambda _i: f"Actualizar a la versión {pending[0][0]}" if pending else "Actualizar",
                         update, visible=lambda _i: bool(pending)),
        pystray.MenuItem(f"Versión {actualizar.current()}", None, enabled=False),
        pystray.MenuItem("Salir (apaga el servidor)", quit_app),
    )
    pystray.Icon("pedidos", Image.open(icon_path), "Pedidos (servidor)", menu).run(setup=look)


def main():
    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    if sys.stdout is None:   # ejecutable de Windows sin ventana
        sys.stdout = sys.stderr = open(folder / "servidor.log", "w", encoding="utf-8", buffering=1)
    load_config(folder)
    os.environ.setdefault("DATA_DIR", str(folder / "data"))
    if "--detener" in sys.argv:
        return stop(folder)
    if "--iniciar-con-el-equipo" in sys.argv or "--no-iniciar-con-el-equipo" in sys.argv:
        inicio.set_enabled("--iniciar-con-el-equipo" in sys.argv)
        return notify("Inicio automático " + ("activado." if inicio.enabled() else "desactivado."))
    if "--actualizar" in sys.argv:
        return update_linux(folder)
    show = not {"--sin-navegador", "--segundo-plano"} & set(sys.argv)
    if busy():   # ya está abierto: solo mostrarlo
        if show:
            webbrowser.open(URL)
        return
    import uvicorn
    from main import app
    print(f"Pedidos y faltantes {actualizar.current()}\n  En esta computadora: {URL}\n"
          f"  En los clientes:     {', '.join(f'{ip}:{PORT}' for ip in addresses())}\n"
          f"  Datos: {os.environ['DATA_DIR']}", flush=True)
    if show:
        threading.Timer(2, webbrowser.open, [URL]).start()
    server = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=PORT))
    if os.name == "nt":
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        tray(server)
        thread.join(10)
    else:
        (folder / "servidor.pid").write_text(str(os.getpid()))
        if found := actualizar.check():
            notify(f"Hay una versión nueva ({found[0]}). Usá «Buscar actualizaciones» en el ícono de la app.")
        server.run()


if __name__ == "__main__":
    main()
