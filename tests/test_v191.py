"""1.9.1: panel con estadísticas, respaldo automático, apariencia, búsqueda avanzada, reglas propias,
respuestas rápidas y recordatorio de vencimientos."""
from datetime import datetime, timedelta

import pytest

from app import stats


# ------------------------------------------------------------------ 16. estadísticas
def _email(i, sender, when, category="importante", subject=None):
    return {"key": f"k{i}", "account_id": "a", "from": sender, "subject": subject or f"Asunto {i}",
            "date": when.replace(microsecond=0).isoformat(), "category": category}


def test_stats_counts_hours_weekdays_and_senders():
    now = datetime(2026, 12, 9, 12, 0)  # miércoles
    emails = [
        _email(1, "Ana <ana@x.cl>", now - timedelta(hours=1)),
        _email(2, "Ana <ana@x.cl>", now - timedelta(days=1, hours=2), "poco_importante"),
        _email(3, "Pedro <p@y.cl>", now - timedelta(days=2)),
        _email(4, "Viejo <v@z.cl>", now - timedelta(days=60)),  # fuera del periodo
    ]
    st = stats.compute(emails, [], days=30, now=now)
    assert st["total"] == 3
    assert st["today"] == 1
    assert st["top_senders"][0]["address"] == "ana@x.cl" and st["top_senders"][0]["count"] == 2
    assert sum(st["per_hour"]) == 3 and sum(st["per_weekday"]) == 3
    assert st["by_category"].get("importante") == 2
    assert stats.insight(st)


def test_stats_response_time_matches_reply_to_received():
    now = datetime(2026, 12, 9, 12, 0)
    got = now - timedelta(hours=5)
    emails = [_email(1, "Ana <ana@x.cl>", got, subject="Presupuesto")]
    sent = [{"date": (got + timedelta(hours=2)).isoformat(), "to": "ana@x.cl", "subject": "Re: Presupuesto", "ok": True},
            {"date": (got + timedelta(hours=3)).isoformat(), "to": "otro@x.cl", "subject": "Re: Otra cosa", "ok": True}]
    st = stats.compute(emails, sent, days=30, now=now)
    assert st["sent"] == 2
    assert st["replies"] == 1
    assert st["reply_median"] == pytest.approx(2.0)
    assert stats.fmt_hours(2.0) == "2 h"


# ------------------------------------------------------------------ 17. respaldo automático
def test_auto_backup_due_and_rotation(service, tmp_path):
    db = service.db
    assert not service.auto_backup_due()
    db.set_setting("auto_backup_enabled", True)
    db.set_setting("auto_backup_dir", str(tmp_path))
    db.set_setting("auto_backup_keep", 2)
    assert service.auto_backup_due()
    t = datetime(2026, 1, 1, 10, 0)
    for i in range(4):
        res = service.run_auto_backup(now=t + timedelta(days=7 * i))
        assert not res["error"], res
    files = sorted(p.name for p in tmp_path.glob("*.correoia"))
    assert len(files) == 2 and files[-1].startswith("CorreoIA-auto-2026-01-22")
    # semanal: no toca de nuevo al día siguiente, sí a la semana
    assert not service.auto_backup_due(now=t + timedelta(days=22))
    assert service.auto_backup_due(now=t + timedelta(days=28))
    # el respaldo automático no lleva secretos
    from app import backup
    assert backup.read_manifest(tmp_path / files[-1])["includes_secrets"] is False


def test_auto_backup_reports_missing_folder(service, tmp_path):
    service.db.set_setting("auto_backup_dir", str(tmp_path / "no-existe"))
    events = []
    service.emit = lambda kind, data: events.append((kind, data))
    res = service.run_auto_backup()
    assert res["error"] and events[-1][0] == "auto_backup"


# ------------------------------------------------------------------ 18. apariencia
def test_appearance_helpers():
    from app.ui import appearance

    assert appearance.theme_label("light") == "Claro"
    assert appearance.size_label(1.14) == "Grande"
    assert appearance.accent_name("nada") == "Azul"
    appearance.apply_accent("Verde")
    assert appearance.accent_color() == appearance.ACCENT_STRONG["Verde"]
    import customtkinter as ctk
    assert ctk.ThemeManager.theme["CTkButton"]["fg_color"][0] == appearance.ACCENTS["Verde"][0]
    appearance.apply_accent("Azul")


