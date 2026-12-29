"""Genera el ejecutable del servidor con PyInstaller (en Windows sale .exe; en Linux, binario)."""
import os
from pathlib import Path

import PyInstaller.__main__

root = Path(__file__).resolve().parent.parent
sep = os.pathsep
work = root / "paquete" / "work"
work.mkdir(parents=True, exist_ok=True)
# version.txt va en una carpeta aparte porque --clean vacía la de trabajo
meta = root / "paquete" / "build-meta"
meta.mkdir(exist_ok=True)
(meta / "version.txt").write_text(os.getenv("VERSION") or "0.0.0")
icon = root.parent / "clientes" / "windows" / "icon.ico"
PyInstaller.__main__.run([
    str(root / "server_app.py"), "--onefile", "--noconfirm", "--clean",
    "--name", "PedidosServidor" if os.name == "nt" else "pedidos-servidor",
    "--paths", str(root),
    "--add-data", f"{root / 'web'}{sep}web",
    "--add-data", f"{root / 'schema.sql'}{sep}.",
    "--hidden-import", "main",
    "--add-data", f"{meta / 'version.txt'}{sep}.",
    "--collect-submodules", "uvicorn",
    "--collect-submodules", "python_multipart",
    "--collect-submodules", "multipart",
    "--distpath", str(root / "paquete" / "dist"),
    "--workpath", str(root / "paquete" / "work"),
    "--specpath", str(root / "paquete" / "work"),
    *(["--noconsole", "--icon", str(icon), "--add-data", f"{icon}{sep}.",
       "--hidden-import", "pystray._win32"] if os.name == "nt" else []),
])
