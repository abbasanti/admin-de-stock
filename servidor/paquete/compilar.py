"""Genera el ejecutable del servidor con PyInstaller (en Windows sale .exe; en Linux, binario)."""
import os
from pathlib import Path

import PyInstaller.__main__

root = Path(__file__).resolve().parent.parent
sep = os.pathsep
PyInstaller.__main__.run([
    str(root / "server_app.py"), "--onefile", "--noconfirm", "--clean",
    "--name", "PedidosServidor" if os.name == "nt" else "pedidos-servidor",
    "--paths", str(root),
    "--add-data", f"{root / 'web'}{sep}web",
    "--add-data", f"{root / 'schema.sql'}{sep}.",
    "--hidden-import", "main",
    "--collect-submodules", "uvicorn",
    "--collect-submodules", "python_multipart",
    "--collect-submodules", "multipart",
    "--distpath", str(root / "paquete" / "dist"),
    "--workpath", str(root / "paquete" / "work"),
    "--specpath", str(root / "paquete" / "work"),
    *(["--icon", str(root.parent / "clientes" / "windows" / "icon.ico")] if os.name == "nt" else []),
])
