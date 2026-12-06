"""Firma de correo por cuenta, en texto simple o con formato.

La firma se agrega al enviar (no se escribe en el cuadro del mensaje), así sirve igual para los
correos programados y el envío masivo. Si el correo es una respuesta, la firma va antes del texto
citado del correo original.

Con formato, el correo se envía también en HTML: la primera línea de la firma (normalmente tu
nombre) va en negrita y del color elegido, el resto en gris, y las direcciones web y de correo
quedan como enlaces. Siempre se incluye la versión en texto simple para los programas que no
muestran HTML.
"""
from __future__ import annotations

import html
import re

COLORS = {"Azul": "#1c7ed6", "Verde": "#2b8a3e", "Morado": "#7048e8", "Rojo": "#c92a2a",
          "Naranjo": "#e8590c", "Gris": "#495057", "Negro": "#111111"}
DEFAULT_COLOR = "Azul"
MAX_LEN = 2000

# Lo que agrega Redactar al responder: "El 2026-12-04 10:30, Ana <ana@x.com> escribió:"
QUOTE_RE = re.compile(r"\n*^El \d{4}-\d\d-\d\d[^\n]*escribió:\n", re.M)
LINK_RE = re.compile(r"(https?://[^\s<>\"']+|www\.[^\s<>\"']+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)")


def clean(sig: dict | None) -> dict:
    sig = sig or {}
    color = sig.get("color") if sig.get("color") in COLORS else DEFAULT_COLOR
    text = str(sig.get("text") or "").replace("\r\n", "\n").strip("\n")[:MAX_LEN]
    return {"text": text.rstrip(), "formatted": bool(sig.get("formatted")), "color": color}


def has_signature(account: dict | None) -> bool:
    return bool(account and clean(account.get("signature"))["text"].strip())


def split_quote(body: str) -> tuple[str, str]:
    """(texto propio, correo citado) de un mensaje de Redactar."""
    m = QUOTE_RE.search(body)
    if not m:
        return body.rstrip(), ""
    return body[:m.start()].rstrip(), body[m.start():].lstrip("\n")


def _linkify(escaped: str) -> str:
    def repl(m: re.Match) -> str:
        text = m.group(0)
        trail = ""
        while text and text[-1] in ".,;:)":
            trail = text[-1] + trail
            text = text[:-1]
        if "@" in text and "://" not in text:
            href = "mailto:" + text
        else:
            href = text if "://" in text else "https://" + text
        return f'<a href="{href}">{text}</a>{trail}'

    return LINK_RE.sub(repl, escaped)


def _html_text(text: str) -> str:
    return _linkify(html.escape(text)).replace("\n", "<br>\n")


def signature_html(sig: dict) -> str:
    sig = clean(sig)
    lines = sig["text"].split("\n")
    color = COLORS[sig["color"]]
    first = f'<div style="font-weight:bold;color:{color};font-size:15px">{_html_text(lines[0])}</div>'
    rest = "\n".join(lines[1:]).strip("\n")
    rest_html = f'<div style="color:#555555;font-size:13px">{_html_text(rest)}</div>' if rest else ""
    return (f'<div style="margin-top:16px;padding-top:8px;border-top:2px solid {color};'
            f'font-family:Arial,Helvetica,sans-serif;line-height:1.4">{first}{rest_html}</div>')


def apply(body: str, sig: dict | None) -> tuple[str, str | None]:
    """Devuelve (texto, html). html es None si la firma es de texto simple o está vacía."""
    sig = clean(sig)
    if not sig["text"].strip():
        return body, None
    main, quote = split_quote(body or "")
    plain = (main + "\n\n" if main.strip() else "") + sig["text"]
    if quote:
        plain += "\n\n\n" + quote
    if not sig["formatted"]:
        return plain, None
    style = "font-family:Arial,Helvetica,sans-serif;font-size:14px;color:#222222"
    parts = [f'<div style="{style}">']
    if main.strip():
        parts.append(f"<div>{_html_text(main)}</div>")
    parts.append(signature_html(sig))
    if quote:
        lines = quote.split("\n")
        head, quoted = lines[0], "\n".join(re.sub(r"^> ?", "", ln) for ln in lines[1:])
        parts.append(f'<div style="margin-top:20px;color:#555555">{_html_text(head)}</div>'
                     f'<blockquote style="margin:4px 0 0 4px;padding-left:10px;border-left:3px solid #cccccc;'
                     f'color:#555555">{_html_text(quoted)}</blockquote>')
    parts.append("</div>")
    return plain, "\n".join(parts)
