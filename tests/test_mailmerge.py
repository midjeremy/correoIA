import csv
import time
from datetime import datetime

import openpyxl
import pytest

from app import mailmerge as mm


# ---------------------------------------------------------------- lectura de archivos
def test_csv_from_spanish_excel_semicolon_and_cp1252(tmp_path):
    p = tmp_path / "lista.csv"
    p.write_bytes("Nombre;Correo;Monto\nJosé Núñez;jose@x.com;$120\n;;\nAna;ana@x.com;$80\n".encode("cp1252"))
    cols, rows = mm.load_table(p)
    assert cols == ["Nombre", "Correo", "Monto"]
    assert len(rows) == 2 and rows[0]["Nombre"] == "José Núñez"  # fila vacía ignorada


def test_csv_utf8_with_bom_and_commas(tmp_path):
    p = tmp_path / "lista.csv"
    p.write_text("nombre,email\nAna,ana@x.com\n", encoding="utf-8-sig")
    cols, rows = mm.load_table(p)
    assert cols == ["nombre", "email"] and rows[0]["email"] == "ana@x.com"


def test_xlsx_with_numbers_dates_and_sheets(tmp_path):
    p = tmp_path / "lista.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Clientes"
    ws.append(["Nombre", "Correo", "Monto", "Vence", None, "Nombre"])
    ws.append(["Ana", "ana@x.com", 120.0, datetime(2026, 12, 15), None, "dup"])
    ws.append([None, None, None, None, None, None])
    wb.create_sheet("Otra").append(["x"])
    wb.save(p)
    assert mm.sheet_names(p) == ["Clientes", "Otra"]
    cols, rows = mm.load_table(p, "Clientes")
    assert cols == ["Nombre", "Correo", "Monto", "Vence", "columna_5", "Nombre_2"]
    assert rows == [{"Nombre": "Ana", "Correo": "ana@x.com", "Monto": "120", "Vence": "15/12/2026",
                     "columna_5": "", "Nombre_2": "dup"}]


def test_unsupported_and_empty_files(tmp_path):
    with pytest.raises(mm.MergeError, match="Formato"):
        mm.load_table(tmp_path / "x.pdf")
    p = tmp_path / "solo_encabezados.csv"
    p.write_text("nombre;correo\n", encoding="utf-8")
    with pytest.raises(mm.MergeError, match="no tiene filas"):
        mm.load_table(p)


# ---------------------------------------------------------------- validación y plantilla
def test_detect_email_column_by_header_or_content():
    assert mm.detect_email_column(["Nombre", "E-mail"], []) == "E-mail"
    rows = [{"a": "Ana", "b": "ana@x.com"}, {"a": "Luis", "b": "luis@x.com"}]
    assert mm.detect_email_column(["a", "b"], rows) == "b"


def test_validate_marks_invalid_duplicates_and_empty():
    rows = [{"c": "ana@x.com"}, {"c": "ANA@x.com"}, {"c": "no-es-correo"}, {"c": ""}, {"c": "luis@x.com"}]
    assert [r["_status"] for r in mm.validate(rows, "c")] == ["ok", "duplicado", "invalido", "vacio", "ok"]


def test_render_is_case_insensitive_and_keeps_unknown():
    row = {"Nombre": "Ana", "Monto": "$120", "_email": "ana@x.com"}
    out = mm.render("Hola {nombre}, debes {MONTO}. {desconocido} {_email}", row)
    assert out == "Hola Ana, debes $120. {desconocido} {_email}"
    assert mm.render("Hoy es {fecha}", row) != "Hoy es {fecha}"  # variables de siempre


def test_missing_placeholders():
    assert mm.missing_placeholders("Hola {Nombre}", "Pago {monto} el {fecha} {extra}", ["nombre", "monto"]) == ["extra"]


# ---------------------------------------------------------------- campañas
class FakeProvider:
    def __init__(self, fail_for=(), fail_all=False):
        self.sent = []
        self.fail_for = set(fail_for)
        self.fail_all = fail_all

    def send(self, to, subject, body, cc="", html=False):
        if self.fail_all or to in self.fail_for:
            raise RuntimeError(f"rechazado {to}")
        self.sent.append((to, subject, body))


def _campaign(service, n=4, delay=0.0):
    acc = service.db.add_account("gmail", "yo@gmail.com")
    rows = mm.validate([{"nombre": f"P{i}", "correo": f"p{i}@x.com"} for i in range(n)] + [{"nombre": "X", "correo": "malo"}],
                       "correo")
    return acc, service.create_campaign("Prueba", acc["id"], "Hola {nombre}", "Cuerpo para {nombre}", rows, delay)


def test_campaign_sends_one_personalized_email_per_valid_row(service):
    prov = FakeProvider()
    service.provider = lambda account: prov
    acc, c = _campaign(service)
    assert len(c["rows"]) == 4  # la fila inválida no entra
    service.start_campaign(c["id"])
    service.wait_campaign(c["id"])
    c = service.db.get_campaign(c["id"])
    assert c["status"] == "done" and c["sent"] == 4 and c["failed"] == 0
    assert prov.sent[0] == ("p0@x.com", "Hola P0", "Cuerpo para P0")
    assert sum(1 for s in service.db.sent_log() if s["source"] == "masivo") == 4


