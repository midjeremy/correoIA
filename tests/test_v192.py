"""1.9.2: optimización. Arranque más rápido (pantallas y librerías al primer uso), sin redibujar lo que no
cambió, búsqueda sin trabajo en cada tecla y menos CPU en reposo."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _modules_after(code: str) -> set[str]:
    out = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(ROOT)!r}); {code}; "
                          "print('\\n'.join(sys.modules))"], capture_output=True, text=True, timeout=120,
                         env={**os.environ, "CORREOIA_DATA_DIR": os.environ.get("CORREOIA_DATA_DIR", "")})
    assert out.returncode == 0, out.stderr
    return set(out.stdout.split())


def test_startup_does_not_import_every_screen_or_excel():
    mods = _modules_after("import app.ui.main_window")
    assert "app.ui.main_window" in mods
    for heavy in ("app.ui.settings", "app.ui.bulk", "app.ui.usage", "app.ui.purchases", "openpyxl"):
        assert heavy not in mods, heavy


def test_all_screens_still_load():
    from app.ui.main_window import VIEW_CLASSES, load_all_views

    load_all_views()
    for module, cls in VIEW_CLASSES.values():
        assert hasattr(sys.modules[f"app.ui.{module}"], cls)


def test_mailmerge_reads_excel_without_preloading(tmp_path):
    import openpyxl

    from app import mailmerge

    wb = openpyxl.Workbook()
    wb.active.append(["nombre", "correo"])
    wb.active.append(["Ana", "ana@x.cl"])
    wb.save(tmp_path / "l.xlsx")
    cols, rows = mailmerge.load_table(tmp_path / "l.xlsx")
    assert cols == ["nombre", "correo"] and rows[0]["correo"] == "ana@x.cl"
    assert mailmerge.sheet_names(tmp_path / "l.xlsx")


def test_db_revision_changes_on_every_save(service):
    db = service.db
    r = db.revision
    db.set_setting("x", 1)
    assert db.revision > r


def _has_display() -> bool:
    return sys.platform.startswith("win") or bool(os.environ.get("DISPLAY"))


@pytest.mark.skipif(not _has_display(), reason="sin pantalla")
def test_lazy_views_unchanged_and_debounced_search(data_dir, monkeypatch):
    from app import database, services
    from app.ui import main_window
    from app.ui.common import unchanged

    monkeypatch.setattr(services, "JsonDB", lambda: database.JsonDB(data_dir / "data.json"))
    db = database.JsonDB(data_dir / "data.json")
    acc = db.add_account("gmail", "a@gmail.com")
    db.add_emails([{"account_id": acc["id"], "uid": str(i), "from": f"p{i}@x.cl", "subject": f"Hola {i}",
                    "date": f"2026-12-0{1 + i % 8}T10:00:00", "body": "x"} for i in range(30)])
    db.flush()
    db.close()
    w = main_window.MainWindow()
    try:
        w.service.stop_background()
        w.withdraw()
        assert set(w.views) == {"dashboard"}  # solo la pantalla inicial se creó al arrancar
        ib = w.views["inbox"]  # se crea al pedirla
        assert "inbox" in w.views
        w.show("inbox")
        assert len(ib._rows) == 30

        # sin cambios no se vuelve a llenar la lista; con cambios, sí
        calls = []
        orig = ib._insert_row
        ib._insert_row = lambda *a, **k: (calls.append(1), orig(*a, **k))
        ib.refresh()
        assert not calls
        w.service.db.update_email(next(iter(ib._rows)), summary="nuevo")
        ib.refresh()
        assert len(calls) == 30

        # helper genérico
        class V:
            app = w
        v = V()
        assert not unchanged(v, "a") and unchanged(v, "a") and not unchanged(v, "b")

        # la búsqueda espera a que dejes de escribir
        ib.search.insert(0, "Hola 1")
        ib._refresh_soon(ms=50)
        ib._refresh_soon(ms=50)
        assert len(ib._rows) == 30  # todavía no filtró
        w.after(200, w.quit)
        w.mainloop()
        assert set(ib._rows) and all("Hola 1" in e["subject"] for e in ib._rows.values())
    finally:
        w.service.stop_background()
        w.tray.stop()
        w.destroy()
