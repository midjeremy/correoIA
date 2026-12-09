"""Estadísticas del Panel: cuándo llega tu correo, quién te escribe y cuánto tardas en responder."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from statistics import median

from .ai import sender_address
from .providers.base import has_reply_prefix, normalize_subject

WEEKDAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]
WEEKDAYS_LONG = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
PERIODS = {"7 días": 7, "30 días": 30, "90 días": 90, "1 año": 365}
MAX_REPLY_HOURS = 30 * 24  # una "respuesta" un mes después no cuenta para el promedio


def _dt(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat((value or "")[:19])
    except ValueError:
        return None


def _name(from_field: str) -> str:
    name = (from_field or "").split("<")[0].strip().strip('"')
    return name or sender_address(from_field)


def fmt_hours(hours: float | None) -> str:
    if hours is None:
        return "—"
    if hours < 1:
        return f"{max(1, round(hours * 60))} min"
    if hours < 48:
        return f"{hours:.1f} h".replace(".0 h", " h").replace(".", ",")
    return f"{hours / 24:.1f} días".replace(".0 días", " días").replace(".", ",")


def response_times(emails: list[dict], sent_log: list[dict], own: set[str]) -> list[float]:
    """Horas entre que llegó un correo y le respondiste (envíos con «Re:» al mismo remitente y asunto)."""
    by_key: dict[tuple[str, str], list[datetime]] = {}
    for e in emails:
        who = sender_address(e.get("from", ""))
        when = _dt(e.get("date", ""))
        if who and when and who not in own:
            by_key.setdefault((who, normalize_subject(e.get("subject", ""))), []).append(when)
    out = []
    for s in sent_log:
        if not s.get("ok") or not has_reply_prefix(s.get("subject", "")):
            continue
        sent = _dt(s.get("date", ""))
        if not sent:
            continue
        subj = normalize_subject(s["subject"])
        for to in (s.get("to") or "").split(","):
            arrivals = [d for d in by_key.get((sender_address(to.strip()), subj), []) if d <= sent]
            if arrivals:
                hours = (sent - max(arrivals)).total_seconds() / 3600
                if hours <= MAX_REPLY_HOURS:
                    out.append(hours)
                break
    return out


def compute(emails: list[dict], sent_log: list[dict], days: int = 30, own: set[str] | None = None,
            now: datetime | None = None) -> dict:
    now = now or datetime.now()
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    recent = [e for e in emails if (_dt(e.get("date", "")) or datetime.min) >= start]
    per_day = {(start + timedelta(days=i)).date().isoformat(): 0 for i in range(days)}
    per_hour = [0] * 24
    per_weekday = [0] * 7
    senders: Counter = Counter()
    names: dict[str, str] = {}
    by_cat: Counter = Counter()
    for e in recent:
        d = _dt(e["date"])
        per_day[d.date().isoformat()] = per_day.get(d.date().isoformat(), 0) + 1
        per_hour[d.hour] += 1
        per_weekday[d.weekday()] += 1
        who = sender_address(e.get("from", ""))
        if who:
            senders[who] += 1
            names.setdefault(who, _name(e.get("from", "")))
        by_cat[e.get("category")] += 1
    sent = [s for s in sent_log if s.get("ok") and (_dt(s.get("date", "")) or datetime.min) >= start]
    times = response_times(recent, sent, own or set())
    busiest_hour = max(range(24), key=lambda h: per_hour[h]) if recent else None
    busiest_day = max(range(7), key=lambda d: per_weekday[d]) if recent else None
    return {
        "days": days,
        "total": len(recent),
        "today": per_day.get(now.date().isoformat(), 0),
        "per_day": per_day,
        "per_hour": per_hour,
        "per_weekday": per_weekday,
        "by_category": dict(by_cat),
        "top_senders": [{"address": a, "name": names[a], "count": n} for a, n in senders.most_common(8)],
        "sent": len(sent),
        "replies": len(times),
        "reply_avg": sum(times) / len(times) if times else None,
        "reply_median": median(times) if times else None,
        "busiest_hour": busiest_hour,
        "busiest_day": busiest_day,
    }


def insight(st: dict) -> str:
    """Una frase con lo más útil de las estadísticas."""
    if not st["total"]:
        return "Todavía no hay correos en este periodo."
    parts = [(f"Recibes más correo los {WEEKDAYS_LONG[st['busiest_day']]} y alrededor de las "
              f"{st['busiest_hour']:02d}:00.")]
    if st["top_senders"]:
        top = st["top_senders"][0]
        parts.append(f"Quien más te escribe: {top['name']} ({top['count']}).")
    if st["reply_median"] is not None:
        parts.append(f"Sueles responder en {fmt_hours(st['reply_median'])}.")
    return " ".join(parts)
