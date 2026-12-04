"""Gmail por IMAP (leer) y SMTP (enviar) con contraseña de aplicación.

La contraseña de aplicación se crea en https://myaccount.google.com/apppasswords
(requiere tener activada la verificación en 2 pasos). No es tu contraseña normal.
"""
from __future__ import annotations

import email
import imaplib
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from pathlib import Path

import re

from .base import (LABEL_NAMES, ProviderError, append_pdf_texts, attachment_content, check_attachments, decode_mime,
                   gmail_label, guess_mime, header_extras, iso_date, message_attachments, message_body, message_links,
                   message_pdf_texts, parse_unsubscribe, split_addresses)

IMAP_HOST, IMAP_PORT = "imap.gmail.com", 993
SMTP_HOST, SMTP_PORT = "smtp.gmail.com", 465


class GmailProvider:
    def __init__(self, address: str, app_password: str, display_name: str = "", read_pdfs: bool = True) -> None:
        self.read_pdfs = read_pdfs
        self.address = address
        self.password = (app_password or "").replace(" ", "")
        self.display_name = display_name

    # ---------- prueba ----------
    def test(self) -> None:
        with self._imap():
            pass
        ctx = ssl.create_default_context()
        try:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx, timeout=30) as s:
                s.login(self.address, self.password)
        except smtplib.SMTPAuthenticationError as e:
            raise ProviderError("Gmail rechazó el inicio de sesión SMTP. Revisa la contraseña de aplicación.") from e

    # ---------- leer ----------
    def _imap(self) -> imaplib.IMAP4_SSL:
        try:
            conn = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, ssl_context=ssl.create_default_context(), timeout=30)
            conn.login(self.address, self.password)
            return conn
        except imaplib.IMAP4.error as e:
            raise ProviderError(
                "Gmail rechazó el inicio de sesión. Usa una contraseña de aplicación "
                "(no tu contraseña normal) y verifica que IMAP esté habilitado."
            ) from e
        except OSError as e:
            raise ProviderError(f"No se pudo conectar con Gmail: {e}") from e

    def fetch(self, last_uid: int | None, limit: int = 50,
              uidvalidity: str | None = None) -> tuple[list[dict], int | None, str | None]:
        """Devuelve (correos nuevos, último UID visto, UIDVALIDITY de la bandeja)."""
        with self._imap() as conn:
            conn.select("INBOX", readonly=True)  # readonly: no marca como leídos
            # Si el servidor renumeró los mensajes (UIDVALIDITY distinto), los UID guardados ya no sirven
            current_validity = None
            typ, resp = conn.response("UIDVALIDITY")
            if resp and resp[0]:
                current_validity = resp[0].decode() if isinstance(resp[0], bytes) else str(resp[0])
            if uidvalidity and current_validity and uidvalidity != current_validity:
                last_uid = None
            criteria = f"UID {last_uid + 1}:*" if last_uid else "ALL"
            typ, data = conn.uid("search", None, criteria)
            if typ != "OK":
                raise ProviderError("No se pudo buscar en la bandeja de Gmail.")
            uids = [int(u) for u in data[0].split()]
            if last_uid:
                uids = [u for u in uids if u > last_uid]  # "N:*" siempre incluye el último
            uids = uids[-limit:]
            out = []
            for uid in uids:
                typ, msg_data = conn.uid("fetch", str(uid), "(X-GM-THRID BODY.PEEK[])")
                if typ != "OK" or not msg_data or not isinstance(msg_data[0], tuple):
                    continue
                msg = email.message_from_bytes(msg_data[0][1])
                m = re.search(rb"X-GM-THRID (\d+)", msg_data[0][0] or b"")
                body = message_body(msg)
                if self.read_pdfs:
                    body = append_pdf_texts(body, message_pdf_texts(msg))
                out.append({
                    "uid": str(uid),
                    "from": decode_mime(msg.get("From")),
                    "to": decode_mime(msg.get("To")),
                    "subject": decode_mime(msg.get("Subject")) or "(sin asunto)",
                    "date": iso_date(msg.get("Date")),
                    "body": body,
                    "attachments": message_attachments(msg),
                    "links": message_links(msg),
                    "thread_id": m.group(1).decode() if m else "",
                    **header_extras(msg),
                })
            new_last = max(uids) if uids else last_uid
            return out, new_last, current_validity

    # ---------- adjuntos ----------
    def _fetch_message(self, uid: str, expected_validity: str | None, message_id: str = ""):
        """Trae el correo completo. Si ya no está en Recibidos (archivado), lo busca en "Todos" por su Message-ID."""
        with self._imap() as conn:
            conn.select("INBOX", readonly=True)
            _, resp = conn.response("UIDVALIDITY")
            validity = (resp[0].decode() if isinstance(resp[0], bytes) else str(resp[0])) if resp and resp[0] else None
            if not (expected_validity and validity and validity != expected_validity):
                typ, data = conn.uid("fetch", str(uid), "(BODY.PEEK[])")
                if typ == "OK" and data and isinstance(data[0], tuple):
                    return email.message_from_bytes(data[0][1])
            all_mail = self._all_mail_folder(conn) if message_id else None
            if all_mail:
                conn.select(f'"{all_mail}"', readonly=True)
                typ, data = conn.uid("search", None, "HEADER", "Message-ID", f'"{message_id}"')
                found = data[0].split() if typ == "OK" and data and data[0] else []
                if found:
                    typ, data = conn.uid("fetch", found[-1].decode(), "(BODY.PEEK[])")
                    if typ == "OK" and data and isinstance(data[0], tuple):
                        return email.message_from_bytes(data[0][1])
        raise ProviderError("No se encontró el correo en Gmail (¿se borró o se movió?).")

    @staticmethod
    def _all_mail_folder(conn) -> str | None:
        """Nombre de la carpeta "Todos" de Gmail (cambia según el idioma de la cuenta)."""
        typ, data = conn.list()
        for line in (data or []) if typ == "OK" else []:
            text = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
            if "\\All" in text:
                name = text.rsplit(' "/" ', 1)[-1].strip()
                return name.strip('"')
        return None

    def list_attachments(self, uid: str, expected_validity: str | None = None, message_id: str = "") -> list[dict]:
        return message_attachments(self._fetch_message(uid, expected_validity, message_id))

    def download_attachment(self, uid: str, att_id: str, expected_validity: str | None = None,
                            message_id: str = "") -> tuple[str, bytes]:
        return attachment_content(self._fetch_message(uid, expected_validity, message_id), att_id)

    def message_details(self, uid: str, expected_validity: str | None = None, message_id: str = "") -> dict:
        """Datos extra de un correo recibido antes de la 1.5.0 (enlaces, cabeceras, PDF)."""
        msg = self._fetch_message(uid, expected_validity, message_id)
        return {"links": message_links(msg), "attachments": message_attachments(msg),
                "pdf_texts": message_pdf_texts(msg), **header_extras(msg)}

    def unsubscribe_info(self, uid: str, expected_validity: str | None = None, message_id: str = "") -> dict | None:
        msg = self._fetch_message(uid, expected_validity, message_id)
        return parse_unsubscribe(msg.get("List-Unsubscribe"), msg.get("List-Unsubscribe-Post"))

    # ---------- acciones en la bandeja ----------
    def apply_actions(self, items: list[dict], expected_validity: str | None) -> dict[str, str]:
        """items: [{uid, label (categoría o None), archive, read}]. Devuelve {uid: error} ("" si salió bien).

        Usa la extensión de Gmail X-GM-LABELS. Nunca borra correos: archivar solo quita la etiqueta
        Recibidos (el correo sigue en "Todos").
        """
        results: dict[str, str] = {}
        with self._imap() as conn:
            typ, _ = conn.select("INBOX")  # lectura y escritura
            if typ != "OK":
                raise ProviderError("No se pudo abrir la bandeja de Gmail.")
            _, resp = conn.response("UIDVALIDITY")
            validity = (resp[0].decode() if isinstance(resp[0], bytes) else str(resp[0])) if resp and resp[0] else None
            if expected_validity and validity and validity != expected_validity:
                # Los UID guardados ya no apuntan a los mismos correos: no tocar nada
                raise ProviderError("Gmail renumeró la bandeja. Pulsa «Revisar» y vuelve a intentarlo.")
            all_labels = " ".join(f'"{gmail_label(c)}"' for c in LABEL_NAMES)
            if any(it.get("label") for it in items):
                for c in LABEL_NAMES:
                    conn.create(f'"{gmail_label(c)}"')  # si ya existe, Gmail responde NO y no pasa nada
            for it in items:
                uid = str(it["uid"])
                try:
                    if it.get("label"):
                        self._store(conn, uid, "-X-GM-LABELS", f"({all_labels})")
                        self._store(conn, uid, "+X-GM-LABELS", f'("{gmail_label(it["label"])}")')
                    if it.get("read"):
                        self._store(conn, uid, "+FLAGS", "(\\Seen)")
                    if it.get("archive"):
                        self._store(conn, uid, "-X-GM-LABELS", "(\\Inbox)")
                    results[uid] = ""
                except (ProviderError, imaplib.IMAP4.error) as e:
                    results[uid] = str(e)
        return results

    @staticmethod
    def _store(conn, uid: str, item: str, value: str) -> None:
        typ, data = conn.uid("STORE", uid, item, value)
        if typ != "OK":
            raise ProviderError(f"Gmail rechazó la acción ({item}): {data}")

    # ---------- enviar ----------
    def send(self, to: str, subject: str, body: str, cc: str = "", html: bool = False,
             attachments: list | None = None, html_body: str | None = None) -> str:
        check_attachments(attachments or [], "gmail")
        msg = EmailMessage()
        msg["From"] = formataddr((self.display_name, self.address)) if self.display_name else self.address
        msg["To"] = ", ".join(split_addresses(to))
        if cc:
            msg["Cc"] = ", ".join(split_addresses(cc))
        msg["Subject"] = subject
        msg["Message-ID"] = make_msgid(domain=self.address.split("@")[-1])
        if html:
            msg.set_content("Este correo requiere un cliente compatible con HTML.")
            msg.add_alternative(body, subtype="html")
        elif html_body:  # firma con formato: texto simple + HTML
            msg.set_content(body)
            msg.add_alternative(html_body, subtype="html")
        else:
            msg.set_content(body)
        for path in attachments or []:
            main, sub = guess_mime(path)
            msg.add_attachment(Path(path).read_bytes(), maintype=main, subtype=sub, filename=Path(path).name)
        ctx = ssl.create_default_context()
        try:
            with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, context=ctx, timeout=30) as s:
                s.login(self.address, self.password)
                s.send_message(msg)
        except smtplib.SMTPAuthenticationError as e:
            raise ProviderError("Gmail rechazó el inicio de sesión SMTP. Revisa la contraseña de aplicación.") from e
        except (smtplib.SMTPException, OSError) as e:
            raise ProviderError(f"Error enviando con Gmail: {e}") from e
        return str(msg["Message-ID"])
