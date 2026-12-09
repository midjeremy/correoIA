"""Lógica de negocio: une base de datos, .env seguro, proveedores e IA.

Incluye el hilo de automatización que:
  - envía los correos programados cuando llega su hora (con repetición), y
  - revisa las bandejas cada N minutos y analiza los correos nuevos.
"""
from __future__ import annotations

import calendar
import queue
import threading
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

from . import secure_env as se
from . import pricing
from . import mailmerge
from .ai import BATCH_SIZE, Analyzer, AIError, sender_address
from .database import JsonDB, now_iso
from . import paths
from . import phishing, signature as sigmod
from . import rules as rulemod
from .providers.base import ProviderError, is_dangerous, safe_filename, split_addresses
from .providers.gmail import GmailProvider
from .providers.outlook import OutlookProvider

REPEAT_OPTIONS = {
    "none": "Una sola vez",
    "daily": "Cada día",
    "weekdays": "Días laborables (L-V)",
    "weekly": "Cada semana",
    "monthly": "Cada mes",
}


MAX_LINKS = 40


def clean_links(links) -> list[dict]:
    """Enlaces a guardar con el correo: sin repetir, y como máximo MAX_LINKS."""
    out, seen = [], set()
    for link in links or []:
        href = str(link.get("href", "")).strip()[:500]
        text = str(link.get("text", "")).strip()[:120]
        if href.lower().startswith(("http://", "https://", "mailto:")) and (href, text) not in seen:
            seen.add((href, text))
            out.append({"href": href, "text": text})
    return out[:MAX_LINKS]


def render_template(text: str) -> str:
    """Variables disponibles en asunto/cuerpo de envíos: {fecha} {hora} {dia} {mes} {anio}."""
    now = datetime.now()
    dias = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
    meses = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
             "septiembre", "octubre", "noviembre", "diciembre"]
    values = {
        "fecha": now.strftime("%d/%m/%Y"), "hora": now.strftime("%H:%M"),
        "dia": dias[now.weekday()], "mes": meses[now.month - 1], "anio": str(now.year),
    }
    for k, v in values.items():
        text = text.replace("{" + k + "}", v)
    return text


def next_run(send_at: datetime, repeat: str, anchor_day: int | None = None) -> datetime | None:
    """Próxima ejecución. anchor_day = día del mes elegido originalmente (evita que el 31 derive al 28)."""
    if repeat == "daily":
        return send_at + timedelta(days=1)
    if repeat == "weekdays":
        nxt = send_at + timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        return nxt
    if repeat == "weekly":
        return send_at + timedelta(weeks=1)
    if repeat == "monthly":
        month = send_at.month % 12 + 1
        year = send_at.year + (send_at.month == 12)
        day = min(anchor_day or send_at.day, calendar.monthrange(year, month)[1])
        return send_at.replace(year=year, month=month, day=day)
    return None


def first_future_run(send_at: datetime, repeat: str, now: datetime | None = None,
                     anchor_day: int | None = None) -> datetime | None:
    """Primera ejecución futura de un envío repetitivo cuya fecha ya pasó (None si no se repite)."""
    now = now or datetime.now()
    nxt = send_at
    while nxt is not None and nxt <= now:
        nxt = next_run(nxt, repeat, anchor_day)
    return nxt


EXTRA_FIELDS = ("tasks", "expense", "shipment", "ai_risk", "ai_risk_reason")
EXPENSE_WORDS = ("factura", "boleta", "pago", "pagar", "cobro", "cuenta", "compra", "pedido", "orden", "recibo",
                 "comprobante", "suscripción", "suscripcion", "renovación", "vence", "monto", "total", "despacho",
                 "envío", "envio", "seguimiento", "tracking", "invoice", "receipt", "order", "shipped", "delivery")


def mailto_parts(mailto: str) -> tuple[str, str, str]:
    """'mailto:baja@x.com?subject=unsubscribe' -> (dirección, asunto, cuerpo)."""
    from urllib.parse import parse_qs, unquote, urlparse

    u = urlparse(mailto)
    q = parse_qs(u.query)
    return unquote(u.path), (q.get("subject") or ["unsubscribe"])[0], (q.get("body") or ["unsubscribe"])[0]


