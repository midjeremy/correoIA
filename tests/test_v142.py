"""1.4.2: ver, abrir y guardar los adjuntos de los correos recibidos."""
import os
import time
from email.message import EmailMessage

import pytest

from app.providers import gmail, outlook
from app.providers.base import (ProviderError, attachment_content, is_dangerous, message_attachments,
                                safe_filename)
from tests.conftest import make_emails

PDF = b"%PDF-1.4 factura de prueba"


def _message() -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = "Banco <banco@x.com>"
    msg["To"] = "yo@gmail.com"
    msg["Subject"] = "Tu factura"
    msg["Message-ID"] = "<abc123@x.com>"
    msg.set_content("Adjuntamos tu factura.")
    msg.add_alternative("<p>Adjuntamos tu <img src='cid:logo'> factura.</p>", subtype="html")
    html = msg.get_payload()[1]
    html.add_related(b"\x89PNG logo", maintype="image", subtype="png", cid="<logo>", filename="logo.png",
                     disposition="inline")
    msg.add_attachment(PDF, maintype="application", subtype="pdf", filename="factura_noviembre.pdf")
    msg.add_attachment(b"MZ...", maintype="application", subtype="octet-stream", filename="programa.exe")
    return msg


# ---------------------------------------------------------------- lectura del correo
def test_lists_real_attachments_but_not_inline_logos():
    atts = message_attachments(_message())
    assert [a["name"] for a in atts] == ["factura_noviembre.pdf", "programa.exe"]
    assert atts[0]["size"] == len(PDF) and atts[0]["mime"] == "application/pdf"


def test_downloads_attachment_by_id():
    msg = _message()
    att = message_attachments(msg)[0]
    assert attachment_content(msg, att["id"]) == ("factura_noviembre.pdf", PDF)
    with pytest.raises(ProviderError):
        attachment_content(msg, "999")


def test_plain_email_has_no_attachments():
    msg = EmailMessage()
    msg.set_content("hola")
    assert message_attachments(msg) == []


def test_safe_filename_and_dangerous_types():
    assert safe_filename("../../Windows/evil.pdf") == "evil.pdf"
    assert safe_filename("..\\..\\evil.pdf") == "evil.pdf"
    assert safe_filename('a:b?"c.pdf') == "a_b__c.pdf"
    assert safe_filename("CON.txt") == "_CON.txt"
    assert safe_filename("   ") == "adjunto"
    assert is_dangerous("Factura.PDF.exe") and is_dangerous("x.js") and is_dangerous("macro.xlsm")
    assert not is_dangerous("factura.pdf") and not is_dangerous("foto.jpg")


# ---------------------------------------------------------------- Gmail
class FakeIMAP:
    def __init__(self, raw: bytes, in_inbox=True, validity=b"100"):
        self.raw, self.in_inbox, self.validity = raw, in_inbox, validity
        self.selected = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def select(self, mailbox, readonly=False):
        self.selected.append(mailbox)
        return "OK", [b"1"]

    def response(self, name):
        return "UIDVALIDITY", [self.validity]

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren \\All) "/" "[Gmail]/Todos"']

    def uid(self, cmd, *args):
        if cmd == "search":
            if args[1:3] == ("HEADER", "Message-ID"):
                return "OK", [b"77"]
            return "OK", [b"5"]
        if cmd == "fetch":
            if self.selected[-1] == "INBOX" and not self.in_inbox:
                return "OK", [None]
            return "OK", [(b"5 (BODY[] {1}", self.raw)]
        return "OK", [b""]


def _gmail(fake):
    p = gmail.GmailProvider("a@gmail.com", "x")
    p._imap = lambda: fake
    return p


def test_gmail_fetch_saves_attachment_list_and_message_id():
    fake = FakeIMAP(_message().as_bytes())
    emails, _last, _v = _gmail(fake).fetch(None)
    assert emails[0]["message_id"] == "<abc123@x.com>"
    assert [a["name"] for a in emails[0]["attachments"]] == ["factura_noviembre.pdf", "programa.exe"]


def test_gmail_download_from_inbox():
    p = _gmail(FakeIMAP(_message().as_bytes()))
    att = p.list_attachments("5", "100")[0]
    assert p.download_attachment("5", att["id"], "100") == ("factura_noviembre.pdf", PDF)


def test_gmail_finds_archived_email_in_all_mail():
    fake = FakeIMAP(_message().as_bytes(), in_inbox=False)
    atts = _gmail(fake).list_attachments("5", "100", "<abc123@x.com>")
    assert atts[0]["name"] == "factura_noviembre.pdf"
    assert fake.selected[-1] == '"[Gmail]/Todos"'


def test_gmail_renumbered_mailbox_uses_message_id_not_uid():
    fake = FakeIMAP(_message().as_bytes(), validity=b"999")
    _gmail(fake).list_attachments("5", "100", "<abc123@x.com>")
    assert fake.selected[-1] == '"[Gmail]/Todos"'
    with pytest.raises(ProviderError):  # sin Message-ID no se arriesga a abrir otro correo
        _gmail(FakeIMAP(_message().as_bytes(), validity=b"999")).list_attachments("5", "100", "")


