"""Base de datos en un archivo JSON (data.json).

Aquí solo va información NO sensible: cuentas (correo y tipo), correos
recibidos con su categoría y resumen, envíos programados e historial.
"""
from __future__ import annotations

import atexit
import copy
import json
import os
import threading
import time
import traceback
import uuid
from datetime import datetime, timedelta

from .paths import DB_FILE

CATEGORIES = ("importante", "poco_importante", "no_importante")
CATEGORY_LABELS = {
    "importante": "Importante",
    "poco_importante": "Poco importante",
    "no_importante": "No importante",
    None: "Sin analizar",
}

_DEFAULT = {
    "version": 1,
    "accounts": [],      # {id, type: gmail|outlook, email, name}
    "emails": [],        # {key, account_id, uid, from, subject, date, category, summary, reason} (el texto va en cuerpos.jsonl)
    "scheduled": [],     # {id, account_id, to, cc, subject, body, send_at, repeat, active, separate, last_sent}
    "sent_log": [],      # {date, account_id, to, subject, ok, error, source}
    "sync_state": {},    # account_id -> {last_uid / last_date}
    "ai_usage": {},      # "AAAA-MM-DD" -> {modelo: {in, out, calls, emails, cost}}
    "learned": {"rules": {}, "examples": []},  # preferencias aprendidas de tus correcciones
    "digests": [],       # resúmenes diarios generados
    "campaigns": [],     # envíos masivos (con el estado de cada fila)
    "tasks": [],         # tareas y fechas límite (detectadas por la IA o creadas a mano)
    "expenses": [],      # gastos y facturas detectados en los correos (o agregados a mano)
    "shipments": [],     # envíos de compras con su número de seguimiento
    "followups": [],     # correos enviados de los que se espera respuesta
    "unsubscribed": {},  # remitente -> fecha en que te diste de baja
    "trusted_senders": [],  # remitentes marcados como "no es estafa"
    "templates": [],     # plantillas de correo guardadas
    "user_rules": [],    # reglas automáticas propias (1.9.1)
    "quick_replies": [],  # respuestas rápidas (1.9.1)
    "settings": {
        "auto_check_minutes": 10,
        "auto_analyze": True,
        "fetch_limit": 50,
        "theme": "dark",
        "minimize_to_tray": True,   # la X oculta la ventana en vez de cerrar
        "notifications": True,      # avisos de Windows para correos importantes
        "tray_hint_shown": False,
        "ai_provider": "auto",       # auto (Claude si hay API key) | claude | ollama | rules
        "ai_model": "claude-haiku-5-5",
        "monthly_budget_usd": 1.0,   # presupuesto mensual de la API
        "budget_action": "stop",     # stop = al llegar al 100 % se usa el modo sin IA; warn = solo avisar
        "confirm_over_usd": 0.05,    # pedir confirmación si un análisis manual cuesta más que esto
        "budget_warned": "",         # "AAAA-MM:80" / "AAAA-MM:100" para avisar una sola vez
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_model": "llama3.2:3b",
        "lock_minutes": 0,            # bloquear con el PIN tras N minutos sin uso (0 = nunca)
        "lock_on_hide": True,         # bloquear con el PIN al ocultar la app en la bandeja
        "learn_enabled": True,        # aprender de las correcciones manuales de categoría
        "box_label": False,           # etiquetar en Gmail / categorizar en Outlook según la categoría
        "box_archive_unimportant": False,  # archivar los "No importante"
        "box_read_unimportant": False,     # marcar como leídos los "No importante"
        "digest_enabled": True,       # resumen diario
        "digest_time": "08:00",
        "digest_email": False,        # enviarme también el resumen por correo
        "digest_account": "",         # cuenta desde la que se envía (id); vacío = la primera
        "last_digest_date": "",
        "read_pdfs": True,            # leer el texto de los PDF adjuntos (facturas, boletas)
        "detect_scams": True,         # marcar posibles estafas (phishing)
        "inbox_threads": True,        # agrupar la bandeja por conversación
        "followup_days": 3,           # días por defecto para avisar si no responden
        "reply_tone": "cordial",
        "reply_signature": "",
        "check_updates": True,        # buscar versiones nuevas automáticamente
        "skipped_version": "",        # versión que el usuario decidió omitir
        "last_update_check": "",
    },
}

