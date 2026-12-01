"""Redactar: enviar ahora o programar (con repetición)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

import customtkinter as ctk

from ..services import REPEAT_OPTIONS, first_future_run
from .common import Toast, account_label, run_bg, text_box_get, text_box_set

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ComposeView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(6, weight=1)

        ctk.CTkLabel(self, text="Redactar", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        def label(row, text):
            ctk.CTkLabel(self, text=text, anchor="w", width=90).grid(row=row, column=0, sticky="nw", pady=6)

        label(1, "Desde")
        self.acc_var = ctk.StringVar()
        self.acc_menu = ctk.CTkOptionMenu(self, variable=self.acc_var, values=["(sin cuentas)"])
        self.acc_menu.grid(row=1, column=1, sticky="ew", pady=6)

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
        self.body = ctk.CTkTextbox(self, wrap="word")
        self.body.grid(row=6, column=1, sticky="nsew", pady=6)

        self.separate = ctk.CTkCheckBox(self, text="Enviar un correo por destinatario (no ven a los demás)")
        self.separate.grid(row=7, column=1, sticky="w", pady=(4, 10))

        # Programación
        sched = ctk.CTkFrame(self, corner_radius=12)
        sched.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(0, 10))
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
        btns.grid(row=9, column=0, columnspan=2, sticky="e")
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
        return {
            "account_id": acc_id, "to": to, "cc": self.cc.get().strip(), "subject": self.subject.get().strip(),
            "body": text_box_get(self.body), "separate": bool(self.separate.get()),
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
                Toast(self.app, f"Correo enviado ({ok}).", "ok")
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
        self.app.service.db.add_scheduled(send_at=when.isoformat(), repeat=repeat, anchor_day=when.day, **data)
        Toast(self.app, f"Programado para {when:%d/%m/%Y %H:%M} ({self.repeat_var.get()}).", "ok")
        self.clear()
        self.app.refresh_all()

    def clear(self) -> None:
        for e in (self.to, self.cc, self.subject):
            e.delete(0, "end")
        text_box_set(self.body, "")
        self.separate.deselect()

    def prefill(self, account_id: str, to: str, subject: str, body: str) -> None:
        self.refresh()
        acc = self.app.service.db.get_account(account_id)
        if acc:
            self.acc_var.set(account_label(acc))
        self.clear()
        self.to.insert(0, to)
        self.subject.insert(0, subject)
        text_box_set(self.body, body)
