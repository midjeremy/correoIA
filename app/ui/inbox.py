"""Bandeja: lista de correos con categoría, resumen y filtros."""
from __future__ import annotations

import customtkinter as ctk

from ..database import CATEGORIES, CATEGORY_LABELS
from .common import CAT_COLORS, Toast, account_label, fmt_date, make_tree, run_bg, text_box_set

FILTERS = {"Todas": "all", **{CATEGORY_LABELS[c]: c for c in (*CATEGORIES, None)}}


class InboxView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=3)
        self.grid_columnconfigure(1, weight=2, minsize=380)
        self.grid_rowconfigure(2, weight=1)
        self._rows: dict[str, dict] = {}

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(head, text="Bandeja", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="⟳  Revisar", width=110, command=app.sync_now).pack(side="right")
        ctk.CTkButton(head, text="✦  Analizar pendientes", width=170, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=self.analyze_pending).pack(side="right", padx=8)
        ctk.CTkButton(head, text="↻  Re-analizar todo con IA", width=190, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.reanalyze_all).pack(side="right")

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(bar, text="Categoría:").pack(side="left")
        self.cat_var = ctk.StringVar(value="Todas")
        ctk.CTkSegmentedButton(bar, values=list(FILTERS), variable=self.cat_var,
                               command=lambda _v: self.refresh()).pack(side="left", padx=(6, 16))
        ctk.CTkLabel(bar, text="Cuenta:").pack(side="left")
        self.acc_var = ctk.StringVar(value="Todas")
        self.acc_menu = ctk.CTkOptionMenu(bar, variable=self.acc_var, values=["Todas"], width=260,
                                          command=lambda _v: self.refresh())
        self.acc_menu.pack(side="left", padx=6)
        self.search = ctk.CTkEntry(bar, placeholder_text="Buscar…", width=200)
        self.search.pack(side="right")
        self.search.bind("<KeyRelease>", lambda _e: self.refresh())

        self.tree = make_tree(self, {
            "cat": ("Categoría", 110), "date": ("Fecha", 120), "from": ("De", 170), "subject": ("Asunto", 260),
        })
        self.tree.container.grid(row=2, column=0, sticky="nsew", padx=(0, 10))
        for c in (*CATEGORIES, None):
            self.tree.tag_configure(str(c), foreground=CAT_COLORS[c])
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.show_selected())

        # Detalle
        det = ctk.CTkFrame(self, corner_radius=12)
        det.grid(row=2, column=1, sticky="nsew")
        det.grid_columnconfigure(0, weight=1)
        det.grid_rowconfigure(4, weight=1)
        self.d_subject = ctk.CTkLabel(det, text="Selecciona un correo", font=ctk.CTkFont(size=16, weight="bold"),
                                      wraplength=340, justify="left", anchor="w")
        self.d_subject.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 2))
        self.d_meta = ctk.CTkLabel(det, text="", anchor="w", justify="left", text_color=("gray35", "gray65"), wraplength=340)
        self.d_meta.grid(row=1, column=0, sticky="ew", padx=14)
        self.d_cat = ctk.CTkLabel(det, text="", anchor="w", justify="left", wraplength=340,
                                  font=ctk.CTkFont(weight="bold"))
        self.d_cat.grid(row=2, column=0, sticky="ew", padx=14, pady=(6, 0))
        sumbox = ctk.CTkFrame(det, fg_color=("gray86", "gray20"), corner_radius=8)
        sumbox.grid(row=3, column=0, sticky="ew", padx=14, pady=8)
        ctk.CTkLabel(sumbox, text="Resumen", font=ctk.CTkFont(size=12, weight="bold")).pack(anchor="w", padx=10, pady=(6, 0))
        self.d_summary = ctk.CTkLabel(sumbox, text="", wraplength=340, justify="left", anchor="w")
        self.d_summary.pack(anchor="w", fill="x", padx=10, pady=(0, 8))
        self.d_body = ctk.CTkTextbox(det, wrap="word")
        self.d_body.grid(row=4, column=0, sticky="nsew", padx=14, pady=(0, 8))

        actions = ctk.CTkFrame(det, fg_color="transparent")
        actions.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 6))
        actions2 = ctk.CTkFrame(det, fg_color="transparent")
        actions2.grid(row=6, column=0, sticky="ew", padx=14, pady=(0, 12))
        ctk.CTkLabel(actions, text="Mover a:").pack(side="left")
        for c in CATEGORIES:
            ctk.CTkButton(actions, text=CATEGORY_LABELS[c], width=10, fg_color=CAT_COLORS[c],
                          hover_color=CAT_COLORS[c], text_color="white",
                          command=lambda cat=c: self.set_category(cat)).pack(side="left", padx=3)
        ctk.CTkButton(actions2, text="✦ Responder con IA", width=10, fg_color="#7048e8", hover_color="#5f3dc4",
                      command=self.reply_ai).pack(side="right")
        ctk.CTkButton(actions2, text="↩ Responder", width=10, command=self.reply).pack(side="right", padx=(6, 6))
        ctk.CTkButton(actions2, text="🗄 Archivar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.box_action({"archive": True})).pack(side="left")
        ctk.CTkButton(actions2, text="✓ Leído", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: self.box_action({"read": True})).pack(side="left", padx=6)
        ctk.CTkButton(actions2, text="Re-analizar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.reanalyze).pack(side="right", padx=6)

    # ------------------------------------------------------------
    def refresh(self) -> None:
        db = self.app.service.db
        accs = db.accounts()
        labels = ["Todas"] + [account_label(a) for a in accs]
        self.acc_menu.configure(values=labels)
        if self.acc_var.get() not in labels:
            self.acc_var.set("Todas")
        acc_id = next((a["id"] for a in accs if account_label(a) == self.acc_var.get()), None)
        emails = db.emails(acc_id, FILTERS[self.cat_var.get()])
        q = self.search.get().strip().lower()
        if q:
            emails = [e for e in emails if q in f'{e["subject"]} {e["from"]} {e.get("summary", "")}'.lower()]

        selected = set(self.tree.selection())
        self.tree.delete(*self.tree.get_children())
        self._rows = {}
        for e in emails:
            self._rows[e["key"]] = e
            self.tree.insert("", "end", iid=e["key"], tags=(str(e.get("category")),), values=(
                CATEGORY_LABELS.get(e.get("category")), fmt_date(e["date"]), e["from"][:60], e["subject"]))
        keep = [k for k in selected if k in self._rows]
        if keep:
            self.tree.selection_set(keep)

    def select(self, key: str) -> None:
        self.cat_var.set("Todas")
        self.acc_var.set("Todas")
        self.search.delete(0, "end")
        self.refresh()
        if key in self._rows:
            self.tree.selection_set(key)
            self.tree.see(key)

    def show_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        e = self._rows.get(sel[0])
        if not e:
            return
        acc = self.app.service.db.get_account(e["account_id"])
        self.d_subject.configure(text=e["subject"])
        self.d_meta.configure(text=f'De: {e["from"]}\nFecha: {fmt_date(e["date"])}\nCuenta: {acc["email"] if acc else "?"}')
        cat = e.get("category")
        self.d_cat.configure(text=f'● {CATEGORY_LABELS.get(cat)}' + (f'  —  {e["reason"]}' if e.get("reason") else ""),
                             text_color=CAT_COLORS[cat])
        self.d_summary.configure(text=e.get("summary") or "Aún no analizado.")
        text_box_set(self.d_body, e.get("body", ""), readonly=True)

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
