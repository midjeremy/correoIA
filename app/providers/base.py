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