# ------------------------------------------------------------------ 19. búsqueda avanzada
def test_search_filters_combine():
    from app import search

    e = {"key": "a:1", "from": "Ana <ana@x.cl>", "subject": "Factura diciembre", "summary": "",
         "date": "2026-12-05T10:00:00", "attachments": [{"name": "f.pdf"}], "opened": False}
    body = {"a:1": "el número de cliente es 4455"}.get
    assert search.matches(e, {"text": "factura"})
    assert not search.matches(e, {"text": "4455"})
    assert search.matches(e, {"text": "4455", "in_body": True}, body)
    assert search.matches(e, {"sender": "ana@", "attachments": True, "unread": True})
    assert not search.matches({**e, "opened": True}, {"unread": True})
    assert not search.matches({**e, "attachments": []}, {"attachments": True})
    assert search.matches(e, {"date_from": "01/12/2026", "date_to": "2026-12-05"})
    assert not search.matches(e, {"date_from": "06/12/2026"})
    # los correos guardados antes de 1.9.1 (sin "opened") cuentan como abiertos
    assert not search.matches({k: v for k, v in e.items() if k != "opened"}, {"unread": True})
    assert search.parse_date("hola") is None
    assert "sin abrir" in search.describe({"unread": True})


def test_saved_searches_roundtrip():
    from app import search

    st = {}
    st["saved_searches"] = search.add_saved(st, "Facturas", {"text": "factura", "attachments": True})
    st["saved_searches"] = search.add_saved(st, "facturas", {"text": "boleta"})  # mismo nombre: reemplaza
    assert len(search.saved(st)) == 1 and search.saved(st)[0]["filters"]["text"] == "boleta"
    with pytest.raises(ValueError):
        search.add_saved(st, "  ", {"text": "x"})
    assert search.remove_saved(st, "facturas") == []


def test_new_emails_start_unopened_and_open_marks_them(service):
    db = service.db
    acc = db.add_account("gmail", "yo@gmail.com")
    db.add_emails([{"account_id": acc["id"], "uid": "1", "from": "a@b.cl", "subject": "Hola",
                    "date": "2026-12-01T10:00:00", "body": "x"}])
    e = db.emails()[0]
    assert e["opened"] is False


# ------------------------------------------------------------------ 20. reglas propias
def test_rule_validation_and_matching():
    from app import rules

    with pytest.raises(rules.RuleError):
        rules.validate({"name": "x", "conditions": [], "actions": {"notify": True}})
    with pytest.raises(rules.RuleError):
        rules.validate({"name": "x", "conditions": [{"field": "from", "value": "a"}], "actions": {}})
    r = rules.validate({"name": "Banco", "conditions": [{"field": "from", "value": "Banco"},
                                                        {"field": "subject", "value": "promo", "negate": True}],
                        "actions": {"category": "importante", "notify": True, "snooze_days": 5}})
    assert r["actions"]["snooze_days"] == 0  # 5 no es una opción válida
    e = {"from": "BancoX <avisos@banco.cl>", "subject": "Cargo en tu cuenta", "attachments": []}
    assert rules.matches(r, e)
    assert not rules.matches(r, {**e, "subject": "Promo de verano"})
    att = rules.validate({"name": "PDF", "conditions": [{"field": "attachment", "value": ".pdf"}],
                          "actions": {"read": True}})
    assert rules.matches(att, {**e, "attachments": [{"name": "boleta.PDF"}]})
    assert not rules.matches(att, e)
    assert "remitente contiene «Banco»" in rules.describe(r)


def test_rules_apply_after_analysis(service):
    db = service.db
    acc = db.add_account("gmail", "yo@gmail.com")
    service.save_user_rule({"name": "Newsletter", "conditions": [{"field": "subject", "value": "boletín"}],
                            "actions": {"category": "no_importante", "notify": True, "snooze_days": 1}})
    db.add_emails([{"account_id": acc["id"], "uid": "1", "from": "n@x.cl", "subject": "Boletín semanal",
                    "date": "2026-12-01T10:00:00", "body": "hola"},
                   {"account_id": acc["id"], "uid": "2", "from": "jefe@x.cl", "subject": "Reunión",
                    "date": "2026-12-01T11:00:00", "body": "mañana"}])
    events = []
    service.emit = lambda kind, data=None: events.append((kind, data))
    service.analyze_pending()
    by_subject = {e["subject"]: e for e in db.emails()}
    news = by_subject["Boletín semanal"]
    assert news["category"] == "no_importante" and news["reason"] == "Regla «Newsletter»"
    assert news["snoozed_until"] and news["rules_done"]
    assert not by_subject["Reunión"].get("rules_done")
    assert next(d for k, d in events if k == "rule_notify")[0]["rule"] == "Newsletter"
    assert db.user_rules()[0]["hits"] == 1
    # al re-analizar se mantiene la categoría, pero no se vuelve a avisar ni posponer
    events.clear()
    service.reanalyze([news["key"]])
    assert not [k for k, _ in events if k == "rule_notify"]
    assert next(e for e in db.emails() if e["key"] == news["key"])["category"] == "no_importante"


