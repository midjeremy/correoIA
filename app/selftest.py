"""Autoprueba del ejecutable: `CorreoIA.exe --selftest resultado.txt`.

La usa GitHub Actions después de compilar para comprobar, en Windows real, que el
.exe incluye todo lo necesario. No abre ventanas permanentes ni toca los datos del usuario.
"""
from __future__ import annotations

import sys
import traceback


def _check_tray() -> str:
    import pystray

    backend = pystray.Icon.__module__
    if sys.platform.startswith("win") and backend != "pystray._win32":
        raise RuntimeError(f"backend de bandeja inesperado: {backend}")
    return backend


def _check_keyring() -> str:
    import keyring

    kr = keyring.get_keyring()
    name = type(kr).__module__ + "." + type(kr).__name__
    if sys.platform.startswith("win"):
        if "Windows" not in name:
            raise RuntimeError(f"no se usa el Administrador de credenciales: {name}")
        # Prueba real de guardar, leer y borrar una credencial (no toca la de CorreoIA)
        service = "CorreoIA-autoprueba"
        keyring.set_password(service, "prueba", "valor-123")
        ok = keyring.get_password(service, "prueba") == "valor-123"
        keyring.delete_password(service, "prueba")
        if not ok:
            raise RuntimeError("la credencial guardada no se pudo leer")
    return name


def _check_crypto() -> str:
    from cryptography.fernet import Fernet

    f = Fernet(Fernet.generate_key())
    assert f.decrypt(f.encrypt(b"hola")) == b"hola"
    return "Fernet OK"


def _check_gui() -> str:
    import customtkinter as ctk
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
    from matplotlib.figure import Figure
    from PIL import ImageTk

    from .tray import make_icon_image

    root = ctk.CTk()
    root.withdraw()
    fig = Figure(figsize=(2, 1))
    fig.add_subplot(1, 1, 1).bar(["a"], [1])
    FigureCanvasTkAgg(fig, master=root).draw()
    ImageTk.PhotoImage(make_icon_image(32), master=root)
    root.update()
    root.destroy()
    return f"customtkinter {ctk.__version__}, Tk OK, gráficos OK"


def _check_network_libs() -> str:
    import os

    import anthropic
    import msal
    import requests

    ca = requests.certs.where()
    if not os.path.exists(ca):
        raise RuntimeError(f"falta el archivo de certificados HTTPS: {ca}")
    return f"anthropic {anthropic.__version__}, msal {msal.__version__}, certificados OK"


def _check_app_modules() -> str:
    import importlib

    mods = ["app.ui.main_window", "app.uninstaller", "app.ollama_manager", "app.autostart",
            "app.providers.gmail", "app.providers.outlook", "app.updater", "app.mailmerge", "app.backup", "app.ask", "app.security",
            "app.phishing", "app.threads", "app.ui.purchases", "app.ui.cleanup",
            "app.signature", "app.ui.templates_ui", "app.ui.links",
            "app.ui.improve_dialog", "app.ui.scrolling",
            "app.stats", "app.search", "app.rules", "app.ui.appearance", "app.ui.rules_ui"]
    for m in mods:
        importlib.import_module(m)
    from .ui.main_window import load_all_views

    load_all_views()  # las pantallas se cargan al primer uso: comprobar que todas vienen en el .exe
    if sys.platform.startswith("win"):
        import winreg  # noqa: F401 - necesario para el inicio con Windows
    import pypdf  # noqa: F401 - lectura de PDF adjuntos

    return f"{len(mods)} módulos de la app OK, pypdf OK"


CHECKS = [
    ("Bandeja del sistema (pystray)", _check_tray),
    ("Administrador de credenciales (keyring)", _check_keyring),
    ("Cifrado (cryptography)", _check_crypto),
    ("Interfaz y gráficos", _check_gui),
    ("Librerías de red", _check_network_libs),
    ("Módulos de CorreoIA", _check_app_modules),
]


def run(output_path: str | None) -> int:
    lines, failed = [], 0
    for name, fn in CHECKS:
        try:
            lines.append(f"OK    {name}: {fn()}")
        except Exception:  # noqa: BLE001
            failed += 1
            lines.append(f"FALLA {name}:\n{traceback.format_exc()}")
    lines.append(f"\nResultado: {len(CHECKS) - failed}/{len(CHECKS)} comprobaciones correctas")
    text = "\n".join(lines)
    if output_path:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 1 if failed else 0