class MailService:
    def __init__(self) -> None:
        self.db = JsonDB()
        self.env = se.SecureEnv()
        self.events: queue.Queue = queue.Queue()  # (tipo, datos) para la interfaz
        self._sync_lock = threading.Lock()
        self._analyze_lock = threading.Lock()  # evita analizar (y pagar) dos veces los mismos correos
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_auto_check = 0.0
        self._campaign_threads: dict[str, threading.Thread] = {}
        self._campaign_stop: dict[str, threading.Event] = {}
        self._cleanup_opened_attachments()
        # Envíos masivos que quedaron a medias (la app se cerró): quedan en pausa para reanudarlos a mano
        for c in self.db.campaigns():
            if c.get("status") == "running":
                self.db.update_campaign(c["id"], status="paused", note="Interrumpido: la app se cerró durante el envío.")

    # ------------------------------------------------------------ helpers
    def emit(self, kind: str, data=None) -> None:
        self.events.put((kind, data))

    # ------------------------------------------------------------ IA y presupuesto
    def ai_provider(self) -> str:
        p = self.db.settings.get("ai_provider", "auto")
        if p == "auto":
            return "claude" if self.env.has(se.ANTHROPIC_KEY) else "rules"
        return p

    def analyzer(self, provider: str | None = None) -> Analyzer:
        st = self.db.settings
        return Analyzer(
            provider or self.ai_provider(),
            api_key=self.env.get(se.ANTHROPIC_KEY),
            model=st.get("ai_model") or pricing.DEFAULT_MODEL,
            ollama_url=st.get("ollama_url"),
            ollama_model=st.get("ollama_model"),
            on_usage=self.db.add_ai_usage,
            examples=self.db.learned_examples(15) if st.get("learn_enabled", True) else [],
            sender_rules=self.db.sender_rules() if st.get("learn_enabled", True) else {},
        )

    def _paid_ai_blocked(self, analyzer: Analyzer) -> bool:
        return analyzer.provider == "claude" and self.budget_state()["blocked"]

    # ------------------------------------------------------------ aprendizaje
    def learn(self, keys: list[str], category: str) -> dict:
        """Corrección manual de categoría. Devuelve {remitentes, otros}: los correos de esos remitentes
        que todavía tienen otra categoría (para ofrecer aplicarles la regla)."""
        emails = [e for e in self.db.emails() if e["key"] in set(keys)]
        self.db.update_emails_bulk({e["key"]: {"category": category, "reason": "Asignado manualmente",
                                               "manual": True} for e in emails})
        senders = set()
        if self.db.settings.get("learn_enabled", True):
            for e in emails:
                senders.add(self.db.learn_correction(e, category))
        others = [e["key"] for e in self.db.emails()
                  if e["key"] not in set(keys) and sender_address(e.get("from", "")) in senders
                  and e.get("category") != category and not e.get("manual")]
        return {"senders": sorted(senders), "others": others}

    def apply_category(self, keys: list[str], category: str) -> None:
        self.db.update_emails_bulk({k: {"category": category,
                                        "reason": "Regla aprendida de tus correcciones para este remitente"}
                                    for k in keys})

    # ------------------------------------------------------------ respuestas sugeridas
    def draft_reply(self, email: dict, tone: str, instruction: str = "", my_name: str = "") -> str:
        an = self.analyzer()
        if not an.uses_ai:
            raise AIError("Para redactar respuestas hace falta IA: elige Claude u Ollama en Configuración.")
        if self._paid_ai_blocked(an):
            raise AIError("Alcanzaste el presupuesto mensual de IA. Súbelo en 'Uso de IA' para seguir.")
        text = an.draft_reply(email, tone, instruction, my_name)
        if an.provider == "claude":
            self.check_budget_warnings()
        return text

    # ------------------------------------------------------------ mejorar mi texto
    def improve_text(self, text: str, action: str = "corregir", instruction: str = "") -> dict:
        """{text, missing}: texto mejorado por la IA y variables {…} del original que ya no aparecen."""
        from .ai import MAX_IMPROVE_CHARS

        if not text.strip():
            raise AIError("Escribe primero el texto que quieres mejorar.")
        if len(text) > MAX_IMPROVE_CHARS:
            raise AIError(f"El texto es muy largo para mejorarlo de una vez (máximo {MAX_IMPROVE_CHARS:,} caracteres). "
                          "Selecciona una parte y mejórala por partes.".replace(",", "."))
        an = self.analyzer()
        if not an.uses_ai:
            raise AIError("Para mejorar textos hace falta IA: elige Claude u Ollama en Configuración.")
        if self._paid_ai_blocked(an):
            raise AIError("Alcanzaste el presupuesto mensual de IA. Súbelo en 'Uso de IA' para seguir.")
        out = an.improve_text(text, action, instruction)
        if an.provider == "claude":
            self.check_budget_warnings()
        before = {m.group(0) for m in mailmerge.PLACEHOLDER_RE.finditer(text)}
        missing = sorted(v for v in before if v not in out)
        return {"text": out, "missing": missing}

    # ------------------------------------------------------------ respuestas rápidas
    DEFAULT_QUICK_REPLIES = (
        "¡Gracias! Lo reviso y te respondo pronto.",
        "Recibido, muchas gracias.",
        "Perfecto, me parece bien.",
        "¿Podemos coordinar una llamada esta semana?",
        "Gracias por la invitación, pero esta vez no podré.",
    )

    def quick_replies(self) -> list[dict]:
        if not self.db.settings.get("quick_replies_seeded"):
            for text in self.DEFAULT_QUICK_REPLIES:
                self.db.add_quick_reply(text)
            self.db.set_setting("quick_replies_seeded", True)
        return self.db.quick_replies()

    def suggest_quick_replies(self, key: str) -> list[str]:
        e = next((x for x in self.db.emails() if x["key"] == key), None)
        if not e:
            raise AIError("El correo ya no está.")
        an = self.analyzer()
        if not an.uses_ai:
            raise AIError("Para sugerir respuestas hace falta IA: elige Claude u Ollama en Configuración.")
        if self._paid_ai_blocked(an):
            raise AIError("Alcanzaste el presupuesto mensual de IA. Súbelo en 'Uso de IA' para seguir.")
        out = an.suggest_quick_replies({**e, "body": self.db.body(key)})
        if an.provider == "claude":
            self.check_budget_warnings()
        if not out:
            raise AIError("La IA no devolvió sugerencias.")
        return out

    # ------------------------------------------------------------ adjuntos de envíos programados
    def store_job_attachments(self, paths: list) -> list[str]:
        """Copia los adjuntos a la carpeta de la app para que sigan disponibles a la hora del envío."""
        import shutil
        import uuid as _uuid

        from .paths import data_dir

        if not paths:
            return []
        folder = data_dir() / "adjuntos" / _uuid.uuid4().hex[:10]
        folder.mkdir(parents=True, exist_ok=True)
        out = []
        for p in paths:
            dst = folder / Path(p).name
            shutil.copy2(p, dst)
            out.append(str(dst))
        return out

    def _delete_job_files(self, job: dict) -> None:
        import shutil

        from .paths import data_dir

        root = (data_dir() / "adjuntos").resolve()
        folders = {Path(p).resolve().parent for p in job.get("attachments") or []}
        for folder in folders:
            if folder.parent == root:  # solo carpetas creadas por la app
                shutil.rmtree(folder, ignore_errors=True)

    def remove_scheduled(self, job_id: str) -> None:
        job = next((j for j in self.db.scheduled() if j["id"] == job_id), None)
        if job:
            self._delete_job_files(job)
        self.db.remove_scheduled(job_id)

    # ------------------------------------------------------------ acciones en la bandeja (Gmail/Outlook)
    def box_actions_enabled(self) -> bool:
        st = self.db.settings
        return bool(st.get("box_label") or st.get("box_archive_unimportant") or st.get("box_read_unimportant"))

    def _desired_actions(self, e: dict) -> dict:
        st = self.db.settings
        state = e.get("box_state") or {}
        cat = e.get("category")
        if state.get("archived") or not cat:
            return {}
        act = {}
        if st.get("box_label") and state.get("label") != cat:
            act["label"] = cat
        if cat == "no_importante":
            if st.get("box_read_unimportant") and not state.get("read"):
                act["read"] = True
            if st.get("box_archive_unimportant"):
                act["archive"] = True
        return act

    def pending_box_actions(self) -> int:
        return sum(1 for e in self.db.emails() if self._desired_actions(e))

    def apply_box_actions(self, keys: list[str] | None = None, manual: dict | None = None) -> dict:
        """Aplica en Gmail/Outlook las acciones que tocan (según los ajustes) o las indicadas en `manual`
        (p. ej. {"archive": True}). Devuelve {done, errors}. Nunca borra correos."""
        wanted = set(keys) if keys is not None else None
        by_account: dict[str, list[tuple[dict, dict]]] = {}
        for e in self.db.emails():
            if wanted is not None and e["key"] not in wanted:
                continue
            if manual is not None:
                if (e.get("box_state") or {}).get("archived"):
                    continue
                act = dict(manual)
            else:
                act = self._desired_actions(e)
            if act:
                by_account.setdefault(e["account_id"], []).append((e, act))
        done, errors = 0, []
        for account_id, pairs in by_account.items():
            account = self.db.get_account(account_id)
            if not account:
                continue
            try:
                prov = self.provider(account)
                validity = self.db.sync_state(account_id).get("uidvalidity") if account["type"] == "gmail" else None
                results = prov.apply_actions([{"uid": e["uid"], **act} for e, act in pairs], validity)
            except Exception as ex:  # noqa: BLE001
                errors.append(f"{account['email']}: {ex}")
                continue
            updates = {}
            for e, act in pairs:
                err = results.get(str(e["uid"]), "sin respuesta")
                if err:
                    errors.append(f"{e['subject'][:40]}: {err}")
                    continue
                state = dict(e.get("box_state") or {})
                if act.get("label"):
                    state["label"] = act["label"]
                if act.get("read"):
                    state["read"] = True
                if act.get("archive"):
                    state["archived"] = True
                updates[e["key"]] = {"box_state": state}
                done += 1
            if updates:
                self.db.update_emails_bulk(updates)
        return {"done": done, "errors": errors[:20]}

    def _auto_box_actions(self, keys: list[str]) -> None:
        if not keys or not self.box_actions_enabled():
            return
        result = self.apply_box_actions(keys)
        if result["errors"]:
            self.emit("error", "Acciones en tu bandeja: " + result["errors"][0])

    # ------------------------------------------------------------ envío masivo
    CAMPAIGN_MAX_FAILS = 3  # fallos seguidos antes de pausar (p. ej. contraseña revocada o límite del proveedor)

    def create_campaign(self, name: str, account_id: str, subject: str, body: str,
                        rows: list[dict], delay: float = 3.0, signature: bool = False) -> dict:
        """rows: filas ya validadas (con _email y _status). Solo se envía a las válidas."""
        valid = [r for r in rows if r.get("_status") == "ok"]
        if not valid:
            raise ProviderError("No hay destinatarios válidos.")
        if not self.db.get_account(account_id):
            raise ProviderError("La cuenta ya no existe.")
        stored = [{"email": r["_email"], "vars": {k: v for k, v in r.items() if not str(k).startswith("_")},
                   "status": "pending", "error": "", "sent_at": ""} for r in valid]
        return self.db.add_campaign({"name": name, "account_id": account_id, "subject": subject, "body": body,
                                     "delay": max(0.0, float(delay)), "status": "ready", "note": "",
                                     "rows": stored, "sent": 0, "failed": 0, "signature": bool(signature)})

    def send_test(self, account_id: str, subject: str, body: str, row: dict, signature: bool = False) -> str:
        """Envía la fila de ejemplo a la propia cuenta, para ver cómo queda."""
        account = self.db.get_account(account_id)
        if not account:
            raise ProviderError("La cuenta ya no existe.")
        subj = "[PRUEBA] " + mailmerge.render(subject, row)
        extra = self._signed(account, mailmerge.render(body, row), signature)
        self.provider(account).send(account["email"], subj, extra.pop("body"), **extra)
        self.db.log_sent(account_id, account["email"], subj, True, source="masivo (prueba)")
        return account["email"]

    def start_campaign(self, campaign_id: str) -> None:
        if campaign_id in self._campaign_threads and self._campaign_threads[campaign_id].is_alive():
            return
        stop = threading.Event()
        self._campaign_stop[campaign_id] = stop
        self.db.update_campaign(campaign_id, status="running", note="")
        t = threading.Thread(target=self._run_campaign, args=(campaign_id, stop), daemon=True, name=f"masivo-{campaign_id}")
        self._campaign_threads[campaign_id] = t
        t.start()

    def pause_campaign(self, campaign_id: str) -> None:
        if campaign_id in self._campaign_stop:
            self._campaign_stop[campaign_id].set()
        c = self.db.get_campaign(campaign_id)
        if c and c["status"] in ("running", "ready"):
            self.db.update_campaign(campaign_id, status="paused", note="Pausado por ti.")

    def cancel_campaign(self, campaign_id: str) -> None:
        if campaign_id in self._campaign_stop:
            self._campaign_stop[campaign_id].set()
        self.db.update_campaign(campaign_id, status="cancelled", note="Cancelado por ti.")

    def wait_campaign(self, campaign_id: str, timeout: float = 30) -> None:
        t = self._campaign_threads.get(campaign_id)
        if t:
            t.join(timeout)

    def _run_campaign(self, campaign_id: str, stop: threading.Event) -> None:
        c = self.db.get_campaign(campaign_id)
        if not c:
            return
        account = self.db.get_account(c["account_id"])
        if not account:
            self.db.update_campaign(campaign_id, status="paused", note="La cuenta de envío ya no existe.")
            return
        try:
            prov = self.provider(account)
        except ProviderError as e:
            self.db.update_campaign(campaign_id, status="paused", note=str(e))
            self.emit("campaign", {"id": campaign_id, "done": True, "note": str(e)})
            return
        fails_in_a_row = 0
        sent, failed = c.get("sent", 0), c.get("failed", 0)
        first = True
        for i, row in enumerate(c["rows"]):
            if row["status"] != "pending":
                continue
            if stop.is_set():
                return
            if not first and c["delay"] > 0 and stop.wait(c["delay"]):  # pausa entre correos (anti-spam)
                return
            first = False
            subject = mailmerge.render(c["subject"], row["vars"])
            extra = self._signed(account, mailmerge.render(c["body"], row["vars"]), c.get("signature", False))
            body = extra.pop("body")
            try:
                prov.send(row["email"], subject, body, **extra)
                sent += 1
                fails_in_a_row = 0
                self.db.update_campaign(campaign_id, i, {"status": "sent", "error": "", "sent_at": now_iso()}, sent=sent)
                self.db.log_sent(account["id"], row["email"], subject, True, source="masivo")
            except Exception as e:  # noqa: BLE001 - se registra y se sigue
                failed += 1
                fails_in_a_row += 1
                self.db.update_campaign(campaign_id, i, {"status": "failed", "error": str(e)}, failed=failed)
                self.db.log_sent(account["id"], row["email"], subject, False, str(e), source="masivo")
                if fails_in_a_row >= self.CAMPAIGN_MAX_FAILS:
                    note = (f"Pausado tras {fails_in_a_row} errores seguidos. Último: {e}. "
                            "Revisa la cuenta o el límite diario del proveedor y reanúdalo.")
                    self.db.update_campaign(campaign_id, status="paused", note=note)
                    self.emit("campaign", {"id": campaign_id, "done": True, "note": note})
                    return
            self.emit("campaign", {"id": campaign_id, "done": False})
        self.db.update_campaign(campaign_id, status="done",
                                note=f"Terminado: {sent} enviados, {failed} con error.")
        self.emit("campaign", {"id": campaign_id, "done": True, "sent": sent, "failed": failed, "name": c["name"]})

    def retry_failed(self, campaign_id: str) -> int:
        c = self.db.get_campaign(campaign_id)
        if not c:
            return 0
        n = 0
        for i, row in enumerate(c["rows"]):
            if row["status"] == "failed":
                self.db.update_campaign(campaign_id, i, {"status": "pending", "error": ""})
                n += 1
        if n:
            self.db.update_campaign(campaign_id, failed=max(0, c.get("failed", 0) - n), status="paused",
                                    note=f"{n} fila(s) con error listas para reintentar.")
        return n

    def export_campaign_csv(self, campaign_id: str, path: str) -> None:
        import csv as _csv

        c = self.db.get_campaign(campaign_id)
        if not c:
            raise ProviderError("El envío ya no existe.")
        labels = {"pending": "Pendiente", "sent": "Enviado", "failed": "Error"}
        var_cols = list(c["rows"][0]["vars"].keys()) if c["rows"] else []
        with open(path, "w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig: Excel lo abre bien
            w = _csv.writer(f, delimiter=";")
            w.writerow([*var_cols, "estado", "enviado_el", "error"])
            for r in c["rows"]:
                w.writerow([*(r["vars"].get(k, "") for k in var_cols), labels.get(r["status"], r["status"]),
                            r.get("sent_at", ""), r.get("error", "")])

    # ------------------------------------------------------------ preguntar a tus correos
    def ask(self, question: str) -> dict:
        from . import ask as ask_mod

        question = (question or "").strip()
        if len(question) < 3:
            raise AIError("Escribe una pregunta.")
        an = self.analyzer()
        if not an.uses_ai:
            raise AIError("Para preguntar a tus correos hace falta IA: elige Claude u Ollama en Configuración.")
        if self._paid_ai_blocked(an):
            raise AIError("Alcanzaste el presupuesto mensual de IA. Súbelo en 'Uso de IA' para seguir.")
        sources = ask_mod.select_emails(question, self.db.emails())
        if not sources:
            return {"answer": "Todavía no hay correos guardados para responder.", "sources": [], "label": an.label}
        before = self.db.ai_usage_summary(1)["today"]["cost"]
        answer = an.answer_question(question, sources)
        if an.provider == "claude":
            self.check_budget_warnings()
        cost = self.db.ai_usage_summary(1)["today"]["cost"] - before
        return {"answer": answer, "label": an.label, "cost": max(cost, 0.0),
                "sources": [{"key": e["key"], "from": e.get("from", ""), "subject": e.get("subject", ""),
                             "date": e.get("date", "")} for e in sources]}

    # ------------------------------------------------------------ tareas
    def tasks_due(self, today=None, days: int = 1) -> list[dict]:
        """Tareas pendientes vencidas o que vencen hoy o en los próximos `days` días."""
        from datetime import date

        today = today or date.today()
        limit = (today + timedelta(days=days)).isoformat()
        return [t for t in self.db.tasks("pending") if t["due"] and t["due"] <= limit]

    def check_task_reminders(self, today=None) -> list[dict]:
        """Avisa una vez al día de las tareas vencidas o que vencen hoy o mañana."""
        from datetime import date

        today = today or date.today()
        due = [t for t in self.tasks_due(today) if t.get("notified") != today.isoformat()]
        for t in due:
            self.db.update_task(t["id"], notified=today.isoformat())
        if due:
            self.emit("tasks_due", {"tasks": due, "today": today.isoformat()})
        return due

    # ------------------------------------------------------------ vencimientos de gastos
    def expenses_due(self, today=None, days: int | None = None) -> list[dict]:
        """Gastos por pagar con fecha de vencimiento vencida o dentro de `days` días (ajuste)."""
        from datetime import date

        today = today or date.today()
        if days is None:
            days = int(self.db.settings.get("expense_remind_days", 3) or 0)
        if days <= 0:
            return []
        limit = (today + timedelta(days=days)).isoformat()
        out = [x for x in self.db.expenses() if x.get("status") == "por_pagar" and x.get("due_date")
               and x["due_date"] <= limit]
        return sorted(out, key=lambda x: x["due_date"])

    def check_expense_reminders(self, today=None) -> list[dict]:
        """Avisa una vez por vencimiento (y otra vez el mismo día en que vence)."""
        from datetime import date

        today = today or date.today()
        due = []
        for x in self.expenses_due(today):
            mark = x["due_date"] + ("!" if x["due_date"] <= today.isoformat() else "")
            if x.get("reminded_due") != mark:
                self.db.mark_expense_reminded(x["id"], mark)
                due.append({**x, "days_left": (date.fromisoformat(x["due_date"]) - today).days})
        if due:
            self.emit("expenses_due", due)
        return due

    # ------------------------------------------------------------ resumen diario
    def build_digest(self, hours: int = 24) -> dict:
        """Arma el resumen con los correos de las últimas `hours` horas (sin IA)."""
        since = (datetime.now() - timedelta(hours=hours)).replace(microsecond=0).isoformat()
        recent = [e for e in self.db.emails() if (e.get("date") or "") >= since]
        counts = {c: 0 for c in ("importante", "poco_importante", "no_importante", None)}
        for e in recent:
            counts[e.get("category")] = counts.get(e.get("category"), 0) + 1
        important = [{"key": e["key"], "from": e.get("from", ""), "subject": e.get("subject", ""),
                      "summary": e.get("summary", ""), "date": e.get("date", "")}
                     for e in recent if e.get("category") == "importante"]
        tasks_due = [{"id": t["id"], "description": t["description"], "due": t["due"], "kind": t["kind"],
                      "email_key": t.get("email_key", "")} for t in self.tasks_due(days=2)]
        bills = [{"company": x.get("company", ""), "amount": x.get("amount", 0), "currency": x.get("currency", ""),
                  "due_date": x["due_date"]} for x in self.expenses_due()]
        return {"created": now_iso(), "date": datetime.now().date().isoformat(), "hours": hours,
                "total": len(recent), "counts": {str(k): v for k, v in counts.items()},
                "important": important, "tasks_due": tasks_due, "bills_due": bills, "intro": "", "intro_by": ""}

    def generate_digest(self, send_email: bool | None = None) -> dict:
        digest = self.build_digest()
        an = self.analyzer()
        if digest["important"] and an.uses_ai and not self._paid_ai_blocked(an):
            try:
                digest["intro"] = an.digest_intro(digest["important"])
                digest["intro_by"] = an.label
            except AIError as e:
                digest["intro_error"] = str(e)
        self.db.add_digest(digest)
        self.db.set_setting("last_digest_date", digest["date"])
        st = self.db.settings
        if send_email if send_email is not None else st.get("digest_email"):
            try:
                self._email_digest(digest)
                digest["emailed"] = True
            except Exception as e:  # noqa: BLE001
                digest["email_error"] = str(e)
        self.emit("digest", digest)
        return digest

    def digest_text(self, digest: dict) -> str:
        c = digest["counts"]
        lines = [f"Resumen de tus correos — {digest['date']}", ""]
        if digest.get("intro"):
            lines += [digest["intro"], ""]
        lines.append(f"Últimas {digest['hours']} horas: {digest['total']} correos — "
                     f"{c.get('importante', 0)} importantes, {c.get('poco_importante', 0)} poco importantes, "
                     f"{c.get('no_importante', 0)} no importantes.")
        if digest.get("tasks_due"):
            lines += ["", "TAREAS QUE VENCEN:"]
            for t in digest["tasks_due"]:
                lines.append(f"• {t['description']} — vence {t['due']}")
        if digest.get("bills_due"):
            lines += ["", "CUENTAS POR PAGAR QUE VENCEN:"]
            for b in digest["bills_due"]:
                amount = f"{b['amount']:,.2f}".rstrip("0").rstrip(".").replace(",", "·").replace(".", ",").replace("·", ".")
                lines.append(f"• {b['company']} — {amount} {b['currency']} — vence {b['due_date']}")
        if digest["important"]:
            lines += ["", "IMPORTANTES:"]
            for e in digest["important"]:
                lines.append(f"• {e['subject']} — {e['from']}")
                if e.get("summary"):
                    lines.append(f"  {e['summary']}")
        else:
            lines += ["", "No llegaron correos importantes."]
        lines += ["", "— Enviado por CorreoIA"]
        return "\n".join(lines)

    def _email_digest(self, digest: dict) -> None:
        accounts = self.db.accounts()
        acc = self.db.get_account(self.db.settings.get("digest_account") or "") or (accounts[0] if accounts else None)
        if not acc:
            raise ProviderError("No hay una cuenta para enviar el resumen.")
        n = digest["counts"].get("importante", 0)
        subject = f"Resumen de correos {digest['date']}: {n} importante{'s' if n != 1 else ''}"
        self.provider(acc).send(acc["email"], subject, self.digest_text(digest))
        self.db.log_sent(acc["id"], acc["email"], subject, True, source="resumen diario")

    def digest_due(self, now: datetime | None = None) -> bool:
        st = self.db.settings
        if not st.get("digest_enabled", True) or not self.db.accounts():
            return False
        now = now or datetime.now()
        try:
            hh, mm = (int(x) for x in (st.get("digest_time") or "08:00").split(":"))
        except ValueError:
            hh, mm = 8, 0
        return now.time() >= now.replace(hour=hh, minute=mm).time() and st.get("last_digest_date") != now.date().isoformat()

    # ------------------------------------------------------------ respaldo automático
    AUTO_BACKUP_PREFIX = "CorreoIA-auto-"
    AUTO_BACKUP_DAYS = {"diario": 1, "semanal": 7}

    def auto_backup_due(self, now: datetime | None = None) -> bool:
        st = self.db.settings
        if not st.get("auto_backup_enabled") or not st.get("auto_backup_dir"):
            return False
        now = now or datetime.now()
        days = self.AUTO_BACKUP_DAYS.get(st.get("auto_backup_freq") or "semanal", 7)
        last = st.get("last_auto_backup")
        if not last:
            return True
        try:
            return now - datetime.fromisoformat(last) >= timedelta(days=days) - timedelta(minutes=30)
        except ValueError:
            return True

    def run_auto_backup(self, now: datetime | None = None) -> dict:
        """Crea un respaldo (sin contraseñas) en la carpeta elegida y borra los más antiguos."""
        from . import backup

        st = self.db.settings
        folder = Path(st.get("auto_backup_dir") or "")
        now = now or datetime.now()
        result = {"date": now.replace(microsecond=0).isoformat(), "path": "", "error": "", "removed": 0}
        try:
            if not str(folder) or not folder.is_dir():
                raise OSError(f"La carpeta de respaldo no existe: {folder}")
            path = folder / f"{self.AUTO_BACKUP_PREFIX}{now:%Y-%m-%d_%H%M}{backup.EXTENSION}"
            backup.create(self.db, self.env, path)
            result["path"] = str(path)
            keep = max(1, int(st.get("auto_backup_keep") or 5))
            old = sorted(folder.glob(f"{self.AUTO_BACKUP_PREFIX}*{backup.EXTENSION}"), reverse=True)[keep:]
            for f in old:
                try:
                    f.unlink()
                    result["removed"] += 1
                except OSError:
                    pass
        except Exception as e:  # noqa: BLE001 - se informa al usuario
            result["error"] = str(e)
        self.db.set_setting("last_auto_backup", result["date"])
        self.db.set_setting("last_auto_backup_result", result)
        self.emit("auto_backup", result)
        return result

    def budget_state(self) -> dict:
        st = self.db.settings
        budget = float(st.get("monthly_budget_usd") or 0)
        spent = self.db.ai_usage_summary(1)["month"]["cost"]
        pct = spent / budget * 100 if budget > 0 else 0.0
        return {"budget": budget, "spent": spent, "pct": pct,
                "exceeded": budget > 0 and spent >= budget,
                "blocked": budget > 0 and spent >= budget and st.get("budget_action", "stop") == "stop"}

    def check_budget_warnings(self) -> None:
        """Avisa una sola vez por mes al pasar el 80 % y el 100 % del presupuesto."""
        b = self.budget_state()
        if b["budget"] <= 0:
            return
        month = datetime.now().strftime("%Y-%m")
        warned = self.db.settings.get("budget_warned", "")
        level = 100 if b["pct"] >= 100 else 80 if b["pct"] >= 80 else 0
        if not level:
            return
        tag = f"{month}:{level}"
        if warned == tag or (level == 80 and warned == f"{month}:100"):
            return
        self.db.set_setting("budget_warned", tag)
        spent, budget = pricing.fmt_usd(b["spent"]), pricing.fmt_usd(b["budget"])
        if level == 100:
            extra = ("La IA de pago queda en pausa hasta el próximo mes (se usan reglas básicas). "
                     "Puedes subir el presupuesto en 'Uso de IA'." if b["blocked"]
                     else "Se seguirá usando la API porque elegiste 'solo avisar'.")
            self.emit("budget", {"level": 100, "message": f"Presupuesto mensual alcanzado: {spent} de {budget}. {extra}"})
        else:
            self.emit("budget", {"level": 80, "message": f"Has usado el {b['pct']:.0f} % del presupuesto mensual de IA ({spent} de {budget})."})

    def estimate_pending(self, extra_keys: list[str] | None = None) -> dict:
        """Estimación de lo que costaría analizar los pendientes (más extra_keys si se van a re-analizar)."""
        extra = set(extra_keys or [])
        emails = [e for e in self.db.emails() if e.get("category") is None or e["key"] in extra]
        an = self.analyzer()
        est = an.estimate(emails)
        est.update(count=len(emails), provider=an.provider, label=an.label)
        return est

    def all_email_keys(self) -> list[str]:
        return [e["key"] for e in self.db.emails()]

    def provider(self, account: dict):
        if account["type"] == "gmail":
            pwd = self.env.get(se.gmail_password_key(account["id"]))
            if not pwd:
                raise ProviderError(f"Falta la contraseña de aplicación de {account['email']}.")
            return GmailProvider(account["email"], pwd, account.get("name", ""),
                                 read_pdfs=bool(self.db.settings.get("read_pdfs", True)))
        if account["type"] == "outlook":
            key = se.outlook_cache_key(account["id"])
            return OutlookProvider(
                account["email"],
                self.env.get(se.OUTLOOK_CLIENT_ID) or "",
                self.env.get(key),
                on_cache_change=lambda data: self.env.set(key, data),
                read_pdfs=bool(self.db.settings.get("read_pdfs", True)),
            )
        raise ProviderError(f"Tipo de cuenta desconocido: {account['type']}")

    # ------------------------------------------------------------ adjuntos recibidos
    OPENED_DIR = "adjuntos_abiertos"

    def _email_provider(self, key: str):
        e = next((x for x in self.db.emails() if x["key"] == key), None)
        if not e:
            raise ProviderError("El correo ya no está guardado en CorreoIA.")
        account = self.db.get_account(e["account_id"])
        if not account:
            raise ProviderError("La cuenta de este correo ya no está en CorreoIA.")
        validity = self.db.sync_state(account["id"]).get("uidvalidity") if account["type"] == "gmail" else None
        return e, self.provider(account), validity

    def email_attachments(self, key: str, refresh: bool = False) -> list[dict]:
        """Adjuntos de un correo. Los correos recibidos antes de la 1.4.2 no los tienen guardados:
        se consultan una vez al proveedor y se guardan."""
        e = next((x for x in self.db.emails() if x["key"] == key), None)
        if e and isinstance(e.get("attachments"), list) and not refresh:
            return e["attachments"]
        e, prov, validity = self._email_provider(key)
        atts = prov.list_attachments(e["uid"], validity, e.get("message_id", ""))
        self.db.update_email(key, attachments=atts)
        return atts

    def download_attachment(self, key: str, att: dict) -> tuple[str, bytes]:
        e, prov, validity = self._email_provider(key)
        name, data = prov.download_attachment(e["uid"], att["id"], validity, e.get("message_id", ""))
        return safe_filename(att.get("name") or name), data

    def save_attachment(self, key: str, att: dict, dest: str) -> str:
        _name, data = self.download_attachment(key, att)
        Path(dest).write_bytes(data)
        return dest

    def open_attachment(self, key: str, att: dict) -> str:
        """Descarga el adjunto a una carpeta propia de la app y devuelve la ruta para abrirlo."""
        import uuid

        if is_dangerous(att.get("name", "")):
            raise ProviderError("Por seguridad, este tipo de archivo no se abre desde CorreoIA. Usa «Guardar».")
        name, data = self.download_attachment(key, att)
        folder = paths.data_dir() / self.OPENED_DIR / uuid.uuid4().hex[:10]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        path.write_bytes(data)
        return str(path)

    def _cleanup_opened_attachments(self, max_age_hours: int = 48) -> None:
        import shutil

        root = paths.data_dir() / self.OPENED_DIR
        if not root.is_dir():
            return
        limit = time.time() - max_age_hours * 3600
        for d in root.iterdir():
            try:
                if d.stat().st_mtime < limit:
                    shutil.rmtree(d, ignore_errors=True) if d.is_dir() else d.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------ estafas (phishing)
    def _prepare_new_email(self, e: dict, trusted: set[str]) -> None:
        """Al recibir: revisión de estafas sin IA. Los enlaces se guardan (1.6.1) para poder abrirlos."""
        if self.db.settings.get("detect_scams", True):
            e["risk_h"] = phishing.analyze(e, trusted)
            e["risk"] = {"level": e["risk_h"]["level"], "reasons": e["risk_h"]["reasons"]}
        e["links"] = clean_links(e.get("links"))

    def backfill_risk(self) -> int:
        """Correos anteriores a la 1.5.0: revisión de estafas sin IA con lo que se tiene guardado."""
        if not self.db.settings.get("detect_scams", True):
            return 0
        trusted = self._trusted()
        own = self._own_addresses()
        fix = not self.db.settings.get("risk_fix_v")
        updates = {}
        for e in self.db.emails():
            risk = e.get("risk")
            if risk is None:
                r = phishing.analyze(e, trusted)
                updates[e["key"]] = {"risk": {"level": r["level"], "reasons": r["reasons"]}}
            elif fix and risk.get("level") and not risk.get("dismissed"):
                # 1.5.1: corrige avisos falsos de la 1.5.0 (correos propios, o solo la IA con nivel medio)
                heur = e.get("risk_h") or {}
                reasons = risk.get("reasons", [])
                ai_only = (heur.get("score") == 0 if heur else reasons and all(r.startswith("IA:") for r in reasons))
                if sender_address(e.get("from", "")) in own or (risk["level"] == "medio" and ai_only):
                    updates[e["key"]] = {"risk": {"level": "", "reasons": []}}
        if fix:
            self.db.set_setting("risk_fix_v", 1)
        if updates:
            self.db.update_emails_bulk(updates)
        return len(updates)

    def _own_addresses(self) -> set[str]:
        return {a["email"].lower() for a in self.db.accounts() if a.get("email")}

    def _trusted(self) -> set[str]:
        """Remitentes de confianza: los marcados por el usuario y sus propias cuentas."""
        return set(self.db.trusted_senders()) | self._own_addresses()

    def mark_not_scam(self, key: str, trust_sender: bool = True) -> None:
        e = self._email(key)
        self.db.update_email(key, risk={"level": "", "reasons": [], "dismissed": True})
        if trust_sender and e:
            self.db.add_trusted_sender(sender_address(e.get("from", "")))

    def email_links(self, key: str) -> list[dict]:
        """Enlaces de un correo. Los recibidos antes de la 1.6.1 no los tienen guardados: se piden una
        vez al proveedor (si falla, se usan las direcciones web escritas en el texto)."""
        from .providers.base import links_in_text

        e = self._email(key)
        if not e:
            return []
        if isinstance(e.get("links"), list):
            return e["links"]
        try:
            e, prov, validity = self._email_provider(key)
            links = clean_links(prov.message_details(e["uid"], validity, e.get("message_id", "")).get("links"))
        except Exception:  # noqa: BLE001 - sin conexión o correo borrado: lo que haya en el texto
            return links_in_text(e.get("body", ""))
        self.db.update_email(key, links=links)
        return links

    def _email(self, key: str) -> dict | None:
        return next((x for x in self.db.emails() if x["key"] == key), None)

    # ------------------------------------------------------------ PDF y datos extra de correos anteriores
    def read_email_details(self, key: str) -> dict:
        """Trae del proveedor los datos que la 1.5.0 guarda al recibir (texto de PDF, cabeceras,
        enlaces) para un correo anterior. Devuelve {pdfs: n}."""
        from .providers.base import append_pdf_texts

        e, prov, validity = self._email_provider(key)
        d = prov.message_details(e["uid"], validity, e.get("message_id", ""))
        pdfs = d.pop("pdf_texts", [])
        fields = {k: v for k, v in d.items() if k != "links" and v not in (None, "")}
        fields["links"] = clean_links(d.get("links"))
        if self.db.settings.get("detect_scams", True) and not (e.get("risk") or {}).get("dismissed"):
            heur = phishing.analyze({**e, **d}, self._trusted())
            fields["risk_h"] = heur
            fields["risk"] = {"level": heur["level"], "reasons": heur["reasons"]}
        fields["details_v"] = 1
        self.db.update_email(key, **fields)
        if pdfs:
            self.db.set_body(key, append_pdf_texts(e.get("body", ""), pdfs))
        return {"pdfs": len(pdfs)}

    def read_pdfs_and_reanalyze(self, key: str) -> dict:
        info = self.read_email_details(key)
        if info["pdfs"]:
            self.reanalyze([key])
        return info

    # ------------------------------------------------------------ gastos y envíos
    def expense_candidates(self, days: int = 120) -> list[str]:
        """Correos de los últimos `days` días, analizados antes de la 1.5.0, que podrían ser gastos o envíos."""
        since = (datetime.now() - timedelta(days=days)).isoformat()
        out = []
        for e in self.db.emails():
            if e.get("extras_v") or (e.get("date") or "") < since or e.get("category") == "no_importante":
                continue
            text = f'{e.get("subject", "")} {e.get("body", "")[:1500]} ' \
                   f'{" ".join(a.get("name", "") for a in e.get("attachments") or [])}'.lower()
            if any(w in text for w in EXPENSE_WORDS):
                out.append(e["key"])
        return out

    @staticmethod
    def expense_totals(expenses: list[dict]) -> dict[str, float]:
        totals: dict[str, float] = {}
        for x in expenses:
            totals[x.get("currency") or "CLP"] = totals.get(x.get("currency") or "CLP", 0.0) + float(x.get("amount") or 0)
        return totals

    def export_expenses(self, path: str, expenses: list[dict]) -> str:
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = "Gastos"
        ws.append(["Fecha", "Empresa", "Tipo", "Monto", "Moneda", "Estado", "Correo"])
        for c in ws[1]:
            c.font = Font(bold=True)
        for x in expenses:
            ws.append([x.get("date", ""), x.get("company", ""), x.get("kind", ""), float(x.get("amount") or 0),
                       x.get("currency", ""), "Pagado" if x.get("status") == "pagado" else "Por pagar",
                       x.get("email_subject", "")])
        ws.append([])
        for cur, total in self.expense_totals(expenses).items():
            ws.append(["", "TOTAL", "", total, cur])
            ws.cell(ws.max_row, 2).font = Font(bold=True)
        for col, width in zip("ABCDEFG", (12, 30, 12, 14, 8, 12, 50)):
            ws.column_dimensions[col].width = width
        wb.save(path)
        return path

    # ------------------------------------------------------------ limpieza de suscripciones
    def sender_stats(self, min_count: int = 2) -> list[dict]:
        """Remitentes ordenados por cuántos correos te envían, con datos para decidir si limpiarlos."""
        groups: dict[str, dict] = {}
        month_ago = (datetime.now() - timedelta(days=30)).isoformat()
        for e in self.db.emails():
            addr = sender_address(e.get("from", ""))
            if not addr:
                continue
            g = groups.setdefault(addr, {"sender": addr, "name": e.get("from", ""), "count": 0, "last_month": 0,
                                         "unimportant": 0, "important": 0, "last": "", "keys": [],
                                         "unsubscribe": None, "risky": False, "archived": 0})
            g["count"] += 1
            g["keys"].append(e["key"])
            g["last_month"] += (e.get("date") or "") >= month_ago
            g["unimportant"] += e.get("category") == "no_importante"
            g["important"] += e.get("category") == "importante"
            g["archived"] += bool((e.get("box_state") or {}).get("archived"))
            g["risky"] |= (e.get("risk") or {}).get("level") == "alto"
            if (e.get("date") or "") > g["last"]:
                g["last"] = e.get("date") or ""
                g["name"] = e.get("from", "")
            if e.get("list_unsubscribe") and not g["unsubscribe"]:
                g["unsubscribe"] = e["list_unsubscribe"]
        unsub = self.db.unsubscribed()
        out = []
        for g in groups.values():
            if g["count"] < min_count:
                continue
            g["unsubscribed"] = unsub.get(g["sender"], "")
            g["newsletter"] = bool(g["unsubscribe"]) or g["unimportant"] >= g["count"] / 2
            out.append(g)
        out.sort(key=lambda g: (not g["newsletter"], -g["count"]))
        return out

    def unsubscribe(self, sender: str, confirm_mailto: bool = True) -> dict:
        """Darse de baja de un remitente. Devuelve {action: done | open | sent | none | risky, url?, detail}."""
        import requests

        emails = sorted((e for e in self.db.emails() if sender_address(e.get("from", "")) == sender),
                        key=lambda e: e.get("date") or "", reverse=True)
        if not emails:
            return {"action": "none", "detail": "No hay correos de ese remitente."}
        if any((e.get("risk") or {}).get("level") == "alto" for e in emails):
            return {"action": "risky", "detail": "Este remitente parece una estafa: darse de baja le confirmaría que tu "
                                                 "dirección existe. Mejor archívalo o márcalo como No importante."}
        info = next((e["list_unsubscribe"] for e in emails if e.get("list_unsubscribe")), None)
        if info is None:
            e = emails[0]
            try:
                _e, prov, validity = self._email_provider(e["key"])
                info = prov.unsubscribe_info(e["uid"], validity, e.get("message_id", ""))
            except ProviderError:
                info = None
            if info:
                self.db.update_email(e["key"], list_unsubscribe=info)
        if not info:
            return {"action": "none", "detail": "Este remitente no ofrece una forma automática de darse de baja. "
                                                "Busca el enlace «darse de baja» al final de uno de sus correos."}
        if info.get("one_click") and info.get("url"):
            try:
                r = requests.post(info["url"], data={"List-Unsubscribe": "One-Click"}, timeout=20)
                if r.status_code < 400:
                    self.db.mark_unsubscribed(sender)
                    return {"action": "done", "detail": "Listo: te diste de baja. Pueden pasar unos días hasta que "
                                                        "dejen de llegar."}
            except requests.RequestException:
                pass
        if info.get("url"):
            self.db.mark_unsubscribed(sender)
            return {"action": "open", "url": info["url"],
                    "detail": "Se abrirá la página del remitente para que confirmes la baja."}
        if info.get("mailto"):
            to, subject, body = mailto_parts(info["mailto"])
            if not confirm_mailto:
                return {"action": "mailto", "to": to, "detail": f"Se enviará un correo de baja a {to}."}
            account_id = emails[0]["account_id"]
            ok, errors = self.send(account_id, to, subject, body, source="baja")
            if ok:
                self.db.mark_unsubscribed(sender)
                return {"action": "sent", "detail": f"Se envió la solicitud de baja a {to}."}
            raise ProviderError(errors[0] if errors else "No se pudo enviar la solicitud de baja.")
        return {"action": "none", "detail": "No se encontró una forma de darse de baja."}

    def keys_from_sender(self, sender: str) -> list[str]:
        return [e["key"] for e in self.db.emails() if sender_address(e.get("from", "")) == sender]

    # ------------------------------------------------------------ posponer correos
    def snooze(self, key: str, until: datetime | None) -> None:
        if until is None:
            self.db.update_email(key, snoozed_until="", resurfaced="")
        else:
            self.db.update_email(key, snoozed_until=until.replace(second=0, microsecond=0).isoformat(), resurfaced="")

    def check_snoozed(self, now: datetime | None = None) -> list[dict]:
        now_s = (now or datetime.now()).replace(microsecond=0).isoformat()
        due = [e for e in self.db.emails() if e.get("snoozed_until") and e["snoozed_until"] <= now_s]
        if due:
            self.db.update_emails_bulk({e["key"]: {"snoozed_until": "", "resurfaced": now_s} for e in due})
            self.emit("snoozed_due", [{"key": e["key"], "subject": e.get("subject", ""), "from": e.get("from", "")}
                                      for e in due])
        return due

    # ------------------------------------------------------------ correos sin respuesta
    def _create_followup(self, account_id: str, to: list[str], subject: str, days: int, message_id: str = "") -> dict:
        now = datetime.now().replace(microsecond=0)
        return self.db.add_followup(account_id=account_id, to=[t.lower() for t in to], subject=subject,
                                    message_id=message_id or "", sent_at=now.isoformat(),
                                    due=(now + timedelta(days=days)).isoformat(), days=days)

    def check_replies(self) -> int:
        """Marca como respondidos los seguimientos que ya tienen respuesta en la bandeja.
        No cuenta la copia del propio correo enviado (si te lo enviaste a ti o con copia), ni otros
        correos tuyos que no sean una respuesta."""
        own = self._own_addresses()
        keys = {e["key"]: e for e in self.db.emails()}
        # 1.5.1: reabre los que la 1.5.0 dio por respondidos con la copia del propio correo
        for f in self.db.followups("replied"):
            e = keys.get(f.get("replied_key", ""))
            if e and not self._is_reply(f, e, own):
                self.db.update_followup(f["id"], status="pending", replied_key="", replied_at="")
        pending = self.db.followups("pending")
        if not pending:
            return 0
        emails = list(keys.values())
        found = 0
        for f in pending:
            for e in emails:
                if (e.get("date") or "") < f["sent_at"][:16] or e["account_id"] != f["account_id"]:
                    continue
                if self._is_reply(f, e, own):
                    self.db.update_followup(f["id"], status="replied", replied_key=e["key"],
                                            replied_at=e.get("date", ""))
                    found += 1
                    break
        return found

    @staticmethod
    def _is_reply(f: dict, e: dict, own: set[str]) -> bool:
        from .providers.base import has_reply_prefix, normalize_subject

        mid = f.get("message_id") or ""
        if mid and e.get("message_id") == mid:
            return False  # es el mismo correo que enviaste
        if mid and mid in f'{e.get("in_reply_to", "")} {e.get("references", "")}':
            return True
        sender = sender_address(e.get("from", ""))
        subj = normalize_subject(f["subject"])
        same_subject = normalize_subject(e.get("subject", "")) == subj or not subj
        if sender in own:
            # un correo tuyo solo cuenta si de verdad es una respuesta (te escribiste a ti mismo)
            return sender in f["to"] and same_subject and has_reply_prefix(e.get("subject", "")) \
                and not has_reply_prefix(f["subject"])
        return sender in f["to"] and same_subject

    def check_followups_due(self, now: datetime | None = None) -> list[dict]:
        now = now or datetime.now()
        today = now.date().isoformat()
        due = [f for f in self.db.followups("pending") if f["due"] <= now.isoformat() and f.get("notified") != today]
        for f in due:
            self.db.update_followup(f["id"], notified=today)
        if due:
            self.emit("followups_due", due)
        return due

    # ------------------------------------------------------------ cuentas
    def add_gmail(self, email: str, app_password: str, name: str = "") -> dict:
        if self.db.find_account("gmail", email):
            raise ProviderError(f"La cuenta {email} ya está agregada.")
        GmailProvider(email, app_password, name).test()  # valida antes de guardar
        acc = self.db.add_account("gmail", email, name)
        self.env.set(se.gmail_password_key(acc["id"]), app_password.replace(" ", ""))
        return acc

    def outlook_begin(self, email: str) -> tuple[OutlookProvider, dict]:
        prov = OutlookProvider(email, self.env.get(se.OUTLOOK_CLIENT_ID) or "", None)
        return prov, prov.start_device_login()

    def outlook_finish(self, prov: OutlookProvider, flow: dict, name: str = "") -> dict:
        real_email = prov.finish_device_login(flow)
        existing = self.db.find_account("outlook", real_email)
        if existing:  # ya estaba: solo se renueva la sesión
            self.env.set(se.outlook_cache_key(existing["id"]), prov.cache.serialize())
            return existing
        acc = self.db.add_account("outlook", real_email, name)
        self.env.set(se.outlook_cache_key(acc["id"]), prov.cache.serialize())
        return acc

    def remove_account(self, account_id: str) -> None:
        self.db.remove_account(account_id)
        self.env.delete(se.gmail_password_key(account_id))
        self.env.delete(se.outlook_cache_key(account_id))

    # ------------------------------------------------------------ recibir
    def sync_account(self, account: dict) -> int:
        prov = self.provider(account)
        state = self.db.sync_state(account["id"])
        limit = int(self.db.settings.get("fetch_limit", 50))
        if account["type"] == "gmail":
            last_uid = state.get("last_uid")
            emails, last, validity = prov.fetch(last_uid, limit, state.get("uidvalidity"))
            new_state = {"last_uid": last, "uidvalidity": validity}
        else:
            emails, last = prov.fetch(state.get("last_date"), limit)
            new_state = {"last_date": last}
        trusted = self._trusted()
        for e in emails:
            e["account_id"] = account["id"]
            self._prepare_new_email(e, trusted)
        added = self.db.add_emails(emails)
        # El estado se guarda después de los correos: si algo falla antes, la próxima revisión los vuelve a traer
        self.db.set_sync_state(account["id"], last_sync=now_iso(), **new_state)
        return added

    def sync_all(self, analyze: bool | None = None) -> dict:
        """Sincroniza todas las cuentas. Seguro de llamar desde cualquier hilo."""
        if not self._sync_lock.acquire(blocking=False):
            return {"skipped": True}
        try:
            self.emit("status", "Revisando bandejas…")
            before = {e["key"] for e in self.db.emails()}
            total, errors = 0, []
            for acc in self.db.accounts():
                try:
                    n = self.sync_account(acc)
                    total += n
                except ProviderError as e:
                    errors.append(f"{acc['email']}: {e}")
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{acc['email']}: {e}")
                    traceback.print_exc()
            if analyze is None:
                analyze = self.db.settings.get("auto_analyze", True)
            analyzed = self.analyze_pending() if analyze else 0
            try:
                self.check_replies()
            except Exception:  # noqa: BLE001 - nunca debe impedir la revisión
                traceback.print_exc()
            important = [e for e in self.db.emails(category="importante") if e["key"] not in before]
            result = {"new": total, "analyzed": analyzed, "errors": errors,
                      "important": [{"key": e["key"], "subject": e["subject"], "from": e["from"],
                                     "summary": e.get("summary", ""), "risk": (e.get("risk") or {}).get("level", "")}
                                    for e in important]}
            self.emit("synced", result)
            return result
        finally:
            self._sync_lock.release()

    def analyze_pending(self) -> int:
        if not self._analyze_lock.acquire(blocking=False):
            self.emit("status", "Ya hay un análisis en curso…")
            return 0
        try:
            return self._analyze_pending()
        finally:
            self._analyze_lock.release()

    def _analyze_pending(self) -> int:
        pending = self.db.pending_analysis()
        if not pending:
            return 0
        analyzer = self.analyzer()
        if analyzer.provider == "claude" and self.budget_state()["blocked"]:
            analyzer = self.analyzer("rules")
        self.emit("status", f"Analizando {len(pending)} correos ({analyzer.label})…")
        results: dict[str, dict] = {}
        chunk = BATCH_SIZE if analyzer.provider == "claude" else 4
        try:
            for i in range(0, len(pending), chunk):
                part = pending[i:i + chunk]
                results.update(analyzer.analyze(part))
                part_keys = {e["key"] for e in part}
                # Guardado parcial (sin tareas, gastos ni envíos: esos van a sus listas al final)
                self.db.update_emails_bulk({k: {f: x for f, x in v.items() if f not in EXTRA_FIELDS}
                                            for k, v in results.items() if k in part_keys})
                self.emit("status", f"Analizando correos ({analyzer.label})… {min(i + chunk, len(pending))}/{len(pending)}")
                if analyzer.provider == "claude":
                    self.check_budget_warnings()
                    if self.budget_state()["blocked"]:
                        analyzer = self.analyzer("rules")  # presupuesto agotado a mitad del análisis
        except AIError as e:
            self.emit("error", f"IA: {e}. Los correos restantes se analizaron con reglas básicas.")
        rest = [e for e in pending if e["key"] not in results]
        if rest:
            results.update(Analyzer("rules").analyze(rest))
        # Tareas, gastos y envíos van a sus propias listas (no se guardan dentro del correo)
        extras = {k: {f: r.pop(f) for f in EXTRA_FIELDS if f in r} for k, r in results.items()}
        by_key = {e["key"]: e for e in pending}
        detect = self.db.settings.get("detect_scams", True)
        trusted = self._trusted()
        for k, r in results.items():
            e = by_key.get(k)
            if not e:
                continue
            if e.get("manual_category"):
                r.update(category=e["manual_category"], reason="Asignado manualmente", manual_category="")
            x = extras.get(k, {})
            if (e.get("risk") or {}).get("dismissed"):
                pass
            elif detect:
                heur = e.get("risk_h") or phishing.analyze(e, trusted)
                r["risk"] = phishing.combine(heur, x.get("ai_risk", ""), x.get("ai_risk_reason", ""))
            else:
                r["risk"] = {"level": "", "reasons": []}
            if "expense" in x:
                r["extras_v"] = 1  # analizado con gastos y envíos (1.5.0)
        rule_side = self._apply_user_rules(results, by_key)
        self.db.update_emails_bulk(results)
        for k, x in extras.items():
            e = by_key.get(k)
            if not e:
                continue
            if x.get("tasks") is not None:
                self.db.set_email_tasks(e, x["tasks"])
            if "expense" in x:
                self.db.set_email_expense(e, x["expense"])
            if x.get("shipment"):
                ship, changed = self.db.upsert_shipment(e, x["shipment"])
                if changed and ship.get("status") in ("en_reparto", "entregado", "problema"):
                    self.emit("shipment", ship)
        try:
            self._auto_box_actions(list(results))
            for act, keys in rule_side["box"].items():
                res = self.apply_box_actions(keys, manual=dict(act))
                if res["errors"]:
                    self.emit("error", "Reglas propias en tu bandeja: " + res["errors"][0])
        except Exception as ex:  # noqa: BLE001 - nunca debe impedir el análisis
            self.emit("error", f"Acciones en tu bandeja: {ex}")
        if rule_side["notify"]:
            self.emit("rule_notify", rule_side["notify"])
        return len(results)

    # ------------------------------------------------------------ reglas propias
    def _apply_user_rules(self, results: dict, by_key: dict) -> dict:
        """Aplica las reglas propias a los correos recién analizados. Cambia la categoría en `results`;
        avisar/archivar/leído/posponer se hacen solo la primera vez que el correo pasa por las reglas."""
        side = {"box": {}, "notify": []}
        rules = [r for r in self.db.user_rules() if r.get("enabled", True)]
        if not rules:
            return side
        hits: dict[str, int] = {}
        for k, r in results.items():
            e = by_key.get(k)
            if not e:
                continue
            acts, names = rulemod.evaluate(rules, {**e, **r}, self.db.body(k))
            if not names:
                continue
            for n in names:
                hits[n] = hits.get(n, 0) + 1
            if acts.get("category") and not e.get("manual_category") and not e.get("manual"):
                r["category"] = acts["category"]
                r["reason"] = f"Regla «{names[-1]}»"
            if e.get("rules_done"):
                continue
            r["rules_done"] = True
            if acts.get("snooze_days"):
                r["snoozed_until"] = rulemod.snooze_until(acts["snooze_days"])
            box = tuple(sorted((a, True) for a in ("archive", "read") if acts.get(a)))
            if box:
                side["box"].setdefault(box, []).append(k)
            if acts.get("notify"):
                side["notify"].append({"key": k, "subject": e.get("subject", ""), "from": e.get("from", ""),
                                       "rule": names[-1]})
        for rule in rules:
            if hits.get(rule["name"]):
                self.db.update_user_rule(rule["id"], hits=int(rule.get("hits", 0)) + hits[rule["name"]],
                                         last_hit=now_iso())
        return side

    def save_user_rule(self, rule: dict, rule_id: str | None = None) -> dict:
        clean = rulemod.validate(rule)
        if rule_id:
            self.db.update_user_rule(rule_id, **clean)
            return {**clean, "id": rule_id}
        return self.db.add_user_rule(clean)

    def apply_rule_to_existing(self, rule_id: str) -> int:
        """Pone la categoría de la regla a los correos ya guardados que la cumplen (no toca los que
        moviste a mano). Devuelve cuántos cambiaron."""
        rule = next((r for r in self.db.user_rules() if r["id"] == rule_id), None)
        if not rule or not (rule.get("actions") or {}).get("category"):
            return 0
        cat = rule["actions"]["category"]
        updates = {}
        for e in self.db.emails():
            if e.get("manual") or e.get("category") == cat:
                continue
            if rulemod.matches({**rule, "enabled": True}, e, self.db.body(e["key"])):
                updates[e["key"]] = {"category": cat, "reason": f"Regla «{rule['name']}»"}
        if updates:
            self.db.update_emails_bulk(updates)
        return len(updates)

    def reanalyze(self, keys: list[str]) -> int:
        # Las categorías que pusiste a mano se conservan (solo se actualizan resumen, tareas, gastos…)
        wanted = set(keys)
        manual = {e["key"]: e.get("category") for e in self.db.emails()
                  if e["key"] in wanted and e.get("manual") and e.get("category")}
        self.db.update_emails_bulk({k: {"category": None, "manual_category": manual.get(k, "")} for k in keys})
        return self.analyze_pending()

    # ------------------------------------------------------------ enviar
    @staticmethod
    def _signed(account: dict, body: str, signature: bool) -> dict:
        """{body, [html_body]} con la firma de la cuenta agregada, si se pidió y existe."""
        if not signature or not sigmod.has_signature(account):
            return {"body": body}
        plain, html_body = sigmod.apply(body, account.get("signature"))
        return {"body": plain, "html_body": html_body} if html_body else {"body": plain}

    def send(self, account_id: str, to: str, subject: str, body: str, cc: str = "",
             separate: bool = False, source: str = "manual", attachments: list | None = None,
             followup_days: int = 0, signature: bool = False) -> tuple[int, list[str]]:
        """Envía un correo. Con separate=True envía uno por destinatario (sin exponer a los demás).
        Con signature=True agrega la firma de la cuenta (si tiene)."""
        account = self.db.get_account(account_id)
        if not account:
            raise ProviderError("La cuenta ya no existe.")
        prov = self.provider(account)
        subject, body = render_template(subject), render_template(body)
        extra = self._signed(account, body, signature)
        body = extra.pop("body")
        recipients = split_addresses(to)
        if not recipients:
            raise ProviderError("Indica al menos un destinatario.")
        targets = [[r] for r in recipients] if separate else [recipients]
        ok, errors = 0, []
        for group in targets:
            to_str = ", ".join(group)
            try:
                if attachments:
                    message_id = prov.send(to_str, subject, body, cc=cc, attachments=list(attachments), **extra)
                else:
                    message_id = prov.send(to_str, subject, body, cc=cc, **extra)
                ok += 1
                if followup_days:
                    self._create_followup(account_id, group, subject, int(followup_days),
                                          message_id if isinstance(message_id, str) else "")
                self.db.log_sent(account_id, to_str, subject, True, source=source)
            except Exception as e:  # noqa: BLE001 - cualquier fallo se registra y se sigue con el resto
                errors.append(f"{to_str}: {e}")
                self.db.log_sent(account_id, to_str, subject, False, str(e), source=source)
            if separate:
                time.sleep(1)  # evita límites de envío del proveedor
        self.emit("sent", {"ok": ok, "errors": errors})
        return ok, errors

    # ------------------------------------------------------------ automatización
    def start_background(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="automatizacion")
        self._thread.start()

    def stop_background(self) -> None:
        self._stop.set()

    def shutdown(self, timeout: float = 30) -> None:
        """Detiene la automatización y espera a que termine lo que esté haciendo (revisión, envío…)."""
        self._stop.set()
        for ev in self._campaign_stop.values():  # detener envíos masivos (quedan en pausa, reanudables)
            ev.set()
        for t in self._campaign_threads.values():
            t.join(timeout=5)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout)
        # Esperar también a un análisis o una revisión iniciados a mano
        for lock in (self._sync_lock, self._analyze_lock):
            if lock.acquire(timeout=timeout):
                lock.release()
        self.db.flush()

    def _loop(self) -> None:
        self._last_auto_check = time.time()
        try:
            self.backfill_risk()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        while not self._stop.is_set():
            try:
                self._run_due_jobs()
                minutes = int(self.db.settings.get("auto_check_minutes", 0) or 0)
                if minutes > 0 and self.db.accounts() and time.time() - self._last_auto_check >= minutes * 60:
                    self._last_auto_check = time.time()
                    self.sync_all()
                if self.digest_due():
                    self.sync_all()  # traer lo último antes de resumir
                    self.generate_digest()
                if self.auto_backup_due():
                    self.run_auto_backup()
                self.check_task_reminders()
                self.check_expense_reminders()
                self.check_snoozed()
                self.check_followups_due()
            except Exception:  # noqa: BLE001 - el hilo nunca debe morir
                traceback.print_exc()
            self._stop.wait(20)

    def _run_due_jobs(self) -> None:
        now = datetime.now()
        for job in self.db.scheduled():
            if not job.get("active"):
                continue
            try:
                send_at = datetime.fromisoformat(job["send_at"])
            except (ValueError, KeyError):
                continue
            if send_at > now:
                continue
            ok, errors = 0, []
            try:
                ok, errors = self.send(job["account_id"], job["to"], job["subject"], job["body"],
                                       cc=job.get("cc", ""), separate=job.get("separate", False),
                                       source="programado", attachments=job.get("attachments") or None,
                                       followup_days=int(job.get("followup_days") or 0),
                                       signature=bool(job.get("signature")))
            except Exception as e:  # noqa: BLE001 - sin esto el trabajo se reintentaría cada 20 s sin fin
                errors = [str(e)]
                self.db.log_sent(job["account_id"], job["to"], job["subject"], False, str(e), source="programado")
            # Si la app estuvo cerrada mucho tiempo, no enviamos todos los atrasados: saltamos al próximo futuro
            nxt = first_future_run(send_at, job.get("repeat", "none"), now, job.get("anchor_day"))
            fields = {"last_sent": now_iso(), "last_error": "; ".join(errors)}
            if nxt:
                fields["send_at"] = nxt.replace(microsecond=0).isoformat()
            else:
                fields["active"] = False
                self._delete_job_files(job)  # envío único ya hecho: sus adjuntos copiados ya no hacen falta
            self.db.update_scheduled(job["id"], **fields)
            self.emit("job_done", {"subject": job["subject"], "ok": ok, "errors": errors})
