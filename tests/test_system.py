"""Seguridad del .env, instancia única, Gmail, actualizaciones y desinstalación."""
import hashlib
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import keyring
import pytest

from app import secure_env, single_instance, uninstaller, updater


# ---------------------------------------------------------------- .env cifrado
def test_env_is_encrypted_on_disk(data_dir):
    env = secure_env.SecureEnv()
    env.set("GMAIL_APP_PASSWORD__x", "contraseña-secreta")
    text = (data_dir / ".env").read_text(encoding="utf-8")
    assert "contraseña-secreta" not in text and "ENC:" in text
    assert secure_env.SecureEnv().get("GMAIL_APP_PASSWORD__x") == "contraseña-secreta"


def test_keyring_failure_does_not_destroy_existing_secrets(data_dir, monkeypatch):
    secure_env.SecureEnv().set("X", "secreto")
    secure_env.KEY_FALLBACK_FILE.unlink(missing_ok=True)

    def broken(*a):
        raise RuntimeError("keyring no disponible")

    monkeypatch.setattr(keyring, "get_password", broken)
    with pytest.raises(RuntimeError, match="Administrador de credenciales"):
        secure_env.SecureEnv()
    assert not secure_env.KEY_FALLBACK_FILE.exists()


# ---------------------------------------------------------------- instancia única
def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_second_instance_shows_the_first(monkeypatch):
    monkeypatch.setattr(single_instance, "PORT", _free_port())
    shown = []
    first = single_instance.acquire(lambda: shown.append(1))
    try:
        assert isinstance(first, single_instance.InstanceServer)
        assert single_instance.acquire(lambda: None) is None
        time.sleep(0.2)
        assert shown == [1]
    finally:
        first.close()


def test_foreign_program_on_port_does_not_block_app(monkeypatch):
    port = _free_port()
    monkeypatch.setattr(single_instance, "PORT", port)
    foreign = socket.socket()
    foreign.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    foreign.bind(("127.0.0.1", port))
    foreign.listen(1)

    def answer():
        c, _ = foreign.accept()
        c.recv(64)
        c.sendall(b"HTTP/1.1 400 Bad Request\r\n\r\n")
        c.close()

    threading.Thread(target=answer, daemon=True).start()
    try:
        assert single_instance.acquire(lambda: None) is not None
    finally:
        foreign.close()


# ---------------------------------------------------------------- Gmail: UIDVALIDITY
def test_gmail_resyncs_when_uidvalidity_changes():
    from app.providers import gmail

    class FakeIMAP:
        criteria = None

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def select(self, *a, **k):
            pass

        def response(self, name):
            return "UIDVALIDITY", [b"200"]

        def uid(self, cmd, *args):
            if cmd == "search":
                FakeIMAP.criteria = args[1]
                return "OK", [b"1 2 3"]
            return "OK", [(b"1", b"From: a@b.com\r\nSubject: hola\r\nDate: Tue, 01 Dec 2026 10:00:00 +0000\r\n\r\ncuerpo")]

    p = gmail.GmailProvider("a@gmail.com", "x")
    p._imap = lambda: FakeIMAP()
    emails, last, validity = p.fetch(500, 50, "100")
    assert FakeIMAP.criteria == "ALL" and validity == "200" and len(emails) == 3
    emails, last, validity = p.fetch(2, 50, "200")
    assert FakeIMAP.criteria == "UID 3:*" and len(emails) == 1


# ---------------------------------------------------------------- actualizaciones
def test_version_comparison():
    assert updater.is_newer("1.0.1", "1.0.0")
    assert updater.is_newer("v1.10.0", "1.9.9")
    assert not updater.is_newer("1.0.0", "1.0.0")
    assert not updater.is_newer("0.9.9", "1.0.0")


@pytest.fixture
def fake_github(monkeypatch):
    exe = b"MZ-version-nueva-" + os.urandom(2000)
    state = {"exe": exe, "sha": hashlib.sha256(exe).hexdigest(), "code": 200}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            base = f"http://127.0.0.1:{self.server.server_port}"
            if self.path == "/latest":
                if state["code"] != 200:
                    self.send_response(state["code"])
                    self.end_headers()
                    return
                body = json.dumps({"tag_name": "v9.9.9", "body": "- Novedad", "html_url": "https://x",
                                   "published_at": "2026-12-02T10:00:00Z",
                                   "assets": [{"name": "CorreoIA.exe", "size": len(state["exe"]), "browser_download_url": base + "/exe"},
                                              {"name": "CorreoIA.exe.sha256", "size": 80, "browser_download_url": base + "/sha"}]}).encode()
            elif self.path == "/exe":
                body = state["exe"]
            else:
                body = f'{state["sha"]}  CorreoIA.exe'.encode()
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(updater, "API_LATEST", f"http://127.0.0.1:{server.server_port}/latest")
    import requests

    # En las pruebas se permite http local (en la app real solo se acepta https)
    monkeypatch.setattr(updater, "_download",
                        lambda url, target, progress=None, expected_size=0: target.write_bytes(requests.get(url, timeout=10).content))
    yield state
    server.shutdown()


