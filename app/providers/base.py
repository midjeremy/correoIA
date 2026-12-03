"""Utilidades comunes a los proveedores de correo."""
from __future__ import annotations

import html
import re
from email.header import decode_header, make_header
from email.message import Message
from email.utils import parsedate_to_datetime

MAX_BODY_CHARS = 8000  # cuánto texto del cuerpo se guarda por correo


class ProviderError(Exception):
    pass


# Acciones en la bandeja del proveedor (etiquetas/categorías, archivar, marcar leído)
LABEL_NAMES = {"importante": "Importante", "poco_importante": "Poco importante", "no_importante": "No importante"}
GMAIL_LABEL_PREFIX = "CorreoIA/"
OUTLOOK_CATEGORY_PREFIX = "CorreoIA: "


def gmail_label(category: str) -> str:
    return GMAIL_LABEL_PREFIX + LABEL_NAMES[category]


def outlook_category(category: str) -> str:
    return OUTLOOK_CATEGORY_PREFIX + LABEL_NAMES[category]


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(raw)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def decode_mime(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:
        return value


def message_body(msg: Message) -> str:
    """Extrae el texto del correo, prefiriendo text/plain sobre HTML."""
    plain, rich = [], []
    parts = msg.walk() if msg.is_multipart() else [msg]
    for part in parts:
        if part.get_content_maintype() == "multipart":
            continue
        if "attachment" in str(part.get("Content-Disposition", "")).lower():
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        try:
            text = payload.decode(charset, errors="replace")
        except LookupError:
            text = payload.decode("utf-8", errors="replace")
        (plain if ctype == "text/plain" else rich).append(text)
    body = "\n".join(plain) if plain else html_to_text("\n".join(rich))
    return body.strip()[:MAX_BODY_CHARS]


def iso_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo:
            dt = dt.astimezone().replace(tzinfo=None)
        return dt.replace(microsecond=0).isoformat()
    except Exception:
        return ""


def split_addresses(value: str) -> list[str]:
    return [a.strip() for a in re.split(r"[;,]", value or "") if a.strip()]
