"""Rutas de datos de la app.

Cuando corre como .exe (PyInstaller), los datos van a %APPDATA%\\CorreoIA para
que no se pierdan: un .exe "onefile" se descomprime en una carpeta temporal
distinta cada vez que se abre.
"""
import os
import sys
from pathlib import Path

APP_NAME = "CorreoIA"


def data_dir() -> Path:
    override = os.environ.get("CORREOIA_DATA_DIR")  # lo usan las pruebas automáticas
    if override:
        path = Path(override)
    elif getattr(sys, "frozen", False):
        base = os.getenv("APPDATA") or str(Path.home())
        path = Path(base) / APP_NAME
    else:
        path = Path(__file__).resolve().parent.parent / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


DB_FILE = data_dir() / "data.json"
ENV_FILE = data_dir() / ".env"
KEY_FALLBACK_FILE = data_dir() / ".master.key"
