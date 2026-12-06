"""Enlaces de los correos: marcarlos en el texto para poder abrirlos y avisar si parecen engañosos."""
from __future__ import annotations

import re
import webbrowser
from tkinter import messagebox
from urllib.parse import parse_qs, unquote, urlparse

URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"'()\[\]]+", re.I)
SHOWN_DOMAIN_RE = re.compile(r"(?:https?://)?((?:[\w-]+\.)+[a-z]{2,})(?:[/\s]|$)", re.I)
LINK_COLOR = ("#1c7ed6", "#74c0fc")


def domain(href: str) -> str:
    if href.lower().startswith("mailto:"):
        return unquote(href[7:].split("?")[0])
    try:
        host = urlparse(href if "://" in href else "http://" + href).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _norm(url: str) -> str:
    return url.rstrip(".,;:!?").lower()


def link_spans(body: str, links: list[dict] | None) -> list[tuple[int, int, str]]:
    """Partes del texto que son enlaces: [(inicio, fin, href)], sin superponerse y en orden.
    Incluye las direcciones web escritas en el texto y las palabras con enlace del correo original."""
    body = body or ""
    spans: list[tuple[int, int, str]] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    def add(a: int, b: int, href: str) -> None:
        spans.append((a, b, href))
        taken.append((a, b))

    for m in URL_RE.finditer(body):
        url = m.group(0).rstrip(".,;:!?")
        href = url if "://" in url else "https://" + url
        # Si el correo trae este mismo enlace, se usa tal cual (con su dirección completa)
        same = next((x["href"] for x in links or [] if _norm(x["href"]) == _norm(href)), href)
        add(m.start(), m.start() + len(url), same)
    for link in links or []:
        text = (link.get("text") or "").strip()
        if len(text) < 2:
            continue
        start = 0
        while True:
            i = body.find(text, start)
            if i < 0:
                break
            if free(i, i + len(text)):
                add(i, i + len(text), link["href"])
                break  # cada enlace del correo marca la primera vez que aparece su texto
            start = i + 1
    return sorted(spans)


def deceptive(link: dict) -> str:
    """Si el texto del enlace muestra un sitio y en realidad lleva a otro, devuelve el sitio que muestra."""
    href = link.get("href", "")
    if href.lower().startswith("mailto:"):
        return ""
    m = SHOWN_DOMAIN_RE.search((link.get("text") or "").strip())
    if not m:
        return ""
    shown, real = domain(m.group(1)), domain(href)
    if shown and real and shown != real and not real.endswith("." + shown) and not shown.endswith("." + real):
        return shown
    return ""


def menu_label(link: dict) -> str:
    text = (link.get("text") or "").strip()
    dom = domain(link.get("href", ""))
    if link.get("href", "").lower().startswith("mailto:"):
        return f"✉  {text or dom}"[:80] + (f"   ({dom})" if text and text != dom else "")
    if not text or domain(text) == dom:
        return f"🔗  {link['href'][:70]}"
    return f"🔗  {text[:50]}   →   {dom}"


def open_link(app, href: str, email: dict | None = None, text: str = "", parent=None) -> bool:
    """Abre un enlace. Pide confirmación si el correo parece estafa o el enlace engaña. Devuelve si se abrió."""
    parent = parent or app
    if href.lower().startswith("mailto:"):
        addr = unquote(href[7:].split("?")[0])
        query = parse_qs(urlparse(href).query)
        subject = (query.get("subject") or [""])[0]
        body = (query.get("body") or [""])[0]
        account = (email or {}).get("account_id") or next((a["id"] for a in app.service.db.accounts()), None)
        app.show("compose")
        app.views["compose"].prefill(account, addr, subject, body)
        return True
    dom = domain(href)
    shown = deceptive({"href": href, "text": text})
    risk = ((email or {}).get("risk") or {}).get("level")
    warn = []
    if shown:
        warn.append(f"El texto muestra «{shown}», pero el enlace lleva a «{dom}».")
    if risk:
        warn.append("Este correo tiene señales de " + ("posible estafa." if risk == "alto" else "ser dudoso."))
    if warn:
        msg = "\n".join(warn) + f"\n\nDirección real:\n{href[:300]}\n\nNo ingreses claves ni datos de tarjetas.\n¿Abrir de todas formas?"
        if not messagebox.askyesno("Abrir enlace", msg, icon="warning", parent=parent):
            return False
    webbrowser.open(href)
    return True
