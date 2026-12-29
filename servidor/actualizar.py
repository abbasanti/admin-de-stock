"""Actualizaciones desde las versiones publicadas en GitHub."""
import fnmatch
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

REPO = "abbasanti/admin-de-stock"


def current() -> str:
    try:
        return (Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "version.txt").read_text().strip()
    except OSError:
        return "0.0.0"


def number(v: str) -> tuple:
    return tuple(int(x) for x in v.lstrip("v").split("."))


def package_pattern() -> str:
    if os.name == "nt":
        return "Instalar-Servidor.exe"
    return "pedidos-servidor*.rpm" if shutil.which("dnf") else "pedidos-servidor*.deb"


def check():
    """(versión, asset) si hay una más nueva; None si no, o si no hay Internet."""
    if current() == "0.0.0":   # corriendo desde el código fuente
        return None
    try:
        url = f"https://api.github.com/repos/{REPO}/releases/latest"
        with urllib.request.urlopen(url, timeout=10) as r:
            release = json.load(r)
        if number(release["tag_name"]) <= number(current()):
            return None
        for asset in release["assets"]:
            if fnmatch.fnmatch(asset["name"], package_pattern()):
                return release["tag_name"].lstrip("v"), asset
    except (OSError, ValueError, KeyError):
        pass
    return None


def download(asset) -> str:
    path = Path(tempfile.mkdtemp()) / Path(asset["name"]).name
    digest = hashlib.sha256()
    with urllib.request.urlopen(asset["browser_download_url"], timeout=60) as r, open(path, "wb") as f:
        while chunk := r.read(1 << 20):
            digest.update(chunk)
            f.write(chunk)
    expected = asset.get("digest")
    if expected and expected != "sha256:" + digest.hexdigest():
        raise OSError("La descarga llegó dañada")
    os.chmod(path.parent, 0o755)
    return str(path)


def install(path: str) -> bool:
    """Windows: el instalador cierra esta app y la vuelve a abrir. Linux: pide la clave de administrador."""
    if os.name == "nt":
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        os.startfile(path, arguments="/S")
        return True
    manager = "dnf" if path.endswith(".rpm") else "apt-get"
    return subprocess.run(["pkexec", manager, "install", "-y", path]).returncode == 0
