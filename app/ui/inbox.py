"""Bandeja: lista de correos con categoría, resumen y filtros."""
from __future__ import annotations

from pathlib import Path

from datetime import datetime, timedelta

import customtkinter as ctk

from .. import search as searchmod
from .. import threads
from ..database import CATEGORIES, CATEGORY_LABELS
from . import links as linkmod
from .common import CAT_COLORS, Toast, account_label, fmt_date, make_tree, run_bg, text_box_set, unchanged

def _fmt_size(size) -> str:
    size = int(size or 0)
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.0f} KB"
    return f"{size / 1024 / 1024:.1f} MB"


def _subject(e: dict, count: int = 1) -> str:
    prefix = ""
    if (e.get("risk") or {}).get("level") == "alto":
        prefix += "⚠ "
    if e.get("resurfaced"):
        prefix += "🔔 "
    if e.get("attachments"):
        prefix += "📎 "
    return prefix + (e.get("subject") or "") + (f"  ({count})" if count > 1 else "")


def _snoozed(e: dict, now: str) -> bool:
    return bool(e.get("snoozed_until")) and e["snoozed_until"] > now


def open_file(path: str) -> None:
    """Abre el archivo con el programa predeterminado del sistema."""
    import os
    import subprocess
    import sys

    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606 - el usuario pidió abrir su adjunto
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


SNOOZED = "⏰ Pospuestos"
FILTERS = {"Todas": "all", **{CATEGORY_LABELS[c]: c for c in (*CATEGORIES, None)}, SNOOZED: "all"}
RISK_COLOR = "#e5484d"


