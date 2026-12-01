"""Inicio automático con Windows.

Usa la clave del registro del usuario actual (no requiere permisos de administrador):
HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run
"""
from __future__ import annotations

import sys
from pathlib import Path

from .paths import APP_NAME

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def supported() -> bool:
    return sys.platform.startswith("win")


def command() -> str:
    """Comando que Windows ejecutará al iniciar sesión (arranca oculto en la bandeja)."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --minimized'
    # En desarrollo: pythonw.exe evita que se abra una consola
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    interpreter = pythonw if pythonw.exists() else exe
    main = Path(__file__).resolve().parent.parent / "main.py"
    return f'"{interpreter}" "{main}" --minimized'


def is_enabled() -> bool:
    if not supported():
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, APP_NAME)
            return bool(value)
    except OSError:
        return False


def enable() -> None:
    if not supported():
        raise RuntimeError("El inicio automático solo está disponible en Windows.")
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command())


def disable() -> None:
    if not supported():
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, APP_NAME)
    except FileNotFoundError:
        pass


def refresh_if_enabled() -> None:
    """Si el .exe se movió de carpeta, actualiza la ruta guardada en el registro."""
    if is_enabled():
        try:
            enable()
        except OSError:
            pass
