"""Tareas y fechas límite (detectadas por la IA en tus correos o creadas a mano)."""
from __future__ import annotations

import re
from datetime import date
from tkinter import messagebox

import customtkinter as ctk

from .common import Toast, make_tree

MUTED = ("gray35", "gray65")
KIND_LABELS = {"pago": "💳 Pago", "reunion": "📅 Reunión", "responder": "↩ Responder", "entrega": "📦 Entrega",
               "otro": "• Otro"}
WAITING = "⏳ Esperando respuesta"
FILTERS = {"Pendientes": "pending", "Hechas": "done", "Todas": None, WAITING: "waiting"}


def due_label(due: str, today: date | None = None) -> tuple[str, str]:
    """Texto y etiqueta de color para la fecha límite."""
    if not due:
        return "Sin fecha", "nodate"
    today = today or date.today()
    d = date.fromisoformat(due)
    delta = (d - today).days
    if delta < 0:
        return f"Vencida ({d:%d/%m})", "overdue"
    if delta == 0:
        return "Hoy", "today"
    if delta == 1:
        return "Mañana", "soon"
    if delta < 7:
        dias = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
        return f"{dias[d.weekday()]} {d:%d/%m}", "soon"
    return f"{d:%d/%m/%Y}", "later"


class TasksView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(head, text="Tareas", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        self.counter = ctk.CTkLabel(head, text="", text_color=MUTED)
        self.counter.pack(side="left", padx=12)
        self.filter_var = ctk.StringVar(value="Pendientes")
        ctk.CTkSegmentedButton(head, values=list(FILTERS), variable=self.filter_var,
                               command=lambda _v: self.refresh()).pack(side="right")

        ctk.CTkLabel(self, anchor="w", justify="left", wraplength=900, text_color=MUTED, text=(
            "La IA detecta en tus correos lo que tienes que hacer (pagar, reuniones, responder, entregar) y su fecha "
            "límite. Te avisa el día antes y el mismo día, y aparecen en tu resumen diario.")).grid(
            row=1, column=0, sticky="ew", pady=(0, 6))

        # nueva tarea manual
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.new_desc = ctk.CTkEntry(row, placeholder_text="Nueva tarea (por ejemplo: Renovar el seguro del auto)")
        self.new_desc.pack(side="left", fill="x", expand=True)
        self.new_desc.bind("<Return>", lambda _e: self.add())
        self.new_due = ctk.CTkEntry(row, width=110, placeholder_text="dd/mm/aaaa")
        self.new_due.pack(side="left", padx=6)
        self.new_kind = ctk.StringVar(value=KIND_LABELS["otro"])
        ctk.CTkOptionMenu(row, variable=self.new_kind, values=list(KIND_LABELS.values()), width=130).pack(side="left")
        ctk.CTkButton(row, text="+ Agregar", width=90, command=self.add).pack(side="left", padx=(6, 0))

        self.tree = make_tree(self, {"status": ("", 40), "due": ("Vence", 130), "task": ("Tarea", 420),
                                     "kind": ("Tipo", 110), "source": ("Del correo", 300)})
        self.tree.container.grid(row=3, column=0, sticky="nsew")
        self.tree.tag_configure("overdue", foreground="#e5484d")
        self.tree.tag_configure("today", foreground="#f5a524")
        self.tree.tag_configure("done", foreground="#8b8d98")
        self.tree.bind("<Double-1>", lambda _e: self.open_email())

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        ctk.CTkButton(btns, text="✓ Marcar como hecha", width=10, fg_color="#2f9e44", hover_color="#2b8a3e",
                      command=lambda: self.set_status("done")).pack(side="left")
        ctk.CTkButton(btns, text="↺ Reabrir", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.set_status("pending")).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="📨 Abrir el correo", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.open_email).pack(side="left")
        ctk.CTkButton(btns, text="Cambiar fecha…", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.change_due).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="Eliminar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.remove).pack(side="right")
        self.nudge_btn = ctk.CTkButton(btns, text="✉ Escribir recordatorio", width=10, fg_color="#7048e8",
                                       hover_color="#5f3dc4", command=self.nudge)
        self.headings = {c: self.tree.heading(c)["text"] for c in ("status", "due", "task", "kind", "source")}

    def _waiting_mode(self) -> bool:
        return self.filter_var.get() == WAITING

    def _refresh_waiting(self) -> None:
        from datetime import datetime

        db = self.app.service.db
        for c, title in zip(("status", "due", "task", "kind", "source"), ("", "Avisar", "Asunto", "Para", "Enviado")):
            self.tree.heading(c, text=title)
        items = db.followups()
        pending = [f for f in items if f["status"] == "pending"]
        now = datetime.now().isoformat()
        late = sum(1 for f in pending if f["due"] <= now)
        self.counter.configure(text=f"{len(pending)} esperando respuesta" + (f" · {late} sin respuesta a tiempo" if late else ""))
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        for f in items:
            if f["status"] == "replied":
                label, tag = f"Respondió {f.get('replied_at', '')[8:10]}/{f.get('replied_at', '')[5:7]}", "done"
            elif f["status"] == "done":
                label, tag = "Cerrado", "done"
            else:
                label, tag = due_label(f["due"][:10])
                if f["due"] <= now:
                    label, tag = "Sin respuesta", "overdue"
            sent = f.get("sent_at", "")
            self.tree.insert("", "end", iid="f:" + f["id"], tags=(tag,), values=(
                "✔" if f["status"] != "pending" else "⏳", label, f["subject"], ", ".join(f.get("to", []))[:60],
                f"{sent[8:10]}/{sent[5:7]} {sent[11:16]}"))
        keep = [x for x in selected if self.tree.exists(x)]
        if keep:
            self.tree.selection_set(keep)

    def _followup(self, iid: str) -> dict | None:
        return next((f for f in self.app.service.db.followups() if "f:" + f["id"] == iid), None)

    def nudge(self) -> None:
        sel = self._selected()
        f = self._followup(sel[0]) if sel else None
        if not f:
            return
        subject = f["subject"] if f["subject"].lower().startswith("re:") else "Re: " + f["subject"]
        sent = f.get("sent_at", "")
        body = (f"Hola:\n\nTe escribo para hacer seguimiento a mi correo del {sent[8:10]}/{sent[5:7]} sobre "
                f"«{f['subject']}». ¿Pudiste revisarlo?\n\nQuedo atento(a). Saludos.")
        self.app.show("compose")
        self.app.views["compose"].prefill(f["account_id"], ", ".join(f.get("to", [])), subject, body)

    def refresh(self) -> None:
        if self._waiting_mode():
            self.nudge_btn.pack(side="right", padx=6)
            self._refresh_waiting()
            return
        self.nudge_btn.pack_forget()
        for c, title in self.headings.items():
            self.tree.heading(c, text=title)
        db = self.app.service.db
        pending = db.tasks("pending")
        overdue = sum(1 for t in pending if t["due"] and t["due"] < date.today().isoformat())
        self.counter.configure(text=f"{len(pending)} pendiente(s)" + (f" · {overdue} vencida(s)" if overdue else ""))
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        for t in db.tasks(FILTERS[self.filter_var.get()]):
            label, tag = due_label(t["due"])
            if t["status"] == "done":
                tag = "done"
            self.tree.insert("", "end", iid=t["id"], tags=(tag,), values=(
                "✔" if t["status"] == "done" else "○", label, t["description"], KIND_LABELS.get(t["kind"], t["kind"]),
                t.get("email_subject") or ("(manual)" if t.get("source") == "manual" else "")))
        keep = [s for s in selected if self.tree.exists(s)]
        if keep:
            self.tree.selection_set(keep)

    @staticmethod
    def _parse_due(text: str) -> str | None:
        text = text.strip()
        if not text:
            return ""
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", text)
        if not m:
            return None
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            return None

    def add(self) -> None:
        desc = self.new_desc.get().strip()
        if not desc:
            return
        due = self._parse_due(self.new_due.get())
        if due is None:
            Toast(self.app, "Fecha no válida. Usa dd/mm/aaaa o déjala vacía.", "error")
            return
        kind = next(k for k, v in KIND_LABELS.items() if v == self.new_kind.get())
        self.app.service.db.add_task(desc, due, kind)
        self.new_desc.delete(0, "end")
        self.new_due.delete(0, "end")
        self.refresh()

    def _selected(self) -> list[str]:
        return list(self.tree.selection())

    def set_status(self, status: str) -> None:
        for tid in self._selected():
            if tid.startswith("f:"):
                self.app.service.db.update_followup(tid[2:], status="done" if status == "done" else "pending")
            else:
                self.app.service.db.update_task(tid, status=status)
        self.refresh()

    def change_due(self) -> None:
        sel = self._selected()
        if not sel:
            return
        dlg = ctk.CTkInputDialog(title="Cambiar fecha", text="Nueva fecha límite (dd/mm/aaaa, vacía = sin fecha):")
        value = dlg.get_input()
        if value is None:
            return
        due = self._parse_due(value)
        if due is None:
            Toast(self.app, "Fecha no válida. Usa dd/mm/aaaa.", "error")
            return
        for tid in sel:
            if tid.startswith("f:"):
                self.app.service.db.update_followup(tid[2:], due=(due or date.today().isoformat()) + "T09:00:00",
                                                    notified="", status="pending")
            else:
                self.app.service.db.update_task(tid, due=due, edited=True, notified="")
        self.refresh()

    def open_email(self) -> None:
        sel = self._selected()
        if not sel:
            return
        if sel[0].startswith("f:"):
            f = self._followup(sel[0])
            if f and f.get("replied_key"):
                self.app.open_email(f["replied_key"])
            else:
                Toast(self.app, "Todavía no hay respuesta a este correo.", "info")
            return
        task = next((t for t in self.app.service.db.tasks() if t["id"] == sel[0]), None)
        if task and task.get("email_key"):
            self.app.open_email(task["email_key"])
        else:
            Toast(self.app, "Esta tarea se creó a mano: no tiene correo asociado.", "info")

    def remove(self) -> None:
        sel = self._selected()
        if sel and messagebox.askyesno("Eliminar", f"¿Eliminar {len(sel)} tarea(s)?", parent=self):
            for tid in sel:
                if tid.startswith("f:"):
                    self.app.service.db.remove_followup(tid[2:])
                else:
                    self.app.service.db.remove_task(tid)
            self.refresh()
