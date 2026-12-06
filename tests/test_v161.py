"""1.6.1: abrir los enlaces de los correos (también los que van en una palabra o frase)."""
from email.message import EmailMessage

from app.providers import outlook
from app.providers.base import html_links, message_body, message_links
from app.ui import links as L
from tests.conftest import make_emails

HTML = ('<p>Hola, revisa <a href="https://docs.empresa.cl/informe?id=7&amp;x=1">el informe aquí</a> '
        'o escribe a <a href="mailto:ana@empresa.cl?subject=Duda">Ana</a>. '
        '<a href="javascript:alert(1)">malo</a></p>')


def test_html_links_keep_words_with_links_and_mailto():
    assert html_links(HTML) == [{"href": "https://docs.empresa.cl/informe?id=7&x=1", "text": "el informe aquí"},
                                {"href": "mailto:ana@empresa.cl?subject=Duda", "text": "Ana"}]


def test_gmail_html_only_email_body_and_links():
    msg = EmailMessage()
    msg.set_content(HTML, subtype="html")
    assert "el informe aquí" in message_body(msg)
    assert message_links(msg)[0]["text"] == "el informe aquí"


def test_outlook_details_return_anchor_links():
    p = outlook.OutlookProvider.__new__(outlook.OutlookProvider)

    class R:
        @staticmethod
        def json():
            return {"id": "M1", "body": {"contentType": "html", "content": HTML}}

    p._request = lambda *a, **k: R()
    assert p.message_details("M1")["links"][0]["href"].startswith("https://docs.empresa.cl/informe")


# ---------------------------------------------------------------- marcar en el texto
def test_link_spans_marks_urls_and_linked_words():
    body = "Hola, revisa el informe aquí o entra a www.empresa.cl/ayuda. Escribe a Ana."
    spans = L.link_spans(body, html_links(HTML))
    marked = [(body[a:b], href) for a, b, href in spans]
    assert marked == [("el informe aquí", "https://docs.empresa.cl/informe?id=7&x=1"),
                      ("www.empresa.cl/ayuda", "https://www.empresa.cl/ayuda"),
                      ("Ana", "mailto:ana@empresa.cl?subject=Duda")]


def test_link_spans_do_not_overlap_and_reuse_full_href():
    body = "Ver https://x.cl/a ahora"
    spans = L.link_spans(body, [{"href": "https://x.cl/a", "text": "https://x.cl/a"}])
    assert spans == [(4, 18, "https://x.cl/a")]
    assert L.link_spans("", None) == []


def test_deceptive_link_and_labels():
    assert L.deceptive({"href": "https://paypa1-login.ru/x", "text": "www.paypal.com"}) == "paypal.com"
    assert L.deceptive({"href": "https://www.paypal.com/x", "text": "paypal.com"}) == ""
    assert L.deceptive({"href": "https://a.cl", "text": "Haz clic aquí"}) == ""
    assert L.menu_label({"href": "https://docs.empresa.cl/i", "text": "el informe"}) == "🔗  el informe   →   docs.empresa.cl"


def test_open_link_asks_only_when_risky(monkeypatch):
    opened, asked = [], []
    monkeypatch.setattr(L.webbrowser, "open", opened.append)
    monkeypatch.setattr(L.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or False)
    assert L.open_link(None, "https://docs.empresa.cl/i", {"risk": {"level": ""}}, "el informe")
    assert opened == ["https://docs.empresa.cl/i"] and not asked
    assert not L.open_link(None, "https://paypa1.ru", {"risk": {"level": ""}}, "www.paypal.com")
    assert not L.open_link(None, "https://a.cl", {"risk": {"level": "alto"}})
    assert len(opened) == 1 and len(asked) == 2 and "paypal.com" in asked[0]


def test_mailto_opens_compose():
    class Compose:
        def prefill(self, *a):
            self.args = a

    class App:
        views = {"compose": Compose()}

        def show(self, name):
            self.shown = name

    app = App()
    L.open_link(app, "mailto:ana@empresa.cl?subject=Duda%20factura", {"account_id": "A1"})
    assert app.shown == "compose" and app.views["compose"].args == ("A1", "ana@empresa.cl", "Duda factura", "")


# ---------------------------------------------------------------- servicio
def test_links_are_kept_on_arrival(service):
    acc = service.db.add_account("gmail", "yo@gmail.com")
    e = {**make_emails(acc["id"], 1)[0], "links": html_links(HTML) * 30}
    service._prepare_new_email(e, set())
    assert len(e["links"]) == 2 and e["links"][0]["text"] == "el informe aquí"


def test_old_email_links_fetched_once_with_fallback(service, monkeypatch):
    acc = service.db.add_account("gmail", "yo@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 2, body="ver https://a.cl/x"))
    calls = []

    class Prov:
        def message_details(self, uid, validity=None, message_id=""):
            calls.append(uid)
            if uid == "1":
                raise OSError("sin conexión")
            return {"links": html_links(HTML)}

    monkeypatch.setattr(service, "provider", lambda account: Prov())
    key0 = next(e["key"] for e in service.db.emails() if e["uid"] == "0")
    key1 = next(e["key"] for e in service.db.emails() if e["uid"] == "1")
    assert service.email_links(key0)[0]["text"] == "el informe aquí"
    assert service.email_links(key0) and calls == ["0"]  # la segunda vez sale de lo guardado
    assert service.email_links(key1) == [{"href": "https://a.cl/x", "text": ""}]  # sin conexión: los del texto
    assert "links" not in next(e for e in service.db.emails() if e["key"] == key1)
