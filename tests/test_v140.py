"""Versión 1.4: PIN, respaldo, adjuntos, tareas y preguntar a tus correos."""
import base64
import json
import zipfile
from datetime import date, datetime, timedelta

import pytest

from app import ai, ask, backup, security
from app import secure_env as se
from app.providers.base import ProviderError
from tests.conftest import make_emails


# ---------------------------------------------------------------- PIN
def test_pin_set_check_and_never_stored_in_clear(data_dir):
    env = se.SecureEnv()
    lock = security.PinLock(env)
    assert not lock.enabled
    lock.set_pin("4821", "4821")
    assert lock.enabled and lock.check("4821") and not lock.check("1111")
    assert "4821" not in env.get(security.PIN_KEY)  # solo la huella


@pytest.mark.parametrize("pin,confirm", [("12", "12"), ("1111", "1111"), ("1234", "1234"), ("4821", "4822"), ("abcd", "abcd")])
def test_weak_or_invalid_pins_are_rejected(data_dir, pin, confirm):
    with pytest.raises(security.PinError):
        security.PinLock(se.SecureEnv()).set_pin(pin, confirm)


def test_pin_lockout_after_failed_attempts(data_dir):
    lock = security.PinLock(se.SecureEnv())
    lock.set_pin("4821", "4821")
    for _ in range(security.FREE_ATTEMPTS):
        assert not lock.check("0000")
    assert lock.wait_seconds() >= 25
    with pytest.raises(security.PinError, match="Espera"):
        lock.check("4821")  # ni siquiera el correcto, hasta que pase la espera


def test_forgotten_pin_reset_also_wipes_secrets(data_dir):
    env = se.SecureEnv()
    env.set("GMAIL_APP_PASSWORD__x", "secreto")
    lock = security.PinLock(env)
    lock.set_pin("4821", "4821")
    security.reset_forgotten_pin(env)
    assert not lock.enabled and env.get("GMAIL_APP_PASSWORD__x") is None