class InboxView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2, minsize=380)
        self.grid_rowconfigure(2, weight=1)
        self._rows: dict[str, dict] = {}
        self._thread_of: dict[str, int] = {}

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(head, text="Bandeja", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="⟳  Revisar", width=110, command=app.sync_now).pack(side="right")
        ctk.CTkButton(head, text="✦  Analizar pendientes", width=170, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=self.analyze_pending).pack(side="right", padx=8)
        ctk.CTkButton(head, text="↻  Re-analizar todo con IA", width=190, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.reanalyze_all).pack(side="right")
        self.threads_var = ctk.BooleanVar(value=bool(app.service.db.settings.get("inbox_threads", True)))
        ctk.CTkCheckBox(head, text="💬 Agrupar conversaciones", variable=self.threads_var,
                        command=self._toggle_threads).pack(side="right", padx=12)

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        bar = ctk.CTkFrame(top, fg_color="transparent")
        bar.pack(fill="x")
        ctk.CTkLabel(bar, text="Categoría:").pack(side="left")
        self.cat_var = ctk.StringVar(value="Todas")
        ctk.CTkSegmentedButton(bar, values=list(FILTERS), variable=self.cat_var,
                               command=lambda _v: self.refresh()).pack(side="left", padx=(6, 16))
        ctk.CTkLabel(bar, text="Cuenta:").pack(side="left")
        self.acc_var = ctk.StringVar(value="Todas")
        self.acc_menu = ctk.CTkOptionMenu(bar, variable=self.acc_var, values=["Todas"], width=200,
                                          command=lambda _v: self.refresh())
        self.acc_menu.pack(side="left", padx=6)
        # Búsqueda (siempre visible) y filtros avanzados (se muestran con «⚙ Filtros»)
        bar2 = ctk.CTkFrame(top, fg_color="transparent")
        bar2.pack(fill="x", pady=(8, 0))
        self.search = ctk.CTkEntry(bar2, placeholder_text="🔍 Buscar en asunto, remitente, resumen o adjuntos…", width=360)
        self.search.pack(side="left")
        self.search.bind("<KeyRelease>", lambda _e: self._refresh_soon())
        self.filters_btn = ctk.CTkButton(bar2, text="⚙ Filtros", width=10, fg_color="transparent", border_width=1,
                                         text_color=("gray10", "gray90"), command=self.toggle_filters)
        self.filters_btn.pack(side="left", padx=(8, 0))
        self.saved_btn = ctk.CTkButton(bar2, text="★ Búsquedas guardadas ▾", width=10, fg_color="transparent",
                                       border_width=1, text_color=("gray10", "gray90"), command=self.saved_menu)
        self.saved_btn.pack(side="left", padx=(8, 0))
        self.filters = ctk.CTkFrame(top, corner_radius=10)
        fl = self.filters
        self.f_sender = ctk.CTkEntry(fl, placeholder_text="De (nombre o correo)", width=170)
        self.f_from = ctk.CTkEntry(fl, placeholder_text="Desde dd/mm/aaaa", width=125)
        self.f_to = ctk.CTkEntry(fl, placeholder_text="Hasta dd/mm/aaaa", width=125)
        for w in (self.f_sender, self.f_from, self.f_to):
            w.pack(side="left", padx=(10, 0), pady=8)
            w.bind("<KeyRelease>", lambda _e: self._refresh_soon())
        self.f_atts = ctk.BooleanVar(value=False)
        self.f_unread = ctk.BooleanVar(value=False)
        self.f_body = ctk.BooleanVar(value=False)
        for text, var in (("📎 Con adjuntos", self.f_atts), ("Sin abrir", self.f_unread),
                          ("Buscar en el texto", self.f_body)):
            ctk.CTkCheckBox(fl, text=text, variable=var, command=self.refresh).pack(side="left", padx=(12, 0))
        ctk.CTkButton(fl, text="★ Guardar", width=10, command=self.save_search).pack(side="right", padx=10)
        ctk.CTkButton(fl, text="Limpiar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.clear_filters).pack(side="right")
        self._filters_shown = False

        self.tree = make_tree(self, {
            "cat": ("Categoría", 110), "date": ("Fecha", 120), "from": ("De", 170), "subject": ("Asunto", 260),
        }, tree_column=28)
        self.tree.container.grid(row=2, column=0, sticky="nsew", padx=(0, 10))
        for c in (*CATEGORIES, None):
            self.tree.tag_configure(str(c), foreground=CAT_COLORS[c])
        self.tree.tag_configure("risk", foreground=RISK_COLOR)
        self._style_unread()
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.show_selected())

        # Detalle
        det = ctk.CTkFrame(self, corner_radius=12)
        det.grid(row=2, column=1, sticky="nsew")
        det.grid_columnconfigure(0, weight=1)
        det.grid_rowconfigure(6, weight=1)
        self.d_subject = ctk.CTkLabel(det, text="Selecciona un correo", font=ctk.CTkFont(size=16, weight="bold"),
                                      wraplength=340, justify="left", anchor="w")
        self.d_subject.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 2))
        self.d_meta = ctk.CTkLabel(det, text="", anchor="w", justify="left", text_color=("gray35", "gray65"), wraplength=340)
        self.d_meta.grid(row=1, column=0, sticky="ew", padx=14)
        self.d_cat = ctk.CTkLabel(det, text="", anchor="w", justify="left", wraplength=340,
                                  font=ctk.CTkFont(weight="bold"))
        self.d_cat.grid(row=2, column=0, sticky="ew", padx=14, pady=(6, 0))
        sumbox = ctk.CTkFrame(det, fg_color=("gray86", "gray20"), corner_radius=8)
        self.d_risk = ctk.CTkFrame(det, fg_color=("#ffe3e3", "#3b1219"), corner_radius=8)
        self.d_risk.grid(row=3, column=0, sticky="ew", padx=14, pady=(8, 0))
        self.d_risk.grid_columnconfigure(0, weight=1)
        self.d_risk_label = ctk.CTkLabel(self.d_risk, text="", justify="left", anchor="w", wraplength=315,
                                         text_color=RISK_COLOR)
        self.d_risk_label.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 4))
        ctk.CTkButton(self.d_risk, text="No es estafa", width=90, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.not_scam).grid(row=1, column=0, sticky="w", padx=10, pady=(0, 8))
        self.d_risk.grid_remove()
        sumbox.grid(row=4, column=0, sticky="ew", padx=14, pady=8)
        ctk.CTkLabel(sumbox, text="Resumen", font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=10, pady=(6, 0))
        self.d_summary = ctk.CTkLabel(sumbox, text="", wraplength=340, justify="left", anchor="w")
        self.d_summary.pack(anchor="w", fill="x", padx=10, pady=(0, 8))
        self.d_atts = ctk.CTkFrame(det, fg_color=("gray86", "gray20"), corner_radius=8)
        self.d_atts.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 8))
        self.d_atts.grid_remove()
        self._att_loading: set[str] = set()
        self._att_errors: dict[str, str] = {}
        self.d_body = ctk.CTkTextbox(det, wrap="word")
        self.d_body.grid(row=6, column=0, sticky="nsew", padx=14, pady=(0, 8))
        self._links_tried: set[str] = set()
        self._link_tags: list[str] = []
        tb = self.d_body._textbox
        tb.tag_configure("link", underline=True)
        tb.tag_bind("link", "<Enter>", lambda _e: tb.configure(cursor="hand2"))
        tb.tag_bind("link", "<Leave>", lambda _e: (tb.configure(cursor="xterm"), self.app.set_status("")))

        actions = ctk.CTkFrame(det, fg_color="transparent")
        actions.grid(row=7, column=0, sticky="ew", padx=14, pady=(0, 6))
        actions2 = ctk.CTkFrame(det, fg_color="transparent")
        actions2.grid(row=8, column=0, sticky="ew", padx=14, pady=(0, 6))
        actions3 = ctk.CTkFrame(det, fg_color="transparent")
        actions3.grid(row=9, column=0, sticky="ew", padx=14, pady=(0, 6))
        actions4 = ctk.CTkFrame(det, fg_color="transparent")
        actions4.grid(row=10, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.quick_btn = ctk.CTkButton(actions4, text="💬 Respuesta rápida ▾", width=10, fg_color="transparent",
                                       border_width=1, text_color=("gray10", "gray90"), command=self.quick_menu)
        self.quick_btn.pack(side="left")
        ctk.CTkButton(actions4, text="⚡ Crear regla", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.new_rule).pack(side="left", padx=6)
        ctk.CTkLabel(actions, text="Mover a:").pack(side="left")
        for c in CATEGORIES:
            ctk.CTkButton(actions, text=CATEGORY_LABELS[c], width=10, fg_color=CAT_COLORS[c],
                          hover_color=CAT_COLORS[c], text_color="white",
                          command=lambda cat=c: self.set_category(cat)).pack(side="left", padx=3)
        ctk.CTkButton(actions3, text="✦ Responder con IA", width=10, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=self.reply_ai).pack(side="right")
        ctk.CTkButton(actions3, text="↩ Responder", width=10, command=self.reply).pack(side="right", padx=(6, 6))
        ctk.CTkButton(actions2, text="🗄 Archivar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.box_action({"archive": True})).pack(side="left")
        ctk.CTkButton(actions2, text="✓ Leído", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.box_action({"read": True})).pack(side="left", padx=6)
        self.snooze_btn = ctk.CTkButton(actions2, text="⏰ Posponer", width=10, fg_color="transparent", border_width=1,
                                        text_color=("gray10", "gray90"), command=self.snooze_menu)
        self.snooze_btn.pack(side="left")
        self.links_btn = ctk.CTkButton(actions3, text="🔗 Enlaces", width=10, fg_color="transparent", border_width=1,
                                       text_color=("gray10", "gray90"), command=self.links_menu)
        self.links_btn.pack(side="left")
        ctk.CTkButton(actions2, text="Re-analizar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.reanalyze).pack(side="right", padx=6)

    # ------------------------------------------------------------
    def refresh(self) -> None:
        # Si nada cambió (datos, filtros, hora de los pospuestos) no se vuelve a llenar la lista de miles de filas
        minute = datetime.now().strftime("%Y-%m-%dT%H:%M")
        if unchanged(self, tuple(self.current_filters().items()), self.cat_var.get(), self.acc_var.get(),
                     bool(self.threads_var.get()), minute):
            return
        db = self.app.service.db
        accs = db.accounts()
        labels = ["Todas"] + [account_label(a) for a in accs]
        self.acc_menu.configure(values=labels)
        if self.acc_var.get() not in labels:
            self.acc_var.set("Todas")
        acc_id = next((a["id"] for a in accs if account_label(a) == self.acc_var.get()), None)
        emails = db.emails(acc_id, FILTERS[self.cat_var.get()])
        now = datetime.now().replace(microsecond=0).isoformat()
        if self.cat_var.get() == SNOOZED:
            emails = sorted((e for e in emails if _snoozed(e, now)), key=lambda e: e["snoozed_until"])
        else:
            emails = [e for e in emails if not _snoozed(e, now)]
        flt = self.current_filters()
        if not searchmod.is_empty(flt):
            emails = [e for e in emails if searchmod.matches(e, flt, db.body)]
        self._update_filters_btn(flt)

        selected = set(self.tree.selection())
        opened = {k for k in self.tree.get_children() if self.tree.item(k, "open")}
        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        self._thread_of = {}
        groups = threads.group(emails) if self.threads_var.get() and self.cat_var.get() != SNOOZED else [[e] for e in emails]
        for g in groups:
            head = g[0]
            self._insert_row("", head, len(g))
            for e in g[1:]:
                self._insert_row(head["key"], e)
            if len(g) > 1:
                for e in g:
                    self._thread_of[e["key"]] = len(g)
                if head["key"] in opened:
                    self.tree.item(head["key"], open=True)
        keep = [k for k in selected if k in self._rows]
        if keep:
            for k in keep:
                parent = self.tree.parent(k)
                if parent:
                    self.tree.item(parent, open=True)
            self.tree.selection_set(keep)

    def _insert_row(self, parent: str, e: dict, count: int = 1) -> None:
        self._rows[e["key"]] = e
        tags = (str(e.get("category")),) + (("risk",) if (e.get("risk") or {}).get("level") == "alto" else ()) \
            + (("unread",) if e.get("opened") is False else ())
        values = (CATEGORY_LABELS.get(e.get("category")), fmt_date(e["date"]), e["from"][:60],
                  ("↳ " if parent else "") + _subject(e, count))
        # Llamada directa a Tk: con miles de filas es bastante más rápida que Treeview.insert
        self.tree.tk.call(self.tree._w, "insert", parent, "end", "-id", e["key"], "-tags", tags, "-values", values)

    def _toggle_threads(self) -> None:
        self.app.service.db.set_setting("inbox_threads", bool(self.threads_var.get()))
        self.refresh()

    def select(self, key: str) -> None:
        self.cat_var.set("Todas")
        self.acc_var.set("Todas")
        self._set_filters(searchmod.empty())
        self.refresh()
        if key in self._rows:
            parent = self.tree.parent(key)
            if parent:
                self.tree.item(parent, open=True)
            self.tree.selection_set(key)
            self.tree.see(key)

    # ------------------------------------------------------------ respuestas rápidas
    def quick_menu(self) -> None:
        import tkinter as tk

        key = self._current_key()
        if not key:
            Toast(self.app, "Primero elige un correo.", "info")
            return
        e = self._rows.get(key)
        menu = tk.Menu(self, tearoff=0)
        for q in self.app.service.quick_replies():
            label = q["text"] if len(q["text"]) <= 70 else q["text"][:67] + "…"
            menu.add_command(label=label, command=lambda t=q["text"]: self._quick_reply(e, t))
        menu.add_separator()
        menu.add_command(label="✦ Sugerir respuestas con IA…", command=lambda: self._suggest_quick(e))
        menu.add_command(label="Editar respuestas rápidas…", command=lambda: QuickRepliesDialog(self.app))
        b = self.quick_btn
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() - 10 - 24 * (len(self.app.service.db.quick_replies()) + 3))

    def _quick_reply(self, e: dict, text: str) -> None:
        """Abre Redactar con la respuesta escrita: la revisas y envías tú."""
        self.app.compose_reply({**e, "body": self.app.service.db.body(e["key"]) or e.get("body", "")}, text)

    def _suggest_quick(self, e: dict) -> None:
        import tkinter as tk

        self.app.set_status("✦ Pidiendo sugerencias de respuesta a la IA…")

        def done(options):
            self.app.set_status("")
            menu = tk.Menu(self, tearoff=0)
            for t in options:
                label = t if len(t) <= 90 else t[:87] + "…"
                menu.add_command(label="✦ " + label, command=lambda x=t: self._quick_reply(e, x))
            b = self.quick_btn
            menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() - 10 - 24 * len(options))

        def fail(err):
            self.app.set_status("")
            Toast(self.app, str(err), "error", 8000)

        run_bg(self, lambda: self.app.service.suggest_quick_replies(e["key"]), done, fail)

    # ------------------------------------------------------------ reglas propias
    def new_rule(self) -> None:
        from .rules_ui import RuleEditor, preset_from_email

        key = self._current_key()
        e = self._rows.get(key) if key else None
        RuleEditor(self.app, preset=preset_from_email(e) if e else None)

    # ------------------------------------------------------------ búsqueda avanzada
    def _refresh_soon(self, ms: int = 180) -> None:
        """Al escribir, se filtra cuando paras un instante (no en cada tecla)."""
        if getattr(self, "_search_job", None):
            self.after_cancel(self._search_job)
        self._search_job = self.after(ms, self._run_search)

    def _run_search(self) -> None:
        self._search_job = None
        self.refresh()

    def _style_unread(self) -> None:
        from . import appearance

        self.tree.tag_configure("unread", font=("Segoe UI", max(8, round(10 * appearance.scale())), "bold"))

    def current_filters(self) -> dict:
        return searchmod.normalize({
            "text": self.search.get(), "sender": self.f_sender.get(), "date_from": self.f_from.get(),
            "date_to": self.f_to.get(), "attachments": self.f_atts.get(), "unread": self.f_unread.get(),
            "in_body": self.f_body.get()})

    def _set_filters(self, f: dict) -> None:
        f = searchmod.normalize(f)
        for entry, value in ((self.search, f["text"]), (self.f_sender, f["sender"]),
                             (self.f_from, f["date_from"]), (self.f_to, f["date_to"])):
            entry.delete(0, "end")
            if value:
                entry.insert(0, value)
        self.f_atts.set(f["attachments"])
        self.f_unread.set(f["unread"])
        self.f_body.set(f["in_body"])
        advanced = any(f[k] for k in ("sender", "date_from", "date_to", "attachments", "unread", "in_body"))
        if advanced and not self._filters_shown:
            self.toggle_filters()

    def _update_filters_btn(self, f: dict) -> None:
        n = sum(1 for k in ("sender", "date_from", "date_to", "attachments", "unread") if f[k])
        self.filters_btn.configure(text=f"⚙ Filtros ({n})" if n else "⚙ Filtros")

    def toggle_filters(self) -> None:
        self._filters_shown = not self._filters_shown
        if self._filters_shown:
            self.filters.pack(fill="x", pady=(6, 0))
        else:
            self.filters.pack_forget()

    def clear_filters(self) -> None:
        self._set_filters(searchmod.empty())
        self.refresh()

    def save_search(self) -> None:
        f = self.current_filters()
        if searchmod.is_empty(f):
            Toast(self.app, "Primero escribe algo en la búsqueda o elige un filtro.", "info")
            return
        dlg = ctk.CTkInputDialog(title="Guardar búsqueda", text=f"Nombre para «{searchmod.describe(f)}»:")
        name = dlg.get_input()
        if not name:
            return
        db = self.app.service.db
        try:
            db.set_setting("saved_searches", searchmod.add_saved(db.settings, name, f))
        except ValueError as e:
            Toast(self.app, str(e), "error")
            return
        Toast(self.app, f"Búsqueda «{name.strip()}» guardada. Está en «★ Guardadas».", "ok")

    def apply_saved(self, name: str) -> None:
        item = next((s for s in searchmod.saved(self.app.service.db.settings) if s["name"] == name), None)
        if item:
            self._set_filters(item["filters"])
            self.refresh()

    def saved_menu(self) -> None:
        import tkinter as tk

        db = self.app.service.db
        items = searchmod.saved(db.settings)
        menu = tk.Menu(self, tearoff=0)
        if not items:
            menu.add_command(label="No hay búsquedas guardadas (usa ⚙ Filtros → ★ Guardar búsqueda)", state="disabled")
        for it in items:
            menu.add_command(label=f'{it["name"]}   ·   {searchmod.describe(it["filters"])}',
                             command=lambda n=it["name"]: self.apply_saved(n))
        if items:
            sub = tk.Menu(menu, tearoff=0)
            for it in items:
                sub.add_command(label=it["name"], command=lambda n=it["name"]: (
                    db.set_setting("saved_searches", searchmod.remove_saved(db.settings, n)),
                    Toast(self.app, f"Se eliminó «{n}».", "ok")))
            menu.add_separator()
            menu.add_cascade(label="Eliminar", menu=sub)
        b = self.saved_btn
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def show_search(self, text: str) -> None:
        """Muestra la bandeja filtrada por un texto (p. ej. un remitente desde el Panel)."""
        self.cat_var.set("Todas")
        self.acc_var.set("Todas")
        self._set_filters({**searchmod.empty(), "text": text})
        self.refresh()

    def show_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        e = self._rows.get(sel[0])
        if not e:
            return
        acc = self.app.service.db.get_account(e["account_id"])
        self.d_subject.configure(text=e["subject"])
        meta = f'De: {e["from"]}\nFecha: {fmt_date(e["date"])}\nCuenta: {acc["email"] if acc else "?"}'
        if self._thread_of.get(e["key"], 1) > 1:
            meta += f'\n💬 Conversación de {self._thread_of[e["key"]]} correos (▸ en la lista para verlos)'
        if e.get("snoozed_until"):
            meta += f'\n⏰ Pospuesto hasta {fmt_date(e["snoozed_until"])}'
        self.d_meta.configure(text=meta)
        risk = e.get("risk") or {}
        if risk.get("level"):
            title = "⚠ POSIBLE ESTAFA" if risk["level"] == "alto" else "⚠ Correo con señales dudosas"
            self.d_risk_label.configure(text=title + "\n" + "\n".join("• " + r for r in risk.get("reasons", [])[:4])
                                        + "\nNo abras enlaces ni adjuntos, ni entregues datos o claves.")
            self.d_risk.grid()
        else:
            self.d_risk.grid_remove()
        self.snooze_btn.configure(text="⏰ Quitar posposición" if e.get("snoozed_until") else "⏰ Posponer")
        if e.get("resurfaced"):
            self.app.service.db.update_email(e["key"], resurfaced="")
            e["resurfaced"] = ""
        if e.get("opened") is False:
            self.app.service.db.update_email(e["key"], opened=True)
            e["opened"] = True
            tags = tuple(t for t in self.tree.item(e["key"], "tags") if t != "unread")
            self.tree.item(e["key"], tags=tags)
        cat = e.get("category")
        self.d_cat.configure(text=f'● {CATEGORY_LABELS.get(cat)}' + (f'  —  {e["reason"]}' if e.get("reason") else ""),
                             text_color=CAT_COLORS[cat])
        self.d_summary.configure(text=e.get("summary") or "Aún no analizado.")
        text_box_set(self.d_body, e.get("body", ""), readonly=True)
        self._render_links(e)
        self._render_attachments(e)

    # ------------------------------------------------------------ estafas
    def not_scam(self) -> None:
        from tkinter import messagebox

        key = self._current_key()
        if not key:
            return
        e = self._rows.get(key, {})
        sender = e.get("from", "")
        trust = messagebox.askyesnocancel(
            "No es estafa", f"¿Confiar también en los próximos correos de {sender}?\n\n"
                            "Sí: no se volverán a marcar.\nNo: solo se quita el aviso de este correo.", parent=self)
        if trust is None:
            return
        self.app.service.mark_not_scam(key, trust_sender=trust)
        self.refresh()
        self.show_selected()

    # ------------------------------------------------------------ posponer
    def snooze_menu(self) -> None:
        import tkinter as tk

        keys = self._selected_keys()
        if not keys:
            return
        e = self._rows.get(keys[0], {})
        if e.get("snoozed_until"):
            for k in keys:
                self.app.service.snooze(k, None)
            Toast(self.app, "Se quitó la posposición.", "ok")
            self.refresh()
            self.show_selected()
            return
        now = datetime.now().replace(second=0, microsecond=0)
        tomorrow9 = (now + timedelta(days=1)).replace(hour=9, minute=0)
        monday9 = (now + timedelta(days=(7 - now.weekday()) or 7)).replace(hour=9, minute=0)
        options = [("En 3 horas", now + timedelta(hours=3))]
        if now.hour < 17:
            options.append(("Esta tarde (18:00)", now.replace(hour=18, minute=0)))
        options += [("Mañana a las 09:00", tomorrow9), ("El lunes a las 09:00", monday9),
                    ("En una semana", (now + timedelta(days=7)).replace(hour=9, minute=0))]
        menu = tk.Menu(self, tearoff=0)
        for label, when in options:
            menu.add_command(label=f"{label}   ·   {when:%d/%m %H:%M}", command=lambda w=when: self._snooze(keys, w))
        menu.add_separator()
        menu.add_command(label="Elegir fecha y hora…", command=lambda: self._snooze_custom(keys))
        b = self.snooze_btn
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() - 10 - 26 * (len(options) + 2))

    def _snooze_custom(self, keys: list[str]) -> None:
        dlg = ctk.CTkInputDialog(title="Posponer", text="¿Cuándo te lo recuerdo? (dd/mm/aaaa HH:MM)")
        value = (dlg.get_input() or "").strip()
        if not value:
            return
        try:
            when = datetime.strptime(value, "%d/%m/%Y %H:%M")
        except ValueError:
            Toast(self.app, "Fecha no válida. Usa dd/mm/aaaa HH:MM, por ejemplo 15/12/2026 09:30.", "error")
            return
        if when <= datetime.now():
            Toast(self.app, "Elige una fecha futura.", "error")
            return
        self._snooze(keys, when)

    def _snooze(self, keys: list[str], when: datetime) -> None:
        for k in keys:
            self.app.service.snooze(k, when)
        Toast(self.app, f"{len(keys)} correo(s) pospuesto(s) hasta el {when:%d/%m a las %H:%M}. "
                        f"Te avisaré y volverán a la bandeja. Los ves en «{SNOOZED}».", "ok", 6000)
        self.refresh()

    # ------------------------------------------------------------ adjuntos
    # ------------------------------------------------------------ enlaces
    def _render_links(self, e: dict) -> None:
        """Marca los enlaces en el texto del correo (subrayados y en azul) para abrirlos con un clic."""
        tb = self.d_body._textbox
        for tag in self._link_tags:
            tb.tag_delete(tag)
        self._link_tags = []
        tb.tag_remove("link", "1.0", "end")
        dark = ctk.get_appearance_mode() == "Dark"
        tb.tag_configure("link", foreground=linkmod.LINK_COLOR[1 if dark else 0])
        links = e.get("links") if isinstance(e.get("links"), list) else []
        texts = {x["href"]: x.get("text", "") for x in links}
        for i, (a, b, href) in enumerate(linkmod.link_spans(e.get("body", ""), links)):
            tag = f"link{i}"
            tb.tag_add("link", f"1.0+{a}c", f"1.0+{b}c")
            tb.tag_add(tag, f"1.0+{a}c", f"1.0+{b}c")
            tb.tag_bind(tag, "<Button-1>", lambda _ev, h=href: self._open_link(h, texts.get(h, "")))
            tb.tag_bind(tag, "<Enter>", lambda _ev, h=href: self.app.set_status(f"🔗 {h[:150]}"))
            self._link_tags.append(tag)
        tb.tag_raise("link")
        n = len({h for *_x, h in linkmod.link_spans(e.get("body", ""), links)} | set(texts))
        self.links_btn.configure(text=f"🔗 Enlaces ({n})" if n else "🔗 Enlaces")
        if not isinstance(e.get("links"), list) and e["key"] not in self._links_tried:
            self._load_links(e["key"])  # correo anterior a la 1.6.1: se piden una vez al proveedor

    def _load_links(self, key: str, then=None) -> None:
        self._links_tried.add(key)

        def done(links):
            e = self._rows.get(key)
            if e is None:
                return
            e["links"] = links
            if self._current_key() == key:
                self._render_links(e)
            if then:
                then()

        run_bg(self, lambda: self.app.service.email_links(key), done, lambda _err: None)

    def _open_link(self, href: str, text: str = "") -> str:
        e = self._rows.get(self._current_key() or "", {})
        linkmod.open_link(self.app, href, e, text, parent=self)
        return "break"

    def links_menu(self) -> None:
        import tkinter as tk

        key = self._current_key()
        if not key:
            return
        e = self._rows.get(key, {})
        if not isinstance(e.get("links"), list) and key not in self._links_tried:
            self.app.set_status("Buscando los enlaces del correo…")
            self._load_links(key, then=self.links_menu)
            return
        links = list(e.get("links") or [])
        hrefs = {x["href"] for x in links}
        for *_x, href in linkmod.link_spans(e.get("body", ""), links):
            if href not in hrefs:
                hrefs.add(href)
                links.append({"href": href, "text": ""})
        if not links:
            Toast(self.app, "Este correo no tiene enlaces.", "info")
            return
        menu = tk.Menu(self, tearoff=0)
        for link in links[:30]:
            label = linkmod.menu_label(link) + ("   ⚠" if linkmod.deceptive(link) else "")
            menu.add_command(label=label, command=lambda x=link: self._open_link(x["href"], x.get("text", "")))
        b = self.links_btn
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height())

    def _current_key(self) -> str | None:
        sel = self.tree.selection()
        return sel[0] if sel else None

    def _render_attachments(self, e: dict) -> None:
        box = self.d_atts
        for w in box.winfo_children():
            w.destroy()
        key = e["key"]
        atts = e.get("attachments")
        if isinstance(atts, list) and not atts:
            box.grid_remove()
            return
        box.grid()
        if not isinstance(atts, list):
            # Correo recibido antes de la 1.4.2: se consulta al proveedor una vez
            err = self._att_errors.get(key)
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=6)
            if err:
                ctk.CTkLabel(row, text=f"📎 No se pudieron consultar los adjuntos: {err}", wraplength=260,
                             justify="left", anchor="w", text_color="#e5484d").pack(side="left", fill="x", expand=True)
                ctk.CTkButton(row, text="Reintentar", width=80,
                              command=lambda: self._load_attachments(key, force=True)).pack(side="right")
            else:
                ctk.CTkLabel(row, text="📎 Buscando adjuntos…", anchor="w",
                             text_color=("gray35", "gray65")).pack(side="left")
                self.after(400, lambda: self._load_attachments(key))
            return
        ctk.CTkLabel(box, text=f"📎 {len(atts)} adjunto{'s' if len(atts) != 1 else ''}",
                     font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=10, pady=(6, 2))
        holder = ctk.CTkScrollableFrame(box, fg_color="transparent", height=min(len(atts), 4) * 34) \
            if len(atts) > 4 else ctk.CTkFrame(box, fg_color="transparent")
        holder.pack(fill="x", padx=6, pady=(0, 6))
        for att in atts:
            self._attachment_row(holder, key, att)

    def _attachment_row(self, parent, key: str, att: dict) -> None:
        from ..providers.base import PDF_MARKER_PREFIX, is_dangerous, is_pdf

        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=1)
        name = att.get("name") or "adjunto"
        danger = is_dangerous(name)
        shown = name if len(name) <= 34 else name[:22] + "…" + name[-10:]
        ctk.CTkLabel(row, text=("⚠ " if danger else "") + f"{shown}  ·  {_fmt_size(att.get('size'))}", anchor="w",
                     text_color="#e5484d" if danger else None).pack(side="left", padx=(4, 0), fill="x", expand=True)
        ctk.CTkButton(row, text="Guardar", width=70, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.save_attachment(key, att)).pack(side="right")
        if att.get("item"):
            return  # elemento de Outlook (correo/evento adjunto): no es un archivo
        if not danger:
            ctk.CTkButton(row, text="Abrir", width=60,
                          command=lambda: self.open_attachment(key, att)).pack(side="right", padx=4)
        if is_pdf(att) and PDF_MARKER_PREFIX + name + "»]" not in (self._rows.get(key, {}).get("body") or ""):
            ctk.CTkButton(row, text="✦ Leer", width=60, fg_color="#7048e8", hover_color="#5f3dc4",
                          command=lambda: self.read_pdf(key)).pack(side="right")

    def _load_attachments(self, key: str, force: bool = False) -> None:
        if key in self._att_loading or self._current_key() != key:
            return  # ya se está consultando, o el usuario pasó a otro correo
        if key in self._att_errors and not force:
            return
        self._att_errors.pop(key, None)
        self._att_loading.add(key)
        if force and key in self._rows:
            self._render_attachments(self._rows[key])

        def done(atts):
            self._att_loading.discard(key)
            if key in self._rows:
                self._rows[key]["attachments"] = atts
                if self.tree.exists(key):
                    vals = list(self.tree.item(key, "values"))
                    vals[3] = _subject(self._rows[key])
                    self.tree.item(key, values=vals)
            if self._current_key() == key:
                self._render_attachments(self._rows[key])

        def fail(err):
            self._att_loading.discard(key)
            self._att_errors[key] = str(err)
            if self._current_key() == key and key in self._rows:
                self._render_attachments(self._rows[key])

        run_bg(self, lambda: self.app.service.email_attachments(key), done, fail)

    def read_pdf(self, key: str) -> None:
        """Lee el texto de los PDF del correo y lo vuelve a analizar (montos, fechas, tareas)."""
        self.app.set_status("Leyendo los PDF adjuntos…")

        def done(info):
            if info["pdfs"]:
                Toast(self.app, "Se leyeron los PDF y se volvió a analizar el correo.", "ok")
            else:
                Toast(self.app, "No se pudo extraer texto del PDF (puede ser una imagen escaneada o estar protegido).",
                      "info", 7000)
            self.app.set_status("")
            self.refresh()
            self.show_selected()

        run_bg(self, lambda: self.app.service.read_pdfs_and_reanalyze(key), done,
               lambda e: (self.app.set_status(""), Toast(self.app, f"No se pudo leer el PDF: {e}", "error", 8000)))

    def open_attachment(self, key: str, att: dict) -> None:
        self.app.set_status(f"Descargando «{att.get('name')}»…")

        def done(path):
            self.app.set_status(f"Abriendo «{att.get('name')}».")
            open_file(path)

        run_bg(self, lambda: self.app.service.open_attachment(key, att), done,
               lambda e: (self.app.set_status(""), Toast(self.app, f"No se pudo abrir el adjunto: {e}", "error", 8000)))

    def save_attachment(self, key: str, att: dict) -> None:
        from tkinter import filedialog, messagebox

        from ..providers.base import is_dangerous, safe_filename

        name = safe_filename(att.get("name") or "adjunto")
        if is_dangerous(name) and not messagebox.askyesno(
                "Archivo potencialmente peligroso",
                f"«{name}» es un tipo de archivo que puede ejecutar programas en tu PC.\n\n"
                "Guárdalo solo si conoces al remitente y esperabas este archivo. Nunca lo abras si el correo "
                "parece sospechoso.\n\n¿Guardarlo de todas formas?", icon="warning", parent=self):
            return
        ext = Path(name).suffix
        dest = filedialog.asksaveasfilename(parent=self, initialfile=name, title="Guardar adjunto",
                                            defaultextension=ext,
                                            filetypes=[(f"Archivo {ext}", f"*{ext}"), ("Todos los archivos", "*.*")]
                                            if ext else [("Todos los archivos", "*.*")])
        if not dest:
            return
        self.app.set_status(f"Descargando «{name}»…")
        run_bg(self, lambda: self.app.service.save_attachment(key, att, dest),
               lambda path: (self.app.set_status(""), Toast(self.app, f"Guardado en {path}", "ok", 6000)),
               lambda e: (self.app.set_status(""), Toast(self.app, f"No se pudo guardar el adjunto: {e}", "error", 8000)))

    def _selected_keys(self) -> list[str]:
        return list(self.tree.selection())

    def set_category(self, cat: str) -> None:
        keys = self._selected_keys()
        if not keys:
            return
        svc = self.app.service
        label = CATEGORY_LABELS[cat]
        # Mostrar el cambio al instante en la lista; el trabajo (y el guardado) va en segundo plano
        for k in keys:
            if self.tree.exists(k):
                self.tree.item(k, tags=(cat,), values=(label, *self.tree.item(k, "values")[1:]))
        self.app.set_status(f"Moviendo {len(keys)} correo(s) a «{label}»…")
        run_bg(self, lambda: svc.learn(keys, cat), lambda result: self._after_learn(keys, cat, result),
               lambda e: Toast(self.app, f"No se pudo cambiar la categoría: {e}", "error"))

    def _after_learn(self, keys: list[str], cat: str, result: dict) -> None:
        from tkinter import messagebox

        svc = self.app.service
        label = CATEGORY_LABELS[cat]
        self.app.set_status(f"{len(keys)} correo(s) movidos a «{label}».")
        self.refresh()
        self.show_selected()
        if svc.db.settings.get("box_label"):
            self._sync_labels(keys)
        if not result["senders"]:
            return
        who = result["senders"][0] if len(result["senders"]) == 1 else f"{len(result['senders'])} remitentes"
        Toast(self.app, f"Aprendido: los correos de {who} se clasificarán como «{label}».", "ok", 6000)
        if result["others"] and messagebox.askyesno(
                "Aplicar a otros correos",
                f"Hay {len(result['others'])} correo(s) más de {who} con otra categoría.\n\n"
                f"¿Moverlos también a «{label}»?", parent=self):
            others = result["others"]

            def done(_r):
                self.refresh()
                if svc.db.settings.get("box_label"):
                    self._sync_labels(others)

            run_bg(self, lambda: svc.apply_category(others, cat), done,
                   lambda e: Toast(self.app, str(e), "error"))

    def _confirm_cost(self, est: dict, always: bool = False) -> bool:
        """Muestra el costo estimado y pide confirmación. True = continuar."""
        from tkinter import messagebox

        from .. import pricing

        svc = self.app.service
        if est["provider"] != "claude":
            if always:
                return messagebox.askyesno("Re-analizar", (
                    f'Se analizarán {est["count"]} correos con {est["label"]} (sin costo).\n\n¿Continuar?'), parent=self)
            return True
        b = svc.budget_state()
        if b["blocked"]:
            messagebox.showwarning("Presupuesto agotado", (
                f'Ya usaste {pricing.fmt_usd(b["spent"])} de tu límite de {pricing.fmt_usd(b["budget"])} este mes.\n'
                "Se analizarán con reglas básicas. Puedes subir el límite en 'Uso de IA'."), parent=self)
            return True
        if not always and est["cost"] <= float(svc.db.settings.get("confirm_over_usd") or 0):
            return True
        remaining = b["budget"] - b["spent"] if b["budget"] > 0 else None
        txt = (f'Se analizarán {est["count"]} correos con {est["label"]}.\n\n'
               f'Estimado: ≈ {pricing.fmt_tokens(est["tokens_in"] + est["tokens_out"])} tokens '
               f'≈ {pricing.fmt_usd(est["cost"])}\n')
        if remaining is not None:
            txt += f'Te quedan {pricing.fmt_usd(max(remaining, 0))} de presupuesto este mes.\n'
            if est["cost"] > remaining:
                txt += "\n⚠ El análisis podría superar tu límite; al llegar a él se usarán reglas básicas.\n"
        return messagebox.askyesno("Confirmar uso de la API", txt + "\n¿Continuar?", parent=self)

    def _run_reanalyze(self, keys: list[str]) -> None:
        self.app.set_status(f"Re-analizando {len(keys)} correo(s)…")
        run_bg(self, lambda: self.app.service.reanalyze(keys),
               lambda n: (self.app.set_status(f"{n} correo(s) analizados."), self.app.refresh_all(), self.show_selected()),
               lambda err: Toast(self.app, str(err), "error"))

    def reanalyze(self) -> None:
        keys = self._selected_keys()
        if keys and self._confirm_cost(self.app.service.estimate_pending(keys)):
            self._run_reanalyze(keys)

    def reanalyze_all(self) -> None:
        keys = self.app.service.all_email_keys()
        if not keys:
            Toast(self.app, "No hay correos guardados.", "info")
            return
        if self._confirm_cost(self.app.service.estimate_pending(keys), always=True):
            self._run_reanalyze(keys)

    def analyze_pending(self) -> None:
        est = self.app.service.estimate_pending()
        if not est["count"]:
            Toast(self.app, "No hay correos pendientes de analizar.", "info")
            return
        if not self._confirm_cost(est):
            return
        self.app.set_status("Analizando…")
        run_bg(self, self.app.service.analyze_pending,
               lambda n: (self.app.set_status(f"{n} correo(s) analizados."), self.app.refresh_all()),
               lambda err: Toast(self.app, str(err), "error"))

    def _sync_labels(self, keys: list[str]) -> None:
        """Tras una corrección manual, actualizar la etiqueta en Gmail/Outlook (en segundo plano)."""
        run_bg(self, lambda: self.app.service.apply_box_actions(keys),
               lambda res: Toast(self.app, "No se pudo actualizar la etiqueta: " + res["errors"][0], "error", 8000)
               if res["errors"] else None)

    def box_action(self, action: dict) -> None:
        from tkinter import messagebox

        keys = self._selected_keys()
        if not keys:
            return
        what = "archivar en tu bandeja real (sale de Recibidos; no se borra)" if action.get("archive") \
            else "marcar como leído(s) en tu bandeja real"
        if not messagebox.askyesno("Confirmar", f"¿{what.capitalize()} {len(keys)} correo(s)?", parent=self):
            return

        def done(res):
            if res["errors"]:
                Toast(self.app, f"{res['done']} listo(s). Error: {res['errors'][0]}", "error", 8000)
            else:
                Toast(self.app, f"{res['done']} correo(s) actualizados en tu bandeja.", "ok")
            self.refresh()
            self.show_selected()

        run_bg(self, lambda: self.app.service.apply_box_actions(keys, manual=action), done,
               lambda e: Toast(self.app, str(e), "error", 8000))

    def reply_ai(self) -> None:
        sel = self._selected_keys()
        if sel:
            from .reply_dialog import ReplyDialog

            ReplyDialog(self.app, self._rows[sel[0]])

    def reply(self) -> None:
        sel = self._selected_keys()
        if not sel:
            return
        e = self._rows[sel[0]]
        self.app.compose_reply(e)


