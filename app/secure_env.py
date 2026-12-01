""".env creado y administrado por la propia app.

Qué se considera sensible (y por eso va aquí y NO en data.json):
  - ANTHROPIC_API_KEY                 -> clave de la IA que resume/categoriza
  - GMAIL_APP_PASSWORD__<id_cuenta>   -> contraseña de aplicación de Gmail
  - OUTLOOK_TOKEN_CACHE__<id_cuenta>  -> tokens OAuth de Microsoft (dan acceso al buzón)
  - OUTLOOK_CLIENT_ID                 -> ID de la app de Azure (no es secreto, pero es config. privada)

Todos los valores se guardan CIFRADOS (Fernet / AES). La clave maestra de
cifrado se guarda en el Administrador de credenciales de Windows (keyring),
así que copiar el .env a otro PC no sirve de nada sin esa clave.
"""
from __future__ import annotations

import os
import threading

from cryptography.fernet import Fernet, InvalidToken

from .paths import APP_NAME, ENV_FILE, KEY_FALLBACK_FILE

_KEYRING_USER = "master_key"
_PREFIX = "ENC:"


def _load_master_key() -> tuple[bytes, bool]:
    """Devuelve (clave, usa_keyring). Crea la clave la primera vez."""
    try:
        import keyring

        key = keyring.get_password(APP_NAME, _KEYRING_USER)
        if key is None:
            # Si había una clave de respaldo en archivo, la migramos al keyring
            if KEY_FALLBACK_FILE.exists():
                key = KEY_FALLBACK_FILE.read_text().strip()
            else:
                key = Fernet.generate_key().decode()
            keyring.set_password(APP_NAME, _KEYRING_USER, key)
            if KEY_FALLBACK_FILE.exists():
                KEY_FALLBACK_FILE.unlink()
        return key.encode(), True
    except Exception as err:
        # Sin keyring disponible (raro en Windows): archivo de respaldo.
        if KEY_FALLBACK_FILE.exists():
            return KEY_FALLBACK_FILE.read_bytes().strip(), False
        if ENV_FILE.exists() and _PREFIX in ENV_FILE.read_text(encoding="utf-8", errors="ignore"):
            # Ya hay secretos cifrados con la clave del Administrador de credenciales: crear una clave
            # nueva los haría ilegibles para siempre. Mejor detenerse y avisar.
            raise RuntimeError(
                "No se pudo acceder al Administrador de credenciales de Windows para leer la clave de cifrado. "
                "Cierra sesión y vuelve a entrar, o reinicia el PC, y abre CorreoIA de nuevo."
            ) from err
        key = Fernet.generate_key()
        KEY_FALLBACK_FILE.write_bytes(key)
        try:
            os.chmod(KEY_FALLBACK_FILE, 0o600)
        except OSError:
            pass
        return key, False


class SecureEnv:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.closed = False  # True tras desinstalar
        key, self.uses_keyring = _load_master_key()
        self._fernet = Fernet(key)
        self._values: dict[str, str] = {}
        self._load()

    # ---------- archivo ----------
    def _load(self) -> None:
        if not ENV_FILE.exists():
            self._write()  # la app crea el .env la primera vez
            return
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            name, raw = line.split("=", 1)
            self._values[name.strip()] = raw.strip()

    def close(self) -> None:
        with self._lock:
            self.closed = True

    def _write(self) -> None:
        if self.closed:
            return
        lines = [
            "# Generado automáticamente por CorreoIA. NO editar a mano.",
            "# Los valores están cifrados; la clave está en el Administrador de credenciales.",
        ]
        lines += [f"{k}={v}" for k, v in sorted(self._values.items())]
        tmp = ENV_FILE.with_suffix(".tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, ENV_FILE)

    # ---------- API pública ----------
    def get(self, name: str, default: str | None = None) -> str | None:
        raw = self._values.get(name)
        if raw is None:
            return default
        if not raw.startswith(_PREFIX):
            return raw
        try:
            return self._fernet.decrypt(raw[len(_PREFIX):].encode()).decode()
        except InvalidToken:
            # La clave maestra cambió (otro PC/usuario): el valor ya no es legible.
            return default

    def set(self, name: str, value: str) -> None:
        with self._lock:
            token = self._fernet.encrypt(value.encode()).decode()
            self._values[name] = _PREFIX + token
            self._write()

    def delete(self, name: str) -> None:
        with self._lock:
            if self._values.pop(name, None) is not None:
                self._write()

    def has(self, name: str) -> bool:
        return self.get(name) is not None


# Nombres de variables centralizados
ANTHROPIC_KEY = "ANTHROPIC_API_KEY"
OUTLOOK_CLIENT_ID = "OUTLOOK_CLIENT_ID"


def gmail_password_key(account_id: str) -> str:
    return f"GMAIL_APP_PASSWORD__{account_id}"


def outlook_cache_key(account_id: str) -> str:
    return f"OUTLOOK_TOKEN_CACHE__{account_id}"
