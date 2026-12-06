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


# ---------------------------------------------------------------- adjuntos
ATTACH_LIMITS_MB = {"gmail": 25, "outlook": 3}  # Outlook: límite del envío directo por Microsoft Graph


def check_attachments(paths: list, provider_type: str) -> int:
    """Valida que existan y que no superen el límite del proveedor. Devuelve el tamaño total en bytes."""
    from pathlib import Path

    total = 0
    for p in paths or []:
        p = Path(p)
        if not p.is_file():
            raise ProviderError(f"No se encuentra el archivo adjunto: {p}")
        total += p.stat().st_size
    limit = ATTACH_LIMITS_MB.get(provider_type, 3)
    if total > limit * 1024 * 1024:
        raise ProviderError(f"Los adjuntos suman {total / 1024 / 1024:.1f} MB y el límite de "
                            f"{'Gmail' if provider_type == 'gmail' else 'Outlook'} en CorreoIA es {limit} MB.")
    return total


def guess_mime(path) -> tuple[str, str]:
    import mimetypes

    ctype, encoding = mimetypes.guess_type(str(path))
    if not ctype or encoding:
        ctype = "application/octet-stream"
    main, sub = ctype.split("/", 1)
    return main, sub


# ---------------------------------------------------------------- adjuntos recibidos
# Extensiones que pueden ejecutar código al abrirlas: solo se permiten guardar, con aviso
DANGEROUS_EXTENSIONS = {
    ".exe", ".com", ".scr", ".pif", ".bat", ".cmd", ".msi", ".msp", ".ps1", ".psm1", ".vbs", ".vbe", ".js",
    ".jse", ".wsf", ".wsh", ".hta", ".jar", ".lnk", ".reg", ".cpl", ".dll", ".iso", ".img", ".vhd", ".vhdx",
    ".appx", ".msix", ".chm", ".scf", ".url", ".docm", ".xlsm", ".pptm",
}


def is_dangerous(name: str) -> bool:
    from pathlib import Path

    return Path(name or "").suffix.lower() in DANGEROUS_EXTENSIONS