# ---------------------------------------------------------------- respaldo
def _seeded(service):
    acc = service.db.add_account("gmail", "yo@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 3, body="TEXTO ORIGINAL"))
    service.db.set_setting("theme", "light")
    service.env.set("ANTHROPIC_API_KEY", "sk-ant-secreta")
    return acc


def test_backup_without_secrets(service, tmp_path):
    _seeded(service)
    out = tmp_path / "r.correoia"
    m = backup.create(service.db, service.env, out)
    assert m["emails"] == 3 and not m["includes_secrets"]
    with zipfile.ZipFile(out) as z:
        assert set(z.namelist()) == {"manifest.json", "data.json", "cuerpos.jsonl"}
        assert "sk-ant-secreta" not in z.read("data.json").decode()


def test_backup_secrets_are_encrypted_and_need_password(service, tmp_path):
    _seeded(service)
    out = tmp_path / "r.correoia"
    backup.create(service.db, service.env, out, password="clave-segura-1")
    with zipfile.ZipFile(out) as z:
        assert "sk-ant-secreta" not in z.read("secretos.enc").decode()
    with pytest.raises(backup.BackupError, match="contraseña"):
        backup.load(out, "otra-clave-xx")
    assert backup.load(out, "clave-segura-1")["secrets"]["ANTHROPIC_API_KEY"] == "sk-ant-secreta"


def test_restore_replaces_data_and_secrets_and_keeps_safety_copy(service, data_dir, tmp_path, monkeypatch):
    from app import database, services

    _seeded(service)
    out = tmp_path / "r.correoia"
    backup.create(service.db, service.env, out, password="clave-segura-1")
    # Cambios posteriores que el respaldo debe deshacer
    service.db.set_setting("theme", "dark")
    service.env.set("ANTHROPIC_API_KEY", "sk-ant-NUEVA")
    res = backup.restore(service, out, "clave-segura-1")
    assert (data_dir / res["safety_copy"].split("/")[-1].split("\\")[-1]).exists()
    monkeypatch.setattr(services, "JsonDB", lambda: database.JsonDB(data_dir / "data.json"))
    again = services.MailService()
    assert again.db.settings["theme"] == "light" and len(again.db.emails()) == 3
    assert again.db.emails()[0]["body"] == "TEXTO ORIGINAL"
    assert again.env.get("ANTHROPIC_API_KEY") == "sk-ant-secreta"


def test_invalid_or_newer_backups_are_rejected(tmp_path):
    bad = tmp_path / "x.correoia"
    bad.write_bytes(b"no es zip")
    with pytest.raises(backup.BackupError, match="no es un respaldo"):
        backup.read_manifest(bad)
    newer = tmp_path / "n.correoia"
    with zipfile.ZipFile(newer, "w") as z:
        z.writestr("manifest.json", json.dumps({"app": "CorreoIA", "format": 99}))
        z.writestr("data.json", "{}")
        z.writestr("cuerpos.jsonl", "")
    with pytest.raises(backup.BackupError, match="más nueva"):
        backup.read_manifest(newer)


# ---------------------------------------------------------------- adjuntos
def test_gmail_sends_attachments(tmp_path, monkeypatch):
    from app.providers import gmail

    f = tmp_path / "factura.pdf"
    f.write_bytes(b"%PDF-1.4 contenido")
    sent = {}

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def login(self, *a):
            pass

        def send_message(self, msg):
            sent["msg"] = msg

    monkeypatch.setattr(gmail.smtplib, "SMTP_SSL", FakeSMTP)
    gmail.GmailProvider("yo@gmail.com", "x").send("a@b.com", "Hola", "Cuerpo", attachments=[str(f)])
    parts = list(sent["msg"].iter_attachments())
    assert len(parts) == 1 and parts[0].get_filename() == "factura.pdf"
    assert parts[0].get_content_type() == "application/pdf" and parts[0].get_content() == b"%PDF-1.4 contenido"


def test_outlook_attachments_and_size_limit(tmp_path):
    from app.providers import outlook

    small = tmp_path / "nota.txt"
    small.write_text("hola")
    p = outlook.OutlookProvider.__new__(outlook.OutlookProvider)
    calls = []
    p._request = lambda method, path, **kw: calls.append(kw["json"])
    p.send("a@b.com", "s", "b", attachments=[str(small)])
    att = calls[0]["message"]["attachments"][0]
    assert att["name"] == "nota.txt" and base64.b64decode(att["contentBytes"]) == b"hola"
    big = tmp_path / "grande.bin"
    big.write_bytes(b"0" * (4 * 1024 * 1024))
    with pytest.raises(ProviderError, match="límite"):
        p.send("a@b.com", "s", "b", attachments=[str(big)])


def test_missing_attachment_is_reported(tmp_path):
    from app.providers.base import check_attachments

    with pytest.raises(ProviderError, match="No se encuentra"):
        check_attachments([str(tmp_path / "no-existe.pdf")], "gmail")


def test_scheduled_job_keeps_its_own_copy_of_attachments(service, tmp_path, data_dir):
    acc = service.db.add_account("gmail", "yo@gmail.com")
    original = tmp_path / "informe.xlsx"
    original.write_bytes(b"datos")
    stored = service.store_job_attachments([str(original)])
    original.unlink()  # el usuario borra el original: el envío programado igual tiene su copia
    received = []

    class P:
        def send(self, to, subject, body, cc="", html=False, attachments=None):
            received.append(attachments)

    service.provider = lambda account: P()
    service.db.add_scheduled(account_id=acc["id"], to="c@d.com", cc="", subject="Informe", body="x",
                             send_at=(datetime.now() - timedelta(minutes=1)).isoformat(), repeat="none",
                             separate=False, attachments=stored)
    service._run_due_jobs()
    assert received and received[0][0].endswith("informe.xlsx")
    assert not (data_dir / "adjuntos").exists() or not any((data_dir / "adjuntos").iterdir())  # se limpió


# ---------------------------------------------------------------- tareas
def test_clean_tasks_normalizes_ai_output():
    raw = [{"description": "  Pagar   factura ", "due": "2026-12-15", "kind": "pago"},
           {"description": "Algo", "due": "15/12/2026", "kind": "desconocido"},
           {"description": "", "due": "", "kind": "otro"}, "basura"]
    assert ai.clean_tasks(raw) == [{"description": "Pagar factura", "due": "2026-12-15", "kind": "pago"},
                                   {"description": "Algo", "due": "", "kind": "otro"}]


def test_tasks_from_analysis_without_duplicates(service, monkeypatch):
    acc = service.db.add_account("gmail", "yo@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 1, subject="Factura Entel"))
    key = service.all_email_keys()[0]

    def fake_analyze(self, emails, progress=None):
        return {e["key"]: {"category": "importante", "summary": "s", "reason": "r",
                           "tasks": [{"description": "Pagar factura Entel", "due": "2026-12-15", "kind": "pago"}]}
                for e in emails}

    monkeypatch.setattr(ai.Analyzer, "analyze", fake_analyze)
    service.analyze_pending()
    tasks = service.db.tasks("pending")
    assert len(tasks) == 1 and tasks[0]["email_key"] == key and tasks[0]["email_subject"] == "Factura Entel"
    assert "tasks" not in service.db.emails()[0]  # no se guarda dentro del correo
    service.reanalyze([key])
    assert len(service.db.tasks()) == 1  # re-analizar no duplica
    service.db.update_task(tasks[0]["id"], status="done")
    service.reanalyze([key])
    assert len(service.db.tasks("done")) == 1  # las hechas se conservan


def test_task_reminders_once_per_day_and_in_digest(service):
    today = date(2026, 12, 3)
    service.db.add_account("gmail", "yo@gmail.com")
    service.db.add_task("Pagar arriendo", (today + timedelta(days=1)).isoformat(), "pago")
    service.db.add_task("Renovar seguro", (today + timedelta(days=20)).isoformat(), "otro")
    service.db.add_task("Factura vencida", (today - timedelta(days=2)).isoformat(), "pago")
    due = service.check_task_reminders(today)
    assert {t["description"] for t in due} == {"Pagar arriendo", "Factura vencida"}
    assert service.check_task_reminders(today) == []  # una vez al día
    assert len(service.check_task_reminders(today + timedelta(days=1))) == 2
    digest = service.build_digest()
    assert {t["description"] for t in digest["tasks_due"]} >= {"Factura vencida"}


# ---------------------------------------------------------------- preguntar a tus correos
def _mail(key, subject, sender, summary="", body="", days_ago=0):
    return {"key": key, "subject": subject, "from": sender, "summary": summary, "body": body,
            "date": (datetime(2026, 12, 3, 12) - timedelta(days=days_ago)).isoformat()}


def test_select_emails_by_relevance_and_dates():
    emails = [_mail("1", "Comprobante de pago Entel", "Entel <c@entel.cl>", "Pago de $25.990"),
              _mail("2", "Oferta de zapatillas", "Tienda <t@x.com>", "50% de descuento"),
              _mail("3", "Cuenta de luz", "Enel <e@enel.cl>", "Pagar $40.000", days_ago=40),
              _mail("4", "Reunión del proyecto", "Ana <a@x.com>", "Jueves a las 10", days_ago=1)]
    today = date(2026, 12, 3)
    assert [e["key"] for e in ask.select_emails("¿Cuánto le pagué a Entel?", emails, today)][0] == "1"
    assert [e["key"] for e in ask.select_emails("¿qué me llegó ayer?", emails, today)] == ["4"]
    assert "3" not in [e["key"] for e in ask.select_emails("pagos de este mes", emails, today)]
    assert ask.date_range("correos de noviembre", today) == (date(2026, 11, 1), date(2026, 11, 30))


def test_ask_uses_selected_emails_and_cites(service, fake_anthropic):
    acc = service.db.add_account("gmail", "yo@gmail.com")
    service.db.add_emails(make_emails(acc["id"], 1, subject="Comprobante Entel", body="Pagaste $25.990"))
    service.env.set(se.ANTHROPIC_KEY, "sk-test")
    res = service.ask("¿Cuánto pagué a Entel?")
    assert res["sources"] and res["sources"][0]["subject"] == "Comprobante Entel"
    prompt = fake_anthropic.requests[-1]["messages"][0]["content"]
    assert "¿Cuánto pagué a Entel?" in prompt and "Pagaste $25.990" in prompt and '<correo n="1">' in prompt
    assert "Cita los correos" in fake_anthropic.requests[-1]["system"]


def test_ask_requires_ai_and_respects_budget(service, fake_anthropic):
    with pytest.raises(ai.AIError, match="hace falta IA"):
        service.ask("¿qué pagué?")
    service.env.set(se.ANTHROPIC_KEY, "sk-test")
    service.db.set_setting("monthly_budget_usd", 0.0001)
    service.db.add_ai_usage("claude-haiku-5-5", 10_000, 0, 1, 0.001)
    with pytest.raises(ai.AIError, match="presupuesto"):
        service.ask("¿qué pagué?")
    assert fake_anthropic.requests == []
