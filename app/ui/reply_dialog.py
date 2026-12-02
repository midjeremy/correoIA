"""Ventana "Responder con IA": borrador editable antes de pasarlo a Redactar."""
from __future__ import annotations

import customtkinter as ctk

from .common import Toast, run_bg, text_box_get, text_box_set

TONES = {"Cordial": "cordial", "Formal": "formal", "Breve": "breve"}
MUTED = ("gray35", "gray65")


class ReplyDialog(ctk.CTkToplevel):
    def __init__(self, app, email: dict):
        super().__init__(app)
        self.app = app
        self.email = email
        st = app.service.db.settings
        self.title("Responder con IA")
        self.geometry("680x640")
        self.minsize(560, 520)
        self.transient(app)
        self.after(100, self.grab_set)

        ctk.CTkLabel(self, text="Responder con IA", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=20, pady=(16, 0))
        ctk.CTkLabel(self, text=f"A: {email.get('from', '')}\nAsunto: {email.get('subject', '')}", anchor="w",
                     justify="left", wraplength=620, text_color=MUTED).pack(fill="x", padx=20, pady=(2, 10))

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20)
        ctk.CTkLabel(row, text="Tono:").pack(side="left")
        self.tone = ctk.StringVar(value=next((k for k, v in TONES.items() if v == st.get("reply_tone")), "Cordial"))
        ctk.CTkSegmentedButton(row, values=list(TONES), variable=self.tone).pack(side="left", padx=8)
        ctk.CTkLabel(row, text="Firmar como:").pack(side="left", padx=(16, 4))
        self.signature = ctk.CTkEntry(row, width=170, placeholder_text="(sin firma)")
        if st.get("reply_signature"):
            self.signature.insert(0, st["reply_signature"])
        self.signature.pack(side="left")

        ctk.CTkLabel(self, text="¿Qué quieres responder? (opcional)", anchor="w").pack(fill="x", padx=20, pady=(12, 2))
        self.instruction = ctk.CTkEntry(self, placeholder_text="Ej.: acepto la reunión, pero el jueves a las 10")
        self.instruction.pack(fill="x", padx=20)
        self.instruction.bind("<Return>", lambda _e: self.generate())

        self.gen_btn = ctk.CTkButton(self, text="✦  Generar borrador", fg_color="#7048e8", hover_color="#5f3dc4",
                                     command=self.generate)
        self.gen_btn.pack(anchor="w", padx=20, pady=10)

        ctk.CTkLabel(self, text="Borrador (puedes editarlo):", anchor="w").pack(fill="x", padx=20)
        self.draft = ctk.CTkTextbox(self, wrap="word")
        self.draft.pack(fill="both", expand=True, padx=20, pady=(2, 4))
        self.info_label = ctk.CTkLabel(self, text="La IA puede equivocarse: revisa el borrador antes de enviarlo.",
                                 anchor="w", text_color=MUTED)
        self.info_label.pack(fill="x", padx=20)

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=12)
        ctk.CTkButton(btns, text="Cancelar", width=100, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.destroy).pack(side="left")
        self.use_btn = ctk.CTkButton(btns, text="Usar en Redactar  →", width=170, state="disabled",
                                     command=self.use_draft)
        self.use_btn.pack(side="right")

    def generate(self) -> None:
        tone = TONES[self.tone.get()]
        signature = self.signature.get().strip()
        db = self.app.service.db
        db.set_setting("reply_tone", tone)
        db.set_setting("reply_signature", signature)
        self.gen_btn.configure(state="disabled", text="Generando…")
        self.info_label.configure(text="Generando el borrador…", text_color=MUTED)

        def done(text):
            self.gen_btn.configure(state="normal", text="↻  Regenerar")
            text_box_set(self.draft, text)
            self.use_btn.configure(state="normal")
            label = self.app.service.analyzer().label
            self.info_label.configure(text=f"Generado con {label}. Revísalo antes de enviarlo.", text_color=MUTED)
            self.app.refresh_all()

        def fail(e):
            self.gen_btn.configure(state="normal", text="✦  Generar borrador")
            self.info_label.configure(text=f"✖ {e}", text_color="#e5484d")

        run_bg(self, lambda: self.app.service.draft_reply(self.email, tone, self.instruction.get(), signature),
               done, fail)

    def use_draft(self) -> None:
        body = text_box_get(self.draft).strip()
        if not body:
            Toast(self.app, "El borrador está vacío.", "error")
            return
        self.destroy()
        self.app.compose_reply(self.email, body=body)
