"""Detector de estafas (phishing) sin IA.

Revisa señales típicas: remitentes que se hacen pasar por bancos o tiendas, enlaces cuyo texto
muestra una dirección y llevan a otra, enlaces acortados o a direcciones IP, adjuntos ejecutables,
fallos de autenticación del remitente (SPF/DKIM/DMARC) y frases de presión ("tu cuenta será
suspendida", "confirma tus datos"). La IA, si está activada, suma su propia opinión.

Nunca bloquea ni borra nada: solo marca el correo y explica por qué.
"""
from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

from .ai import sender_address
from .providers.base import is_dangerous

LEVELS = ("", "medio", "alto")

# marca -> (palabras que la nombran, dominios oficiales)
BRANDS = {
    "PayPal": (("paypal",), ("paypal.com", "paypal.cl", "paypal.es")),
    "Netflix": (("netflix",), ("netflix.com",)),
    "Amazon": (("amazon",), ("amazon.com", "amazon.es", "amazon.com.mx", "amazon.co.uk", "amazonses.com", "amazon.cl")),
    "Apple": (("apple", "icloud", "itunes"), ("apple.com", "icloud.com", "itunes.com")),
    "Microsoft": (("microsoft", "office 365", "outlook", "onedrive"), ("microsoft.com", "outlook.com", "office.com",
                                                                      "live.com", "microsoftonline.com", "office365.com")),
    "Google": (("google", "gmail"), ("google.com", "accounts.google.com", "youtube.com")),
    "Facebook/Meta": (("facebook", "instagram", "whatsapp", "meta"), ("facebook.com", "facebookmail.com",
                                                                      "instagram.com", "whatsapp.com", "meta.com")),
    "Mercado Libre": (("mercado libre", "mercadolibre", "mercado pago", "mercadopago"),
                      ("mercadolibre.com", "mercadolibre.cl", "mercadolibre.com.mx", "mercadolibre.com.ar",
                       "mercadopago.com", "mercadopago.cl", "mercadopago.com.mx", "mercadopago.com.ar")),
    "BancoEstado": (("bancoestado", "banco estado"), ("bancoestado.cl",)),
    "Banco de Chile": (("banco de chile", "bancochile"), ("bancochile.cl", "bancoedwards.cl")),
    "Santander": (("santander",), ("santander.cl", "santander.com", "santander.es", "santander.com.mx")),
    "BCI": (("bci",), ("bci.cl",)),
    "Itaú": (("itau", "itaú"), ("itau.cl", "itau.com", "itau.com.br")),
    "Scotiabank": (("scotiabank",), ("scotiabank.cl", "scotiabank.com")),
    "Falabella": (("falabella", "cmr"), ("falabella.com", "falabella.cl", "bancofalabella.cl", "cmrfalabella.cl")),
    "SII": (("servicio de impuestos internos",), ("sii.cl",)),
    "Correos de Chile": (("correos de chile", "correoschile"), ("correos.cl",)),
    "Chilexpress": (("chilexpress",), ("chilexpress.cl",)),
    "DHL": (("dhl",), ("dhl.com", "dhl.cl", "dhl.de")),
    "FedEx": (("fedex",), ("fedex.com",)),
    "Entel": (("entel",), ("entel.cl",)),
    "Movistar": (("movistar",), ("movistar.cl", "movistar.com", "telefonica.com")),
}

SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "cutt.ly", "rebrand.ly", "shorturl.at",
              "rb.gy", "tiny.cc", "bitly.com", "s.id", "t.ly"}
FREE_MAIL = {"gmail.com", "hotmail.com", "outlook.com", "live.com", "yahoo.com", "yahoo.es", "icloud.com",
             "protonmail.com", "proton.me", "gmx.com", "aol.com"}

PRESSURE = [
    "verifica tu cuenta", "verificar su cuenta", "verifique su cuenta", "confirma tus datos", "confirme sus datos",
    "actualiza tus datos", "actualice sus datos", "cuenta suspendida", "cuenta será suspendida", "cuenta bloqueada",
    "será bloqueada", "será eliminada", "acceso restringido", "actividad inusual", "actividad sospechosa",
    "inicia sesión para", "ingrese su clave", "ingresa tu clave", "tarjeta de coordenadas", "clave dinámica",
    "en las próximas 24 horas", "dentro de 24 horas", "inmediatamente", "has ganado", "ha ganado", "premio",
    "reembolso pendiente", "pago rechazado", "paquete retenido", "pague el envío", "pagar aranceles",
    "verify your account", "account suspended", "unusual activity", "confirm your identity", "you have won",
]


def _domain(address_or_url: str) -> str:
    text = (address_or_url or "").strip().lower()
    if "@" in text and "://" not in text:
        return text.rsplit("@", 1)[-1].strip(">")
    try:
        host = urlparse(text if "://" in text else "http://" + text).hostname or ""
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _matches(domain: str, official: tuple[str, ...]) -> bool:
    return any(domain == d or domain.endswith("." + d) for d in official)


def _display_name(from_field: str) -> str:
    m = re.match(r'\s*"?([^"<]*)"?\s*<', from_field or "")
    return (m.group(1) if m else "").strip().lower()


