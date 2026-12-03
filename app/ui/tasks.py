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
FILTERS = {"Pendientes": "pending", "Hechas": "done", "Todas": None}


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

    def refresh(self) -> None:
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
            self.app.service.db.update_task(tid, due=due, edited=True, notified="")
        self.refresh()

    def open_email(self) -> None:
        sel = self._selected()
        if not sel:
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
                self.app.service.db.remove_task(tid)
            self.refresh()
