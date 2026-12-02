import threading
import time
from datetime import datetime, timedelta

import pytest

from app import ai
from app import secure_env as se
from app.services import first_future_run, next_run
from tests.conftest import make_emails


# ---------------------------------------------------------------- programador
def test_monthly_repeat_keeps_original_day():
    seq = [datetime(2026, 1, 31, 9)]
    for _ in range(4):
        seq.append(next_run(seq[-1], "monthly", 31))
    assert [d.day for d in seq] == [31, 28, 31, 30, 31]


def test_weekdays_skip_weekend():
    assert next_run(datetime(2026, 12, 4, 9), "weekdays") == datetime(2026, 12, 7, 9)  # viernes -> lunes


def test_first_future_run():
    now = datetime(2026, 12, 1, 10)
    assert first_future_run(datetime(2026, 12, 1, 9), "daily", now) == datetime(2026, 12, 2, 9)
    assert first_future_run(datetime(2026, 11, 1, 9), "none", now) is None


def test_failing_scheduled_job_is_not_retried_forever(service):
    acc = service.db.add_account("gmail", "a@gmail.com")
    calls = []

    class Boom:
        def send(self, *a, **k):
            calls.append(1)
            raise ValueError("encabezado inválido")

    service.provider = lambda account: Boom()
    service.db.add_scheduled(account_id=acc["id"], to="c@d.com", cc="", subject="Prueba", body="x",
                             send_at=(datetime.now() - timedelta(minutes=1)).isoformat(), repeat="none", separate=False)
    for _ in range(3):
        service._run_due_jobs()
    job = service.db.scheduled()[0]
    assert len(calls) == 1 and not job["active"] and "encabezado" in job["last_error"]


# ---------------------------------------------------------------- cuentas
def test_duplicate_gmail_account_is_rejected(service):
    from app.providers.base import ProviderError

    service.db.add_account("gmail", "B@gmail.com")
    with pytest.raises(ProviderError, match="ya está agregada"):
        service.add_gmail("b@gmail.com", "x")


# ---------------------------------------------------------------- análisis y presupuesto
def test_concurrent_analysis_processes_each_email_once(service, monkeypatch):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 4))
    processed = []
    original = ai.Analyzer.analyze

    def slow(self, emails, progress=None):
        processed.extend(e["key"] for e in emails)
        time.sleep(0.2)
        return original(self, emails, progress)

    monkeypatch.setattr(ai.Analyzer, "analyze", slow)
    threads = [threading.Thread(target=service.analyze_pending) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(processed) == sorted(e["key"] for e in service.db.emails())


def test_budget_stops_paid_ai_midway(service, fake_anthropic):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.env.set(se.ANTHROPIC_KEY, "sk-test")
    service.db.set_setting("monthly_budget_usd", 0.002)  # cada lote de 8 cuesta ~$0.0018
    service.db.add_emails(make_emails(acc["id"], 30))
    service.analyze_pending()
    reasons = [e["reason"] for e in service.db.emails()]
    assert len(fake_anthropic.requests) == 2
    assert reasons.count("ia") == 16 and all(e["category"] for e in service.db.emails())
    assert service.budget_state()["blocked"]
    events = []
    while not service.events.empty():
        kind, data = service.events.get()
        if kind == "budget":
            events.append(data["level"])
    assert events == [80, 100]
    # Con el presupuesto agotado no se vuelve a llamar a la API
    service.db.add_emails(make_emails(acc["id"], 1, start=999))
    service.analyze_pending()
    assert len(fake_anthropic.requests) == 2


def test_estimate_for_reanalysis(service):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 5))
    keys = service.all_email_keys()
    service.db.update_emails_bulk({k: {"category": "importante"} for k in keys[:3]})
    assert service.estimate_pending()["count"] == 2
    assert service.estimate_pending(keys)["count"] == 5


# ---------------------------------------------------------------- aprendizaje
def test_learn_from_correction(service):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 3, sender="Tienda <promo@tienda.com>"))
    service.db.update_emails_bulk({k: {"category": "importante"} for k in service.all_email_keys()})
    first = service.all_email_keys()[0]
    result = service.learn([first], "no_importante")
    assert result["senders"] == ["promo@tienda.com"]
    assert len(result["others"]) == 2
    service.apply_category(result["others"], "no_importante")
    assert {e["category"] for e in service.db.emails()} == {"no_importante"}
    # Los correos nuevos de ese remitente salen con la regla aprendida
    service.db.add_emails(make_emails(acc["id"], 1, start=50, sender="Tienda <promo@tienda.com>",
                                      subject="Factura urgente", body="pago urgente vence"))
    service.analyze_pending()
    new = [e for e in service.db.emails() if e["uid"] == "50"][0]
    assert new["category"] == "no_importante" and "Regla aprendida" in new["reason"]


