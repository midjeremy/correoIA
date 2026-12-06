"""Envío masivo desde Excel/CSV con plantilla, vista previa, progreso e historial."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .. import mailmerge as mm
from .. import signature as sigmod
from .improve_dialog import open_improve
from .templates_ui import fill_template, save_as_template, templates_menu
from .common import Toast, account_label, fmt_date, make_tree, run_bg, text_box_get, text_box_set

MUTED = ("gray35", "gray65")
CAMPAIGN_STATUS = {"ready": "Listo", "running": "Enviando…", "paused": "En pausa", "done": "Terminado",
                   "cancelled": "Cancelado"}


class BulkView(ctk.CTkScrollableFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.path: Path | None = None
        self.columns: list[str] = []
        self.rows: list[dict] = []        # filas validadas
        self.preview_index = 0
        self._last_field = None

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(head, text="Envío masivo", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="Descargar plantilla de ejemplo", width=210, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.save_example).pack(side="right")

        # ---------------- 1. destinatarios
        box = self._card(1, "1. Destinatarios (Excel o CSV)")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        ctk.CTkButton(row, text="📂  Abrir Excel o CSV…", width=180, command=self.open_file).pack(side="left")
        self.file_label = ctk.CTkLabel(row, text="Ningún archivo. La primera fila deben ser los encabezados "
                                                 "(por ejemplo: nombre, correo, monto).", text_color=MUTED)
        self.file_label.pack(side="left", padx=10)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(row, text="Hoja:").pack(side="left")
        self.sheet_var = ctk.StringVar(value="—")
        self.sheet_menu = ctk.CTkOptionMenu(row, variable=self.sheet_var, values=["—"], width=160,
                                            command=lambda _v: self.load(keep_sheet=True))
        self.sheet_menu.pack(side="left", padx=(6, 16))
        ctk.CTkLabel(row, text="Columna con el correo:").pack(side="left")
        self.email_var = ctk.StringVar(value="—")
        self.email_menu = ctk.CTkOptionMenu(row, variable=self.email_var, values=["—"], width=180,
                                            command=lambda _v: self.revalidate())
        self.email_menu.pack(side="left", padx=6)
        self.summary = ctk.CTkLabel(box, text="", anchor="w", justify="left")
        self.summary.pack(fill="x", padx=12, pady=(4, 2))
        self.table = make_tree(box, {"_": ("", 10)})
        self.table.configure(height=6)
        self.table.container.pack(fill="x", padx=12, pady=(0, 12))
        for status, color in (("invalido", "#e5484d"), ("duplicado", "#f5a524"), ("vacio", "#e5484d")):
            self.table.tag_configure(status, foreground=color)

        # ---------------- 2. mensaje
        box = self._card(2, "2. Mensaje")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(row, text="Desde:", width=70, anchor="w").pack(side="left")
        self.acc_var = ctk.StringVar()
        self.acc_menu = ctk.CTkOptionMenu(row, variable=self.acc_var, values=["(sin cuentas)"], width=320,
                                          command=lambda _v: self.update_limits())
        self.acc_menu.pack(side="left")
        self.tpl_btn = ctk.CTkButton(row, text="📄  Plantillas ▾", width=150, fg_color="transparent", border_width=1,
                                     text_color=("gray10", "gray90"), command=self.templates)
        self.tpl_btn.pack(side="right")
        ctk.CTkButton(row, text="✦  Mejorar con IA", width=150, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=lambda: open_improve(self.app, self.body, self.update_preview)).pack(side="right", padx=8)
        self.sig_check = ctk.CTkCheckBox(row, text="✍ Agregar firma", state="disabled")
        self.sig_check.pack(side="left", padx=16)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(row, text="Asunto:", width=70, anchor="w").pack(side="left")
        self.subject = ctk.CTkEntry(row, placeholder_text="Ej.: Recordatorio de pago, {nombre}")
        self.subject.pack(side="left", fill="x", expand=True)
        self.vars_box = ctk.CTkFrame(box, fg_color="transparent")
        self.vars_box.pack(fill="x", padx=12, pady=(6, 2))
        self.body = ctk.CTkTextbox(box, height=170, wrap="word", undo=True)
        self.body.pack(fill="x", padx=12, pady=4)
        text_box_set(self.body, "Hola {nombre}:\n\nTe recordamos que tienes un pago pendiente de {monto}, "
                                "con vencimiento el {vencimiento}.\n\nSaludos.")
        self.warn = ctk.CTkLabel(box, text="", anchor="w", justify="left", wraplength=860, text_color="#f5a524")
        self.warn.pack(fill="x", padx=12, pady=(0, 10))
        for w in (self.subject, self.body):
            w.bind("<KeyRelease>", lambda _e: self.update_preview())
            w.bind("<FocusIn>", lambda _e, field=w: setattr(self, "_last_field", field))

        # ---------------- vista previa
        box = self._card(3, "Vista previa")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        ctk.CTkButton(row, text="◀", width=36, command=lambda: self.move_preview(-1)).pack(side="left")
        self.preview_pos = ctk.CTkLabel(row, text="—", width=170)
        self.preview_pos.pack(side="left")
        ctk.CTkButton(row, text="▶", width=36, command=lambda: self.move_preview(1)).pack(side="left")
        self.preview_head = ctk.CTkLabel(box, text="", anchor="w", justify="left", wraplength=860)
        self.preview_head.pack(fill="x", padx=12)
        self.preview_body = ctk.CTkTextbox(box, height=150, wrap="word")
        self.preview_body.pack(fill="x", padx=12, pady=(4, 12))

        # ---------------- 3. enviar
        box = self._card(4, "3. Enviar")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(row, text="Pausa entre correos (segundos):").pack(side="left")
        self.delay = ctk.CTkEntry(row, width=60)
        self.delay.insert(0, "3")
        self.delay.pack(side="left", padx=6)
        self.limits = ctk.CTkLabel(row, text="", text_color=MUTED)
        self.limits.pack(side="left", padx=10)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(6, 12))
        ctk.CTkButton(row, text="Enviarme una prueba", width=170, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.send_test).pack(side="left")
        self.send_btn = ctk.CTkButton(row, text="✉  Enviar", width=200, command=self.send_all)
        self.send_btn.pack(side="right")

        # ---------------- historial
        box = self._card(5, "Envíos masivos")
        self.history = make_tree(box, {
            "date": ("Fecha", 120), "name": ("Nombre", 220), "status": ("Estado", 100),
            "progress": ("Enviados", 90), "failed": ("Errores", 70), "note": ("Detalle", 360),
        })
        self.history.configure(height=5)
        self.history.container.pack(fill="x", padx=12, pady=(4, 4))
        self.history.tag_configure("running", foreground="#4c6ef5")
        self.history.tag_configure("paused", foreground="#f5a524")
        self.progress = ctk.CTkProgressBar(box)
        self.progress.set(0)
        self.progress.pack(fill="x", padx=12, pady=(4, 0))
        self.progress_label = ctk.CTkLabel(box, text="Selecciona un envío para ver su progreso.", anchor="w",
                                           text_color=MUTED)
        self.progress_label.pack(fill="x", padx=12)
        self.history.bind("<<TreeviewSelect>>", lambda _e: self.update_progress())
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(6, 12))
        for text, cmd in (("▶ Reanudar", self.resume), ("⏸ Pausar", self.pause), ("Reintentar errores", self.retry),
                          ("Exportar resultados", self.export), ("✖ Cancelar", self.cancel), ("Eliminar", self.remove)):
            ctk.CTkButton(row, text=text, width=10, fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"), command=cmd).pack(side="left", padx=(0, 6))

        self.render_vars()
        self.update_preview()

    def _card(self, row: int, title: str) -> ctk.CTkFrame:
        box = ctk.CTkFrame(self, corner_radius=12)
        box.grid(row=row, column=0, sticky="ew", pady=6)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=12, pady=(10, 4))
        return box

    # ------------------------------------------------------------ archivo
    def save_example(self) -> None:
        path = filedialog.asksaveasfilename(parent=self, title="Guardar plantilla de ejemplo",
                                            defaultextension=".csv", initialfile="plantilla_envio_masivo.csv",
                                            filetypes=[("CSV", "*.csv")])
        if path:
            Path(path).write_text(mm.example_csv(), encoding="utf-8-sig")
            Toast(self.app, "Plantilla guardada. Ábrela con Excel, completa tus datos y vuelve a importarla.", "ok", 7000)

    def open_file(self) -> None:
        path = filedialog.askopenfilename(parent=self, title="Abrir lista de destinatarios",
                                          filetypes=[("Excel o CSV", "*.xlsx *.xlsm *.csv"), ("Todos", "*.*")])
        if path:
            self.path = Path(path)
            self.load()

    def load(self, keep_sheet: bool = False) -> None:
        if not self.path:
            return
        try:
            sheets = mm.sheet_names(self.path)
            sheet = self.sheet_var.get() if keep_sheet and self.sheet_var.get() in sheets else (sheets[0] if sheets else None)
            self.sheet_menu.configure(values=sheets or ["—"], state="normal" if sheets else "disabled")
            self.sheet_var.set(sheet or "—")
            self.columns, raw = mm.load_table(self.path, sheet)
        except mm.MergeError as e:
            Toast(self.app, str(e), "error", 8000)
            return
        self._raw = raw
        email_col = mm.detect_email_column(self.columns, raw) or self.columns[0]
        self.email_menu.configure(values=self.columns)
        self.email_var.set(email_col)
        self.file_label.configure(text=f"{self.path.name}  ·  {len(raw)} filas  ·  columnas: {', '.join(self.columns)}",
                                  text_color=("gray10", "gray90"))
        self.revalidate()
        self.render_vars()

    def revalidate(self) -> None:
        if not getattr(self, "_raw", None):
            return
        self.rows = mm.validate(self._raw, self.email_var.get())
        counts = {k: sum(1 for r in self.rows if r["_status"] == k) for k in mm.STATUS_LABELS}
        parts = [f"✔ {counts['ok']} válidos"]
        for k in ("invalido", "duplicado", "vacio"):
            if counts[k]:
                parts.append(f"⚠ {counts[k]} {mm.STATUS_LABELS[k].lower()}")
        self.summary.configure(text="  ·  ".join(parts) + ("  (solo se envía a los válidos)" if len(parts) > 1 else ""))
        shown = self.columns[:6]
        cols = ["_estado", *shown]
        self.table.configure(columns=cols)
        self.table.heading("_estado", text="Estado")
        self.table.column("_estado", width=120, anchor="w")
        for c in shown:
            self.table.heading(c, text=c)
            self.table.column(c, width=140, anchor="w")
        self.table.delete(*self.table.get_children())
        for i, r in enumerate(self.rows[:200]):
            self.table.insert("", "end", iid=str(i), tags=(r["_status"],),
                              values=[mm.STATUS_LABELS[r["_status"]], *(r.get(c, "") for c in shown)])
        self.preview_index = 0
        self.update_preview()
        self.update_limits()

    # ------------------------------------------------------------ plantilla
    def render_vars(self) -> None:
        for w in self.vars_box.winfo_children():
            w.destroy()
        ctk.CTkLabel(self.vars_box, text="Insertar:", text_color=MUTED).pack(side="left")
        for name in [*self.columns, *mm.BUILTIN_VARS]:
            ctk.CTkButton(self.vars_box, text="{" + name + "}", width=10, height=24, fg_color=("gray80", "gray25"),
                          text_color=("gray10", "gray90"), hover_color=("gray70", "gray30"),
                          command=lambda n=name: self.insert_var(n)).pack(side="left", padx=2)

    def insert_var(self, name: str) -> None:
        token = "{" + name + "}"
        if self._last_field is self.subject:
            self.subject.insert("insert", token)
        else:
            self.body.insert("insert", token)
        self.update_preview()

    def _valid_rows(self) -> list[dict]:
        return [r for r in self.rows if r["_status"] == "ok"]

    def move_preview(self, step: int) -> None:
        valid = self._valid_rows()
        if valid:
            self.preview_index = (self.preview_index + step) % len(valid)
            self.update_preview()

    def update_preview(self) -> None:
        subject, body = self.subject.get(), text_box_get(self.body)
        missing = mm.missing_placeholders(subject, body, self.columns)
        self.warn.configure(text=("⚠ Estas variables no coinciden con ninguna columna y se enviarían tal cual: "
                                  + ", ".join("{" + m + "}" for m in missing)) if missing and self.columns else "")
        valid = self._valid_rows()
        if not valid:
            self.preview_pos.configure(text="—")
            self.preview_head.configure(text="Abre un archivo para ver cómo queda cada correo.")
            text_box_set(self.preview_body, "", readonly=True)
            self.send_btn.configure(text="✉  Enviar", state="disabled")
            return
        row = valid[min(self.preview_index, len(valid) - 1)]
        self.preview_pos.configure(text=f"Destinatario {self.preview_index + 1} de {len(valid)}")
        self.preview_head.configure(text=f"Para: {row['_email']}\nAsunto: {mm.render(subject, row)}")
        text_box_set(self.preview_body, mm.render(body, row), readonly=True)
        self.send_btn.configure(text=f"✉  Enviar a {len(valid)} destinatarios", state="normal")

    def _account(self) -> dict | None:
        return next((a for a in self.app.service.db.accounts() if account_label(a) == self.acc_var.get()), None)

    def _delay(self) -> float | None:
        try:
            return max(0.0, float(self.delay.get().replace(",", ".")))
        except ValueError:
            Toast(self.app, "La pausa entre correos debe ser un número de segundos.", "error")
            return None

    def update_limits(self) -> None:
        self._update_signature()
        acc = self._account()
        n = len(self._valid_rows())
        if not acc:
            self.limits.configure(text="")
            return
        limit = mm.DAILY_LIMITS.get(acc["type"], 300)
        txt = f"Límite aproximado de {'Gmail' if acc['type'] == 'gmail' else 'Outlook'}: ~{limit} destinatarios por día."
        self.limits.configure(text=txt + (f"  ⚠ Tu lista tiene {n}." if n > limit else ""),
                              text_color="#e5484d" if n > limit else MUTED)

    # ------------------------------------------------------------ plantillas y firma
    def templates(self) -> None:
        templates_menu(self.tpl_btn, self.app, self.use_template,
                       on_save=lambda: save_as_template(self.app, self.subject.get().strip(), text_box_get(self.body)))

    def use_template(self, tpl: dict) -> None:
        # Aquí las variables no se preguntan: salen de las columnas del Excel en cada fila
        def apply(subject: str, body: str) -> None:
            if subject:
                self.subject.delete(0, "end")
                self.subject.insert(0, subject)
            text_box_set(self.body, body)
            self.update_preview()

        fill_template(self.app, tpl, apply, ask_vars=False)

    def _update_signature(self) -> None:
        has = sigmod.has_signature(self._account())
        if has and self.sig_check.cget("state") == "disabled":
            self.sig_check.select()
        self.sig_check.configure(state="normal" if has else "disabled",
                                 text="✍ Agregar firma" if has else "✍ Sin firma (créala en Redactar o Configuración)")
        if not has:
            self.sig_check.deselect()

    def _check_ready(self) -> tuple[dict, str, str] | None:
        acc = self._account()
        subject, body = self.subject.get().strip(), text_box_get(self.body).strip()
        if not acc:
            Toast(self.app, "Primero agrega una cuenta en Configuración.", "error")
        elif not self._valid_rows():
            Toast(self.app, "Abre un archivo con al menos un destinatario válido.", "error")
        elif not subject or not body:
            Toast(self.app, "Escribe el asunto y el mensaje.", "error")
        else:
            return acc, subject, body
        return None

    def send_test(self) -> None:
        ready = self._check_ready()
        if not ready:
            return
        acc, subject, body = ready
        row = self._valid_rows()[min(self.preview_index, len(self._valid_rows()) - 1)]
        sig = bool(self.sig_check.get())
        run_bg(self, lambda: self.app.service.send_test(acc["id"], subject, body, row, signature=sig),
               lambda to: Toast(self.app, f"Prueba enviada a {to} (con los datos del destinatario mostrado).", "ok", 7000),
               lambda e: Toast(self.app, f"No se pudo enviar la prueba: {e}", "error", 8000))

    def send_all(self) -> None:
        ready = self._check_ready()
        delay = self._delay()
        if not ready or delay is None:
            return
        acc, subject, body = ready
        valid = self._valid_rows()
        skipped = len(self.rows) - len(valid)
        missing = mm.missing_placeholders(subject, body, self.columns)
        limit = mm.DAILY_LIMITS.get(acc["type"], 300)
        minutes = len(valid) * delay / 60
        msg = (f"Se enviará un correo individual a {len(valid)} destinatarios desde {acc['email']}.\n"
               + (f"Se omitirán {skipped} fila(s) sin correo válido o repetidas.\n" if skipped else "")
               + f"Duración aproximada: {minutes:.0f} min (pausa de {delay:g} s entre correos).\n")
        if missing:
            msg += "\n⚠ Variables sin columna (se enviarán tal cual): " + ", ".join("{" + m + "}" for m in missing) + "\n"
        if len(valid) > limit:
            msg += (f"\n⚠ Superas el límite aproximado de ~{limit} por día de tu proveedor: puede bloquear los envíos. "
                    "Si pasa, CorreoIA pausará el envío y podrás reanudarlo otro día.\n")
        msg += "\nLa app debe seguir abierta (puede estar en la bandeja) hasta que termine.\n\n¿Enviar ahora?"
        if not messagebox.askyesno("Confirmar envío masivo", msg, parent=self):
            return
        name = f"{self.path.stem if self.path else 'Envío'} · {datetime.now():%d/%m %H:%M}"
        try:
            c = self.app.service.create_campaign(name, acc["id"], subject, body, self.rows, delay,
                                                 signature=bool(self.sig_check.get()))
        except Exception as e:  # noqa: BLE001
            Toast(self.app, str(e), "error")
            return
        self.app.service.start_campaign(c["id"])
        Toast(self.app, f"Envío masivo iniciado: {len(valid)} destinatarios.", "ok")
        self.refresh()
        if c["id"] in self.history.get_children():
            self.history.selection_set(c["id"])

    # ------------------------------------------------------------ historial
    def refresh(self) -> None:
        db = self.app.service.db
        accs = db.accounts()
        labels = [account_label(a) for a in accs] or ["(sin cuentas)"]
        self.acc_menu.configure(values=labels)
        if self.acc_var.get() not in labels:
            self.acc_var.set(labels[0])
        self.update_limits()
        selected = self.history.selection()
        self.history.delete(*self.history.get_children())
        for c in db.campaigns():
            total = len(c["rows"])
            self.history.insert("", "end", iid=c["id"], tags=(c["status"],), values=(
                fmt_date(c["created"]), c["name"], CAMPAIGN_STATUS.get(c["status"], c["status"]),
                f"{c.get('sent', 0)}/{total}", c.get("failed", 0), c.get("note", "")))
        keep = [s for s in selected if s in self.history.get_children()]
        if keep:
            self.history.selection_set(keep)
        elif self.history.get_children():
            self.history.selection_set(self.history.get_children()[0])
        self.update_progress()

    def _selected_campaign(self) -> dict | None:
        sel = self.history.selection()
        return self.app.service.db.get_campaign(sel[0]) if sel else None

    def update_progress(self) -> None:
        c = self._selected_campaign()
        if not c:
            self.progress.set(0)
            self.progress_label.configure(text="Todavía no hay envíos masivos.")
            return
        total = len(c["rows"]) or 1
        done = c.get("sent", 0) + c.get("failed", 0)
        self.progress.set(done / total)
        self.progress_label.configure(text=f"{c['name']}: {c.get('sent', 0)} enviados, {c.get('failed', 0)} con error, "
                                           f"{total - done} pendientes · {CAMPAIGN_STATUS.get(c['status'], c['status'])}")

    def resume(self) -> None:
        c = self._selected_campaign()
        if not c:
            return
        if c["status"] in ("done", "cancelled"):
            Toast(self.app, "Este envío ya terminó. Usa «Reintentar errores» si hubo fallos.", "info")
            return
        if not any(r["status"] == "pending" for r in c["rows"]):
            Toast(self.app, "No quedan destinatarios pendientes.", "info")
            return
        self.app.service.start_campaign(c["id"])
        self.refresh()

    def pause(self) -> None:
        c = self._selected_campaign()
        if c:
            self.app.service.pause_campaign(c["id"])
            self.refresh()

    def cancel(self) -> None:
        c = self._selected_campaign()
        if c and c["status"] not in ("done", "cancelled") and messagebox.askyesno(
                "Cancelar envío", "¿Cancelar este envío masivo? Los pendientes no se enviarán.", parent=self):
            self.app.service.cancel_campaign(c["id"])
            self.refresh()

    def retry(self) -> None:
        c = self._selected_campaign()
        if c:
            n = self.app.service.retry_failed(c["id"])
            Toast(self.app, f"{n} destinatario(s) listos para reintentar: pulsa «Reanudar»." if n
                  else "No hay errores que reintentar.", "info")
            self.refresh()

    def export(self) -> None:
        c = self._selected_campaign()
        if not c:
            return
        path = filedialog.asksaveasfilename(parent=self, title="Exportar resultados", defaultextension=".csv",
                                            initialfile="resultados_envio.csv", filetypes=[("CSV", "*.csv")])
        if path:
            self.app.service.export_campaign_csv(c["id"], path)
            Toast(self.app, "Resultados exportados (se abren con Excel).", "ok")

    def remove(self) -> None:
        c = self._selected_campaign()
        if not c:
            return
        if c["status"] == "running":
            Toast(self.app, "Pausa o cancela el envío antes de eliminarlo.", "error")
            return
        if messagebox.askyesno("Eliminar", "¿Eliminar este envío del historial? (Los correos ya enviados no se ven afectados.)",
                               parent=self):
            self.app.service.db.remove_campaign(c["id"])
            self.refresh()