class QuickRepliesDialog(ctk.CTkToplevel):
    """Editar la lista de respuestas rápidas."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Respuestas rápidas")
        self.geometry("640x480")
        self.transient(app)
        self.after(150, self.grab_set)
        ctk.CTkLabel(self, text="💬 Respuestas rápidas", font=ctk.CTkFont(size=18, weight="bold")).pack(
            anchor="w", padx=16, pady=(14, 2))
        ctk.CTkLabel(self, text="Al elegir una, se abre Redactar con el texto listo para revisar y enviar.",
                     text_color=("gray35", "gray65"), anchor="w").pack(fill="x", padx=16)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=10)
        self.new = ctk.CTkEntry(row, placeholder_text="Escribe una respuesta nueva…")
        self.new.pack(side="left", fill="x", expand=True)
        self.new.bind("<Return>", lambda _e: self.add())
        ctk.CTkButton(row, text="Agregar", width=90, command=self.add).pack(side="left", padx=(8, 0))
        self.list = ctk.CTkScrollableFrame(self)
        self.list.pack(fill="both", expand=True, padx=16, pady=(0, 14))
        self.render()

    def render(self) -> None:
        for w in self.list.winfo_children():
            w.destroy()
        for q in self.app.service.quick_replies():
            r = ctk.CTkFrame(self.list, fg_color=("gray88", "gray19"), corner_radius=8)
            r.pack(fill="x", pady=2)
            ctk.CTkLabel(r, text=q["text"], anchor="w", justify="left", wraplength=470).pack(side="left", padx=10, pady=6)
            ctk.CTkButton(r, text="✕", width=30, fg_color="transparent", text_color=("gray10", "gray90"),
                          command=lambda qid=q["id"]: (self.app.service.db.remove_quick_reply(qid), self.render())
                          ).pack(side="right", padx=6)

    def add(self) -> None:
        text = self.new.get().strip()
        if not text:
            return
        if len(text) > 500:
            Toast(self, "La respuesta es muy larga (máximo 500 caracteres).", "error")
            return
        self.app.service.db.add_quick_reply(text)
        self.new.delete(0, "end")
        self.render()