def test_campaign_records_individual_failures(service):
    prov = FakeProvider(fail_for={"p1@x.com"})
    service.provider = lambda account: prov
    _, c = _campaign(service)
    service.start_campaign(c["id"])
    service.wait_campaign(c["id"])
    c = service.db.get_campaign(c["id"])
    assert c["sent"] == 3 and c["failed"] == 1 and c["status"] == "done"
    assert c["rows"][1]["status"] == "failed" and "rechazado" in c["rows"][1]["error"]
    # Reintentar solo las fallidas
    prov.fail_for.clear()
    assert service.retry_failed(c["id"]) == 1
    service.start_campaign(c["id"])
    service.wait_campaign(c["id"])
    c = service.db.get_campaign(c["id"])
    assert c["sent"] == 4 and c["failed"] == 0 and len(prov.sent) == 4


def test_campaign_pauses_after_consecutive_errors(service):
    service.provider = lambda account: FakeProvider(fail_all=True)
    _, c = _campaign(service, n=6)
    service.start_campaign(c["id"])
    service.wait_campaign(c["id"])
    c = service.db.get_campaign(c["id"])
    assert c["status"] == "paused" and c["failed"] == service.CAMPAIGN_MAX_FAILS
    assert "errores seguidos" in c["note"]
    assert sum(1 for r in c["rows"] if r["status"] == "pending") == 6 - service.CAMPAIGN_MAX_FAILS


def test_campaign_pause_and_resume(service):
    prov = FakeProvider()
    service.provider = lambda account: prov
    _, c = _campaign(service, n=5, delay=0.3)
    service.start_campaign(c["id"])
    deadline = time.time() + 10
    while not prov.sent and time.time() < deadline:  # esperar el primer envío (sin depender de la velocidad del PC)
        time.sleep(0.02)
    service.pause_campaign(c["id"])
    service.wait_campaign(c["id"])
    mid = service.db.get_campaign(c["id"])
    assert mid["status"] == "paused" and 1 <= mid["sent"] < 5
    service.start_campaign(c["id"])
    service.wait_campaign(c["id"])
    end = service.db.get_campaign(c["id"])
    assert end["status"] == "done" and end["sent"] == 5
    assert len({to for to, *_ in prov.sent}) == 5  # nadie recibió dos veces


def test_campaign_cancel(service):
    prov = FakeProvider()
    service.provider = lambda account: prov
    _, c = _campaign(service, n=5, delay=0.3)
    service.start_campaign(c["id"])
    time.sleep(0.1)
    service.cancel_campaign(c["id"])
    service.wait_campaign(c["id"])
    c = service.db.get_campaign(c["id"])
    assert c["status"] == "cancelled" and len(prov.sent) < 5


def test_interrupted_campaign_is_paused_on_next_start(service, data_dir, monkeypatch):
    from app import database, services

    _, c = _campaign(service)
    service.db.update_campaign(c["id"], status="running")
    service.db.flush()  # la app guardó antes de cerrarse
    monkeypatch.setattr(services, "JsonDB", lambda: database.JsonDB(data_dir / "data.json"))
    again = services.MailService()
    c2 = again.db.get_campaign(c["id"])
    assert c2["status"] == "paused" and "se cerró" in c2["note"]


def test_send_test_goes_to_own_account(service):
    prov = FakeProvider()
    service.provider = lambda account: prov
    acc = service.db.add_account("gmail", "yo@gmail.com")
    to = service.send_test(acc["id"], "Hola {nombre}", "Monto {monto}", {"nombre": "Ana", "monto": "$5"})
    assert to == "yo@gmail.com" and prov.sent == [("yo@gmail.com", "[PRUEBA] Hola Ana", "Monto $5")]


def test_export_results_csv(service, tmp_path):
    prov = FakeProvider(fail_for={"p2@x.com"})
    service.provider = lambda account: prov
    _, c = _campaign(service)
    service.start_campaign(c["id"])
    service.wait_campaign(c["id"])
    out = tmp_path / "res.csv"
    service.export_campaign_csv(c["id"], str(out))
    rows = list(csv.reader(out.open(encoding="utf-8-sig"), delimiter=";"))
    assert rows[0] == ["nombre", "correo", "estado", "enviado_el", "error"]
    assert [r[2] for r in rows[1:]] == ["Enviado", "Enviado", "Error", "Enviado"]


def test_campaign_without_valid_rows_is_rejected(service):
    from app.providers.base import ProviderError

    acc = service.db.add_account("gmail", "yo@gmail.com")
    with pytest.raises(ProviderError, match="válidos"):
        service.create_campaign("x", acc["id"], "s", "b", mm.validate([{"c": "malo"}], "c"))
