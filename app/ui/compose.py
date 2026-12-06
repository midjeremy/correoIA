"""Redactar: enviar ahora o programar (con repetición)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

import customtkinter as ctk

from ..services import REPEAT_OPTIONS, first_future_run
from ..providers.base import ATTACH_LIMITS_MB, ProviderError, check_attachments
from .. import signature as sigmod
from .common import Toast, account_label, run_bg, text_box_get, text_box_set
from .improve_dialog import open_improve
from .templates_ui import SignatureDialog, fill_template, save_as_template, templates_menu

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ComposeView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(6, weight=1)

        ctk.CTkLabel(self, text="Redactar", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=1, sticky="e", pady=(0, 12))
        ctk.CTkButton(head, text="✦  Mejorar con IA", width=150, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=self.improve).pack(side="left", padx=(0, 8))
        self.tpl_btn = ctk.CTkButton(head, text="📄  Plantillas ▾", width=150, fg_color="transparent", border_width=1,
                                     text_color=("gray10", "gray90"), command=self.templates)
        self.tpl_btn.pack(side="left")

        def label(row, text):
            ctk.CTkLabel(self, text=text, anchor="w", width=90).grid(row=row, column=0, sticky="nw", pady=6)

        label(1, "Desde")
        self.acc_var = ctk.StringVar()
        acc_row = ctk.CTkFrame(self, fg_color="transparent")
        acc_row.grid(row=1, column=1, sticky="ew", pady=6)
        self.acc_menu = ctk.CTkOptionMenu(acc_row, variable=self.acc_var, values=["(sin cuentas)"],
                                          command=lambda _v: self._update_signature(reset=True))
        self.acc_menu.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(acc_row, text="Editar firma", width=100, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.edit_signature).pack(side="right", padx=(8, 0))
        self.sig_check = ctk.CTkCheckBox(acc_row, text="✍ Agregar firma", state="disabled")
        self.sig_check.pack(side="right", padx=(12, 0))

        label(2, "Para")
        self.to = ctk.CTkEntry(self, placeholder_text="correo@ejemplo.com, otro@ejemplo.com")
        self.to.grid(row=2, column=1, sticky="ew", pady=6)
        label(3, "CC")
        self.cc = ctk.CTkEntry(self, placeholder_text="(opcional)")
        self.cc.grid(row=3, column=1, sticky="ew", pady=6)
        label(4, "Asunto")
        self.subject = ctk.CTkEntry(self)
        self.subject.grid(row=4, column=1, sticky="ew", pady=6)

        ctk.CTkLabel(self, text="Variables: {fecha} {hora} {dia} {mes} {anio}  — se reemplazan al enviar.",
                     text_color=("gray35", "gray65"), anchor="w").grid(row=5, column=1, sticky="w")
        label(6, "Mensaje")
        self.body = ctk.CTkTextbox(self, wrap="word", undo=True)
        self.body.grid(row=6, column=1, sticky="nsew", pady=6)

        opts = ctk.CTkFrame(self, fg_color="transparent")
        opts.grid(row=7, column=1, sticky="ew", pady=(4, 10))
        self.separate = ctk.CTkCheckBox(opts, text="Uno por destinatario (no ven a los demás)")
        self.separate.pack(side="left")
        self.followup = ctk.CTkCheckBox(opts, text="⏳ Avisarme si no responden en")
        self.followup.pack(side="left", padx=(16, 4))
        self.followup_days = ctk.StringVar(value=f'{int(app.service.db.settings.get("followup_days", 3))} días')
        ctk.CTkOptionMenu(opts, variable=self.followup_days, width=90,
                          values=[f"{d} día{'s' if d > 1 else ''}" for d in (1, 2, 3, 5, 7, 14)]).pack(side="left")
        ctk.CTkButton(opts, text="📎  Adjuntar archivos…", width=170, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.add_attachments).pack(side="right")
        self.attachments: list[str] = []
        self.attach_box = ctk.CTkFrame(self, fg_color="transparent", height=1)
        self.attach_box.grid(row=8, column=1, sticky="ew")

        # Programación
        sched = ctk.CTkFrame(self, corner_radius=12)
        sched.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(sched, text="Programar envío", font=ctk.CTkFont(weight="bold")).grid(
            row=0, column=0, columnspan=6, sticky="w", padx=12, pady=(10, 4))
        tomorrow = datetime.now() + timedelta(days=1)
        ctk.CTkLabel(sched, text="Fecha (dd/mm/aaaa)").grid(row=1, column=0, padx=(12, 4), pady=(0, 12))
        self.date = ctk.CTkEntry(sched, width=120)
        self.date.insert(0, tomorrow.strftime("%d/%m/%Y"))
        self.date.grid(row=1, column=1, pady=(0, 12))
        ctk.CTkLabel(sched, text="Hora (HH:MM)").grid(row=1, column=2, padx=(16, 4), pady=(0, 12))
        self.time = ctk.CTkEntry(sched, width=80)
        self.time.insert(0, "09:00")
        self.time.grid(row=1, column=3, pady=(0, 12))
        ctk.CTkLabel(sched, text="Repetir").grid(row=1, column=4, padx=(16, 4), pady=(0, 12))
        self.repeat_var = ctk.StringVar(value=REPEAT_OPTIONS["none"])
        ctk.CTkOptionMenu(sched, variable=self.repeat_var, values=list(REPEAT_OPTIONS.values()), width=190).grid(
            row=1, column=5, padx=(0, 12), pady=(0, 12))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=10, column=0, columnspan=2, sticky="e")
        ctk.CTkButton(btns, text="Limpiar", fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), width=100, command=self.clear).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="🕒  Programar", width=140, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=self.schedule).pack(side="left", padx=6)
        self.send_btn = ctk.CTkButton(btns, text="✉  Enviar ahora", width=150, command=self.send_now)
        self.send_btn.pack(side="left")

    # ------------------------------------------------------------
    def refresh(self) -> None:
        accs = self.app.service.db.accounts()
        labels = [account_label(a) for a in accs] or ["(sin cuentas)"]
        self.acc_menu.configure(values=labels)
        if self.acc_var.get() not in labels:
            self.acc_var.set(labels[0])
            self._update_signature(reset=True)
        else:
            self._update_signature()

    def _account(self) -> dict | None:
        acc_id = self._account_id()
        return self.app.service.db.get_account(acc_id) if acc_id else None

    def _update_signature(self, reset: bool = False) -> None:
        """La casilla de firma: marcada si la cuenta tiene firma; desactivada si no tiene."""
        has = sigmod.has_signature(self._account())
        was_disabled = self.sig_check.cget("state") == "disabled"
        self.sig_check.configure(state="normal" if has else "disabled",
                                 text="✍ Agregar firma" if has else "✍ Sin firma")
        if not has:
            self.sig_check.deselect()
        elif reset or was_disabled:
            self.sig_check.select()

    def edit_signature(self) -> None:
        acc = self._account()
        if not acc:
            Toast(self.app, "Primero agrega una cuenta en Configuración.", "error")
            return
        SignatureDialog(self.app, acc, on_saved=lambda: self._update_signature(reset=True))

    # ------------------------------------------------------------ mejorar con IA
    def improve(self) -> None:
        open_improve(self.app, self.body)

    # ------------------------------------------------------------ plantillas
    def templates(self) -> None:
        templates_menu(self.tpl_btn, self.app, self.use_template,
                       on_save=lambda: save_as_template(self.app, self.subject.get().strip(), text_box_get(self.body)))

    def use_template(self, tpl: dict) -> None:
        fill_template(self.app, tpl, self._insert_template)

    def _insert_template(self, subject: str, body: str) -> None:
        if subject and not self.subject.get().strip():
            self.subject.insert(0, subject)
        current = text_box_get(self.body)
        if not current.strip():
            text_box_set(self.body, body)
        elif current.startswith("\n"):  # respuesta: el texto va antes del correo citado
            self.body.insert("1.0", body)
        else:
            self.body.insert("insert", body)
        self.body.focus_set()

    def _account_id(self) -> str | None:
        return next((a["id"] for a in self.app.service.db.accounts() if account_label(a) == self.acc_var.get()), None)

    def _validate(self) -> dict | None:
        acc_id = self._account_id()
        if not acc_id:
            Toast(self.app, "Primero agrega una cuenta en Configuración.", "error")
            return None
        to = self.to.get().strip()
        bad = [a for a in re.split(r"[;,]", to) if a.strip() and not EMAIL_RE.match(a.strip())]
        if not to or bad:
            Toast(self.app, f"Destinatario no válido: {', '.join(bad) or '(vacío)'}", "error")
            return None
        cc = self.cc.get().strip()
        bad_cc = [a for a in re.split(r"[;,]", cc) if a.strip() and not EMAIL_RE.match(a.strip())]
        if bad_cc:
            Toast(self.app, f"Dirección en CC no válida: {', '.join(bad_cc)}", "error")
            return None
        if not self.subject.get().strip():
            Toast(self.app, "Escribe un asunto.", "error")
            return None
        acc = self.app.service.db.get_account(acc_id)
        try:
            check_attachments(self.attachments, acc["type"])
        except ProviderError as e:
            Toast(self.app, str(e), "error", 8000)
            return None
        return {
            "account_id": acc_id, "to": to, "cc": self.cc.get().strip(), "subject": self.subject.get().strip(),
            "body": text_box_get(self.body), "separate": bool(self.separate.get()),
            "attachments": list(self.attachments),
            "followup_days": int(self.followup_days.get().split()[0]) if self.followup.get() else 0,
            "signature": bool(self.sig_check.get()),
        }

    def send_now(self) -> None:
        data = self._validate()
        if not data:
            return
        self.send_btn.configure(state="disabled", text="Enviando…")

        def done(result):
            ok, errors = result
            self.send_btn.configure(state="normal", text="✉  Enviar ahora")
            if errors:
                Toast(self.app, f"Enviados: {ok}. Errores:\n" + "\n".join(errors[:3]), "error", 8000)
            else:
                Toast(self.app, f"Correo enviado ({ok})." + (
                    f" Te avisaré si no responden en {data['followup_days']} día(s) (lo ves en Tareas)."
                    if data.get("followup_days") else ""), "ok", 6000 if data.get("followup_days") else 3500)
                self.clear()
            self.app.refresh_all()

        def fail(err):
            self.send_btn.configure(state="normal", text="✉  Enviar ahora")
            Toast(self.app, str(err), "error", 8000)

        run_bg(self, lambda: self.app.service.send(**data), done, fail)

    def schedule(self) -> None:
        data = self._validate()
        if not data:
            return
        try:
            when = datetime.strptime(f"{self.date.get().strip()} {self.time.get().strip()}", "%d/%m/%Y %H:%M")
        except ValueError:
            Toast(self.app, "Fecha u hora no válidas. Usa dd/mm/aaaa y HH:MM.", "error")
            return
        repeat = next(k for k, v in REPEAT_OPTIONS.items() if v == self.repeat_var.get())
        if when <= datetime.now():
            if repeat == "none":
                Toast(self.app, "La fecha debe ser futura.", "error")
                return
            # Repetitivo con fecha pasada: empieza en la próxima ocurrencia (antes se enviaba al instante)
            when = first_future_run(when, repeat, anchor_day=when.day)
        try:
            data["attachments"] = self.app.service.store_job_attachments(data["attachments"])
        except OSError as e:
            Toast(self.app, f"No se pudieron copiar los adjuntos: {e}", "error")
            return
        self.app.service.db.add_scheduled(send_at=when.isoformat(), repeat=repeat, anchor_day=when.day, **data)
        Toast(self.app, f"Programado para {when:%d/%m/%Y %H:%M} ({self.repeat_var.get()}).", "ok")
        self.clear()
        self.app.refresh_all()

    def clear(self) -> None:
        for e in (self.to, self.cc, self.subject):
            e.delete(0, "end")
        text_box_set(self.body, "")
        self.separate.deselect()
        self.followup.deselect()
        self._update_signature(reset=True)
        self.attachments = []
        self.render_attachments()

    # ------------------------------------------------------------ adjuntos
    def add_attachments(self) -> None:
        from tkinter import filedialog

        paths = filedialog.askopenfilenames(parent=self, title="Adjuntar archivos")
        for p in paths:
            if p not in self.attachments:
                self.attachments.append(p)
        self.render_attachments()

    def remove_attachment(self, path: str) -> None:
        self.attachments = [p for p in self.attachments if p != path]
        self.render_attachments()

    def render_attachments(self) -> None:
        from pathlib import Path

        for w in self.attach_box.winfo_children():
            w.destroy()
        if not self.attachments:
            return
        total = 0
        for p in self.attachments:
            size = Path(p).stat().st_size if Path(p).exists() else 0
            total += size
            chip = ctk.CTkFrame(self.attach_box, fg_color=("gray86", "gray20"), corner_radius=6)
            chip.pack(side="left", padx=(0, 6), pady=(0, 6))
            ctk.CTkLabel(chip, text=f"📎 {Path(p).name} ({size / 1024:.0f} KB)").pack(side="left", padx=(8, 2))
            ctk.CTkButton(chip, text="✖", width=24, height=22, fg_color="transparent", text_color=("gray10", "gray90"),
                          hover_color=("gray75", "gray30"), command=lambda x=p: self.remove_attachment(x)).pack(side="left")
        acc = next((a for a in self.app.service.db.accounts() if account_label(a) == self.acc_var.get()), None)
        limit = ATTACH_LIMITS_MB.get(acc["type"], 3) if acc else 25
        over = total > limit * 1024 * 1024
        size_txt = f"{total / 1024 / 1024:.1f} MB" if total >= 1024 * 1024 else f"{total / 1024:.0f} KB"
        ctk.CTkLabel(self.attach_box, text=f"Total {size_txt} de {limit} MB"
                     + ("  ⚠ supera el límite" if over else ""),
                     text_color="#e5484d" if over else ("gray35", "gray65")).pack(side="left", padx=6)

    def prefill(self, account_id: str, to: str, subject: str, body: str) -> None:
        self.refresh()
        acc = self.app.service.db.get_account(account_id)
        if acc:
            self.acc_var.set(account_label(acc))
        self.clear()  # también ajusta la casilla de firma a la cuenta elegida
        self.to.insert(0, to)
        self.subject.insert(0, subject)
        text_box_set(self.body, body)
