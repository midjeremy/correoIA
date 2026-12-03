"""Respaldo y restauración de CorreoIA.

Un respaldo es un archivo .correoia (zip) con:
  - manifest.json  versión del formato y de la app, fecha y si incluye secretos
  - data.json      cuentas, correos (sin el texto), resúmenes, reglas, tareas, ajustes…
  - cuerpos.jsonl  el texto de los correos
  - secretos.enc   (opcional) contraseñas de aplicación, sesiones de Outlook y API key,
                   cifradas con una contraseña de respaldo (scrypt + Fernet).

Los secretos del .env normal están cifrados con una clave atada a tu usuario de Windows, que en
otro PC no sirve; por eso en el respaldo se vuelven a cifrar con la contraseña que elijas.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import zipfile
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .version import __version__

FORMAT = 1
EXTENSION = ".correoia"


class BackupError(Exception):
    pass


def _key(password: str, salt: bytes) -> bytes:
    raw = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 15, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)
    return base64.urlsafe_b64encode(raw)


def validate_password(password: str, confirm: str) -> None:
    if len(password or "") < 8:
        raise BackupError("La contraseña del respaldo debe tener al menos 8 caracteres.")
    if password != confirm:
        raise BackupError("Las contraseñas no coinciden.")


def create(db, env, path: str | Path, password: str | None = None) -> dict:
    """Crea el respaldo. Con password incluye los secretos cifrados."""
    path = Path(path)
    with db._lock:  # noqa: SLF001 - foto consistente de la base
        data_text = db._dumps(db.data)  # noqa: SLF001
        bodies = "".join(db._body_line(k, b) for k, b in db.bodies.items())  # noqa: SLF001
        n_emails = len(db.data.get("emails", []))
        n_accounts = len(db.data.get("accounts", []))
    manifest = {"format": FORMAT, "app": "CorreoIA", "app_version": __version__,
                "created": datetime.now().replace(microsecond=0).isoformat(),
                "includes_secrets": bool(password), "emails": n_emails, "accounts": n_accounts}
    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr("data.json", data_text)
        z.writestr("cuerpos.jsonl", bodies)
        if password:
            secrets = {name: env.get(name) for name in list(env._values)}  # noqa: SLF001
            salt = os.urandom(16)
            token = Fernet(_key(password, salt)).encrypt(json.dumps(secrets).encode()).decode()
            z.writestr("secretos.enc", json.dumps({"kdf": "scrypt", "salt": salt.hex(), "token": token}))
    os.replace(tmp, path)
    return manifest


def read_manifest(path: str | Path) -> dict:
    try:
        with zipfile.ZipFile(path) as z:
            manifest = json.loads(z.read("manifest.json"))
            names = set(z.namelist())
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, OSError) as e:
        raise BackupError("El archivo no es un respaldo válido de CorreoIA.") from e
    if manifest.get("app") != "CorreoIA" or not {"data.json", "cuerpos.jsonl"} <= names:
        raise BackupError("El archivo no es un respaldo válido de CorreoIA.")
    if int(manifest.get("format", 0)) > FORMAT:
        raise BackupError("Este respaldo se hizo con una versión más nueva de CorreoIA. Actualiza la app primero.")
    return manifest


def load(path: str | Path, password: str | None = None) -> dict:
    """Lee y valida el respaldo. Devuelve {manifest, data_text, bodies_text, secrets|None}."""
    manifest = read_manifest(path)
    with zipfile.ZipFile(path) as z:
        data_text = z.read("data.json").decode("utf-8")
        bodies_text = z.read("cuerpos.jsonl").decode("utf-8")
        secrets = None
        if manifest.get("includes_secrets") and password is not None:
            enc = json.loads(z.read("secretos.enc"))
            try:
                secrets = json.loads(Fernet(_key(password, bytes.fromhex(enc["salt"]))).decrypt(enc["token"].encode()))
            except (InvalidToken, ValueError, KeyError) as e:
                raise BackupError("La contraseña del respaldo no es correcta.") from e
    try:
        data = json.loads(data_text)
        assert isinstance(data.get("emails", []), list) and isinstance(data.get("settings", {}), dict)
    except (json.JSONDecodeError, AssertionError) as e:
        raise BackupError("Los datos del respaldo están dañados.") from e
    return {"manifest": manifest, "data_text": data_text, "bodies_text": bodies_text, "secrets": secrets}


def restore(service, path: str | Path, password: str | None = None) -> dict:
    """Reemplaza los datos actuales por los del respaldo (antes guarda una copia del estado actual).
    Después hay que reiniciar la app. Devuelve {manifest, safety_copy}."""
    from .paths import data_dir

    content = load(path, password)  # valida todo antes de tocar nada
    folder = data_dir()
    safety = folder / f"antes-de-restaurar-{datetime.now():%Y%m%d-%H%M%S}{EXTENSION}"
    service.db.flush()
    create(service.db, service.env, safety)  # sin secretos: estos se conservan si el respaldo no trae
    service.shutdown(20)
    service.db.close()  # a partir de aquí nada vuelve a escribir la base en memoria
    for name, text in (("data.json", content["data_text"]), ("cuerpos.jsonl", content["bodies_text"])):
        tmp = folder / (name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, folder / name)
    if content["secrets"] is not None:
        for name in list(service.env._values):  # noqa: SLF001
            service.env.delete(name)
        for name, value in content["secrets"].items():
            if value is not None:
                service.env.set(name, value)
    return {"manifest": content["manifest"], "safety_copy": str(safety)}
