"""Arrancar junto con la computadora."""
import os
import sys
from pathlib import Path

NAME = "PedidosServidor"
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Acá guarda el Administrador de tareas si el inicio está habilitado o deshabilitado.
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
DESKTOP = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / "pedidos-servidor.desktop"


def _read(key):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return None


def enabled() -> bool:
    if os.name != "nt":
        return DESKTOP.exists()
    state = _read(APPROVED)
    return _read(RUN) is not None and not (state and state[0] & 1)


def set_enabled(on: bool):
    if os.name != "nt":
        if on:
            DESKTOP.parent.mkdir(parents=True, exist_ok=True)
            DESKTOP.write_text("[Desktop Entry]\nType=Application\nName=Pedidos (servidor)\n"
                               "Exec=pedidos-servidor --segundo-plano\nTerminal=false\n")
        else:
            DESKTOP.unlink(missing_ok=True)
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, f'"{sys.executable}" --segundo-plano')
        elif _read(RUN) is not None:
            winreg.DeleteValue(k, NAME)
    if on and _read(APPROVED) is not None:   # quita un "deshabilitado" anterior
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, APPROVED, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, NAME)
