"""Preguntar a tus correos: elegir los correos relevantes para una pregunta.

Sin servicios externos: puntuación por palabras (sin tildes ni mayúsculas) en asunto, remitente,
resumen y texto, más filtros de fecha ("hoy", "ayer", "esta semana", "este mes", "en noviembre").
Solo los correos elegidos se envían a la IA.
"""
from __future__ import annotations

import math
import re
import unicodedata
from datetime import date, datetime, timedelta

MAX_SOURCES = 15
BODY_CHARS = 1500

STOPWORDS = set("""
a al algo algun alguna algunos ante antes aqui asi aun cada como con contra cual cuales cuando cuanto cuanta cuantos
cuantas de del desde donde dos el ella ellas ellos en entre era es esa ese eso esta estas este esto estos fue fueron
ha han hay hasta la las le les lo los me mi mis mas muy nada ni no nos o otra otro para pero por porque que quien
quienes se segun ser si sin sobre son su sus tambien te tengo tiene tienen todo todos tu tus un una uno unos y ya yo
correo correos mail mails email emails mensaje mensajes dime decir dijo me cual cuales hay tengo recibi recibido
llego llegaron mande enviaron envio
""".split())
MONTHS = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
          "septiembre": 9, "setiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def terms(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9@._-]{3,}", normalize(text))
    return [w.strip("._-") for w in words if w.strip("._-") not in STOPWORDS]


def date_range(question: str, today: date | None = None) -> tuple[date, date] | None:
    """Rango de fechas mencionado en la pregunta, o None."""
    today = today or date.today()
    q = normalize(question)
    if "hoy" in re.findall(r"[a-z]+", q):
        return today, today
    if "ayer" in re.findall(r"[a-z]+", q):
        d = today - timedelta(days=1)
        return d, d
    if "esta semana" in q or "ultima semana" in q or "ultimos 7 dias" in q:
        return today - timedelta(days=7), today
    if "este mes" in q:
        return today.replace(day=1), today
    if "mes pasado" in q:
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1), last
    for name, num in MONTHS.items():
        if re.search(rf"\b{name}\b", q):
            year = today.year if num <= today.month else today.year - 1
            start = date(year, num, 1)
            end = (date(year + (num == 12), num % 12 + 1, 1) - timedelta(days=1))
            return start, end
    return None


def _email_date(e: dict) -> date | None:
    try:
        return datetime.fromisoformat((e.get("date") or "")[:19]).date()
    except ValueError:
        return None


def select_emails(question: str, emails: list[dict], today: date | None = None,
                  limit: int = MAX_SOURCES) -> list[dict]:
    """Correos más relevantes para la pregunta (como mucho `limit`)."""
    rng = date_range(question, today)
    pool = emails
    if rng:
        pool = [e for e in emails if (d := _email_date(e)) and rng[0] <= d <= rng[1]]
    q_terms = set(terms(question))
    if not q_terms:
        return sorted(pool, key=lambda e: e.get("date", ""), reverse=True)[:limit]
    # Peso inverso a la frecuencia: una palabra rara (p. ej. "entel") pesa más que una común
    n = max(len(pool), 1)
    df = {t: 0 for t in q_terms}
    docs = []
    for e in pool:
        fields = {
            "subject": set(terms(e.get("subject", ""))),
            "from": set(terms(e.get("from", ""))),
            "summary": set(terms(e.get("summary", ""))),
            "body": set(terms((e.get("body") or "")[:4000])),
        }
        allw = set().union(*fields.values())
        for t in q_terms:
            if any(w.startswith(t) or t.startswith(w) for w in allw if len(w) >= 4) or t in allw:
                df[t] += 1
        docs.append((e, fields))
    scored = []
    for e, fields in docs:
        score = 0.0
        for t in q_terms:
            idf = math.log(1 + n / (1 + df[t]))
            for name, weight in (("subject", 3), ("from", 2.5), ("summary", 2), ("body", 1)):
                words = fields[name]
                if t in words or any(len(w) >= 4 and (w.startswith(t) or t.startswith(w)) for w in words):
                    score += weight * idf
        if score > 0:
            scored.append((score, e.get("date", ""), e))
    if not scored:
        # Sin coincidencias: si la pregunta tenía fechas, usar los de ese rango; si no, los más recientes
        return sorted(pool, key=lambda e: e.get("date", ""), reverse=True)[:limit]
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [e for _, _, e in scored[:limit]]


def context_block(emails: list[dict]) -> str:
    """Los correos numerados [1], [2]… para la IA (el contenido se trata como datos)."""
    from .ai import _clean

    parts = []
    for i, e in enumerate(emails, start=1):
        body = _clean((e.get("body") or "")[:BODY_CHARS])
        parts.append(f'<correo n="{i}">\nDe: {_clean(e.get("from", ""))}\nFecha: {e.get("date", "")}\n'
                     f'Asunto: {_clean(e.get("subject", ""))}\nResumen: {_clean(e.get("summary", ""))}\n\n{body}\n</correo>')
    return "\n\n".join(parts)
