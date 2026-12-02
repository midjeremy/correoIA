"""Configuración común de las pruebas.

Las pruebas NUNCA tocan los datos reales del usuario:
  - la carpeta de datos es temporal (CORREOIA_DATA_DIR),
  - el almacén de claves es uno en memoria (no el Administrador de credenciales),
  - las APIs (Anthropic, GitHub, Ollama) se simulan con servidores locales.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Antes de importar la app: carpeta de datos temporal y sin proxy para 127.0.0.1
_SESSION_DIR = tempfile.mkdtemp(prefix="correoia-tests-")
os.environ["CORREOIA_DATA_DIR"] = _SESSION_DIR
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import keyring  # noqa: E402
import pytest  # noqa: E402
from keyring.backend import KeyringBackend  # noqa: E402


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self):
        super().__init__()
        self.store = {}

    def set_password(self, service, username, password):
        self.store[(service, username)] = password

    def get_password(self, service, username):
        return self.store.get((service, username))

    def delete_password(self, service, username):
        self.store.pop((service, username), None)


keyring.set_keyring(MemoryKeyring())


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Carpeta de datos aislada para cada prueba."""
    from app import paths, secure_env, updater, uninstaller

    d = tmp_path / "CorreoIA"
    d.mkdir()
    monkeypatch.setenv("CORREOIA_DATA_DIR", str(d))
    monkeypatch.setattr(secure_env, "ENV_FILE", d / ".env")
    monkeypatch.setattr(secure_env, "KEY_FALLBACK_FILE", d / ".master.key")
    for mod in (paths, updater, uninstaller):
        monkeypatch.setattr(mod, "data_dir", lambda: d)
    keyring.get_keyring().store.clear()
    return d


@pytest.fixture
def service(data_dir, monkeypatch):
    """MailService con base de datos y .env en la carpeta temporal."""
    from app import database, services

    monkeypatch.setattr(services, "JsonDB", lambda: database.JsonDB(data_dir / "data.json"))
    svc = services.MailService()
    yield svc
    svc.stop_background()


def make_emails(account_id: str, n: int, start: int = 0, **extra) -> list[dict]:
    from datetime import datetime

    return [{"account_id": account_id, "uid": str(start + i), "from": extra.get("sender", f"Persona {i} <p{i}@x.com>"),
             "subject": extra.get("subject", f"Asunto {start + i}"), "date": datetime.now().replace(microsecond=0).isoformat(),
             "body": extra.get("body", "texto de prueba")} for i in range(n)]


# ---------------------------------------------------------------- API de Anthropic simulada
class FakeAnthropic(BaseHTTPRequestHandler):
    requests: list[dict] = []
    tokens_in_per_email = 1500
    tokens_out_per_email = 150

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        FakeAnthropic.requests.append(body)
        prompt = body["messages"][0]["content"]
        n = max(prompt.count("<correo "), 1)
        if "format" in body.get("output_config", {}):
            text = json.dumps({"results": [{"id": str(i), "category": "importante", "summary": f"Resumen IA {i}",
                                            "reason": "ia"} for i in range(n)]})
        elif "borrador" in prompt:
            text = "Hola:\n\nConfirmo la reunión.\n\nSaludos"
        else:
            text = "Lo más urgente es pagar la factura."
        out = {"id": "m", "type": "message", "role": "assistant", "model": body["model"], "stop_reason": "end_turn",
               "stop_sequence": None,
               "usage": {"input_tokens": self.tokens_in_per_email * n, "output_tokens": self.tokens_out_per_email * n},
               "content": [{"type": "text", "text": text}]}
        data = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture
def fake_anthropic(monkeypatch):
    FakeAnthropic.requests = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAnthropic)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    yield FakeAnthropic
    server.shutdown()
