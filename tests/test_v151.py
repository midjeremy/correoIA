"""1.5.1: el aviso "sin respuesta" no se cierra con tu propia copia y no se marcan como dudosos tus correos."""
from datetime import datetime, timedelta

import pytest

from app import phishing
from tests.conftest import make_emails
from tests.test_v150 import SendProv


@pytest.fixture
def acc(service):
    return service.db.add_account("gmail", "yo@gmail.com")


def _later(hours=1):
    return (datetime.now() + timedelta(hours=hours)).replace(microsecond=0).isoformat()


def _own_copy(acc, **kw):
    return {**make_emails(acc["id"], 1, sender="Yo <yo@gmail.com>", subject="[PRUEBA] paga")[0],
            "date": _later(), "message_id": "<abc@gmail.com>", **kw}


def test_own_copy_of_sent_email_is_not_a_reply(service, acc, monkeypatch):
    monkeypatch.setattr(service, "provider", lambda account: SendProv())
    service.send(acc["id"], "yo@gmail.com", "[PRUEBA] paga", "hola", followup_days=3)
    service.db.add_emails([_own_copy(acc)])
    assert service.check_replies() == 0
    assert service.db.followups()[0]["status"] == "pending"


def test_own_non_reply_email_does_not_close_followup_to_someone_else(service, acc, monkeypatch):
    monkeypatch.setattr(service, "provider", lambda account: SendProv())
    service.send(acc["id"], "ana@empresa.com, yo@gmail.com", "Cotización", "hola", followup_days=3)
    service.db.add_emails([{**_own_copy(acc, subject="Cotización"), "message_id": "<otro@gmail.com>"}])
    assert service.check_replies() == 0
    service.db.add_emails([{**make_emails(acc["id"], 1, start=5, sender="Ana <ana@empresa.com>",
                                          subject="RE: Cotización")[0], "date": _later(2)}])
    assert service.check_replies() == 1


def test_wrongly_replied_followup_is_reopened(service, acc, monkeypatch):
    monkeypatch.setattr(service, "provider", lambda account: SendProv())
    service.send(acc["id"], "yo@gmail.com", "[PRUEBA] paga", "hola", followup_days=3)
    service.db.add_emails([_own_copy(acc)])
    f = service.db.followups()[0]
    key = service.db.emails()[0]["key"]
    service.db.update_followup(f["id"], status="replied", replied_key=key, replied_at=_later())  # como en la 1.5.0
    assert service.check_replies() == 0
    f = service.db.followups()[0]
    assert f["status"] == "pending" and not f["replied_key"]


def test_ai_medium_alone_is_ignored_but_high_is_kept():
    clean = {"level": "", "score": 0, "reasons": []}
    assert phishing.combine(clean, "medio", "cuenta personal")["level"] == ""
    assert phishing.combine(clean, "alto", "pide la clave")["level"] == "alto"
    weak = {"level": "", "score": 1, "reasons": ["Usa enlaces acortados"]}
    assert phishing.combine(weak, "medio", "raro")["level"] == "medio"


def test_own_account_is_trusted(service, acc):
    service.db.add_emails(make_emails(acc["id"], 1, sender="Yo <yo@gmail.com>", subject="PayPal: verifica tu cuenta"))
    assert "yo@gmail.com" in service._trusted()
    service.backfill_risk()
    assert service.db.emails()[0]["risk"]["level"] == ""


def test_migration_clears_false_risks_but_keeps_real_ones(service, acc):
    mk = lambda i, sender, risk, **kw: {**make_emails(acc["id"], 1, start=i, sender=sender)[0], "risk": risk, **kw}
    service.db.add_emails([
        mk(0, "Yo <yo@gmail.com>", {"level": "medio", "reasons": ["IA: cuenta personal"]}),
        mk(1, "A <a@x.com>", {"level": "medio", "reasons": ["IA: raro"]}),
        mk(2, "B <b@x.com>", {"level": "alto", "reasons": ["Dice ser de PayPal"]}),
        mk(3, "C <c@x.com>", {"level": "medio", "reasons": ["IA: raro"]}, risk_h={"level": "", "score": 2, "reasons": ["x"]}),
    ])
    service.backfill_risk()
    levels = {e["uid"]: e["risk"]["level"] for e in service.db.emails()}
    assert levels == {"0": "", "1": "", "2": "alto", "3": "medio"}
    service.db.update_email(service.db.emails()[1]["key"], risk={"level": "medio", "reasons": ["IA: nuevo"]})
    service.backfill_risk()  # la corrección se hace una sola vez
    assert service.db.emails()[1]["risk"]["level"] == "medio"
