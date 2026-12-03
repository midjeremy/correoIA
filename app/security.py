"""PIN para abrir CorreoIA.

Se guarda solo una huella del PIN (scrypt con sal aleatoria) en el .env cifrado; el PIN en
sí nunca se guarda. Tras varios intentos fallidos se imponen esperas crecientes.

Importante: el PIN protege el acceso a la app (que nadie la abra en tu PC), no cifra los
archivos de datos. Los secretos (contraseñas, API key) ya van cifrados en el .env.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import time

from . import secure_env as se

PIN_KEY = "APP_PIN_HASH"
PIN_RE = re.compile(r"^\d{4,8}$")
FREE_ATTEMPTS = 3          # intentos sin espera
MAX_WAIT_SECONDS = 300     # espera máxima entre intentos


class PinError(Exception):
    pass


def _hash(pin: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pin.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)


def validate_new_pin(pin: str, confirm: str) -> None:
    if not PIN_RE.match(pin or ""):
        raise PinError("El PIN debe tener entre 4 y 8 dígitos.")
    if pin != confirm:
        raise PinError("Los dos PIN no coinciden.")
    if len(set(pin)) == 1 or pin in "0123456789" or pin in "9876543210":
        raise PinError("Elige un PIN menos obvio (no todos iguales ni seguidos).")


class PinLock:
    def __init__(self, env: se.SecureEnv) -> None:
        self.env = env
        self.failures = 0
        self.locked_until = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.env.get(PIN_KEY))

    def set_pin(self, pin: str, confirm: str) -> None:
        validate_new_pin(pin, confirm)
        salt = os.urandom(16)
        self.env.set(PIN_KEY, salt.hex() + "$" + _hash(pin, salt).hex())

    def remove_pin(self) -> None:
        self.env.delete(PIN_KEY)

    def wait_seconds(self) -> int:
        return max(0, round(self.locked_until - time.monotonic()))

    def check(self, pin: str) -> bool:
        """True si el PIN es correcto. Lanza PinError si hay que esperar antes de reintentar."""
        wait = self.wait_seconds()
        if wait > 0:
            raise PinError(f"Demasiados intentos. Espera {wait} s.")
        stored = self.env.get(PIN_KEY)
        if not stored:
            return True
        try:
            salt_hex, hash_hex = stored.split("$", 1)
            ok = hmac.compare_digest(_hash(pin or "", bytes.fromhex(salt_hex)), bytes.fromhex(hash_hex))
        except ValueError:
            ok = False
        if ok:
            self.failures = 0
            return True
        self.failures += 1
        if self.failures >= FREE_ATTEMPTS:
            # 3 fallos: 30 s; luego se duplica (60, 120…) hasta 5 minutos
            self.locked_until = time.monotonic() + min(MAX_WAIT_SECONDS, 30 * 2 ** (self.failures - FREE_ATTEMPTS))
        return False


def reset_forgotten_pin(env: se.SecureEnv) -> None:
    """Restablecer un PIN olvidado: por seguridad borra también los secretos guardados
    (contraseñas de aplicación, sesiones de Outlook y API key), que habrá que volver a ingresar.
    Los correos, resúmenes y la configuración se conservan."""
    for name in list(env._values):  # noqa: SLF001 - módulo de la misma app
        env.delete(name)