def test_update_download_verifies_sha256_and_selftest(data_dir, fake_github, monkeypatch):
    class Ok:
        returncode = 0

    monkeypatch.setattr(updater.subprocess, "run", lambda *a, **k: Ok())
    info = updater.check_latest()
    assert info["version"] == "9.9.9"
    assert updater.download_and_verify(info).read_bytes() == fake_github["exe"]

    fake_github["exe"] += b"ALTERADO"
    with pytest.raises(updater.UpdateError, match="no coincide"):
        updater.download_and_verify(updater.check_latest())

    fake_github["sha"] = hashlib.sha256(fake_github["exe"]).hexdigest()

    class Fail:
        returncode = 1

    monkeypatch.setattr(updater.subprocess, "run", lambda *a, **k: Fail())
    with pytest.raises(updater.UpdateError, match="autoprueba"):
        updater.download_and_verify(updater.check_latest())


def test_update_check_private_repo_message(fake_github):
    fake_github["code"] = 404
    with pytest.raises(updater.UpdateError, match="no es público"):
        updater.check_latest()


def test_install_keeps_previous_exe(tmp_path, monkeypatch):
    cur = tmp_path / "CorreoIA.exe"
    cur.write_bytes(b"viejo")
    new = tmp_path / "nuevo.exe"
    new.write_bytes(b"nuevo")
    monkeypatch.setattr(updater.sys, "executable", str(cur))
    assert updater.install(new) == (cur.resolve(), False)
    assert cur.read_bytes() == b"nuevo" and (tmp_path / "CorreoIA.old.exe").read_bytes() == b"viejo"


def test_install_uses_another_name_if_old_copy_is_locked(tmp_path, monkeypatch):
    """Caso real (1.3.0 → 1.3.1): CorreoIA.old.exe seguía bloqueado y Windows negó el acceso."""
    cur = tmp_path / "CorreoIA.exe"
    cur.write_bytes(b"viejo")
    locked = tmp_path / "CorreoIA.old.exe"
    locked.write_bytes(b"version-anterior-en-uso")
    new = tmp_path / "nuevo.exe"
    new.write_bytes(b"nuevo")
    monkeypatch.setattr(updater.sys, "executable", str(cur))
    real_unlink = Path.unlink

    def unlink(self, missing_ok=False):
        if self.name == "CorreoIA.old.exe":
            raise PermissionError(5, "Acceso denegado")
        return real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    exe, deferred = updater.install(new)
    assert not deferred and cur.read_bytes() == b"nuevo"
    assert locked.read_bytes() == b"version-anterior-en-uso"  # no se tocó
    assert [p.read_bytes() for p in tmp_path.glob("CorreoIA.old-*.exe")] == [b"viejo"]


def test_install_defers_when_windows_refuses_the_rename(tmp_path, monkeypatch):
    cur = tmp_path / "CorreoIA.exe"
    cur.write_bytes(b"viejo")
    new = tmp_path / "nuevo.exe"
    new.write_bytes(b"nuevo")
    monkeypatch.setattr(updater.sys, "executable", str(cur))
    monkeypatch.setattr(updater.time, "sleep", lambda s: None)
    real_replace = os.replace

    def replace(src, dst):
        if Path(src) == cur.resolve():
            raise PermissionError(5, "Acceso denegado")
        return real_replace(src, dst)

    monkeypatch.setattr(updater.os, "replace", replace)
    scheduled = []
    monkeypatch.setattr(updater, "_schedule_replace_after_exit", lambda n, c: scheduled.append((n, c)))
    exe, deferred = updater.install(new)
    assert deferred and scheduled == [(new, cur.resolve())]
    assert cur.read_bytes() == b"viejo"  # el programa actual sigue intacto hasta que se cierre


