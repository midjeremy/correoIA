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

from . import secure_env as se
from . import pricing
from .ai import BATCH_SIZE, Analyzer, AIError, sender_address
from .database import JsonDB, now_iso
from .providers.base import ProviderError, split_addresses
from .providers.gmail import GmailProvider
from .providers.outlook import OutlookProvider

REPEAT_OPTIONS = {
    "none": "Una sola vez",
    "daily": "Cada día",
    "weekdays": "Días laborables (L-V)",
    "weekly": "Cada semana",
    "monthly": "Cada mes",
}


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
        return {"created": now_iso(), "date": datetime.now().date().isoformat(), "hours": hours,
                "total": len(recent), "counts": {str(k): v for k, v in counts.items()},
                "important": important, "intro": "", "intro_by": ""}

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
            return GmailProvider(account["email"], pwd, account.get("name", ""))
        if account["type"] == "outlook":
            key = se.outlook_cache_key(account["id"])
            return OutlookProvider(
                account["email"],
                self.env.get(se.OUTLOOK_CLIENT_ID) or "",
                self.env.get(key),
                on_cache_change=lambda data: self.env.set(key, data),
            )
        raise ProviderError(f"Tipo de cuenta desconocido: {account['type']}")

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
        for e in emails:
            e["account_id"] = account["id"]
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
            important = [e for e in self.db.emails(category="importante") if e["key"] not in before]
            result = {"new": total, "analyzed": analyzed, "errors": errors,
                      "important": [{"key": e["key"], "subject": e["subject"], "from": e["from"],
                                     "summary": e.get("summary", "")} for e in important]}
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
                self.db.update_emails_bulk({k: v for k, v in results.items() if k in {e["key"] for e in part}})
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
        self.db.update_emails_bulk(results)
        return len(results)

    def reanalyze(self, keys: list[str]) -> int:
        self.db.update_emails_bulk({k: {"category": None} for k in keys})
        return self.analyze_pending()

    # ------------------------------------------------------------ enviar
    def send(self, account_id: str, to: str, subject: str, body: str, cc: str = "",
             separate: bool = False, source: str = "manual") -> tuple[int, list[str]]:
        """Envía un correo. Con separate=True envía uno por destinatario (sin exponer a los demás)."""
        account = self.db.get_account(account_id)
        if not account:
            raise ProviderError("La cuenta ya no existe.")
        prov = self.provider(account)
        subject, body = render_template(subject), render_template(body)
        recipients = split_addresses(to)
        if not recipients:
            raise ProviderError("Indica al menos un destinatario.")
        targets = [[r] for r in recipients] if separate else [recipients]
        ok, errors = 0, []
        for group in targets:
            to_str = ", ".join(group)
            try:
                prov.send(to_str, subject, body, cc=cc)
                ok += 1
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
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout)
        # Esperar también a un análisis o una revisión iniciados a mano
        for lock in (self._sync_lock, self._analyze_lock):
            if lock.acquire(timeout=timeout):
                lock.release()

    def _loop(self) -> None:
        self._last_auto_check = time.time()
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
                                       source="programado")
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
            self.db.update_scheduled(job["id"], **fields)
            self.emit("job_done", {"subject": job["subject"], "ok": ok, "errors": errors})
