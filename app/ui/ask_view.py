"""Preguntar a tus correos."""
from __future__ import annotations

import re

import customtkinter as ctk

from .. import pricing
from .common import Toast, fmt_date, run_bg, text_box_set

MUTED = ("gray35", "gray65")
EXAMPLES = ["¿Cuánto pagué este mes y a quién?", "¿Qué correos importantes llegaron esta semana?",
            "¿Qué me pidió mi banco?", "¿Tengo alguna reunión pendiente?"]


class AskView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)
        self.sources: list[dict] = []

        ctk.CTkLabel(self, text="Preguntar a tus correos", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 4))
        ctk.CTkLabel(self, anchor="w", justify="left", wraplength=900, text_color=MUTED, text=(
            "Pregunta en lenguaje normal. CorreoIA busca los correos guardados que tienen que ver con tu pregunta "
            "(hasta 15) y solo esos se envían a la IA para responder, citando de qué correo sale cada dato.")).grid(
            row=1, column=0, sticky="ew")
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=2, column=0, sticky="ew", pady=8)
        self.question = ctk.CTkEntry(row, placeholder_text="Ej.: ¿Cuánto le pagué a Entel en diciembre?", height=36)
        self.question.pack(side="left", fill="x", expand=True)
        self.question.bind("<Return>", lambda _e: self.ask())
        self.ask_btn = ctk.CTkButton(row, text="💬  Preguntar", width=130, height=36, command=self.ask)
        self.ask_btn.pack(side="left", padx=(8, 0))
        ex = ctk.CTkFrame(self, fg_color="transparent")
        ex.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(ex, text="Ejemplos:", text_color=MUTED).pack(side="left")
        for q in EXAMPLES:
            ctk.CTkButton(ex, text=q, width=10, height=26, fg_color=("gray80", "gray25"), text_color=("gray10", "gray90"),
                          hover_color=("gray70", "gray30"), command=lambda x=q: self._example(x)).pack(side="left", padx=3)

        box = ctk.CTkFrame(self, corner_radius=12)
        box.grid(row=4, column=0, sticky="nsew")
        box.grid_columnconfigure(0, weight=1)
        box.grid_rowconfigure(1, weight=1)
        self.answer_title = ctk.CTkLabel(box, text="Respuesta", font=ctk.CTkFont(size=15, weight="bold"), anchor="w")
        self.answer_title.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 2))
        self.answer = ctk.CTkTextbox(box, wrap="word", font=ctk.CTkFont(size=14))
        self.answer.grid(row=1, column=0, sticky="nsew", padx=12)
        self.meta = ctk.CTkLabel(box, text="", anchor="w", text_color=MUTED)
        self.meta.grid(row=2, column=0, sticky="ew", padx=12, pady=(4, 0))
        ctk.CTkLabel(box, text="Correos consultados (clic para abrir):", anchor="w",
                     font=ctk.CTkFont(weight="bold")).grid(row=3, column=0, sticky="ew", padx=12, pady=(8, 2))
        self.sources_box = ctk.CTkScrollableFrame(box, height=150, fg_color="transparent")
        self.sources_box.grid(row=4, column=0, sticky="ew", padx=8, pady=(0, 10))
        text_box_set(self.answer, "Escribe una pregunta arriba.", readonly=True)

    def refresh(self) -> None:
        pass

    def _example(self, q: str) -> None:
        self.question.delete(0, "end")
        self.question.insert(0, q)
        self.ask()

    def ask(self) -> None:
        q = self.question.get().strip()
        if len(q) < 3:
            Toast(self.app, "Escribe una pregunta.", "error")
            return
        self.ask_btn.configure(state="disabled", text="Pensando…")
        text_box_set(self.answer, "Buscando en tus correos…", readonly=True)
        self.meta.configure(text="")

        def done(res):
            self.ask_btn.configure(state="normal", text="💬  Preguntar")
            self.sources = res["sources"]
            text_box_set(self.answer, res["answer"], readonly=True)
            cost = res.get("cost", 0.0)
            self.meta.configure(text=f"Respondido con {res['label']} usando {len(self.sources)} correo(s)"
                                     + (f" · costo ≈ {pricing.fmt_usd(cost)}" if cost else ""))
            self._render_sources(res["answer"])
            self.app.refresh_all()

        def fail(e):
            self.ask_btn.configure(state="normal", text="💬  Preguntar")
            text_box_set(self.answer, f"No se pudo responder: {e}", readonly=True)

        run_bg(self, lambda: self.app.service.ask(q), done, fail)

    def _render_sources(self, answer: str) -> None:
        for w in self.sources_box.winfo_children():
            w.destroy()
        cited = {int(n) for n in re.findall(r"\[(\d+)\]", answer)}
        for i, s in enumerate(self.sources, start=1):
            mark = "★ " if i in cited else ""
            b = ctk.CTkButton(self.sources_box, anchor="w", fg_color="transparent", text_color=("gray10", "gray90"),
                              hover_color=("gray85", "gray25"),
                              text=f"{mark}[{i}]  {s['subject'][:70]}  —  {s['from'][:40]}  ·  {fmt_date(s['date'])}",
                              command=lambda k=s["key"]: self.app.open_email(k))
            b.pack(fill="x")
