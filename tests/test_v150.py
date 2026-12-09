"""1.5.0: PDF, estafas, limpieza, posponer, conversaciones, gastos, envíos y correos sin respuesta."""
from datetime import date, datetime, timedelta
from email.message import EmailMessage

import pytest

from app import phishing, threads
from app.ai import _email_block, clean_expense, clean_shipment
from app.providers import base, gmail
from app.ui.purchases import fmt_money, month_options, parse_amount, tracking_url
from tests.conftest import make_emails


def make_pdf(text: str) -> bytes:
    """PDF mínimo de una página con ese texto (sin librerías)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


# ---------------------------------------------------------------- 1. PDF adjuntos
def test_extracts_text_from_pdf():
    assert "Total a pagar 25990" in base.extract_pdf_text(make_pdf("Total a pagar 25990"))
    assert base.extract_pdf_text(b"esto no es un pdf") == ""
    assert base.extract_pdf_text(b"") == ""


def test_pdf_text_is_appended_once_and_split_for_the_ai():
    body = base.append_pdf_texts("Adjunto factura.", [("f.pdf", "Total $25.990")])
    assert base.append_pdf_texts(body, [("f.pdf", "Total $25.990")]) == body  # no se repite
    text, pdf = base.split_pdf_text(body)
    assert text == "Adjunto factura." and "Total $25.990" in pdf
    block = _email_block({"from": "a", "subject": "s", "body": "x" * 9000 + body[len("Adjunto factura."):]}, 0, 6000)
    assert "Total $25.990" in block  # el PDF no se pierde aunque el cuerpo sea largo


def _invoice_message(pdf_text="Total a pagar 25990") -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = "Entel <cobranza@entel.cl>"
    msg["Subject"] = "Tu boleta"
    msg["Message-ID"] = "<m1@entel.cl>"
    msg["List-Unsubscribe"] = "<https://entel.cl/baja?u=1>, <mailto:baja@entel.cl?subject=baja>"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg["Authentication-Results"] = "mx.google.com; dkim=pass; spf=pass; dmarc=pass"
    msg.set_content("Adjuntamos tu boleta.")
    msg.add_alternative('<p>Paga en <a href="https://www.entel.cl/pagar">entel.cl</a></p>', subtype="html")
    msg.add_attachment(make_pdf(pdf_text), maintype="application", subtype="pdf", filename="boleta.pdf")
    return msg


class FakeIMAP:
    def __init__(self, raw):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def select(self, *a, **k):
        return "OK", [b"1"]

    def response(self, name):
        return "UIDVALIDITY", [b"1"]

    def uid(self, cmd, *args):
        if cmd == "search":
            return "OK", [b"5"]
        return "OK", [(b"5 (X-GM-THRID 1777 BODY[] {1}", self.raw), b")"]


def test_gmail_fetch_reads_pdf_thread_links_and_headers():
    p = gmail.GmailProvider("a@gmail.com", "x")
    p._imap = lambda: FakeIMAP(_invoice_message().as_bytes())
    (e,), _last, _v = p.fetch(None)
    assert e["thread_id"] == "1777"
    assert "Total a pagar 25990" in e["body"] and "boleta.pdf" in e["body"]
    assert e["links"] == [{"href": "https://www.entel.cl/pagar", "text": "entel.cl"}]
    assert e["list_unsubscribe"] == {"url": "https://entel.cl/baja?u=1", "mailto": "mailto:baja@entel.cl?subject=baja",
                                     "one_click": True}
    assert e["auth"] == {"spf": "pass", "dkim": "pass", "dmarc": "pass"}

    p.read_pdfs = False
    (e,), _l, _v = p.fetch(None)
    assert "Total a pagar" not in e["body"]


def test_header_helpers():
    assert base.normalize_subject("RE: Fwd:  Reunión del Lunes") == "reunión del lunes"
    assert base.normalize_subject("RV: [2] Hola") == "hola" or base.normalize_subject("RV: [2] Hola") == "[2] hola"
    assert base.has_reply_prefix("Re: x") and not base.has_reply_prefix("Resumen semanal")
    assert base.parse_unsubscribe(None) is None
    assert base.parse_unsubscribe("<mailto:x@y.com>")["one_click"] is False
    assert base.parse_auth_results("spf=softfail smtp.mailfrom=x; dmarc=fail")["dmarc"] == "fail"


# ---------------------------------------------------------------- 2. estafas
def _mail(**kw):
    return {"from": "Banco <x@x.com>", "subject": "Hola", "body": "", "links": [], "attachments": [], **kw}


def test_brand_impersonation_and_fake_link_is_high_risk():
    r = phishing.analyze(_mail(from_="", **{"from": "PayPal Seguridad <alerta@paypa1-soporte.com>"},
                               subject="Tu cuenta será suspendida", body="Verifica tu cuenta en 24 horas",
                               links=[{"href": "http://paypa1-soporte.com/login", "text": "https://www.paypal.com"}]))
    assert r["level"] == "alto"
    assert any("PayPal" in x for x in r["reasons"]) and any("lleva a" in x for x in r["reasons"])


def test_real_brand_email_is_not_flagged():
    r = phishing.analyze(_mail(**{"from": "PayPal <service@paypal.com>"}, subject="Recibo de tu pago",
                               links=[{"href": "https://www.paypal.com/activity", "text": "Ver en paypal.com"}],
                               auth={"spf": "pass", "dkim": "pass", "dmarc": "pass"}))
    assert r["level"] == ""


def test_disguised_attachment_and_failed_dmarc():
    r = phishing.analyze(_mail(attachments=[{"name": "Factura.pdf.exe"}], auth={"dmarc": "fail"}))
    assert r["level"] == "alto"
    assert phishing.analyze(_mail(attachments=[{"name": "foto.jpg"}]))["level"] == ""


def test_trusted_sender_and_combine_with_ai():
    m = _mail(**{"from": "Netflix <x@raro.com>"})
    assert phishing.analyze(m)["level"] == "medio" or phishing.analyze(m)["level"] == "alto"
    assert phishing.analyze(m, trusted={"x@raro.com"})["level"] == ""
    c = phishing.combine({"level": "", "reasons": []}, "alto", "Pide la clave del banco")
    assert c == {"level": "alto", "reasons": ["IA: Pide la clave del banco"]}


# ---------------------------------------------------------------- 5. conversaciones
def test_threads_group_by_id_and_by_reply_subject():
    emails = [
        {"key": "1", "account_id": "a", "subject": "Re: Proyecto", "date": "2026-12-03T10:00", "thread_id": ""},
        {"key": "2", "account_id": "a", "subject": "Proyecto", "date": "2026-12-01T10:00", "thread_id": ""},
        {"key": "3", "account_id": "a", "subject": "Tu factura", "date": "2026-11-01T10:00", "thread_id": ""},
        {"key": "4", "account_id": "a", "subject": "Tu factura", "date": "2026-12-02T10:00", "thread_id": ""},
        {"key": "5", "account_id": "a", "subject": "Otra cosa", "date": "2026-12-04T10:00", "thread_id": "T9"},
        {"key": "6", "account_id": "a", "subject": "Re: otra cosa", "date": "2026-12-04T11:00", "thread_id": "T9"},
    ]
    groups = [[e["key"] for e in g] for g in threads.group(emails)]
    assert groups == [["6", "5"], ["1", "2"], ["4"], ["3"]]  # "Tu factura" no se agrupa (no es respuesta)


# ---------------------------------------------------------------- IA: gastos y envíos
def test_clean_expense_and_shipment():
    assert clean_expense({"is_expense": False}) is None
    x = clean_expense({"is_expense": True, "company": "Entel", "amount": 25990, "amount_text": "$25.990",
                       "currency": "clp", "date": "2026-12-15", "kind": "boleta", "status": "por_pagar"})
    assert x == {"company": "Entel", "amount": 25990.0, "amount_text": "$25.990", "currency": "CLP",
                 "date": "2026-12-15", "kind": "boleta", "status": "por_pagar", "due_date": ""}
    assert clean_expense({"is_expense": True, "company": "", "amount": 0}) is None
    s = clean_shipment({"is_shipment": True, "store": "Falabella", "carrier": "Chilexpress", "tracking": " 123 456 ",
                        "status": "volando", "eta": "mañana"})
    assert s == {"store": "Falabella", "carrier": "Chilexpress", "tracking": "123456", "status": "enviado", "eta": ""}


# ---------------------------------------------------------------- servicio: análisis con extras
class FakeAnalyzer:
    provider, label, uses_ai = "ollama", "Fake", True

    def __init__(self, results):
        self.results = results

    def analyze(self, emails, progress=None):
        return {e["key"]: dict(self.results.get(e["subject"], {"category": "poco_importante", "summary": "s",
                                                                "reason": "r"})) for e in emails}


def _ship(status, tracking="CX123"):
    return {"store": "Falabella", "carrier": "Chilexpress", "tracking": tracking, "status": status, "eta": ""}


@pytest.fixture
def acc(service):
    return service.db.add_account("gmail", "yo@gmail.com")


def test_analysis_saves_expenses_shipments_and_risk(service, acc, monkeypatch):
    exp = {"company": "Entel", "amount": 25990.0, "amount_text": "$25.990", "currency": "CLP", "date": "2026-12-15",
           "kind": "boleta", "status": "por_pagar"}
    res = {"Boleta": {"category": "importante", "summary": "s", "reason": "r", "tasks": [], "expense": exp,
                      "shipment": None, "ai_risk": "", "ai_risk_reason": ""},
           "Despachado": {"category": "poco_importante", "summary": "s", "reason": "r", "tasks": [], "expense": None,
                          "shipment": _ship("enviado"), "ai_risk": "", "ai_risk_reason": ""},
           "Premio": {"category": "importante", "summary": "s", "reason": "r", "tasks": [], "expense": None,
                      "shipment": None, "ai_risk": "alto", "ai_risk_reason": "Pide datos de tarjeta"}}
    monkeypatch.setattr(service, "analyzer", lambda provider=None: FakeAnalyzer(res))
    for i, subj in enumerate(res):
        service.db.add_emails(make_emails(acc["id"], 1, start=i, subject=subj))
    service.analyze_pending()
    assert [(x["company"], x["amount"]) for x in service.db.expenses()] == [("Entel", 25990.0)]
    ships = service.db.shipments()
    assert len(ships) == 1 and ships[0]["status"] == "enviado"
    risky = [e for e in service.db.emails() if e["subject"] == "Premio"][0]
    assert risky["risk"]["level"] == "alto" and "IA: Pide datos de tarjeta" in risky["risk"]["reasons"]
    assert all(e.get("extras_v") == 1 for e in service.db.emails())

    # Un aviso nuevo con el mismo número de seguimiento actualiza el envío (y avisa)
    res["En reparto"] = {**res["Despachado"], "shipment": _ship("en_reparto")}
    service.db.add_emails([{**make_emails(acc["id"], 1, start=10, subject="En reparto")[0],
                            "date": (datetime.now() + timedelta(minutes=5)).replace(microsecond=0).isoformat()}])
    while not service.events.empty():
        service.events.get()
    service.analyze_pending()
    ships = service.db.shipments()
    assert len(ships) == 1 and ships[0]["status"] == "en_reparto" and len(ships[0]["email_keys"]) == 2
    events = [service.events.get() for _ in range(service.events.qsize())]
    assert any(k == "shipment" for k, _ in events)


def test_edited_expense_survives_reanalysis_and_manual_category_is_kept(service, acc, monkeypatch):
    exp = {"company": "Entel", "amount": 100.0, "amount_text": "", "currency": "CLP", "date": "2026-12-01",
           "kind": "boleta", "status": "por_pagar"}
    res = {"Boleta": {"category": "importante", "summary": "s", "reason": "r", "expense": exp}}
    monkeypatch.setattr(service, "analyzer", lambda provider=None: FakeAnalyzer(res))
    service.db.add_emails(make_emails(acc["id"], 1, subject="Boleta"))
    service.analyze_pending()
    x = service.db.expenses()[0]
    service.db.update_expense(x["id"], amount=200.0)
    key = service.db.emails()[0]["key"]
    service.learn([key], "no_importante")
    service.reanalyze([key])
    assert service.db.expenses()[0]["amount"] == 200.0
    e = service.db.emails()[0]
    assert e["category"] == "no_importante" and e["reason"] == "Asignado manualmente"


def test_risk_is_checked_on_arrival_and_links_are_stored(service, acc, monkeypatch):
    raw = make_emails(acc["id"], 1, sender="PayPal <x@paypa1.com>")[0]
    raw["links"] = [{"href": "http://1.2.3.4/login", "text": "https://paypal.com"}]

    class Prov:
        def fetch(self, *a):
            return [dict(raw)], 5, "1"

    monkeypatch.setattr(service, "provider", lambda account: Prov())
    service.sync_account(acc)
    e = service.db.emails()[0]
    assert e["risk"]["level"] == "alto" and e["links"] == raw["links"]  # desde la 1.6.1 se guardan para abrirlos
    service.mark_not_scam(e["key"])
    assert service.db.emails()[0]["risk"]["dismissed"] and "x@paypa1.com" in service.db.trusted_senders()


def test_backfill_risk_for_old_emails(service, acc):
    service.db.add_emails(make_emails(acc["id"], 2))
    assert service.backfill_risk() == 2
    assert service.backfill_risk() == 0
    assert all("risk" in e for e in service.db.emails())


# ---------------------------------------------------------------- 4. posponer
def test_snooze_and_resurface(service, acc):
    service.db.add_emails(make_emails(acc["id"], 1, subject="Pagar luz"))
    key = service.db.emails()[0]["key"]
    service.snooze(key, datetime.now() + timedelta(hours=3))
    assert service.check_snoozed() == []
    due = service.check_snoozed(datetime.now() + timedelta(hours=4))
    assert [d["key"] for d in due] == [key]
    e = service.db.emails()[0]
    assert not e["snoozed_until"] and e["resurfaced"]
    assert ("snoozed_due", [{"key": key, "subject": "Pagar luz", "from": e["from"]}]) in \
        [service.events.get() for _ in range(service.events.qsize())]


# ---------------------------------------------------------------- 8. sin respuesta
class SendProv:
    def send(self, to, subject, body, cc="", attachments=None):
        return "<abc@gmail.com>"


def test_followup_created_on_send_and_closed_by_reply(service, acc, monkeypatch):
    monkeypatch.setattr(service, "provider", lambda account: SendProv())
    service.send(acc["id"], "Ana@Empresa.com", "Cotización", "hola", followup_days=3)
    f = service.db.followups()[0]
    assert f["to"] == ["ana@empresa.com"] and f["message_id"] == "<abc@gmail.com>" and f["status"] == "pending"
    assert service.check_followups_due() == []
    when = datetime.now() + timedelta(days=3, minutes=1)
    due = service.check_followups_due(when)
    assert [d["id"] for d in due] == [f["id"]]
    assert service.check_followups_due(when) == []  # un aviso por día (mismo instante: nunca cruza la medianoche)
    # llega la respuesta
    later = (datetime.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    service.db.add_emails([{**make_emails(acc["id"], 1, sender="Ana <ana@empresa.com>", subject="RE: Cotización")[0],
                            "date": later}])
    assert service.check_replies() == 1
    assert service.db.followups()[0]["status"] == "replied"


def test_reply_detected_by_message_id(service, acc, monkeypatch):
    monkeypatch.setattr(service, "provider", lambda account: SendProv())
    service.send(acc["id"], "ana@empresa.com", "Cotización", "hola", followup_days=2)
    later = (datetime.now() + timedelta(hours=1)).replace(microsecond=0).isoformat()
    service.db.add_emails([{**make_emails(acc["id"], 1, sender="Otra <otra@empresa.com>", subject="Respuesta")[0],
                            "date": later, "in_reply_to": "<abc@gmail.com>"}])
    assert service.check_replies() == 1


def test_no_followup_by_default(service, acc, monkeypatch):
    monkeypatch.setattr(service, "provider", lambda account: SendProv())
    service.send(acc["id"], "ana@empresa.com", "Hola", "hola")
    assert service.db.followups() == []


# ---------------------------------------------------------------- 3. limpieza de suscripciones
def _newsletter(acc_id, n, sender="Tienda <promo@tienda.cl>", start=0, **extra):
    return [{**e, **extra} for e in make_emails(acc_id, n, start=start, sender=sender, subject="Ofertas")]


def test_sender_stats_lists_newsletters_first(service, acc):
    unsub = {"url": "https://tienda.cl/baja", "mailto": "", "one_click": True}
    service.db.add_emails(_newsletter(acc["id"], 3, list_unsubscribe=unsub))
    service.db.add_emails(make_emails(acc["id"], 4, start=10, sender="Jefe <jefe@empresa.com>"))
    stats = service.sender_stats()
    assert [g["sender"] for g in stats] == ["promo@tienda.cl", "jefe@empresa.com"]
    assert stats[0]["count"] == 3 and stats[0]["newsletter"] and stats[0]["unsubscribe"] == unsub


def test_one_click_unsubscribe(service, acc, monkeypatch):
    import requests

    calls = []

    class R:
        status_code = 200

    monkeypatch.setattr(requests, "post", lambda url, data=None, timeout=None: calls.append((url, data)) or R())
    service.db.add_emails(_newsletter(acc["id"], 2, list_unsubscribe={"url": "https://tienda.cl/baja", "mailto": "",
                                                                       "one_click": True}))
    res = service.unsubscribe("promo@tienda.cl")
    assert res["action"] == "done" and calls == [("https://tienda.cl/baja", {"List-Unsubscribe": "One-Click"})]
    assert "promo@tienda.cl" in service.db.unsubscribed()


def test_unsubscribe_opens_page_or_sends_mailto(service, acc, monkeypatch):
    service.db.add_emails(_newsletter(acc["id"], 2, list_unsubscribe={"url": "https://tienda.cl/baja", "mailto": "",
                                                                       "one_click": False}))
    assert service.unsubscribe("promo@tienda.cl") == {
        "action": "open", "url": "https://tienda.cl/baja",
        "detail": "Se abrirá la página del remitente para que confirmes la baja."}

    sent = []

    class Prov(SendProv):
        def send(self, to, subject, body, cc="", attachments=None):
            sent.append((to, subject))
            return ""

    monkeypatch.setattr(service, "provider", lambda account: Prov())
    service.db.add_emails(_newsletter(acc["id"], 2, sender="News <n@news.com>", start=20,
                                      list_unsubscribe={"url": "", "mailto": "mailto:baja@news.com?subject=BAJA",
                                                        "one_click": False}))
    assert service.unsubscribe("n@news.com", confirm_mailto=False)["action"] == "mailto"
    assert sent == []
    assert service.unsubscribe("n@news.com")["action"] == "sent"
    assert sent == [("baja@news.com", "BAJA")]


def test_never_unsubscribe_from_scams(service, acc):
    service.db.add_emails(_newsletter(acc["id"], 2, list_unsubscribe={"url": "https://x.com", "mailto": "",
                                                                       "one_click": True},
                                      risk={"level": "alto", "reasons": []}))
    assert service.unsubscribe("promo@tienda.cl")["action"] == "risky"


# ---------------------------------------------------------------- 6. gastos
def test_expense_candidates_and_excel_export(service, acc, tmp_path):
    service.db.add_emails(make_emails(acc["id"], 1, subject="Tu boleta de diciembre"))
    service.db.add_emails(make_emails(acc["id"], 1, start=5, subject="Hola, ¿cómo estás?", body="nada"))
    keys = service.expense_candidates()
    assert len(keys) == 1
    service.db.add_expense(company="Entel", amount=25990.0, currency="CLP", date="2026-12-15", kind="boleta",
                           status="por_pagar")
    service.db.add_expense(company="Netflix", amount=9.99, currency="USD", date="2026-12-02", kind="suscripcion",
                           status="pagado")
    path = service.export_expenses(str(tmp_path / "g.xlsx"), service.db.expenses())
    from openpyxl import load_workbook

    rows = list(load_workbook(path).active.values)
    assert rows[0][:4] == ("Fecha", "Empresa", "Tipo", "Monto")
    assert ("2026-12-15", "Entel", "boleta", 25990, "CLP", "Por pagar") == rows[1][:6]
    assert service.expense_totals(service.db.expenses()) == {"CLP": 25990.0, "USD": 9.99}


def test_money_and_amount_helpers():
    assert fmt_money(25990, "CLP") == "25.990 CLP"
    assert fmt_money(1234.5, "USD") == "1.234,50 USD"
    assert parse_amount("25.990") == 25990 and parse_amount("$ 5,95") == 5.95
    assert parse_amount("1.234,50") == 1234.5 and parse_amount("1,234.50") == 1234.5
    assert parse_amount("12.5") == 12.5 and parse_amount("") is None
    opts = month_options(date(2026, 1, 10))
    assert opts[0] == ("Este mes", "2026-01") and opts[1] == ("Diciembre 2025", "2025-12") and opts[-1] == ("Todo", "")
    assert tracking_url("DHL Express", "123") == "https://www.dhl.com/global-en/home/tracking.html?tracking-id=123"
    assert tracking_url("Chilexpress", "99").startswith("https://t.17track.net/")


def test_set_body_survives_reload(service, acc):
    from app.database import JsonDB

    service.db.add_emails(make_emails(acc["id"], 1, body="original"))
    key = service.db.emails()[0]["key"]
    service.db.set_body(key, "nuevo texto")
    service.db.flush()
    assert JsonDB(service.db.path).body(key) == "nuevo texto"
