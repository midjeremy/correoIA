"""Búsqueda avanzada de la bandeja: filtros combinables y búsquedas guardadas."""
from __future__ import annotations

import re
from datetime import date, datetime

FIELDS = ("text", "sender", "date_from", "date_to", "attachments", "unread", "in_body")
MAX_SAVED = 30


def empty() -> dict:
    return {"text": "", "sender": "", "date_from": "", "date_to": "", "attachments": False,
            "unread": False, "in_body": False}


def normalize(f: dict | None) -> dict:
    out = empty()
    for k in FIELDS:
        if f and k in f:
            out[k] = bool(f[k]) if isinstance(out[k], bool) else str(f[k] or "").strip()
    return out


def is_empty(f: dict) -> bool:
    return normalize(f) == empty()


def parse_date(text: str) -> date | None:
    """Acepta 2026-12-31, 31/12/2026, 31-12-2026 y 31/12 (año actual). None si no se entiende."""
    text = (text or "").strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    m = re.fullmatch(r"(\d{1,2})[/-](\d{1,2})", text)
    if m:
        try:
            return date(date.today().year, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def _email_date(e: dict) -> date | None:
    try:
        return datetime.fromisoformat(str(e.get("date", ""))[:19]).date()
    except ValueError:
        return None


def matches(e: dict, f: dict, body_of=None) -> bool:
    """¿El correo cumple todos los filtros? body_of(key) da el texto (solo si se busca en el cuerpo)."""
    f = normalize(f)
    if f["sender"] and f["sender"].lower() not in str(e.get("from", "")).lower():
        return False
    if f["attachments"] and not e.get("attachments"):
        return False
    if f["unread"] and e.get("opened", True):
        return False
    d1, d2 = parse_date(f["date_from"]), parse_date(f["date_to"])
    if d1 or d2:
        d = _email_date(e)
        if not d or (d1 and d < d1) or (d2 and d > d2):
            return False
    q = f["text"].lower()
    if q:
        hay = (f'{e.get("subject", "")} {e.get("from", "")} {e.get("summary", "")} '
               f'{" ".join(a.get("name", "") for a in e.get("attachments") or [])}').lower()
        in_body = f["in_body"] and body_of and q in (body_of(e["key"]) or "").lower()
        if q not in hay and not in_body:
            return False
    return True


def describe(f: dict) -> str:
    f = normalize(f)
    parts = []
    if f["text"]:
        parts.append(f'«{f["text"]}»' + (" (también en el texto)" if f["in_body"] else ""))
    if f["sender"]:
        parts.append(f'de {f["sender"]}')
    if f["date_from"] or f["date_to"]:
        parts.append(f'{f["date_from"] or "…"} → {f["date_to"] or "…"}')
    if f["attachments"]:
        parts.append("con adjuntos")
    if f["unread"]:
        parts.append("sin abrir")
    return ", ".join(parts) or "todo"


def saved(settings: dict) -> list[dict]:
    return [s for s in settings.get("saved_searches") or [] if isinstance(s, dict) and s.get("name")]


def add_saved(settings: dict, name: str, f: dict) -> list[dict]:
    name = (name or "").strip()[:60]
    if not name:
        raise ValueError("Escribe un nombre para la búsqueda.")
    items = [s for s in saved(settings) if s["name"].lower() != name.lower()]
    items.append({"name": name, "filters": normalize(f)})
    return items[-MAX_SAVED:]


def remove_saved(settings: dict, name: str) -> list[dict]:
    return [s for s in saved(settings) if s["name"] != name]
