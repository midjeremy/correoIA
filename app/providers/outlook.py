"""Outlook / Hotmail / Microsoft 365 mediante Microsoft Graph + OAuth (MSAL).

Microsoft ya no permite usuario+contraseña por IMAP/SMTP en Outlook.com, así
que se usa inicio de sesión moderno: la app muestra un código, el usuario lo
introduce en https://microsoft.com/devicelogin y autoriza el acceso.

Requiere un "Client ID" de una app registrada en Azure (gratis). Ver README.
"""
from __future__ import annotations

import msal
import requests

import base64
from pathlib import Path

from .base import (MAX_BODY_CHARS, OUTLOOK_CATEGORY_PREFIX, ProviderError, append_pdf_texts, check_attachments,
                   extract_pdf_text, guess_mime, html_links, html_to_text, is_pdf, links_in_text, outlook_category,
                   parse_auth_results, parse_unsubscribe, split_addresses)

PDF_DOWNLOAD_MAX = 5 * 1024 * 1024  # al recibir, solo se leen PDFs de hasta 5 MB

AUTHORITY = "https://login.microsoftonline.com/common"  # cuentas personales y de trabajo
SCOPES = ["Mail.Read", "Mail.Send", "User.Read"]
WRITE_SCOPES = ["Mail.ReadWrite"]  # solo para acciones en la bandeja (categorías, archivar, marcar leído)
GRAPH = "https://graph.microsoft.com/v1.0"


