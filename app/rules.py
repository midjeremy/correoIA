"""Reglas automáticas propias: «si llega un correo que cumple X, hacer Y».

Una regla:
    {"id", "name", "enabled": True, "match": "all" | "any",
     "conditions": [{"field": "from" | "subject" | "body" | "text" | "attachment", "value": "...", "negate": False}],
     "actions": {"category": "importante" | ... | "", "notify": bool, "archive": bool, "read": bool,
                 "snooze_days": 0}}

Se aplican a los correos nuevos justo después del análisis; ganan sobre la categoría que dio la IA,
pero no sobre una categoría que pusiste tú a mano.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from .database import CATEGORIES

FIELDS = {"from": "Remitente", "subject": "Asunto", "body": "Texto del correo", "text": "Cualquier parte",
          "attachment": "Tiene adjunto"}
SNOOZE_OPTIONS = (0, 1, 3, 7)


class RuleError(ValueError):
    pass


def validate(rule: dict) -> dict:
    name = str(rule.get("name") or "").strip()[:60]
    if not name:
        raise RuleError("Ponle un nombre a la regla.")
    conds = []
    for c in rule.get("conditions") or []:
        field = c.get("field")
        if field not in FIELDS:
            continue
        value = str(c.get("value") or "").strip()
        if field != "attachment" and not value:
            continue
        conds.append({"field": field, "value": value[:200], "negate": bool(c.get("negate"))})
    if not conds:
        raise RuleError("Agrega al menos una condición (por ejemplo: el remitente contiene «banco»).")
    a = rule.get("actions") or {}
    actions = {
        "category": a.get("category") if a.get("category") in CATEGORIES else "",
        "notify": bool(a.get("notify")),
        "archive": bool(a.get("archive")),
        "read": bool(a.get("read")),
        "snooze_days": int(a.get("snooze_days") or 0) if int(a.get("snooze_days") or 0) in SNOOZE_OPTIONS else 0,
    }
    if not any(actions.values()):
        raise RuleError("Elige al menos una acción (categoría, avisar, archivar, marcar leído o posponer).")
    return {"name": name, "enabled": bool(rule.get("enabled", True)),
            "match": "any" if rule.get("match") == "any" else "all", "conditions": conds, "actions": actions}


def _cond(c: dict, e: dict, body: str) -> bool:
    field, value = c["field"], c.get("value", "").lower()
    if field == "attachment":
        names = " ".join(a.get("name", "") for a in e.get("attachments") or []).lower()
        ok = bool(e.get("attachments")) and (not value or value in names)
    else:
        hay = {"from": str(e.get("from", "")), "subject": str(e.get("subject", "")), "body": body,
               "text": f'{e.get("from", "")} {e.get("subject", "")} {body}'}[field].lower()
        ok = value in hay
    return not ok if c.get("negate") else ok


def matches(rule: dict, e: dict, body: str = "") -> bool:
    if not rule.get("enabled", True) or not rule.get("conditions"):
        return False
    results = (_cond(c, e, body or "") for c in rule["conditions"])
    return any(results) if rule.get("match") == "any" else all(results)


def evaluate(rules: list[dict], e: dict, body: str = "") -> tuple[dict, list[str]]:
    """Acciones combinadas de todas las reglas que se cumplen (en orden; la última categoría gana)
    y los nombres de esas reglas."""
    out: dict = {}
    names: list[str] = []
    for r in rules:
        if matches(r, e, body):
            names.append(r["name"])
            a = r.get("actions") or {}
            if a.get("category"):
                out["category"] = a["category"]
            for k in ("notify", "archive", "read"):
                if a.get(k):
                    out[k] = True
            if a.get("snooze_days"):
                out["snooze_days"] = max(out.get("snooze_days", 0), int(a["snooze_days"]))
    return out, names


def snooze_until(days: int, now: datetime | None = None) -> str:
    now = now or datetime.now()
    return (now + timedelta(days=days)).replace(hour=9, minute=0, second=0, microsecond=0).isoformat()


def describe(rule: dict) -> str:
    from .database import CATEGORY_LABELS

    joiner = " y " if rule.get("match") != "any" else " o "
    conds = []
    for c in rule.get("conditions") or []:
        neg = "no " if c.get("negate") else ""
        if c["field"] == "attachment":
            conds.append(f"{neg}tiene adjunto" + (f" «{c['value']}»" if c.get("value") else ""))
        else:
            conds.append(f"{FIELDS[c['field']].lower()} {neg}contiene «{c['value']}»")
    a = rule.get("actions") or {}
    acts = []
    if a.get("category"):
        acts.append(f"→ {CATEGORY_LABELS[a['category']]}")
    if a.get("notify"):
        acts.append("avisar")
    if a.get("read"):
        acts.append("marcar leído")
    if a.get("archive"):
        acts.append("archivar")
    if a.get("snooze_days"):
        acts.append(f"posponer {a['snooze_days']} día{'s' if a['snooze_days'] != 1 else ''}")
    return "Si " + joiner.join(conds) + ": " + ", ".join(acts)
