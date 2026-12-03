"""Acciones en la bandeja real: etiquetas/categorías, marcar leído y archivar."""
import pytest

from app.providers import gmail, outlook
from app.providers.base import ProviderError
from tests.conftest import make_emails


# ---------------------------------------------------------------- Gmail (IMAP X-GM-LABELS)
class FakeIMAP:
    def __init__(self, validity=b"100", fail_uid=None):
        self.validity = validity
        self.fail_uid = fail_uid
        self.commands = []
        self.created = []
        self.readonly = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def select(self, mailbox, readonly=False):
        self.readonly = readonly
        return "OK", [b"3"]

    def response(self, name):
        return "UIDVALIDITY", [self.validity]

    def create(self, name):
        self.created.append(name)
        return "NO", [b"already exists"]

    def uid(self, cmd, *args):
        self.commands.append((cmd, *args))
        if args and args[0] == self.fail_uid:
            return "NO", [b"error"]
        return "OK", [b""]


def _gmail(fake):
    p = gmail.GmailProvider("a@gmail.com", "x")
    p._imap = lambda: fake
    return p


def test_gmail_label_read_and_archive_commands():
    fake = FakeIMAP()
    res = _gmail(fake).apply_actions([{"uid": "7", "label": "no_importante", "read": True, "archive": True}], "100")
    assert res == {"7": ""}
    assert fake.readonly is False  # se abre con escritura
    assert '"CorreoIA/No importante"' in fake.created
    stores = [c[2:] for c in fake.commands]
    assert stores[0][0] == "-X-GM-LABELS" and '"CorreoIA/Importante"' in stores[0][1]  # quita las otras etiquetas
    assert stores[1] == ("+X-GM-LABELS", '("CorreoIA/No importante")')
    assert stores[2] == ("+FLAGS", "(\\Seen)")
    assert stores[3] == ("-X-GM-LABELS", "(\\Inbox)")  # archivar = quitar Recibidos (no borra)
    assert not any("Deleted" in str(c) for c in fake.commands)


def test_gmail_refuses_if_mailbox_was_renumbered():
    fake = FakeIMAP(validity=b"999")
    with pytest.raises(ProviderError, match="renumeró"):
        _gmail(fake).apply_actions([{"uid": "7", "archive": True}], "100")
    assert fake.commands == []  # no tocó ningún correo


def test_gmail_reports_per_message_errors():
    fake = FakeIMAP(fail_uid="8")
    res = _gmail(fake).apply_actions([{"uid": "7", "read": True}, {"uid": "8", "read": True}], "100")
    assert res["7"] == "" and "rechazó" in res["8"]


# ---------------------------------------------------------------- Outlook (Graph)
class FakeGraph:
    def __init__(self, missing_scope=False):
        self.calls = []
        self.missing_scope = missing_scope

    def __call__(self, method, path, headers=None, scopes=None, **kw):
        if self.missing_scope:
            raise ProviderError("Para modificar tu bandeja de Outlook hace falta el permiso Mail.ReadWrite")
        assert scopes == outlook.WRITE_SCOPES
        self.calls.append((method, path, kw.get("json")))

        class R:
            @staticmethod
            def json():
                return {"categories": ["Personal", "CorreoIA: Importante"]}

        return R()


def _outlook(fake):
    p = outlook.OutlookProvider.__new__(outlook.OutlookProvider)
    p._request = fake
    return p


def test_outlook_keeps_user_categories_and_archives():
    fake = FakeGraph()
    res = _outlook(fake).apply_actions([{"uid": "m1", "label": "no_importante", "read": True, "archive": True}])
    assert res == {"m1": ""}
    patch_cats = [c for c in fake.calls if c[0] == "PATCH" and "categories" in (c[2] or {})][0][2]
    assert patch_cats["categories"] == ["Personal", "CorreoIA: No importante"]
    assert ("PATCH", "/me/messages/m1", {"isRead": True}) in fake.calls
    assert ("POST", "/me/messages/m1/move", {"destinationId": "archive"}) in fake.calls