class OutlookProvider:
    def __init__(self, address: str, client_id: str, token_cache: str | None, on_cache_change=None,
                 read_pdfs: bool = True) -> None:
        self.read_pdfs = read_pdfs
        if not client_id:
            raise ProviderError("Falta el Client ID de Azure para Outlook (pestaña Configuración).")
        self.address = address
        self.cache = msal.SerializableTokenCache()
        if token_cache:
            self.cache.deserialize(token_cache)
        self.on_cache_change = on_cache_change  # callback(str) para guardar el caché cifrado
        self.app = msal.PublicClientApplication(client_id, authority=AUTHORITY, token_cache=self.cache)

    def _persist(self) -> None:
        if self.cache.has_state_changed and self.on_cache_change:
            self.on_cache_change(self.cache.serialize())

    # ---------- autenticación ----------
    def start_device_login(self) -> dict:
        flow = self.app.initiate_device_flow(scopes=SCOPES + WRITE_SCOPES)
        if "user_code" not in flow:
            raise ProviderError(f"No se pudo iniciar el inicio de sesión: {flow.get('error_description', flow)}")
        return flow  # flow["user_code"], flow["verification_uri"], flow["message"]

    def finish_device_login(self, flow: dict) -> str:
        """Bloquea hasta que el usuario autorice. Devuelve el correo de la cuenta."""
        result = self.app.acquire_token_by_device_flow(flow)
        if "access_token" not in result:
            raise ProviderError(result.get("error_description", "Inicio de sesión cancelado o fallido."))
        self._persist()
        claims = result.get("id_token_claims") or {}
        return claims.get("preferred_username") or self.address

    def _token(self, scopes: list[str] | None = None) -> str:
        accounts = self.app.get_accounts(username=self.address) or self.app.get_accounts()
        if accounts:
            result = self.app.acquire_token_silent(scopes or SCOPES, account=accounts[0])
            if result and "access_token" in result:
                self._persist()
                return result["access_token"]
        if scopes == WRITE_SCOPES:
            raise ProviderError("Para modificar tu bandeja de Outlook hace falta el permiso Mail.ReadWrite: "
                                "elimina la cuenta en Configuración y vuelve a agregarla.")
        raise ProviderError("La sesión de Outlook expiró. Vuelve a iniciar sesión en Configuración.")

    def _request(self, method: str, path: str, headers: dict | None = None, scopes: list[str] | None = None,
                 **kw) -> requests.Response:
        headers = {"Authorization": f"Bearer {self._token(scopes)}", **(headers or {})}
        try:
            r = requests.request(method, GRAPH + path, headers=headers, timeout=30, **kw)
        except requests.RequestException as e:
            raise ProviderError(f"No se pudo conectar con Outlook: {e}") from e
        if r.status_code >= 400:
            try:
                detail = r.json().get("error", {}).get("message", r.text)
            except ValueError:
                detail = r.text
            raise ProviderError(f"Outlook respondió {r.status_code}: {detail}")
        return r

    def test(self) -> None:
        self._request("GET", "/me")

    # ---------- leer ----------
    def fetch(self, last_date: str | None, limit: int = 50) -> tuple[list[dict], str | None]:
        params = {
            "$top": str(min(limit, 100)),
            "$orderby": "receivedDateTime desc",
            "$select": ("id,subject,from,toRecipients,receivedDateTime,body,bodyPreview,hasAttachments,conversationId,"
                        "replyTo,internetMessageId,internetMessageHeaders"),
        }
        if last_date:
            params["$filter"] = f"receivedDateTime gt {last_date}"
        headers_extra = {"Prefer": 'outlook.body-content-type="text"'}
        try:
            r = self._request("GET", "/me/mailFolders/inbox/messages", params=params, headers=headers_extra)
        except ProviderError as e:
            if " 400" not in str(e):
                raise
            # Por si la cuenta no permite pedir las cabeceras en la lista: se reciben sin ellas
            params["$select"] = params["$select"].replace(",internetMessageHeaders", "")
            r = self._request("GET", "/me/mailFolders/inbox/messages", params=params, headers=headers_extra)
        items = r.json().get("value", [])
        out = []
        newest = last_date
        for m in items:
            received = m.get("receivedDateTime", "")  # UTC ISO, ej. 2026-12-01T10:00:00Z
            if not newest or received > newest:
                newest = received
            sender = (m.get("from") or {}).get("emailAddress", {})
            body = (m.get("body") or {}).get("content") or m.get("bodyPreview", "")
            links = None
            if (m.get("body") or {}).get("contentType") == "html":
                links = html_links(body)  # antes de pasar a texto, para no perder los enlaces en palabras
                body = html_to_text(body)
            atts = self._safe_list_attachments(m["id"]) if m.get("hasAttachments") else []
            text = body.strip()[:MAX_BODY_CHARS]
            if self.read_pdfs and atts:
                text = append_pdf_texts(text, self._pdf_texts(m["id"], atts))
            out.append({
                "uid": m["id"],
                "from": f'{sender.get("name", "")} <{sender.get("address", "")}>'.strip(),
                "to": ", ".join(t["emailAddress"]["address"] for t in m.get("toRecipients", [])),
                "subject": m.get("subject") or "(sin asunto)",
                "date": _utc_to_local(received),
                "body": text,
                "attachments": atts,
                "links": links if links else links_in_text(body),
                "thread_id": m.get("conversationId") or "",
                **_header_extras(m),
            })
        return out, newest

    # ---------- adjuntos ----------
    def _pdf_texts(self, mid: str, atts: list | None, limit: int = 2) -> list[tuple[str, str]]:
        out = []
        for a in [a for a in atts or [] if is_pdf(a) and 0 < a.get("size", 0) <= PDF_DOWNLOAD_MAX][:limit]:
            try:
                name, data = self.download_attachment(mid, a["id"])
            except ProviderError:
                continue
            text = extract_pdf_text(data)
            if text:
                out.append((a.get("name") or name, text))
        return out

    def message_details(self, uid: str, expected_validity: str | None = None, message_id: str = "") -> dict:
        """Datos extra de un correo recibido antes de la 1.5.0 (cabeceras, PDF)."""
        try:
            m = self._request("GET", f"/me/messages/{uid}", params={
                "$select": "id,conversationId,replyTo,internetMessageId,internetMessageHeaders,hasAttachments,body"}).json()
        except ProviderError as e:
            if "404" in str(e):
                raise ProviderError("No se encontró el correo en Outlook (¿se movió a otra carpeta o se borró?).") from e
            raise
        atts = self.list_attachments(uid) if m.get("hasAttachments") else []
        b = m.get("body") or {}
        links = html_links(b.get("content", "")) if b.get("contentType") == "html" else []
        return {"links": links or links_in_text(html_to_text(b.get("content", ""))), "attachments": atts,
                "pdf_texts": self._pdf_texts(uid, atts), "thread_id": m.get("conversationId") or "",
                **_header_extras(m)}

    def unsubscribe_info(self, uid: str, expected_validity: str | None = None, message_id: str = "") -> dict | None:
        return self.message_details(uid).get("list_unsubscribe")

    def _safe_list_attachments(self, mid: str):
        try:
            return self.list_attachments(mid)
        except ProviderError:
            return None  # se vuelve a intentar al abrir el correo

    def list_attachments(self, uid: str, expected_validity: str | None = None, message_id: str = "") -> list[dict]:
        try:
            r = self._request("GET", f"/me/messages/{uid}/attachments",
                              params={"$select": "id,name,size,contentType,isInline"})
        except ProviderError as e:
            if "404" in str(e):
                raise ProviderError("No se encontró el correo en Outlook (¿se movió a otra carpeta o se borró?).") from e
            raise
        out = []
        for a in r.json().get("value", []):
            if a.get("isInline") and str(a.get("contentType", "")).startswith("image/"):
                continue  # imágenes incrustadas en el texto (logos, firmas)
            out.append({"id": a["id"], "name": a.get("name") or "adjunto", "size": int(a.get("size") or 0),
                        "mime": a.get("contentType") or "",
                        "item": a.get("@odata.type", "").endswith("itemAttachment")})
        return out

    def download_attachment(self, uid: str, att_id: str, expected_validity: str | None = None,
                            message_id: str = "") -> tuple[str, bytes]:
        meta = self._request("GET", f"/me/messages/{uid}/attachments/{att_id}",
                             params={"$select": "id,name"}).json()
        if not meta.get("@odata.type", "").endswith("fileAttachment"):
            raise ProviderError("Este adjunto es un elemento de Outlook (un correo o evento): ábrelo en Outlook.")
        r = self._request("GET", f"/me/messages/{uid}/attachments/{att_id}/$value")
        return meta.get("name") or "adjunto", r.content

    # ---------- acciones en la bandeja ----------
    def apply_actions(self, items: list[dict], expected_validity: str | None = None) -> dict[str, str]:
        """Categorías de Outlook, marcar leído y archivar (mover a la carpeta Archivo). Nunca borra."""
        results: dict[str, str] = {}
        for it in items:
            mid = it["uid"]
            try:
                if it.get("label"):
                    r = self._request("GET", f"/me/messages/{mid}", params={"$select": "categories"}, scopes=WRITE_SCOPES)
                    cats = [c for c in r.json().get("categories", []) if not c.startswith(OUTLOOK_CATEGORY_PREFIX)]
                    self._request("PATCH", f"/me/messages/{mid}", json={"categories": [*cats, outlook_category(it["label"])]},
                                  scopes=WRITE_SCOPES)
                if it.get("read"):
                    self._request("PATCH", f"/me/messages/{mid}", json={"isRead": True}, scopes=WRITE_SCOPES)
                if it.get("archive"):
                    self._request("POST", f"/me/messages/{mid}/move", json={"destinationId": "archive"}, scopes=WRITE_SCOPES)
                results[mid] = ""
            except ProviderError as e:
                results[mid] = str(e)
                if "Mail.ReadWrite" in str(e):  # falta el permiso: no tiene sentido seguir
                    for rest in items:
                        results.setdefault(rest["uid"], str(e))
                    break
        return results

    # ---------- enviar ----------
    def send(self, to: str, subject: str, body: str, cc: str = "", html: bool = False,
             attachments: list | None = None, html_body: str | None = None) -> None:
        check_attachments(attachments or [], "outlook")

        def rcpts(value):
            return [{"emailAddress": {"address": a}} for a in split_addresses(value)]

        payload = {
            "message": {
                "subject": subject,
                "body": {"contentType": "HTML" if html or html_body else "Text",
                         "content": html_body if html_body and not html else body},
                "toRecipients": rcpts(to),
                "ccRecipients": rcpts(cc),
            },
            "saveToSentItems": True,
        }
        if attachments:
            payload["message"]["attachments"] = [{
                "@odata.type": "#microsoft.graph.fileAttachment",
                "name": Path(p).name,
                "contentType": "/".join(guess_mime(p)),
                "contentBytes": base64.b64encode(Path(p).read_bytes()).decode(),
            } for p in attachments]
        self._request("POST", "/me/sendMail", json=payload)


def _header_extras(m: dict) -> dict:
    headers = {}
    for h in m.get("internetMessageHeaders") or []:
        headers.setdefault(str(h.get("name", "")).lower(), str(h.get("value", "")))
    reply = (m.get("replyTo") or [{}])
    reply_addr = ((reply[0] if reply else {}).get("emailAddress") or {}).get("address", "")
    return {
        "message_id": m.get("internetMessageId") or headers.get("message-id", ""),
        "reply_to": reply_addr[:300],
        "in_reply_to": headers.get("in-reply-to", "")[:300],
        "references": " ".join(headers.get("references", "").split()[-10:])[:1500],
        "list_unsubscribe": parse_unsubscribe(headers.get("list-unsubscribe"), headers.get("list-unsubscribe-post")),
        "auth": parse_auth_results(headers.get("authentication-results", "")),
    }


def _utc_to_local(value: str) -> str:
    from datetime import datetime

    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone().replace(tzinfo=None, microsecond=0).isoformat()
    except ValueError:
        return value[:19]