def _word_in(word: str, text: str) -> bool:
    return re.search(rf"(?<![\w]){re.escape(word)}(?![\w])", text) is not None


def analyze(email: dict, trusted: set[str] | None = None) -> dict:
    """{level: "" | "medio" | "alto", score, reasons: [...]}"""
    sender = sender_address(email.get("from", ""))
    domain = _domain(sender)
    if trusted and (sender in trusted or domain in trusted):
        return {"level": "", "score": 0, "reasons": []}
    score, reasons = 0, []

    def add(points: int, reason: str) -> None:
        nonlocal score
        score += points
        if reason not in reasons:
            reasons.append(reason)

    name = _display_name(email.get("from", ""))
    subject = (email.get("subject") or "").lower()
    body = (email.get("body") or "")[:6000].lower()

    # 1. Se hace pasar por una marca conocida
    for brand, (words, official) in BRANDS.items():
        if any(_word_in(w, name) for w in words) and domain and not _matches(domain, official):
            add(4, f"Dice ser de {brand}, pero lo envía {domain or 'una dirección desconocida'}")
            break
        if any(_word_in(w, subject) for w in words) and domain in FREE_MAIL:
            add(2, f"Habla de {brand} y lo envía una cuenta gratuita ({domain})")
            break

    # 2. Autenticación del remitente
    auth = email.get("auth") or {}
    if auth.get("dmarc") == "fail":
        add(3, "El remitente no superó la verificación DMARC (podría ser falsificado)")
    if auth.get("spf") in ("fail", "softfail") and auth.get("dkim") not in ("pass",):
        add(2, "El servidor que lo envió no está autorizado por el dominio del remitente (SPF)")

    # 3. Responder-a distinto del remitente
    reply_dom = _domain(sender_address(email.get("reply_to", "")))
    if reply_dom and domain and reply_dom != domain and reply_dom in FREE_MAIL and domain not in FREE_MAIL:
        add(2, f"Las respuestas irían a otra dirección ({reply_dom})")

    # 4. Enlaces
    links = email.get("links") or []
    for link in links:
        if not link.get("href", "").lower().startswith(("http://", "https://")):
            continue  # mailto: no lleva a ningún sitio
        href_dom = _domain(link.get("href", ""))
        text = (link.get("text") or "").strip().lower()
        if not href_dom:
            continue
        shown = re.search(r"(?:https?://)?((?:[\w-]+\.)+[a-z]{2,})(?:/|\s|$)", text)
        if shown:
            shown_dom = _domain(shown.group(1))
            if shown_dom and shown_dom != href_dom and not href_dom.endswith("." + shown_dom) \
                    and not shown_dom.endswith("." + href_dom):
                add(4, f"Un enlace muestra «{shown_dom}» pero lleva a «{href_dom}»")
        try:
            ipaddress.ip_address(href_dom)
            add(3, "Tiene enlaces a una dirección IP en lugar de un sitio con nombre")
        except ValueError:
            pass
        if href_dom.startswith("xn--") or ".xn--" in href_dom:
            add(3, f"Un enlace usa letras de otro alfabeto que imitan a las normales ({href_dom})")
        if href_dom in SHORTENERS:
            add(1, f"Usa enlaces acortados ({href_dom}) que ocultan el destino real")

    # 5. Adjuntos peligrosos
    for att in email.get("attachments") or []:
        att_name = att.get("name", "")
        if is_dangerous(att_name):
            parts = att_name.lower().split(".")
            if len(parts) > 2 and parts[-2] in ("pdf", "doc", "docx", "xls", "xlsx", "jpg", "png", "txt", "zip"):
                add(5, f"Adjunto disfrazado: «{att_name}» parece un documento pero es un programa")
            else:
                add(3, f"Trae un archivo que puede ejecutar programas («{att_name}»)")

    # 6. Frases de presión (cuentan solo si hay enlaces o adjuntos: es lo que usa la estafa)
    hits = [p for p in PRESSURE if p in subject or p in body]
    if hits and (links or email.get("attachments")):
        add(min(3, len(hits)), f"Usa frases de presión típicas de estafas («{hits[0]}»)")

    level = "alto" if score >= 6 else "medio" if score >= 3 else ""
    return {"level": level, "score": score, "reasons": reasons[:5]}


def combine(heuristic: dict, ai_risk: str = "", ai_reason: str = "") -> dict:
    """Une el resultado sin IA con la opinión de la IA (gana el nivel más alto)."""
    ai_risk = ai_risk if ai_risk in LEVELS else ""
    if ai_risk == "medio" and not heuristic.get("score"):
        # Sin ninguna señal concreta, una duda "media" de la IA da demasiados avisos falsos
        # (p. ej. correos que te envías a ti mismo). Un riesgo "alto" de la IA sí se muestra.
        ai_risk = ""
    level = max(heuristic.get("level", ""), ai_risk, key=LEVELS.index)
    reasons = list(heuristic.get("reasons", []))
    if ai_risk and ai_reason:
        reasons.append("IA: " + ai_reason.strip()[:200])
    return {"level": level, "reasons": reasons[:6]}
