"""La ventana principal arranca y recorre todas las pantallas, también sin cuentas (instalación nueva).

En la 1.4.0 la app fallaba al abrir sin cuentas: Configuración consultaba el PIN antes de crearlo.
Necesita una pantalla: en Windows (GitHub Actions) se ejecuta; en Linux sin pantalla se omite.
"""
import os
import sys

import pytest

ctk = pytest.importorskip("customtkinter")


def _has_display() -> bool:
    if sys.platform.startswith("win") or sys.platform == "darwin":
        return True
    return bool(os.environ.get("DISPLAY"))


pytestmark = pytest.mark.skipif(not _has_display(), reason="sin pantalla")


@pytest.mark.parametrize("with_account", [False, True], ids=["instalacion-nueva", "con-cuenta"])
def test_main_window_starts_and_shows_every_view(data_dir, monkeypatch, with_account):
    from app import database, services
    from app.ui import main_window

    monkeypatch.setattr(services, "JsonDB", lambda: database.JsonDB(data_dir / "data.json"))
    if with_account:
        db = database.JsonDB(data_dir / "data.json")
        db.add_account("gmail", "a@gmail.com")
        db.flush()
    w = main_window.MainWindow()
    try:
        w.service.stop_background()
        w.withdraw()
        for key in main_window.VIEW_CLASSES:  # las pantallas se crean al abrirlas (1.9.2)
            w.show(key)
            w.update()
        assert w.current == list(main_window.VIEW_CLASSES)[-1]
        assert set(w.views) == set(main_window.VIEW_CLASSES)
    finally:
        w.service.stop_background()
        w.tray.stop()
        w.destroy()