MAX_EMAILS_STORED = 3000
MAX_LOG = 2000


def now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


class JsonDB:
    """Base de datos en memoria con guardado diferido.

    Los cambios se aplican al instante en memoria; un hilo aparte escribe el archivo
    a lo sumo una vez cada SAVE_DELAY segundos, juntando todos los cambios de ese lapso.
    Así ninguna acción de la interfaz espera a reescribir el archivo completo.
    """

    SAVE_DELAY = 0.5

    def __init__(self, path=DB_FILE) -> None:
        self.path = path
        # El texto de los correos (95 % del tamaño) va aparte, en un archivo de una línea por correo
        # al que solo se le agregan líneas: así data.json queda liviano y se guarda en milisegundos.
        self.bodies_path = path.with_name("cuerpos.jsonl")
        self.bodies: dict[str, str] = {}
        self._pending_bodies: list[tuple[str, str]] = []
        self._body_lines = 0
        self._compact_bodies = False
        self._lock = threading.RLock()     # protege self.data y self.bodies
        self._io_lock = threading.Lock()   # una sola escritura de archivo a la vez
        self._dirty = False
        self.revision = 0  # sube con cada cambio: las pantallas no se redibujan si no cambió nada
        self._wake = threading.Event()
        self._writer: threading.Thread | None = None
        self.closed = False  # True tras desinstalar: no se vuelve a escribir (ni a recrear la carpeta)
        self.data = self._load()
        self._load_bodies()
        atexit.register(self.flush)  # guardar lo pendiente si el programa termina

    # ---------- E/S ----------
    def _load(self) -> dict:
        if not self.path.exists():
            data = copy.deepcopy(_DEFAULT)
            self._write(data)
            return data
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError):
            # Archivo dañado: se respalda y se empieza de cero
            backup = self.path.with_suffix(f".corrupto-{datetime.now():%Y%m%d%H%M%S}.json")
            os.replace(self.path, backup)
            data = copy.deepcopy(_DEFAULT)
        for k, v in _DEFAULT.items():
            data.setdefault(k, copy.deepcopy(v))
        for k, v in _DEFAULT["settings"].items():
            data["settings"].setdefault(k, v)
        return data

    def _load_bodies(self) -> None:
        if self.bodies_path.exists():
            with open(self.bodies_path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    self._body_lines += 1
                    try:
                        item = json.loads(line)
                        self.bodies[item["k"]] = item["b"]
                    except (json.JSONDecodeError, KeyError, TypeError):
                        continue  # p. ej. una línea a medias si el PC se apagó escribiendo
        migrated = False
        for e in self.data["emails"]:  # formato anterior: el texto estaba dentro de data.json
            if "body" in e:
                body = e.pop("body") or ""
                if e["key"] not in self.bodies:
                    self.bodies[e["key"]] = body
                    self._pending_bodies.append((e["key"], body))
                migrated = True
        live = {e["key"] for e in self.data["emails"]}
        for k in [k for k in self.bodies if k not in live]:
            del self.bodies[k]
        if self._body_lines > 2 * len(self.bodies) + 200:
            self._compact_bodies = True
        if migrated or self._compact_bodies:
            self.save()

    def body(self, key: str) -> str:
        with self._lock:
            return self.bodies.get(key, "")

    def set_body(self, key: str, body: str) -> None:
        """Reemplaza el texto de un correo (se agrega una línea nueva: al cargar gana la última)."""
        with self._lock:
            self.bodies[key] = body
            self._pending_bodies.append((key, body))
            self.save()

    def _with_body(self, e: dict) -> dict:
        return {**e, "body": self.bodies.get(e["key"], "")}

    def _write_text(self, text: str) -> None:
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, self.path)  # escritura atómica: nunca queda un archivo a medias

    @staticmethod
    def _dumps(data: dict) -> str:
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))  # compacto: más rápido y liviano

    def _write(self, data: dict) -> None:
        self._write_text(self._dumps(data))

    def save(self) -> None:
        """Marca que hay cambios; el archivo se escribe enseguida en segundo plano."""
        with self._lock:
            self.revision += 1
            if self.closed:
                return
            self._dirty = True
            if self._writer is None or not self._writer.is_alive():
                self._writer = threading.Thread(target=self._writer_loop, daemon=True, name="guardado-datos")
                self._writer.start()
        self._wake.set()

    def _writer_loop(self) -> None:
        while not self.closed:
            self._wake.wait()
            time.sleep(self.SAVE_DELAY)  # juntar los cambios de este lapso en una sola escritura
            self._wake.clear()
            self.flush()

    def flush(self) -> None:
        """Escribe ya los cambios pendientes (al cerrar, actualizar o en las pruebas)."""
        with self._io_lock:
            with self._lock:
                if self.closed or not self._dirty:
                    return
                text = self._dumps(self.data)
                appends, self._pending_bodies = self._pending_bodies, []
                compact = self._compact_bodies
                if compact:
                    lines = [self._body_line(k, b) for k, b in self.bodies.items()]
                    self._compact_bodies = False
                self._dirty = False
            try:
                self._write_text(text)
                if compact:
                    tmp = self.bodies_path.with_suffix(".tmp")
                    with open(tmp, "w", encoding="utf-8") as f:
                        f.writelines(lines)
                    os.replace(tmp, self.bodies_path)
                    self._body_lines = len(lines)
                elif appends:
                    with open(self.bodies_path, "a", encoding="utf-8") as f:
                        f.writelines(self._body_line(k, b) for k, b in appends)
                    self._body_lines += len(appends)
            except OSError:
                traceback.print_exc()
                with self._lock:
                    self._dirty = True  # se reintentará en el próximo guardado
                    if compact:
                        self._compact_bodies = True
                    elif appends:
                        self._pending_bodies[:0] = appends

    @staticmethod
    def _body_line(key: str, body: str) -> str:
        return json.dumps({"k": key, "b": body}, ensure_ascii=False) + "\n"

    def _forget_bodies(self, keys) -> None:
        for k in keys:
            self.bodies.pop(k, None)
        if self._body_lines > 2 * len(self.bodies) + 200:
            self._compact_bodies = True

    def close(self) -> None:
        """Tras desinstalar: no volver a escribir nunca (espera a que termine una escritura en curso)."""
        with self._io_lock:
            with self._lock:
                self.closed = True
                self._dirty = False
        self._wake.set()

    # ---------- cuentas ----------
    def accounts(self) -> list[dict]:
        with self._lock:
            return list(self.data["accounts"])

    def get_account(self, account_id: str) -> dict | None:
        with self._lock:
            return next((a for a in self.data["accounts"] if a["id"] == account_id), None)

    def find_account(self, acc_type: str, email: str) -> dict | None:
        email = email.strip().lower()
        with self._lock:
            return next((a for a in self.data["accounts"]
                         if a["type"] == acc_type and a["email"].lower() == email), None)

    def add_account(self, acc_type: str, email: str, name: str = "") -> dict:
        with self._lock:
            acc = {"id": uuid.uuid4().hex[:10], "type": acc_type, "email": email.strip(), "name": name.strip()}
            self.data["accounts"].append(acc)
            self.save()
            return acc

    def update_account(self, account_id: str, **fields) -> None:
        with self._lock:
            for a in self.data["accounts"]:
                if a["id"] == account_id:
                    a.update(fields)
            self.save()

    def remove_account(self, account_id: str) -> None:
        with self._lock:
            self.data["accounts"] = [a for a in self.data["accounts"] if a["id"] != account_id]
            self._forget_bodies(e["key"] for e in self.data["emails"] if e["account_id"] == account_id)
            self._compact_bodies = True  # no dejar el texto de esa cuenta en el disco
            self.data["emails"] = [e for e in self.data["emails"] if e["account_id"] != account_id]
            self.data["scheduled"] = [s for s in self.data["scheduled"] if s["account_id"] != account_id]
            self.data["sync_state"].pop(account_id, None)
            self.save()

    # ---------- correos ----------
    def add_emails(self, emails: list[dict]) -> int:
        """Agrega correos nuevos (evita duplicados). Devuelve cuántos se añadieron."""
        with self._lock:
            current = list(self.data["emails"])
            existing = {e["key"] for e in current}
            added = 0
            for raw in emails:
                key = f'{raw["account_id"]}:{raw["uid"]}'
                if key in existing:
                    continue
                meta = {k: v for k, v in raw.items() if k != "body"}
                current.append({**meta, "key": key, "category": None, "summary": "", "reason": "", "fetched_at": now_iso(),
                                "opened": bool(meta.get("opened", False))})
                body = raw.get("body") or ""
                self.bodies[key] = body
                self._pending_bodies.append((key, body))
                existing.add(key)
                added += 1
            if added:
                # Se construye una lista nueva y se reemplaza de una vez: ordenar "en el sitio"
                # haría que la interfaz (otro hilo) viera la lista vacía durante el ordenamiento.
                current.sort(key=lambda x: x.get("date", ""), reverse=True)
                self._forget_bodies(e["key"] for e in current[MAX_EMAILS_STORED:])
                self.data["emails"] = current[:MAX_EMAILS_STORED]
                self.save()
            return added

    def emails(self, account_id: str | None = None, category: str | None = "all") -> list[dict]:
        with self._lock:
            out = self.data["emails"]
            if account_id:
                out = [e for e in out if e["account_id"] == account_id]
            if category != "all":
                out = [e for e in out if e.get("category") == category]
            return [self._with_body(e) for e in out]  # copias: la interfaz no ve cambios a medias

    def pending_analysis(self) -> list[dict]:
        with self._lock:
            return [self._with_body(e) for e in self.data["emails"] if e.get("category") is None]

    def update_email(self, key: str, **fields) -> None:
        with self._lock:
            for e in self.data["emails"]:
                if e["key"] == key:
                    e.update(fields)
                    break
            self.save()

    def update_emails_bulk(self, updates: dict[str, dict]) -> None:
        with self._lock:
            for e in self.data["emails"]:
                if e["key"] in updates:
                    e.update(updates[e["key"]])
            self.save()

    # ---------- sync ----------
    def sync_state(self, account_id: str) -> dict:
        with self._lock:
            return dict(self.data["sync_state"].get(account_id, {}))

    def set_sync_state(self, account_id: str, **fields) -> None:
        with self._lock:
            self.data["sync_state"].setdefault(account_id, {}).update(fields)
            self.save()

    # ---------- programados ----------
    def scheduled(self) -> list[dict]:
        with self._lock:
            return [dict(j) for j in self.data["scheduled"]]

    def sent_log(self, limit: int = 300) -> list[dict]:
        with self._lock:
            return [dict(x) for x in self.data["sent_log"][:limit]]

    def add_scheduled(self, **job) -> dict:
        with self._lock:
            job = {"id": uuid.uuid4().hex[:10], "active": True, "last_sent": None, **job}
            self.data["scheduled"].append(job)
            self.save()
            return job

    def update_scheduled(self, job_id: str, **fields) -> None:
        with self._lock:
            for j in self.data["scheduled"]:
                if j["id"] == job_id:
                    j.update(fields)
            self.save()

    def remove_scheduled(self, job_id: str) -> None:
        with self._lock:
            self.data["scheduled"] = [j for j in self.data["scheduled"] if j["id"] != job_id]
            self.save()

    # ---------- historial ----------
    def log_sent(self, account_id: str, to: str, subject: str, ok: bool, error: str = "", source: str = "manual") -> None:
        with self._lock:
            self.data["sent_log"].insert(0, {
                "date": now_iso(), "account_id": account_id, "to": to,
                "subject": subject, "ok": ok, "error": error, "source": source,
            })
            del self.data["sent_log"][MAX_LOG:]
            self.save()

    # ---------- ajustes ----------
    @property
    def settings(self) -> dict:
        return self.data["settings"]

    def set_setting(self, name: str, value) -> None:
        with self._lock:
            self.data["settings"][name] = value
            self.save()

    # ---------- aprendizaje ----------
    MAX_EXAMPLES = 30

    def learn_correction(self, email: dict, category: str) -> str:
        """Guarda una corrección manual: regla por remitente + ejemplo para la IA. Devuelve el remitente."""
        from .ai import sender_address

        addr = sender_address(email.get("from", ""))
        with self._lock:
            learned = self.data.setdefault("learned", {"rules": {}, "examples": []})
            rule = learned["rules"].get(addr, {"count": 0})
            learned["rules"][addr] = {"category": category, "count": rule.get("count", 0) + 1,
                                      "name": email.get("from", ""), "updated": now_iso()}
            examples = [x for x in learned["examples"]
                        if not (x.get("from") == email.get("from") and x.get("subject") == email.get("subject"))]
            examples.insert(0, {"from": email.get("from", ""), "subject": email.get("subject", ""),
                                "category": category, "date": now_iso()})
            learned["examples"] = examples[:self.MAX_EXAMPLES]
            self.save()
        return addr

    def sender_rules(self) -> dict[str, str]:
        with self._lock:
            return {a: r["category"] for a, r in self.data.get("learned", {}).get("rules", {}).items()}

    def learned_rules(self) -> list[dict]:
        with self._lock:
            rules = self.data.get("learned", {}).get("rules", {})
            return sorted(({"address": a, **r} for a, r in rules.items()), key=lambda r: r.get("updated", ""), reverse=True)

    def learned_examples(self, limit: int = 15) -> list[dict]:
        with self._lock:
            return [dict(x) for x in self.data.get("learned", {}).get("examples", [])[:limit]]

    def forget_rule(self, address: str) -> None:
        with self._lock:
            learned = self.data.setdefault("learned", {"rules": {}, "examples": []})
            learned["rules"].pop(address, None)
            from .ai import sender_address

            learned["examples"] = [x for x in learned["examples"] if sender_address(x.get("from", "")) != address]
            self.save()

    def forget_all(self) -> None:
        with self._lock:
            self.data["learned"] = {"rules": {}, "examples": []}
            self.save()

    # ---------- resúmenes diarios ----------
    MAX_DIGESTS = 30

    def add_digest(self, digest: dict) -> None:
        with self._lock:
            self.data.setdefault("digests", []).insert(0, digest)
            del self.data["digests"][self.MAX_DIGESTS:]
            self.save()

    def digests(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self.data.get("digests", []))

    # ---------- tareas ----------
    MAX_TASKS = 1000

    def set_email_tasks(self, email: dict, tasks: list[dict]) -> int:
        """Reemplaza las tareas pendientes detectadas para ese correo (al re-analizar no se duplican).
        Las marcadas como hechas o editadas a mano se conservan. Devuelve cuántas quedaron."""
        with self._lock:
            current = self.data.setdefault("tasks", [])

            def replaceable(t):
                return (t.get("email_key") == email["key"] and t.get("source") == "ia"
                        and t.get("status") == "pending" and not t.get("edited"))

            previous = {t["description"].lower(): t for t in current if replaceable(t)}
            keep = [t for t in current if not replaceable(t)]
            existing = {(t.get("email_key"), t["description"].lower()) for t in keep}
            added = 0
            for t in tasks:
                if (email["key"], t["description"].lower()) in existing:
                    continue
                same = previous.get(t["description"].lower())
                if same:  # la misma tarea: se conserva (id y aviso), solo se actualizan fecha y tipo
                    same.update(due=t.get("due", ""), kind=t.get("kind", "otro"))
                    keep.append(same)
                    existing.add((email["key"], t["description"].lower()))
                    continue
                keep.append({"id": uuid.uuid4().hex[:10], "description": t["description"], "due": t.get("due", ""),
                             "kind": t.get("kind", "otro"), "status": "pending", "source": "ia",
                             "email_key": email["key"], "email_subject": email.get("subject", ""),
                             "created": now_iso(), "done_at": "", "notified": ""})
                added += 1
            if len(keep) > self.MAX_TASKS:  # descartar primero las hechas más antiguas
                done = sorted((t for t in keep if t["status"] == "done"), key=lambda t: t.get("done_at", ""))
                drop = {t["id"] for t in done[:len(keep) - self.MAX_TASKS]}
                keep = [t for t in keep if t["id"] not in drop]
            self.data["tasks"] = keep
            self.save()
            return added

    def add_task(self, description: str, due: str = "", kind: str = "otro") -> dict:
        with self._lock:
            task = {"id": uuid.uuid4().hex[:10], "description": description.strip(), "due": due, "kind": kind,
                    "status": "pending", "source": "manual", "email_key": "", "email_subject": "",
                    "created": now_iso(), "done_at": "", "notified": ""}
            self.data.setdefault("tasks", []).append(task)
            self.save()
            return dict(task)

    def tasks(self, status: str | None = None) -> list[dict]:
        with self._lock:
            out = [dict(t) for t in self.data.get("tasks", []) if status is None or t["status"] == status]
        # Pendientes con fecha primero (más próximas antes), luego sin fecha
        return sorted(out, key=lambda t: (t["status"] != "pending", t["due"] == "", t["due"], t["created"]))

    def update_task(self, task_id: str, **fields) -> None:
        with self._lock:
            for t in self.data.get("tasks", []):
                if t["id"] == task_id:
                    if "status" in fields:
                        fields.setdefault("done_at", now_iso() if fields["status"] == "done" else "")
                    t.update(fields)
            self.save()

    def remove_task(self, task_id: str) -> None:
        with self._lock:
            self.data["tasks"] = [t for t in self.data.get("tasks", []) if t["id"] != task_id]
            self.save()

    # ---------- colecciones simples (gastos, envíos, seguimientos) ----------
    def _items(self, name: str) -> list[dict]:
        with self._lock:
            return [copy.deepcopy(x) for x in self.data.setdefault(name, [])]

    def _add_item(self, name: str, item: dict, limit: int = 3000) -> dict:
        with self._lock:
            item = {"id": uuid.uuid4().hex[:10], "created": now_iso(), **item}
            items = self.data.setdefault(name, [])
            items.append(item)
            del items[:-limit]
            self.save()
            return copy.deepcopy(item)

    def _update_item(self, name: str, item_id: str, **fields) -> None:
        with self._lock:
            for x in self.data.setdefault(name, []):
                if x["id"] == item_id:
                    x.update(fields)
            self.save()

    def _remove_item(self, name: str, item_id: str) -> None:
        with self._lock:
            self.data[name] = [x for x in self.data.setdefault(name, []) if x["id"] != item_id]
            self.save()

    # plantillas de correo
    def templates(self) -> list[dict]:
        return sorted(self._items("templates"), key=lambda x: x.get("name", "").lower())

    def add_template(self, name: str, subject: str, body: str) -> dict:
        return self._add_item("templates", {"name": name.strip(), "subject": subject, "body": body}, limit=500)

    def update_template(self, template_id: str, **fields) -> None:
        self._update_item("templates", template_id, **fields)

    def remove_template(self, template_id: str) -> None:
        self._remove_item("templates", template_id)

    # reglas automáticas propias
    def user_rules(self) -> list[dict]:
        return self._items("user_rules")

    def add_user_rule(self, rule: dict) -> dict:
        return self._add_item("user_rules", {**rule, "hits": 0}, limit=200)

    def update_user_rule(self, rule_id: str, **fields) -> None:
        self._update_item("user_rules", rule_id, **fields)

    def remove_user_rule(self, rule_id: str) -> None:
        self._remove_item("user_rules", rule_id)

    # respuestas rápidas
    def quick_replies(self) -> list[dict]:
        return self._items("quick_replies")

    def add_quick_reply(self, text: str) -> dict:
        return self._add_item("quick_replies", {"text": text.strip()}, limit=100)

    def remove_quick_reply(self, reply_id: str) -> None:
        self._remove_item("quick_replies", reply_id)

    # gastos
    def expenses(self) -> list[dict]:
        return sorted(self._items("expenses"), key=lambda x: x.get("date") or "", reverse=True)

    def set_email_expense(self, email: dict, expense: dict | None) -> None:
        """Gasto detectado por la IA en un correo. Al re-analizar se reemplaza, salvo que lo hayas editado."""
        with self._lock:
            items = self.data.setdefault("expenses", [])
            current = next((x for x in items if x.get("email_key") == email["key"]), None)
            if current and current.get("edited"):
                return
            if expense is None:
                if current:
                    items.remove(current)
                    self.save()
                return
            fields = {**expense, "date": expense.get("date") or (email.get("date") or "")[:10],
                      "email_key": email["key"], "email_subject": email.get("subject", ""), "source": "ia"}
            if current:
                current.update(fields)
                self.save()
            else:
                self._add_item("expenses", fields)

    def add_expense(self, **fields) -> dict:
        return self._add_item("expenses", {"source": "manual", "email_key": "", "email_subject": "",
                                           "amount_text": "", "edited": True, **fields})

    def update_expense(self, expense_id: str, **fields) -> None:
        self._update_item("expenses", expense_id, edited=True, **fields)

    def mark_expense_reminded(self, expense_id: str, mark: str) -> None:
        self._update_item("expenses", expense_id, reminded_due=mark)

    def remove_expense(self, expense_id: str) -> None:
        self._remove_item("expenses", expense_id)

    # envíos
    SHIP_ORDER = ("confirmado", "preparando", "enviado", "en_camino", "en_reparto", "entregado")

    def shipments(self) -> list[dict]:
        return sorted(self._items("shipments"), key=lambda x: x.get("updated") or "", reverse=True)

    def upsert_shipment(self, email: dict, ship: dict) -> tuple[dict, bool]:
        """Agrega o actualiza un envío (se reconoce por su número de seguimiento, o por tienda dentro
        de la misma conversación). Devuelve (envío, cambió_de_estado)."""
        with self._lock:
            items = self.data.setdefault("shipments", [])
            when = email.get("date") or now_iso()
            current = None
            if ship.get("tracking"):
                current = next((x for x in items if x.get("tracking") == ship["tracking"]), None)
            if current is None:
                current = next((x for x in items if email["key"] in x.get("email_keys", [])), None)
            if current is None and email.get("thread_id"):
                current = next((x for x in items if x.get("thread_id") == email["thread_id"]
                                and x.get("store", "").lower() == ship.get("store", "").lower()), None)
            if current is None:
                item = self._add_item("shipments", {
                    **ship, "updated": when, "email_keys": [email["key"]], "thread_id": email.get("thread_id", ""),
                    "subject": email.get("subject", ""), "history": [{"date": when, "status": ship["status"]}]}, 500)
                return item, True
            if email["key"] not in current.setdefault("email_keys", []):
                current["email_keys"].append(email["key"])
            changed = False
            if when >= current.get("updated", "") and not current.get("manual_status"):
                changed = ship["status"] != current.get("status")
                for k in ("status", "eta"):
                    if ship.get(k):
                        current[k] = ship[k]
                current["updated"] = when
                if changed:
                    current.setdefault("history", []).append({"date": when, "status": ship["status"]})
            for k in ("tracking", "carrier", "store"):
                if ship.get(k) and not current.get(k):
                    current[k] = ship[k]
            self.save()
            return copy.deepcopy(current), changed

    def update_shipment(self, ship_id: str, **fields) -> None:
        self._update_item("shipments", ship_id, **fields)

    def remove_shipment(self, ship_id: str) -> None:
        self._remove_item("shipments", ship_id)

    # seguimiento de correos enviados
    def followups(self, status: str | None = None) -> list[dict]:
        out = [f for f in self._items("followups") if status is None or f["status"] == status]
        return sorted(out, key=lambda f: (f["status"] != "pending", f.get("due", "")))

    def add_followup(self, **fields) -> dict:
        return self._add_item("followups", {"status": "pending", "notified": "", "replied_key": "", **fields}, 500)

    def update_followup(self, followup_id: str, **fields) -> None:
        self._update_item("followups", followup_id, **fields)

    def remove_followup(self, followup_id: str) -> None:
        self._remove_item("followups", followup_id)

    # remitentes
    def mark_unsubscribed(self, sender: str) -> None:
        with self._lock:
            self.data.setdefault("unsubscribed", {})[sender] = now_iso()
            self.save()

    def unsubscribed(self) -> dict:
        with self._lock:
            return dict(self.data.setdefault("unsubscribed", {}))

    def trusted_senders(self) -> set[str]:
        with self._lock:
            return set(self.data.setdefault("trusted_senders", []))

    def add_trusted_sender(self, sender: str) -> None:
        with self._lock:
            lst = self.data.setdefault("trusted_senders", [])
            if sender and sender not in lst:
                lst.append(sender)
                self.save()

    # ---------- envíos masivos ----------
    MAX_CAMPAIGNS = 50

    def add_campaign(self, campaign: dict) -> dict:
        with self._lock:
            campaign = {"id": uuid.uuid4().hex[:10], "created": now_iso(), **campaign}
            self.data.setdefault("campaigns", []).insert(0, campaign)
            del self.data["campaigns"][self.MAX_CAMPAIGNS:]
            self.save()
            return copy.deepcopy(campaign)

    def campaigns(self) -> list[dict]:
        with self._lock:
            return copy.deepcopy(self.data.get("campaigns", []))

    def get_campaign(self, campaign_id: str) -> dict | None:
        with self._lock:
            c = next((c for c in self.data.get("campaigns", []) if c["id"] == campaign_id), None)
            return copy.deepcopy(c) if c else None

    def update_campaign(self, campaign_id: str, row_index: int | None = None, row_fields: dict | None = None,
                        **fields) -> None:
        with self._lock:
            for c in self.data.get("campaigns", []):
                if c["id"] == campaign_id:
                    c.update(fields)
                    if row_index is not None and row_fields:
                        c["rows"][row_index].update(row_fields)
                    break
            self.save()

    def remove_campaign(self, campaign_id: str) -> None:
        with self._lock:
            self.data["campaigns"] = [c for c in self.data.get("campaigns", []) if c["id"] != campaign_id]
            self.save()

    # ---------- uso de la IA ----------
    def add_ai_usage(self, model: str, tokens_in: int, tokens_out: int, emails: int, cost: float) -> None:
        with self._lock:
            day = datetime.now().date().isoformat()
            rec = self.data["ai_usage"].setdefault(day, {}).setdefault(
                model, {"in": 0, "out": 0, "calls": 0, "emails": 0, "cost": 0.0})
            rec["in"] += tokens_in
            rec["out"] += tokens_out
            rec["calls"] += 1
            rec["emails"] += emails
            rec["cost"] = round(rec["cost"] + cost, 6)
            self.save()

    def ai_usage_summary(self, days: int = 30) -> dict:
        today = datetime.now().date()
        month = today.strftime("%Y-%m")
        with self._lock:
            usage = copy.deepcopy(self.data["ai_usage"])  # foto consistente para leer sin bloquear

        def total(filter_fn):
            t = {"in": 0, "out": 0, "calls": 0, "emails": 0, "cost": 0.0}
            by_model: dict[str, dict] = {}
            for day, models in usage.items():
                if not filter_fn(day):
                    continue
                for model, r in models.items():
                    for k in t:
                        t[k] += r[k]
                    m = by_model.setdefault(model, {"in": 0, "out": 0, "calls": 0, "emails": 0, "cost": 0.0})
                    for k in m:
                        m[k] += r[k]
            t["by_model"] = by_model
            return t

        series = {}
        for i in range(days - 1, -1, -1):
            d = (today - timedelta(days=i)).isoformat()
            series[d] = sum(r["cost"] for r in usage.get(d, {}).values())
        last7 = [(today - timedelta(days=i)).isoformat() for i in range(7)]
        cost7 = sum(series.get(d, 0.0) for d in last7)
        all_time = total(lambda d: True)
        # Promedios solo con la API de Claude (los modelos locales usan otro tokenizador)
        api = [r for m, r in all_time["by_model"].items() if not m.startswith("ollama:")]
        api_emails = sum(r["emails"] for r in api)
        avg_in = sum(r["in"] for r in api) / api_emails if api_emails else None
        avg_out = sum(r["out"] for r in api) / api_emails if api_emails else None
        return {
            "today": total(lambda d: d == today.isoformat()),
            "month": total(lambda d: d.startswith(month)),
            "all": all_time,
            "series": series,
            "projection_month": cost7 / 7 * 30,
            "avg_in_per_email": avg_in,
            "avg_out_per_email": avg_out,
        }

    # ---------- estadísticas para el panel ----------
    def stats(self, days: int = 14) -> dict:
        with self._lock:
            emails = list(self.data["emails"])
            sent_log = list(self.data["sent_log"])
            scheduled = list(self.data["scheduled"])
        today = datetime.now().date()
        per_day = {(today - timedelta(days=i)).isoformat(): 0 for i in range(days - 1, -1, -1)}
        by_cat = {c: 0 for c in (*CATEGORIES, None)}
        by_account: dict[str, int] = {}
        for e in emails:
            d = (e.get("date") or "")[:10]
            if d in per_day:
                per_day[d] += 1
            by_cat[e.get("category")] = by_cat.get(e.get("category"), 0) + 1
            by_account[e["account_id"]] = by_account.get(e["account_id"], 0) + 1
        sent_ok = sum(1 for s in sent_log if s["ok"])
        return {
            "total": len(emails),
            "today": per_day.get(today.isoformat(), 0),
            "per_day": per_day,
            "by_category": by_cat,
            "by_account": by_account,
            "sent_ok": sent_ok,
            "sent_failed": len(sent_log) - sent_ok,
            "scheduled_active": sum(1 for j in scheduled if j.get("active")),
        }