def test_cleanup_removes_all_old_copies(tmp_path, monkeypatch):
    cur = tmp_path / "CorreoIA.exe"
    cur.write_bytes(b"x")
    for name in ("CorreoIA.old.exe", "CorreoIA.old-123.exe"):
        (tmp_path / name).write_bytes(b"viejo")
    monkeypatch.setattr(updater.sys, "executable", str(cur))
    monkeypatch.setattr(updater, "can_self_update", lambda: True)
    monkeypatch.setattr(updater, "data_dir", lambda: tmp_path / "datos")
    updater.cleanup_after_update()
    assert sorted(p.name for p in tmp_path.glob("CorreoIA*.exe")) == ["CorreoIA.exe"]


def test_relaunch_uses_independent_environment(monkeypatch):
    """Sin esto, la versión nueva reutilizaba la carpeta temporal de la vieja (aviso de error en Windows)."""
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", r"C:\Temp\_MEI123")
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", r"C:\x\CorreoIA.exe")
    seen = {}

    class P:
        def __init__(self, cmd, **kw):
            seen.update(kw)

    monkeypatch.setattr(updater.subprocess, "Popen", P)
    updater.relaunch(Path("CorreoIA.exe"))
    env = seen["env"]
    assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert not any(k.startswith(("_PYI_", "_MEI")) for k in env)


def test_changelog_has_entry_for_current_version():
    import re

    from app.version import __version__

    text = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## \[{re.escape(__version__)}\]", text, re.M), "Falta la entrada de esta versión en CHANGELOG.md"


# ---------------------------------------------------------------- desinstalación
def test_uninstall_refuses_unexpected_folders(tmp_path):
    with pytest.raises(RuntimeError):
        uninstaller._safe_rmtree(tmp_path, {"CorreoIA", "data"})
    with pytest.raises(RuntimeError):
        uninstaller._safe_rmtree(tmp_path / ".ollama", {".ollama"}, must_be_in=tmp_path / "otra")


def test_uninstall_removes_data_and_stops_writing(service, data_dir):
    service.db.add_account("gmail", "a@gmail.com")
    service.env.set("ANTHROPIC_API_KEY", "sk-x")
    report = uninstaller.run(service, uninstaller.Options(include_ollama=False, delete_exe=False), lambda _t: None)
    assert not data_dir.exists()
    assert any("Datos de CorreoIA" in r for r in report["removed"])
    service.db.set_setting("theme", "light")
    service.env.set("X", "y")
    assert not data_dir.exists()


# ---------------------------------------------------------------- instalador de Windows
def test_installer_script_matches_app_identity():
    """El AppId del instalador y el de la app deben coincidir (actualizar versión y desinstalar)."""
    from app.version import INSTALLER_APP_ID, INSTALLER_UNINSTALL_KEY

    iss = (Path(__file__).resolve().parent.parent / "installer" / "CorreoIA.iss").read_text(encoding="utf-8")
    assert f"AppId={{{{{INSTALLER_APP_ID}}}" in iss
    assert INSTALLER_UNINSTALL_KEY.endswith(f"{{{INSTALLER_APP_ID}}}_is1")
    assert r"DefaultDirName={localappdata}\Programs\{#MyAppName}" in iss  # misma carpeta que el script manual
    assert "PrivilegesRequired=lowest" in iss  # sin permisos de administrador
    assert "UninstallSilent()" in iss  # en silencio (desde la app) no pregunta por los datos


def test_update_installer_registry_is_harmless_without_installer():
    assert updater.update_installer_registry("9.9.9") in (True, False)


def test_in_app_uninstall_uses_official_uninstaller_when_installed(service, data_dir, tmp_path, monkeypatch):
    exe = tmp_path / "Programs" / "CorreoIA" / "CorreoIA.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    (exe.parent / "unins000.exe").write_bytes(b"MZ")
    monkeypatch.setattr(uninstaller, "exe_path", lambda: exe)
    monkeypatch.setattr(uninstaller, "IS_WINDOWS", True)
    scheduled = []
    monkeypatch.setattr(uninstaller, "_schedule_after_exit", scheduled.append)
    monkeypatch.setattr(uninstaller, "_schedule_self_delete", lambda e: scheduled.append("borrado directo"))
    report = uninstaller.run(service, uninstaller.Options(delete_exe=True), lambda _t: None)
    assert len(scheduled) == 1 and "unins000.exe" in scheduled[0] and "/VERYSILENT" in scheduled[0]
    assert any("Agregar o quitar programas" in r for r in report["removed"])
