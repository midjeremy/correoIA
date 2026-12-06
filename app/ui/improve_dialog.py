"""Ventana "Mejorar con IA": corrige o reescribe el texto de un correo antes de enviarlo."""
from __future__ import annotations

import customtkinter as ctk

from .common import run_bg, text_box_get, text_box_set

MUTED = ("gray35", "gray65")
ACTIONS = [("corregir", "✓ Corregir ortografía"), ("formal", "👔 Más formal"), ("cordial", "😊 Más cordial"),
           ("breve", "✂ Más corto"), ("claro", "🧩 Más claro"), ("ingles", "🌐 Traducir al inglés")]


class ImproveDialog(ctk.CTkToplevel):
    """text: lo que se mejora. on_use(texto_mejorado) se llama al pulsar «Usar este texto»."""

    def __init__(self, app, text: str, on_use, scope: str = "todo el mensaje"):
        super().__init__(app)
        self.app, self.on_use, self.original = app, on_use, text
        self.title("Mejorar con IA")
        self.geometry("720x660")
        self.minsize(600, 560)
        self.transient(app)
        self.after(100, self.grab_set)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(5, weight=1)

        ctk.CTkLabel(self, text="Mejorar con IA", font=ctk.CTkFont(size=20, weight="bold"), anchor="w").grid(
            row=0, column=0, sticky="ew", padx=20, pady=(16, 0))
        ctk.CTkLabel(self, text=f"Se mejorará {scope}. Elige qué hacer:", anchor="w", text_color=MUTED).grid(
            row=1, column=0, sticky="ew", padx=20, pady=(2, 6))

        grid = ctk.CTkFrame(self, fg_color="transparent")
        grid.grid(row=2, column=0, sticky="ew", padx=20)
        self.buttons = []
        for i, (key, label) in enumerate(ACTIONS):
            b = ctk.CTkButton(grid, text=label, fg_color="#7048e8", hover_color="#5f3dc4",
                              command=lambda k=key: self.run(k))
            b.grid(row=i // 3, column=i % 3, sticky="ew", padx=3, pady=3)
            grid.grid_columnconfigure(i % 3, weight=1)
            self.buttons.append(b)

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=3, column=0, sticky="ew", padx=20, pady=(6, 0))
        self.custom = ctk.CTkEntry(row, placeholder_text="U otra indicación: «agrega que pagaré el viernes», «más entusiasta»…")
        self.custom.pack(side="left", fill="x", expand=True)
        self.custom.bind("<Return>", lambda _e: self.run("custom"))
        b = ctk.CTkButton(row, text="Aplicar", width=90, command=lambda: self.run("custom"))
        b.pack(side="left", padx=(6, 3))
        self.buttons.append(b)

        self.info = ctk.CTkLabel(self, text="", anchor="w", justify="left", wraplength=670, text_color=MUTED)
        self.info.grid(row=4, column=0, sticky="ew", padx=20, pady=(8, 2))
        self.result = ctk.CTkTextbox(self, wrap="word", undo=True)
        self.result.grid(row=5, column=0, sticky="nsew", padx=20)
        text_box_set(self.result, text)
        self.info.configure(text="Este es tu texto. Al elegir una mejora, aquí aparece la versión nueva (puedes editarla).")

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.grid(row=6, column=0, sticky="ew", padx=20, pady=12)
        ctk.CTkButton(btns, text="Cancelar", width=100, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.destroy).pack(side="left")
        self.orig_btn = ctk.CTkButton(btns, text="↺ Volver al original", width=150, fg_color="transparent",
                                      border_width=1, text_color=("gray10", "gray90"), state="disabled",
                                      command=self.restore)
        self.orig_btn.pack(side="left", padx=8)
        self.use_btn = ctk.CTkButton(btns, text="Usar este texto", width=160, state="disabled", command=self.use)
        self.use_btn.pack(side="right")

    def _busy(self, busy: bool) -> None:
        for b in self.buttons:
            b.configure(state="disabled" if busy else "normal")

    def run(self, action: str) -> None:
        instruction = self.custom.get().strip() if action == "custom" else ""
        if action == "custom" and not instruction:
            self.info.configure(text="Escribe qué quieres cambiar en el cuadro de indicación.", text_color="#e5484d")
            return
        # Las mejoras se encadenan: se trabaja sobre lo que haya en el cuadro (editado o ya mejorado)
        source = text_box_get(self.result).strip() or self.original
        self._busy(True)
        self.info.configure(text="✦ Mejorando el texto…", text_color=MUTED)

        def done(res):
            self._busy(False)
            text_box_set(self.result, res["text"])
            self.use_btn.configure(state="normal")
            self.orig_btn.configure(state="normal")
            label = self.app.service.analyzer().label
            msg = f"Listo ({label}). Revisa el texto: puedes editarlo o aplicar otra mejora encima."
            color = MUTED
            if res["missing"]:
                msg = ("⚠ La IA quitó estas variables: " + ", ".join(res["missing"])
                       + ". Agrégalas de nuevo o vuelve al original.")
                color = "#f5a524"
            self.info.configure(text=msg, text_color=color)
            self.app.refresh_all()

        def fail(err):
            self._busy(False)
            self.info.configure(text=f"✖ {err}", text_color="#e5484d")

        run_bg(self, lambda: self.app.service.improve_text(source, action if action != "custom" else "corregir",
                                                           instruction), done, fail)

    def restore(self) -> None:
        text_box_set(self.result, self.original)
        self.use_btn.configure(state="disabled")
        self.info.configure(text="Volviste al texto original.", text_color=MUTED)

    def use(self) -> None:
        text = text_box_get(self.result).strip()
        if text:
            self.destroy()
            self.on_use(text)


def _replace(tb, start: str, end: str, new: str) -> None:
    """Reemplaza el texto como un solo paso, para que Ctrl+Z lo deshaga entero."""
    auto = tb.cget("autoseparators")
    tb.configure(autoseparators=False)
    try:
        tb.edit_separator()
        tb.delete(start, end)
        tb.insert(start, new)
        tb.edit_separator()
    finally:
        tb.configure(autoseparators=auto)


def open_improve(app, box: ctk.CTkTextbox, on_change=None) -> None:
    """Abre la ventana para el texto seleccionado del cuadro, o para todo el mensaje (sin el correo citado).
    El cambio se puede deshacer con Ctrl+Z en el cuadro."""
    from tkinter import TclError

    from .. import signature as sigmod
    from .common import Toast

    tb = box._textbox
    try:
        start, end = tb.index("sel.first"), tb.index("sel.last")
    except TclError:
        start = end = None
    if start and tb.get(start, end).strip():
        text = tb.get(start, end)

        def use(new: str) -> None:
            _replace(tb, start, end, new)
            Toast(app, "Texto mejorado. Ctrl+Z para deshacer.", "ok")
            if on_change:
                on_change()

        ImproveDialog(app, text, use, scope="el texto que seleccionaste")
        return
    main, quote = sigmod.split_quote(text_box_get(box))
    if not main.strip():
        Toast(app, "Escribe primero el mensaje que quieres mejorar.", "info")
        return

    def use_all(new: str) -> None:
        _replace(tb, "1.0", "end-1c", new + ("\n\n\n" + quote if quote else ""))
        Toast(app, "Texto mejorado. Ctrl+Z para deshacer.", "ok")
        if on_change:
            on_change()

    ImproveDialog(app, main.strip(), use_all,
                  scope="todo el mensaje" + (" (sin el correo que estás respondiendo)" if quote else ""))