def safe_filename(name: str, fallback: str = "adjunto") -> str:
    """Nombre de archivo válido en Windows y sin rutas (evita escribir fuera de la carpeta elegida)."""
    name = (name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    if not name:
        name = fallback
    stem = name.split(".")[0].upper()
    if stem in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        name = "_" + name
    return name[:150]


def _attachment_parts(msg: Message) -> list[tuple[str, Message]]:
    """[(id, parte)] de los adjuntos. El id es la posición de la parte en el mensaje (estable)."""
    out = []
    for i, part in enumerate(msg.walk()):
        if part.get_content_maintype() == "multipart":
            continue
        disp = str(part.get("Content-Disposition", "")).lower()
        filename = part.get_filename()
        if "attachment" in disp:
            out.append((str(i), part))
        elif filename:
            # Imágenes incrustadas en el texto (logos, firmas) no se listan como adjuntos
            if part.get_content_maintype() == "image" and part.get("Content-ID") and "inline" in disp:
                continue
            if part.get_content_type() in ("text/plain", "text/html") and not disp:
                continue
            out.append((str(i), part))
    return out


def message_attachments(msg: Message) -> list[dict]:
    """Datos de los adjuntos (sin el contenido) para mostrarlos en la bandeja."""
    out = []
    for att_id, part in _attachment_parts(msg):
        payload = part.get_payload(decode=True) or b""
        out.append({"id": att_id, "name": decode_mime(part.get_filename()) or f"adjunto-{att_id}",
                    "size": len(payload), "mime": part.get_content_type()})
    return out


def attachment_content(msg: Message, att_id: str) -> tuple[str, bytes]:
    for pid, part in _attachment_parts(msg):
        if pid == str(att_id):
            return decode_mime(part.get_filename()) or f"adjunto-{pid}", part.get_payload(decode=True) or b""
    raise ProviderError("El adjunto ya no está en el correo.")


def gmail_label(category: str) -> str:
    return GMAIL_LABEL_PREFIX + LABEL_NAMES[category]


def outlook_category(category: str) -> str:
    return OUTLOOK_CATEGORY_PREFIX + LABEL_NAMES[category]


def html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", raw)
    # Etiquetas dentro de una línea (enlaces, negritas…) no separan palabras: «<a>Ana</a>.» -> «Ana.»
    raw = re.sub(r"(?i)</?(?:a|span|b|strong|i|em|u|font|small|big|sub|sup|mark|abbr)\b[^>]*>", "", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(raw)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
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


# ---------------------------------------------------------------- datos extra del correo (1.5.0)
PDF_MAX_BYTES = 10 * 1024 * 1024   # PDFs más grandes no se leen
PDF_MAX_CHARS = 3000               # texto de PDF que se guarda por correo
PDF_MARKER = "\n\n[Texto del PDF adjunto «{name}»]\n"
PDF_MARKER_PREFIX = "\n\n[Texto del PDF adjunto «"


def extract_pdf_text(data: bytes, max_chars: int = PDF_MAX_CHARS) -> str:
    """Texto de un PDF (vacío si está escaneado, cifrado, dañado o falta la librería)."""
    if not data or len(data) > PDF_MAX_BYTES:
        return ""
    try:
        import io
        import logging

        from pypdf import PdfReader

        logging.getLogger("pypdf").setLevel(logging.ERROR)
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:  # noqa: BLE001
                return ""
        out = []
        total = 0
        for page in reader.pages[:10]:
            text = page.extract_text() or ""
            out.append(text)
            total += len(text)
            if total >= max_chars:
                break
    except Exception:  # noqa: BLE001 - un PDF raro nunca debe impedir recibir el correo
        return ""
    text = re.sub(r"[ \t\r\f\v]+", " ", "\n".join(out))
    text = re.sub(r"\n\s*\n+", "\n", text).strip()
    return text[:max_chars]


def is_pdf(att: dict) -> bool:
    return (att.get("mime") == "application/pdf" or str(att.get("name", "")).lower().endswith(".pdf")) \
        and not att.get("item")


def append_pdf_texts(body: str, pdfs: list[tuple[str, str]], max_chars: int = PDF_MAX_CHARS) -> str:
    """Agrega al cuerpo el texto de los PDF adjuntos [(nombre, texto)], sin repetir uno ya agregado."""
    left = max_chars
    for name, text in pdfs:
        if not text or left <= 200 or (PDF_MARKER_PREFIX + name + "»]") in body:
            continue
        chunk = text[:left]
        body += PDF_MARKER.format(name=name) + chunk
        left -= len(chunk)
    return body


def split_pdf_text(body: str) -> tuple[str, str]:
    """(texto del correo, texto de los PDF adjuntos)."""
    i = (body or "").find(PDF_MARKER_PREFIX)
    return (body, "") if i < 0 else (body[:i], body[i:])


def message_pdf_texts(msg: Message, limit: int = 2) -> list[tuple[str, str]]:
    out = []
    for _att_id, part in _attachment_parts(msg):
        name = decode_mime(part.get_filename()) or "adjunto.pdf"
        if part.get_content_type() != "application/pdf" and not name.lower().endswith(".pdf"):
            continue
        text = extract_pdf_text(part.get_payload(decode=True) or b"")
        if text:
            out.append((name, text))
        if len(out) >= limit:
            break
    return out


def message_links(msg: Message, limit: int = 30) -> list[dict]:
    """Enlaces del correo [{href, text}] (del HTML si hay, si no del texto plano)."""
    out, seen = [], set()
    parts = msg.walk() if msg.is_multipart() else [msg]
    htmls, plains = [], []
    for part in parts:
        if part.get_content_maintype() == "multipart" or "attachment" in str(part.get("Content-Disposition", "")).lower():
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/html", "text/plain"):
            continue
        payload = part.get_payload(decode=True) or b""
        try:
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except LookupError:
            text = payload.decode("utf-8", errors="replace")
        (htmls if ctype == "text/html" else plains).append(text)
    for raw in htmls:
        for link in html_links(raw, limit):
            if (link["href"], link["text"]) not in seen:
                seen.add((link["href"], link["text"]))
                out.append(link)
            if len(out) >= limit:
                return out
    if not htmls:
        out.extend(links_in_text("\n".join(plains), limit))
    return out[:limit]


def html_links(raw: str, limit: int = 30) -> list[dict]:
    """Enlaces <a href> de un HTML [{href, text}]: web (http/https) y de correo (mailto)."""
    out = []
    for m in re.finditer(r'(?is)<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>', raw or ""):
        href = html.unescape(m.group(1)).strip()
        text = html_to_text(m.group(2))[:120]
        if href.lower().startswith(("http://", "https://", "mailto:")):
            out.append({"href": href[:500], "text": text})
        if len(out) >= limit:
            break
    return out


def links_in_text(text: str, limit: int = 30) -> list[dict]:
    out, seen = [], set()
    for m in re.finditer(r"https?://[^\s<>\"')\]]+", text or ""):
        href = m.group(0).rstrip(".,;:")
        if href not in seen:
            seen.add(href)
            out.append({"href": href[:500], "text": ""})
        if len(out) >= limit:
            break
    return out


def parse_unsubscribe(value: str | None, post: str | None = None) -> dict | None:
    """Cabecera List-Unsubscribe -> {url, mailto, one_click} (None si no hay)."""
    if not value:
        return None
    items = re.findall(r"<([^>]+)>", value) or [v.strip() for v in value.split(",")]
    url = next((i.strip() for i in items if i.strip().lower().startswith("https://")), "")
    url = url or next((i.strip() for i in items if i.strip().lower().startswith("http://")), "")
    mailto = next((i.strip() for i in items if i.strip().lower().startswith("mailto:")), "")
    if not url and not mailto:
        return None
    return {"url": url[:800], "mailto": mailto[:500],
            "one_click": bool(url.lower().startswith("https://") and post and "one-click" in post.lower())}


def parse_auth_results(value: str | None) -> dict:
    """Authentication-Results -> {spf, dkim, dmarc} ("pass", "fail", "softfail"…, o "")."""
    out = {"spf": "", "dkim": "", "dmarc": ""}
    for k in out:
        m = re.search(rf"\b{k}=(\w+)", value or "", re.I)
        if m:
            out[k] = m.group(1).lower()
    return out


_REPLY_PREFIX = re.compile(r"^\s*((re|rv|fw|fwd|reenv|reenviado|aw|sv|tr|res)\s*(\[\d+\])?\s*:\s*)+", re.I)


def normalize_subject(subject: str) -> str:
    """'RE: Fwd: Reunión del lunes' -> 'reunión del lunes' (para agrupar conversaciones)."""
    s = _REPLY_PREFIX.sub("", subject or "")
    return re.sub(r"\s+", " ", s).strip().lower()


def has_reply_prefix(subject: str) -> bool:
    return bool(_REPLY_PREFIX.match(subject or ""))


def header_extras(msg: Message) -> dict:
    """Datos de las cabeceras que usan las funciones de conversación, estafas y suscripciones."""
    auth = msg.get_all("Authentication-Results") or []
    return {
        "message_id": (msg.get("Message-ID") or "").strip(),
        "reply_to": decode_mime(msg.get("Reply-To"))[:300],
        "in_reply_to": (msg.get("In-Reply-To") or "").strip()[:300],
        "references": " ".join((msg.get("References") or "").split()[-10:])[:1500],
        "list_unsubscribe": parse_unsubscribe(msg.get("List-Unsubscribe"), msg.get("List-Unsubscribe-Post")),
        "auth": parse_auth_results(" ".join(str(a) for a in auth[:1])),
    }
