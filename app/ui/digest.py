"""Resumen diario: configuración, último resumen e historial."""
from __future__ import annotations

import re

import customtkinter as ctk

from ..database import CATEGORY_LABELS
from .common import CAT_COLORS, Toast, account_label, fmt_date, run_bg, unchanged

MUTED = ("gray35", "gray65")


class DigestView(ctk.CTkScrollableFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self._digests: list[dict] = []

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(head, text="Resumen diario", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        self.gen_btn = ctk.CTkButton(head, text="☀  Generar ahora", width=150, command=self.generate)
        self.gen_btn.pack(side="right")

        # ---------- configuración
        box = ctk.CTkFrame(self, corner_radius=12)
        box.grid(row=1, column=0, sticky="ew")
        st = app.service.db.settings
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(10, 4))
        self.enabled = ctk.CTkSwitch(row, text="Generar un resumen cada día a las", command=self.save)
        self.enabled.pack(side="left")
        if st.get("digest_enabled", True):
            self.enabled.select()
        self.time = ctk.CTkEntry(row, width=70)
        self.time.insert(0, st.get("digest_time") or "08:00")
        self.time.pack(side="left", padx=6)
        self.time.bind("<FocusOut>", lambda _e: self.save())
        self.time.bind("<Return>", lambda _e: self.save())
        ctk.CTkLabel(row, text="(HH:MM). Si el PC estaba apagado a esa hora, se genera al abrir la app.",
                     text_color=MUTED).pack(side="left", padx=6)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(4, 12))
        self.email = ctk.CTkSwitch(row, text="Enviármelo también por correo desde", command=self.save)
        self.email.pack(side="left")
        if st.get("digest_email"):
            self.email.select()
        self.acc_var = ctk.StringVar()
        self.acc_menu = ctk.CTkOptionMenu(row, variable=self.acc_var, values=["(sin cuentas)"], width=280,
                                          command=lambda _v: self.save())
        self.acc_menu.pack(side="left", padx=6)

        # ---------- historial
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew", pady=(12, 4))
        ctk.CTkLabel(row, text="Ver resumen del:").pack(side="left")
        self.hist_var = ctk.StringVar()
        self.hist_menu = ctk.CTkOptionMenu(row, variable=self.hist_var, values=["—"], width=220,
                                           command=lambda _v: self.show_selected())
        self.hist_menu.pack(side="left", padx=6)
        ctk.CTkButton(row, text="Copiar texto", width=110, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.copy_text).pack(side="right")

        # ---------- contenido
        self.content = ctk.CTkFrame(self, corner_radius=12)
        self.content.grid(row=3, column=0, sticky="ew", pady=(4, 10))

    # ------------------------------------------------------------
    def refresh(self) -> None:
        if unchanged(self, self.hist_var.get()):
            return
        db = self.app.service.db
        accs = db.accounts()
        labels = [account_label(a) for a in accs] or ["(sin cuentas)"]
        self.acc_menu.configure(values=labels)
        chosen = db.get_account(db.settings.get("digest_account") or "") or (accs[0] if accs else None)
        self.acc_var.set(account_label(chosen) if chosen else labels[0])

        self._digests = db.digests()
        names = [self._label_for(d, i) for i, d in enumerate(self._digests)] or ["—"]
        self.hist_menu.configure(values=names)
        if self.hist_var.get() not in names:
            self.hist_var.set(names[0])
        self.show_selected()

    @staticmethod
    def _label_for(d: dict, i: int) -> str:
        return f"{fmt_date(d['created'])}" + ("  (último)" if i == 0 else "")

    def _current(self) -> dict | None:
        for i, d in enumerate(self._digests):
            if self._label_for(d, i) == self.hist_var.get():
                return d
        return None

    def show_selected(self) -> None:
        for w in self.content.winfo_children():
            w.destroy()
        d = self._current()
        if not d:
            ctk.CTkLabel(self.content, text="Todavía no hay resúmenes. Pulsa «Generar ahora» para crear el primero.",
                         text_color=MUTED).pack(anchor="w", padx=16, pady=16)
            return
        c = d["counts"]
        ctk.CTkLabel(self.content, text=f"Resumen del {d['date']}", font=ctk.CTkFont(size=18, weight="bold"),
                     anchor="w").pack(fill="x", padx=16, pady=(14, 2))
        ctk.CTkLabel(self.content, anchor="w", text_color=MUTED, text=(
            f"Últimas {d['hours']} horas: {d['total']} correos · {c.get('importante', 0)} importantes · "
            f"{c.get('poco_importante', 0)} poco importantes · {c.get('no_importante', 0)} no importantes"
            + ("  ·  enviado por correo ✔" if d.get("emailed") else ""))).pack(fill="x", padx=16)
        if d.get("intro"):
            box = ctk.CTkFrame(self.content, fg_color=("gray86", "gray20"), corner_radius=8)
            box.pack(fill="x", padx=16, pady=10)
            ctk.CTkLabel(box, text="Lo más urgente", font=ctk.CTkFont(weight="bold"), anchor="w").pack(fill="x", padx=12, pady=(8, 0))
            ctk.CTkLabel(box, text=d["intro"], wraplength=820, justify="left", anchor="w").pack(fill="x", padx=12, pady=(0, 2))
            ctk.CTkLabel(box, text=f"Redactado por {d.get('intro_by', 'IA')}", text_color=MUTED,
                         anchor="w").pack(fill="x", padx=12, pady=(0, 8))
        for key, label in (("intro_error", "No se pudo redactar la introducción"), ("email_error", "No se pudo enviar por correo")):
            if d.get(key):
                ctk.CTkLabel(self.content, text=f"⚠ {label}: {d[key]}", text_color="#e5484d", anchor="w",
                             wraplength=820, justify="left").pack(fill="x", padx=16, pady=(4, 0))
        if d.get("tasks_due"):
            ctk.CTkLabel(self.content, text=f"✅ Tareas que vencen ({len(d['tasks_due'])})", font=ctk.CTkFont(weight="bold"),
                         anchor="w", text_color="#f5a524").pack(fill="x", padx=16, pady=(10, 2))
            for t in d["tasks_due"]:
                ctk.CTkLabel(self.content, text=f"• {t['description']} — vence {t['due']}", anchor="w",
                             wraplength=820, justify="left").pack(fill="x", padx=24)
        if d.get("bills_due"):
            from .purchases import fmt_money

            ctk.CTkLabel(self.content, text=f"💳 Cuentas por pagar que vencen ({len(d['bills_due'])})",
                         font=ctk.CTkFont(weight="bold"), anchor="w", text_color="#e5484d").pack(fill="x", padx=16, pady=(10, 2))
            for b in d["bills_due"]:
                ctk.CTkLabel(self.content, text=f"• {b['company']} — {fmt_money(b['amount'], b['currency'])} — vence "
                                                f"{b['due_date'][8:10]}/{b['due_date'][5:7]}", anchor="w",
                             wraplength=820, justify="left").pack(fill="x", padx=24)
        title = ctk.CTkLabel(self.content, text=f"● {CATEGORY_LABELS['importante']} ({len(d['important'])})",
                             text_color=CAT_COLORS["importante"], font=ctk.CTkFont(weight="bold"), anchor="w")
        title.pack(fill="x", padx=16, pady=(10, 4))
        if not d["important"]:
            ctk.CTkLabel(self.content, text="No llegaron correos importantes. 🎉", anchor="w").pack(fill="x", padx=16, pady=(0, 14))
        for e in d["important"]:
            item = ctk.CTkFrame(self.content, fg_color="transparent", cursor="hand2")
            item.pack(fill="x", padx=16, pady=3)
            subj = ctk.CTkLabel(item, text=f"{e['subject']}", font=ctk.CTkFont(weight="bold"), anchor="w",
                                wraplength=820, justify="left")
            subj.pack(fill="x")
            meta = ctk.CTkLabel(item, text=f"{e['from']} · {fmt_date(e.get('date', ''))}", text_color=MUTED, anchor="w")
            meta.pack(fill="x")
            summ = ctk.CTkLabel(item, text=e.get("summary") or "", wraplength=820, justify="left", anchor="w")
            summ.pack(fill="x")
            for w in (item, subj, meta, summ):
                w.bind("<Button-1>", lambda _e, k=e["key"]: self.app.open_email(k))
        ctk.CTkLabel(self.content, text="", height=6).pack()

    # ------------------------------------------------------------
    def save(self) -> None:
        db = self.app.service.db
        t = self.time.get().strip()
        if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", t):
            Toast(self.app, "Hora no válida. Usa el formato HH:MM, por ejemplo 08:00.", "error")
            self.time.delete(0, "end")
            self.time.insert(0, db.settings.get("digest_time") or "08:00")
            return
        hh, mm = t.split(":")
        db.set_setting("digest_time", f"{int(hh):02d}:{mm}")
        db.set_setting("digest_enabled", bool(self.enabled.get()))
        db.set_setting("digest_email", bool(self.email.get()))
        acc = next((a for a in db.accounts() if account_label(a) == self.acc_var.get()), None)
        db.set_setting("digest_account", acc["id"] if acc else "")

    def generate(self) -> None:
        self.save()
        self.gen_btn.configure(state="disabled", text="Generando…")

        def done(_d):
            self.gen_btn.configure(state="normal", text="☀  Generar ahora")
            self.hist_var.set("")
            self.app.refresh_all()

        def fail(e):
            self.gen_btn.configure(state="normal", text="☀  Generar ahora")
            Toast(self.app, f"No se pudo generar el resumen: {e}", "error", 8000)

        run_bg(self, self.app.service.generate_digest, done, fail)

    def copy_text(self) -> None:
        d = self._current()
        if d:
            self.clipboard_clear()
            self.clipboard_append(self.app.service.digest_text(d))
            Toast(self.app, "Resumen copiado al portapapeles.", "ok")