def test_outlook_missing_permission_stops_early():
    res = _outlook(FakeGraph(missing_scope=True)).apply_actions([{"uid": "a", "read": True}, {"uid": "b", "read": True}])
    assert set(res) == {"a", "b"} and all("Mail.ReadWrite" in v for v in res.values())


def test_outlook_login_requests_write_permission():
    assert "Mail.ReadWrite" in outlook.WRITE_SCOPES and "Mail.ReadWrite" not in outlook.SCOPES


# ---------------------------------------------------------------- servicio
class RecordingProvider:
    def __init__(self):
        self.calls = []

    def apply_actions(self, items, expected_validity):
        self.calls.append((items, expected_validity))
        return {str(it["uid"]): "" for it in items}


def _setup(service, **settings):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.db.set_sync_state(acc["id"], uidvalidity="100")
    service.db.add_emails(make_emails(acc["id"], 3))
    keys = service.all_email_keys()
    service.db.update_emails_bulk({keys[0]: {"category": "importante"}, keys[1]: {"category": "no_importante"},
                                   keys[2]: {"category": "poco_importante"}})
    for k, v in settings.items():
        service.db.set_setting(k, v)
    prov = RecordingProvider()
    service.provider = lambda account: prov
    return prov, keys


def test_disabled_by_default_does_nothing(service):
    prov, _ = _setup(service)
    assert not service.box_actions_enabled()
    assert service.pending_box_actions() == 0
    assert service.apply_box_actions()["done"] == 0 and prov.calls == []


def test_actions_follow_settings_and_are_not_repeated(service):
    prov, keys = _setup(service, box_label=True, box_archive_unimportant=True, box_read_unimportant=True)
    assert service.pending_box_actions() == 3
    res = service.apply_box_actions()
    assert res == {"done": 3, "errors": []}
    items, validity = prov.calls[0]
    assert validity == "100"
    by_uid = {it["uid"]: it for it in items}
    unimportant = next(e for e in service.db.emails() if e["key"] == keys[1])
    assert by_uid[unimportant["uid"]] == {"uid": unimportant["uid"], "label": "no_importante", "read": True, "archive": True}
    important = next(e for e in service.db.emails() if e["key"] == keys[0])
    assert by_uid[important["uid"]] == {"uid": important["uid"], "label": "importante"}
    assert service.pending_box_actions() == 0  # ya aplicado: no se repite
    assert service.apply_box_actions()["done"] == 0


def test_label_follows_manual_correction(service):
    prov, keys = _setup(service, box_label=True)
    service.apply_box_actions()
    service.learn([keys[0]], "poco_importante")
    assert service.pending_box_actions() == 1
    service.apply_box_actions([keys[0]])
    assert prov.calls[-1][0][0]["label"] == "poco_importante"


def test_archived_emails_are_left_alone(service):
    prov, keys = _setup(service, box_label=True, box_archive_unimportant=True)
    service.apply_box_actions()
    service.learn([keys[1]], "importante")  # ya estaba archivado
    assert service.pending_box_actions() == 0


def test_manual_archive_from_inbox(service):
    prov, keys = _setup(service)
    res = service.apply_box_actions([keys[0]], manual={"archive": True})
    assert res["done"] == 1 and prov.calls[0][0][0]["archive"] is True
    assert next(e for e in service.db.emails() if e["key"] == keys[0])["box_state"]["archived"]


def test_runs_automatically_after_analysis(service):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.db.set_setting("box_label", True)
    prov = RecordingProvider()
    service.provider = lambda account: prov
    service.db.add_emails(make_emails(acc["id"], 2))
    service.analyze_pending()
    assert len(prov.calls) == 1 and len(prov.calls[0][0]) == 2


def test_provider_errors_are_reported_not_raised(service):
    _, keys = _setup(service, box_label=True)

    class Broken:
        def apply_actions(self, items, validity):
            raise ProviderError("Gmail renumeró la bandeja.")

    service.provider = lambda account: Broken()
    res = service.apply_box_actions()
    assert res["done"] == 0 and "renumeró" in res["errors"][0]
    assert service.pending_box_actions() == 3  # nada se marcó como hecho
