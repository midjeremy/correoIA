"""Outlook / Hotmail / Microsoft 365 mediante Microsoft Graph + OAuth (MSAL).

Microsoft ya no permite usuario+contraseña por IMAP/SMTP en Outlook.com, así
que se usa inicio de sesión moderno: la app muestra un código, el usuario lo
introduce en https://microsoft.com/devicelogin y autoriza el acceso.

Requiere un "Client ID" de una app registrada en Azure (gratis). Ver README.
"""
from __future__ import annotations

import msal
import requests

from .base import MAX_BODY_CHARS, ProviderError, html_to_text, split_addresses

AUTHORITY = "https://login.microsoftonline.com/common"  # cuentas personales y de trabajo
SCOPES = ["Mail.Read", "Mail.Send", "User.Read"]
GRAPH = "https://graph.microsoft.com/v1.0"


class OutlookProvider:
    def __init__(self, address: str, client_id: str, token_cache: str | None, on_cache_change=None) -> None:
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
        flow = self.app.initiate_device_flow(scopes=SCOPES)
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

    def _token(self) -> str:
        accounts = self.app.get_accounts(username=self.address) or self.app.get_accounts()
        if accounts:
            result = self.app.acquire_token_silent(SCOPES, account=accounts[0])
            if result and "access_token" in result:
                self._persist()
                return result["access_token"]
        raise ProviderError("La sesión de Outlook expiró. Vuelve a iniciar sesión en Configuración.")

    def _request(self, method: str, path: str, headers: dict | None = None, **kw) -> requests.Response:
        headers = {"Authorization": f"Bearer {self._token()}", **(headers or {})}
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
            "$select": "id,subject,from,toRecipients,receivedDateTime,body,bodyPreview",
        }
        if last_date:
            params["$filter"] = f"receivedDateTime gt {last_date}"
        headers_extra = {"Prefer": 'outlook.body-content-type="text"'}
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
            if (m.get("body") or {}).get("contentType") == "html":
                body = html_to_text(body)
            out.append({
                "uid": m["id"],
                "from": f'{sender.get("name", "")} <{sender.get("address", "")}>'.strip(),
                "to": ", ".join(t["emailAddress"]["address"] for t in m.get("toRecipients", [])),
                "subject": m.get("subject") or "(sin asunto)",
                "date": _utc_to_local(received),
                "body": body.strip()[:MAX_BODY_CHARS],
            })
        return out, newest

    # ---------- enviar ----------
    def send(self, to: str, subject: str, body: str, cc: str = "", html: bool = False) -> None:
        def rcpts(value):
            return [{"emailAddress": {"address": a}} for a in split_addresses(value)]

        payload = {
            "message": {
                "subject": subject,
                "body": {"contentType": "HTML" if html else "Text", "content": body},
                "toRecipients": rcpts(to),
                "ccRecipients": rcpts(cc),
            },
            "saveToSentItems": True,
        }
        self._request("POST", "/me/sendMail", json=payload)


def _utc_to_local(value: str) -> str:
    from datetime import datetime

    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone().replace(tzinfo=None, microsecond=0).isoformat()
    except ValueError:
        return value[:19]
