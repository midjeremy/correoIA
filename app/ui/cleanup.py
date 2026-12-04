"""Limpieza de suscripciones: quién te escribe más y cómo dejar de recibirlo."""
from __future__ import annotations

import webbrowser
from tkinter import messagebox

import customtkinter as ctk

from .common import Toast, fmt_date, make_tree, run_bg

MUTED = ("gray35", "gray65")
FILTERS = ("Boletines y publicidad", "Todos los remitentes")


class CleanupView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        self._stats: dict[str, dict] = {}

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ctk.CTkLabel(head, text="Limpieza", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        self.summary = ctk.CTkLabel(head, text="", text_color=MUTED)
        self.summary.pack(side="left", padx=12)
        self.filter_var = ctk.StringVar(value=FILTERS[0])
        ctk.CTkSegmentedButton(head, values=list(FILTERS), variable=self.filter_var,
                               command=lambda _v: self.refresh()).pack(side="right")

        ctk.CTkLabel(self, anchor="w", justify="left", wraplength=950, text_color=MUTED, text=(
            "Remitentes que más te escriben, primero los boletines y la publicidad. Puedes darte de baja, archivar "
            "todos sus correos en Gmail/Outlook (no se borran) o hacer que siempre vayan a «No importante».")).grid(
            row=1, column=0, sticky="ew", pady=(0, 6))

        self.tree = make_tree(self, {"sender": ("Remitente", 300), "count": ("Correos", 70),
                                     "month": ("Último mes", 90), "unimp": ("No importantes", 110),
                                     "last": ("Último", 120), "state": ("Estado", 230)})
        self.tree.container.grid(row=2, column=0, sticky="nsew")
        self.tree.tag_configure("done", foreground="#8b8d98")
        self.tree.tag_configure("risk", foreground="#e5484d")

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        ctk.CTkButton(btns, text="✋ Darme de baja", width=10, fg_color="#e5484d", hover_color="#c92a2a",
                      command=self.unsubscribe).pack(side="left")
        ctk.CTkButton(btns, text="🗄 Archivar todos sus correos", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.archive_all).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="⬇ Siempre «No importante»", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.always_unimportant).pack(side="left")
        ctk.CTkButton(btns, text="📨 Ver sus correos", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.show_emails).pack(side="right")

    def refresh(self) -> None:
        stats = self.app.service.sender_stats()
        if self.filter_var.get() == FILTERS[0]:
            stats = [g for g in stats if g["newsletter"]]
        self._stats = {g["sender"]: g for g in stats}
        self.summary.configure(text=f"{len(stats)} remitentes · {sum(g['count'] for g in stats)} correos")
        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        for g in stats:
            state = []
            if g["risky"]:
                state.append("⚠ posible estafa")
            if g["unsubscribed"]:
                state.append(f"baja pedida {fmt_date(g['unsubscribed'])[:10]}")
            elif g["unsubscribe"]:
                state.append("baja automática disponible" if g["unsubscribe"].get("one_click") else "tiene enlace de baja")
            if g["archived"]:
                state.append(f"{g['archived']} archivados")
            tag = "risk" if g["risky"] else "done" if g["unsubscribed"] else ""
            self.tree.insert("", "end", iid=g["sender"], tags=(tag,), values=(
                g["name"][:70], g["count"], g["last_month"], f"{g['unimportant']} de {g['count']}",
                fmt_date(g["last"])[:10], " · ".join(state)))
        keep = [s for s in selected if self.tree.exists(s)]
        if keep:
            self.tree.selection_set(keep)

    def _selected(self) -> list[str]:
        return list(self.tree.selection())

    def unsubscribe(self) -> None:
        sel = self._selected()
        if not sel:
            return
        if len(sel) > 1:
            Toast(self.app, "Date de baja de un remitente a la vez.", "info")
            return
        sender = sel[0]
        if not messagebox.askyesno("Darme de baja", f"¿Pedir a {sender} que deje de enviarte correos?", parent=self):
            return
        svc = self.app.service

        def done(res):
            action = res["action"]
            if action == "open":
                webbrowser.open(res["url"])
                Toast(self.app, res["detail"], "info", 7000)
            elif action == "mailto":
                if messagebox.askyesno("Darme de baja", res["detail"] + "\n\n¿Enviarlo?", parent=self):
                    run_bg(self, lambda: svc.unsubscribe(sender, confirm_mailto=True), done,
                           lambda e: Toast(self.app, f"No se pudo: {e}", "error", 8000))
                return
            elif action in ("done", "sent"):
                Toast(self.app, res["detail"], "ok", 7000)
            else:
                messagebox.showinfo("Darme de baja", res["detail"], parent=self)
            self.refresh()

        self.app.set_status(f"Buscando cómo darte de baja de {sender}…")
        run_bg(self, lambda: svc.unsubscribe(sender, confirm_mailto=False), done,
               lambda e: Toast(self.app, f"No se pudo: {e}", "error", 8000))

    def archive_all(self) -> None:
        sel = self._selected()
        if not sel:
            return
        keys = [k for s in sel for k in self.app.service.keys_from_sender(s)]
        if not messagebox.askyesno("Archivar", f"¿Archivar en tu Gmail/Outlook los {len(keys)} correo(s) de "
                                               f"{len(sel)} remitente(s)?\n\nSalen de Recibidos; no se borran.",
                                   parent=self):
            return

        def done(res):
            if res["errors"]:
                Toast(self.app, f"{res['done']} archivado(s). Error: {res['errors'][0]}", "error", 8000)
            else:
                Toast(self.app, f"{res['done']} correo(s) archivados.", "ok")
            self.refresh()

        run_bg(self, lambda: self.app.service.apply_box_actions(keys, manual={"archive": True}), done,
               lambda e: Toast(self.app, str(e), "error", 8000))

    def always_unimportant(self) -> None:
        sel = self._selected()
        if not sel:
            return
        keys = [k for s in sel for k in self.app.service.keys_from_sender(s)]
        run_bg(self, lambda: self.app.service.learn(keys, "no_importante"),
               lambda _r: (Toast(self.app, f"Listo: los correos de {len(sel)} remitente(s) irán siempre a "
                                           "«No importante».", "ok"), self.refresh()),
               lambda e: Toast(self.app, str(e), "error"))

    def show_emails(self) -> None:
        sel = self._selected()
        if sel:
            inbox = self.app.views["inbox"]
            self.app.show("inbox")
            inbox.cat_var.set("Todas")
            inbox.acc_var.set("Todas")
            inbox.search.delete(0, "end")
            inbox.search.insert(0, sel[0])
            inbox.refresh()