def test_apply_rule_to_existing_skips_manual(service):
    db = service.db
    acc = db.add_account("gmail", "yo@gmail.com")
    db.add_emails([{"account_id": acc["id"], "uid": str(i), "from": "tienda@x.cl", "subject": f"Oferta {i}",
                    "date": "2026-12-01T10:00:00", "body": ""} for i in range(3)])
    keys = [e["key"] for e in db.emails()]
    db.update_email(keys[0], manual=True, category="importante")
    rule = service.save_user_rule({"name": "Tienda", "conditions": [{"field": "from", "value": "tienda@"}],
                                   "actions": {"category": "no_importante"}})
    assert service.apply_rule_to_existing(rule["id"]) == 2
    assert next(e for e in db.emails() if e["key"] == keys[0])["category"] == "importante"


# ------------------------------------------------------------------ 21. respuestas rápidas
def test_quick_replies_seed_and_ai(service, monkeypatch):
    from app import ai

    qs = service.quick_replies()
    assert len(qs) == len(service.DEFAULT_QUICK_REPLIES)
    service.db.remove_quick_reply(qs[0]["id"])
    assert len(service.quick_replies()) == len(qs) - 1  # no se vuelven a sembrar
    assert ai.parse_quick_replies("1. Sí, de acuerdo.\n- «Necesito más datos»\n\n• No puedo, lo siento.\n4) Extra") == \
        ["Sí, de acuerdo.", "Necesito más datos", "No puedo, lo siento."]
    acc = service.db.add_account("gmail", "yo@gmail.com")
    service.db.add_emails([{"account_id": acc["id"], "uid": "1", "from": "a@b.cl", "subject": "¿Vienes?",
                            "date": "2026-12-01T10:00:00", "body": "¿Vienes el viernes?"}])
    key = service.db.emails()[0]["key"]
    with pytest.raises(ai.AIError):  # sin IA configurada
        service.suggest_quick_replies(key)


# ------------------------------------------------------------------ 22. vencimientos
def test_expense_due_reminders(service):
    from datetime import date

    from app import ai

    assert ai.clean_expense({"is_expense": True, "company": "Luz", "amount": 100, "status": "por_pagar",
                             "due_date": "2026-12-20"})["due_date"] == "2026-12-20"
    db = service.db
    db.set_setting("expense_remind_days", 3)
    luz = db.add_expense(company="Luz", amount=25000, currency="CLP", date="2026-12-01", kind="factura",
                         status="por_pagar", due_date="2026-12-12")
    db.add_expense(company="Agua", amount=9000, currency="CLP", date="2026-12-01", kind="factura",
                   status="por_pagar", due_date="2026-12-30")
    db.add_expense(company="Gas", amount=9000, currency="CLP", date="2026-12-01", kind="factura",
                   status="pagado", due_date="2026-12-10")
    events = []
    service.emit = lambda kind, data=None: events.append((kind, data))
    due = service.check_expense_reminders(date(2026, 12, 9))
    assert [x["company"] for x in due] == ["Luz"] and due[0]["days_left"] == 3
    assert service.check_expense_reminders(date(2026, 12, 10)) == []  # ya avisado
    assert [x["company"] for x in service.check_expense_reminders(date(2026, 12, 12))] == ["Luz"]  # el día que vence
    assert len([k for k, _ in events if k == "expenses_due"]) == 2
    db.set_setting("expense_remind_days", 0)
    assert service.expenses_due(date(2026, 12, 12)) == []
    db.set_setting("expense_remind_days", 3)
    db.update_expense(luz["id"], status="pagado")
    assert service.expenses_due(date(2026, 12, 12)) == []


def test_due_label():
    from datetime import date

    from app.ui.purchases import due_label

    today = date(2026, 12, 9)
    assert due_label({"due_date": "2026-12-08", "status": "por_pagar"}, today).endswith("(venció)")
    assert due_label({"due_date": "2026-12-09", "status": "por_pagar"}, today).endswith("(hoy)")
    assert due_label({"due_date": "2026-12-12", "status": "por_pagar"}, today) == "12/12/2026 (3 d)"
    assert due_label({"due_date": "2026-12-12", "status": "pagado"}, today) == "12/12/2026"
    assert due_label({}, today) == ""