# ---------------------------------------------------------------- Outlook
class FakeGraph:
    def __init__(self):
        self.calls = []

    def __call__(self, method, path, **kw):
        self.calls.append(path)

        class R:
            content = PDF

            @staticmethod
            def json():
                if path.endswith("/attachments"):
                    return {"value": [
                        {"@odata.type": "#microsoft.graph.fileAttachment", "id": "A1", "name": "factura.pdf",
                         "size": 26, "contentType": "application/pdf", "isInline": False},
                        {"@odata.type": "#microsoft.graph.fileAttachment", "id": "A2", "name": "logo.png",
                         "size": 9, "contentType": "image/png", "isInline": True},
                        {"@odata.type": "#microsoft.graph.itemAttachment", "id": "A3", "name": "Reunión",
                         "size": 900, "contentType": None, "isInline": False}]}
                if path.endswith("/A3"):
                    return {"@odata.type": "#microsoft.graph.itemAttachment", "name": "Reunión"}
                return {"@odata.type": "#microsoft.graph.fileAttachment", "name": "factura.pdf"}

        return R()


def _outlook(fake):
    p = outlook.OutlookProvider.__new__(outlook.OutlookProvider)
    p._request = fake
    return p


def test_outlook_lists_and_downloads_attachments():
    p = _outlook(FakeGraph())
    atts = p.list_attachments("M1")
    assert [(a["name"], a["item"]) for a in atts] == [("factura.pdf", False), ("Reunión", True)]
    assert p.download_attachment("M1", "A1") == ("factura.pdf", PDF)
    with pytest.raises(ProviderError, match="elemento de Outlook"):
        p.download_attachment("M1", "A3")


# ---------------------------------------------------------------- servicio
class FakeProvider:
    def __init__(self):
        self.list_calls = 0

    def list_attachments(self, uid, validity=None, message_id=""):
        self.list_calls += 1
        return [{"id": "1", "name": "factura.pdf", "size": len(PDF), "mime": "application/pdf"},
                {"id": "2", "name": "virus.exe", "size": 4, "mime": "application/octet-stream"}]

    def download_attachment(self, uid, att_id, validity=None, message_id=""):
        return ("factura.pdf", PDF) if att_id == "1" else ("virus.exe", b"MZ..")


@pytest.fixture
def svc_with_email(service, monkeypatch):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 1))  # correo de una versión anterior: sin lista de adjuntos
    prov = FakeProvider()
    monkeypatch.setattr(service, "provider", lambda account: prov)
    return service, service.db.emails()[0]["key"], prov


def test_old_emails_query_attachments_once_and_save_them(svc_with_email):
    svc, key, prov = svc_with_email
    assert "attachments" not in svc.db.emails()[0]
    atts = svc.email_attachments(key)
    assert [a["name"] for a in atts] == ["factura.pdf", "virus.exe"]
    assert svc.email_attachments(key) == atts and prov.list_calls == 1  # la segunda vez sale de lo guardado
    assert svc.db.emails()[0]["attachments"] == atts


def test_open_saves_in_app_folder_and_refuses_dangerous(svc_with_email, data_dir):
    svc, key, _prov = svc_with_email
    atts = svc.email_attachments(key)
    path = svc.open_attachment(key, atts[0])
    assert open(path, "rb").read() == PDF
    assert str(data_dir / "adjuntos_abiertos") in path and path.endswith("factura.pdf")
    with pytest.raises(ProviderError, match="Guardar"):
        svc.open_attachment(key, atts[1])


def test_save_attachment_where_the_user_chooses(svc_with_email, tmp_path):
    svc, key, _prov = svc_with_email
    dest = tmp_path / "mis documentos" / "copia.pdf"
    dest.parent.mkdir()
    svc.save_attachment(key, svc.email_attachments(key)[0], str(dest))
    assert dest.read_bytes() == PDF


def test_old_opened_attachments_are_cleaned_up(service, data_dir):
    root = data_dir / "adjuntos_abiertos"
    old, new = root / "viejo", root / "nuevo"
    for d in (old, new):
        d.mkdir(parents=True)
        (d / "a.pdf").write_bytes(b"x")
    past = time.time() - 3 * 24 * 3600
    os.utime(old, (past, past))
    service._cleanup_opened_attachments()
    assert not old.exists() and new.exists()


def test_attachment_names_go_to_the_ai():
    from app.ai import _email_block

    block = _email_block({"from": "a", "subject": "s", "body": "b", "attachments": [{"name": "factura.pdf"}]}, 0, 100)
    assert "Adjuntos: factura.pdf" in block
    assert "Adjuntos" not in _email_block({"from": "a", "subject": "s", "body": "b"}, 0, 100)
