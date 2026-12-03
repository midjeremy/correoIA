"""Base de datos en un archivo JSON (data.json).

Aquí solo va información NO sensible: cuentas (correo y tipo), correos
recibidos con su categoría y resumen, envíos programados e historial.
"""
from __future__ import annotations

import copy
import json
import os
import threading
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
    "emails": [],        # {key, account_id, uid, from, subject, date, body, category, summary, reason}
    "scheduled": [],     # {id, account_id, to, cc, subject, body, send_at, repeat, active, separate, last_sent}
    "sent_log": [],      # {date, account_id, to, subject, ok, error, source}
    "sync_state": {},    # account_id -> {last_uid / last_date}
    "ai_usage": {},      # "AAAA-MM-DD" -> {modelo: {in, out, calls, emails, cost}}
    "learned": {"rules": {}, "examples": []},  # preferencias aprendidas de tus correcciones
    "digests": [],       # resúmenes diarios generados
    "campaigns": [],     # envíos masivos (con el estado de cada fila)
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
        "learn_enabled": True,        # aprender de las correcciones manuales de categoría
        "box_label": False,           # etiquetar en Gmail / categorizar en Outlook según la categoría
        "box_archive_unimportant": False,  # archivar los "No importante"
        "box_read_unimportant": False,     # marcar como leídos los "No importante"
        "digest_enabled": True,       # resumen diario
        "digest_time": "08:00",
        "digest_email": False,        # enviarme también el resumen por correo
        "digest_account": "",         # cuenta desde la que se envía (id); vacío = la primera
        "last_digest_date": "",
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
    def __init__(self, path=DB_FILE) -> None:
        self.path = path
        self._lock = threading.RLock()
        self.closed = False  # True tras desinstalar: no se vuelve a escribir (ni a recrear la carpeta)
        self.data = self._load()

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

    def _write(self, data: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)  # escritura atómica

    def save(self) -> None:
        with self._lock:
            if self.closed:
                return
            self._write(self.data)

    def close(self) -> None:
        with self._lock:
            self.closed = True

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

    def remove_account(self, account_id: str) -> None:
        with self._lock:
            self.data["accounts"] = [a for a in self.data["accounts"] if a["id"] != account_id]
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
                current.append({**raw, "key": key, "category": None, "summary": "", "reason": "", "fetched_at": now_iso()})
                existing.add(key)
                added += 1
            if added:
                # Se construye una lista nueva y se reemplaza de una vez: ordenar "en el sitio"
                # haría que la interfaz (otro hilo) viera la lista vacía durante el ordenamiento.
                current.sort(key=lambda x: x.get("date", ""), reverse=True)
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
            return [dict(e) for e in out]  # copias: la interfaz no ve cambios a medias

    def pending_analysis(self) -> list[dict]:
        with self._lock:
            return [dict(e) for e in self.data["emails"] if e.get("category") is None]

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
