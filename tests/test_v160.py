"""1.6.0: plantillas de correo y firma por cuenta."""
from email import message_from_bytes

import pytest

from app import mailmerge, signature as sig
from app.providers import gmail, outlook
from tests.conftest import make_emails


# ---------------------------------------------------------------- firma
def test_plain_signature_goes_before_quoted_reply():
    body = "Gracias, lo reviso.\n\n\nEl 2026-12-04 10:30, Ana <ana@x.com> escribió:\n> hola\n> chao"
    plain, html = sig.apply(body, {"text": "Jeremy\nTel. 123"})
    assert html is None
    assert plain == ("Gracias, lo reviso.\n\nJeremy\nTel. 123\n\n\n"
                     "El 2026-12-04 10:30, Ana <ana@x.com> escribió:\n> hola\n> chao")


def test_formatted_signature_html_escapes_and_links():
    plain, html = sig.apply("Hola <b>Ana</b>", {"text": "Jeremy\nwww.mi-sitio.cl · yo@x.com", "formatted": True,
                                                  "color": "Verde"})
    assert plain.endswith("Jeremy\nwww.mi-sitio.cl · yo@x.com")
    assert "&lt;b&gt;Ana&lt;/b&gt;" in html and "<b>Ana</b>" not in html
    assert 'href="https://www.mi-sitio.cl"' in html and 'href="mailto:yo@x.com"' in html
    assert sig.COLORS["Verde"] in html and "font-weight:bold" in html


def test_empty_or_invalid_signature():
    assert sig.apply("hola", None) == ("hola", None)
    assert sig.apply("hola", {"text": "   "}) == ("hola", None)
    assert sig.clean({"text": "x", "color": "Fucsia"})["color"] == sig.DEFAULT_COLOR
    assert not sig.has_signature({"email": "a"}) and sig.has_signature({"signature": {"text": "Yo"}})


def test_signature_on_empty_body_and_formatted_reply_quote():
    assert sig.apply("", {"text": "Yo"})[0] == "Yo"
    _p, html = sig.apply("ok\n\n\nEl 2026-12-04 10:30, Ana escribió:\n> uno", {"text": "Yo", "formatted": True})
    assert "<blockquote" in html and "uno" in html and html.index("Yo") < html.index("blockquote")


# ---------------------------------------------------------------- envío
class Prov:
    def __init__(self):
        self.calls = []

    def send(self, to, subject, body, cc="", attachments=None, html_body=None):
        self.calls.append({"to": to, "body": body, "html_body": html_body})
        return "<m@x>"


@pytest.fixture
def acc(service):
    a = service.db.add_account("gmail", "yo@gmail.com")
    service.db.update_account(a["id"], signature={"text": "Jeremy", "formatted": True, "color": "Azul"})
    return service.db.get_account(a["id"])


def test_send_adds_signature_only_when_asked(service, acc, monkeypatch):
    prov = Prov()
    monkeypatch.setattr(service, "provider", lambda account: prov)
    service.send(acc["id"], "ana@x.com", "Hola", "Texto", signature=True)
    service.send(acc["id"], "ana@x.com", "Hola", "Texto")
    assert prov.calls[0]["body"] == "Texto\n\nJeremy" and "Jeremy" in prov.calls[0]["html_body"]
    assert prov.calls[1] == {"to": "ana@x.com", "body": "Texto", "html_body": None}


def test_scheduled_and_bulk_respect_signature_flag(service, acc, monkeypatch):
    from datetime import datetime, timedelta

    prov = Prov()
    monkeypatch.setattr(service, "provider", lambda account: prov)
    past = (datetime.now() - timedelta(minutes=1)).isoformat()
    service.db.add_scheduled(send_at=past, repeat="none", anchor_day=1, account_id=acc["id"], to="a@x.com", cc="",
                             subject="S", body="B", separate=False, attachments=[], signature=True)
    service._run_due_jobs()
    assert prov.calls[-1]["body"] == "B\n\nJeremy"
    rows = [{"_email": "b@x.com", "_status": "ok", "nombre": "Bea"}]
    c = service.create_campaign("c", acc["id"], "Hola {nombre}", "Hola {nombre}", rows, delay=0, signature=True)
    service.start_campaign(c["id"])
    service.wait_campaign(c["id"])
    assert prov.calls[-1]["body"] == "Hola Bea\n\nJeremy"
    service.send_test(acc["id"], "S", "Hola {nombre}", rows[0])
    assert prov.calls[-1]["body"] == "Hola Bea"


def test_gmail_builds_multipart_with_html_signature(monkeypatch):
    sent = {}

    class SMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg):
            sent["msg"] = message_from_bytes(msg.as_bytes())

    monkeypatch.setattr(gmail.smtplib, "SMTP_SSL", SMTP)
    gmail.GmailProvider("yo@gmail.com", "x").send("a@x.com", "S", "Hola\n\nYo", html_body="<div>Hola</div>")
    parts = {p.get_content_type(): p.get_payload(decode=True).decode() for p in sent["msg"].walk()
             if not p.is_multipart()}
    assert "Hola\n\nYo" in parts["text/plain"] and parts["text/html"].strip() == "<div>Hola</div>"


def test_outlook_sends_html_body():
    calls = []
    p = outlook.OutlookProvider.__new__(outlook.OutlookProvider)
    p._request = lambda method, path, **kw: calls.append(kw["json"])
    p.send("a@x.com", "S", "texto", html_body="<p>x</p>")
    p.send("a@x.com", "S", "texto")
    assert calls[0]["message"]["body"] == {"contentType": "HTML", "content": "<p>x</p>"}
    assert calls[1]["message"]["body"] == {"contentType": "Text", "content": "texto"}


# ---------------------------------------------------------------- plantillas
def test_template_storage(service):
    db = service.db
    t = db.add_template("Cotización", "Cotización {producto}", "Hola {nombre}")
    db.add_template("aviso", "", "x")
    assert [x["name"] for x in db.templates()] == ["aviso", "Cotización"]
    db.update_template(t["id"], body="Hola {Nombre}, {fecha}")
    assert next(x for x in db.templates() if x["id"] == t["id"])["body"] == "Hola {Nombre}, {fecha}"
    db.remove_template(t["id"])
    assert [x["name"] for x in db.templates()] == ["aviso"]


def test_custom_vars_and_fill_keep_date_vars():
    assert mailmerge.custom_vars("Cotización {producto}", "Hola {nombre}, {Nombre} {fecha} {monto}") == \
        ["producto", "nombre", "monto"]
    assert mailmerge.fill("Hola {Nombre}, hoy {fecha}: {monto}", {"nombre": "Ana"}) == "Hola Ana, hoy {fecha}: {monto}"