def test_learning_can_be_disabled(service):
    acc = service.db.add_account("gmail", "a@gmail.com")
    service.db.set_setting("learn_enabled", False)
    service.db.add_emails(make_emails(acc["id"], 1, sender="x@y.com"))
    service.learn(service.all_email_keys(), "importante")
    assert service.db.sender_rules() == {}
    assert service.analyzer().sender_rules == {}


# ---------------------------------------------------------------- respuestas sugeridas
def test_draft_reply_requires_ai(service):
    with pytest.raises(ai.AIError):
        service.draft_reply({"from": "x", "subject": "s", "body": "b"}, "cordial")


def test_draft_reply_respects_budget(service, fake_anthropic):
    service.env.set(se.ANTHROPIC_KEY, "sk-test")
    service.db.set_setting("monthly_budget_usd", 0.0001)
    service.db.add_ai_usage("claude-haiku-5-5", 10_000, 0, 1, 0.001)
    with pytest.raises(ai.AIError, match="presupuesto"):
        service.draft_reply({"from": "x", "subject": "s", "body": "b"}, "cordial")
    assert fake_anthropic.requests == []


# ---------------------------------------------------------------- resumen diario
def _seed_digest(service):
    acc = service.db.add_account("gmail", "me@gmail.com")
    now = datetime.now().replace(microsecond=0)
    emails = make_emails(acc["id"], 4)
    emails[3]["date"] = (now - timedelta(days=3)).isoformat()  # fuera de las últimas 24 h
    service.db.add_emails(emails)
    keys = [e["key"] for e in service.db.emails()]
    recent = [e["key"] for e in service.db.emails() if e["date"] >= (now - timedelta(hours=24)).isoformat()]
    service.db.update_emails_bulk({recent[0]: {"category": "importante", "summary": "Pagar"},
                                   recent[1]: {"category": "importante", "summary": "Responder"},
                                   recent[2]: {"category": "no_importante"}})
    return acc, keys


def test_build_digest_counts_last_24h(service):
    _seed_digest(service)
    d = service.build_digest()
    assert d["total"] == 3 and len(d["important"]) == 2
    assert d["counts"]["importante"] == 2 and d["counts"]["no_importante"] == 1


def test_generate_digest_without_ai_and_email(service):
    acc, _ = _seed_digest(service)
    sent = []

    class FakeProvider:
        def send(self, to, subject, body, cc="", html=False):
            sent.append((to, subject, body))

    service.provider = lambda account: FakeProvider()
    d = service.generate_digest(send_email=True)
    assert d["intro"] == "" and d["emailed"]
    assert sent[0][0] == "me@gmail.com" and "2 importantes" in sent[0][1] and "Pagar" in sent[0][2]
    assert service.db.settings["last_digest_date"] == d["date"]
    assert service.db.digests()[0]["date"] == d["date"]


def test_generate_digest_with_ai_intro(service, fake_anthropic):
    _seed_digest(service)
    service.env.set(se.ANTHROPIC_KEY, "sk-test")
    d = service.generate_digest(send_email=False)
    assert "urgente" in d["intro"] and d["intro_by"].startswith("Claude")


def test_digest_due(service):
    service.db.add_account("gmail", "me@gmail.com")
    service.db.set_setting("digest_time", "08:00")
    service.db.set_setting("last_digest_date", "")
    assert not service.digest_due(datetime(2026, 12, 2, 7, 59))
    assert service.digest_due(datetime(2026, 12, 2, 8, 0))
    assert service.digest_due(datetime(2026, 12, 2, 15, 0))  # PC apagado a las 8: se genera al abrir
    service.db.set_setting("last_digest_date", "2026-12-02")
    assert not service.digest_due(datetime(2026, 12, 2, 15, 0))  # una vez al día
    service.db.set_setting("digest_enabled", False)
    assert not service.digest_due(datetime(2026, 12, 3, 9, 0))
