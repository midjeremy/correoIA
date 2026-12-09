"""Automatizaciones: envíos programados e historial de envíos."""
from __future__ import annotations

import customtkinter as ctk

from datetime import datetime

from ..services import REPEAT_OPTIONS, first_future_run
from .common import Toast, fmt_date, make_tree


class AutomationsView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self.grid_rowconfigure(5, weight=1)

        ctk.CTkLabel(self, text="Automatizaciones", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 10))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        ctk.CTkLabel(bar, text="Envíos programados", font=ctk.CTkFont(size=15, weight="bold")).pack(side="left")
        ctk.CTkButton(bar, text="Eliminar", width=90, fg_color="#c92a2a", hover_color="#a61e1e",
                      command=self.delete).pack(side="right")
        ctk.CTkButton(bar, text="Pausar / Reanudar", width=140, command=self.toggle).pack(side="right", padx=6)
        ctk.CTkButton(bar, text="+ Nuevo", width=90, command=lambda: app.show("compose")).pack(side="right")
        ctk.CTkButton(bar, text="⚡ Reglas propias…", width=150, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=self.open_rules).pack(side="right", padx=(0, 16))

        self.jobs = make_tree(self, {
            "state": ("Estado", 90), "next": ("Próximo envío", 140), "repeat": ("Repetición", 150),
            "from": ("Desde", 200), "to": ("Para", 220), "subject": ("Asunto", 240), "last": ("Último resultado", 220),
        })
        self.jobs.container.grid(row=2, column=0, sticky="nsew")

        info = ctk.CTkLabel(self, anchor="w", justify="left", text_color=("gray35", "gray65"), text=(
            "Los envíos programados y la revisión automática funcionan mientras la app esté en marcha, aunque esté "
            "oculta en la bandeja. En Configuración puedes hacer que se inicie con Windows."))
        info.grid(row=3, column=0, sticky="ew", pady=8)

        ctk.CTkLabel(self, text="Historial de envíos", font=ctk.CTkFont(size=15, weight="bold")).grid(
            row=4, column=0, sticky="w", pady=(8, 6))
        self.log = make_tree(self, {
            "date": ("Fecha", 140), "ok": ("Resultado", 90), "source": ("Origen", 100),
            "from": ("Desde", 200), "to": ("Para", 220), "subject": ("Asunto", 260), "error": ("Error", 260),
        })
        self.log.container.grid(row=5, column=0, sticky="nsew")
        self.log.tag_configure("fail", foreground="#e5484d")

    def open_rules(self) -> None:
        from .rules_ui import RulesDialog

        RulesDialog(self.app)

    def refresh(self) -> None:
        db = self.app.service.db
        email_of = {a["id"]: a["email"] for a in db.accounts()}
        self.jobs.delete(*self.jobs.get_children())
        for j in sorted(db.scheduled(), key=lambda x: x["send_at"]):
            last = ""
            if j.get("last_sent"):
                last = f'{fmt_date(j["last_sent"])} ' + ("✖ " + j["last_error"] if j.get("last_error") else "✔")
            self.jobs.insert("", "end", iid=j["id"], values=(
                "Activo" if j.get("active") else "Pausado/fin", fmt_date(j["send_at"]),
                REPEAT_OPTIONS.get(j.get("repeat", "none")), email_of.get(j["account_id"], "?"),
                j["to"], j["subject"], last))
        self.log.delete(*self.log.get_children())
        for s in db.sent_log(300):
            self.log.insert("", "end", tags=() if s["ok"] else ("fail",), values=(
                fmt_date(s["date"]), "✔ OK" if s["ok"] else "✖ Error", s.get("source", ""),
                email_of.get(s["account_id"], "?"), s["to"], s["subject"], s.get("error", "")))

    def toggle(self) -> None:
        db = self.app.service.db
        for jid in self.jobs.selection():
            job = next((j for j in db.scheduled() if j["id"] == jid), None)
            if not job:
                continue
            if job.get("active"):
                db.update_scheduled(jid, active=False)
                continue
            # Reanudar: si la fecha ya pasó, no enviar al instante
            send_at = datetime.fromisoformat(job["send_at"])
            if send_at <= datetime.now():
                if job.get("repeat", "none") == "none":
                    Toast(self.app, f'"{job["subject"]}": su fecha ya pasó. Crea un envío nuevo.', "error")
                    continue
                send_at = first_future_run(send_at, job["repeat"], anchor_day=job.get("anchor_day"))
            db.update_scheduled(jid, active=True, send_at=send_at.isoformat())
        self.refresh()

    def delete(self) -> None:
        for jid in self.jobs.selection():
            self.app.service.remove_scheduled(jid)
        self.refresh()
