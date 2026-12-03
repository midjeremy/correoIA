"""Ventana para desinstalar CorreoIA (y opcionalmente Ollama)."""
from __future__ import annotations

import webbrowser

import customtkinter as ctk

from .. import uninstaller
from .common import run_bg, text_box_set, ui_call

CONFIRM_WORD = "DESINSTALAR"
MUTED = ("gray35", "gray65")
REVOKE_LINKS = [
    ("Contraseñas de aplicación de Google", "https://myaccount.google.com/apppasswords"),
    ("Permisos de apps de Microsoft", "https://account.live.com/consent/Manage"),
    ("API keys de Anthropic", "https://platform.claude.com/settings/keys"),
]


class UninstallDialog(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.state_info: dict | None = None
        self.running = False
        self.finished = False
        self.title("Desinstalar CorreoIA")
        self.geometry("680x700")
        self.minsize(620, 600)
        self.transient(app)
        self.after(100, self.grab_set)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.body = ctk.CTkFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=20, pady=16)
        ctk.CTkLabel(self.body, text="Desinstalar CorreoIA", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        self.loading = ctk.CTkLabel(self.body, text="Revisando qué está instalado…", text_color=MUTED)
        self.loading.pack(anchor="w", pady=10)
        st = app.service.db.settings
        run_bg(self, lambda: uninstaller.collect_info(st.get("ollama_url")), self._build,
               lambda e: self.loading.configure(text=f"Error: {e}"))

    # ------------------------------------------------------------ formulario
    def _build(self, info: dict) -> None:
        self.state_info = info
        self.loading.destroy()
        b = self.body
        ctk.CTkLabel(b, text="Elige qué quieres eliminar:", anchor="w").pack(fill="x", pady=(8, 4))

        self.mode = ctk.StringVar(value="app")
        ctk.CTkRadioButton(b, text="Solo CorreoIA", variable=self.mode, value="app",
                           command=self._update).pack(anchor="w", pady=3)
        if info["ollama_installed"]:
            txt = "CorreoIA y también Ollama (IA local)"
            state = "normal"
        else:
            txt = "CorreoIA y también Ollama (Ollama no está instalado en este PC)"
            state = "disabled"
        ctk.CTkRadioButton(b, text=txt, variable=self.mode, value="all", state=state,
                           command=self._update).pack(anchor="w", pady=3)

        self.ollama_box = ctk.CTkFrame(b, fg_color=("#fff4e6", "#3a2a12"), corner_radius=8)
        ctk.CTkLabel(self.ollama_box, justify="left", anchor="w", wraplength=600, text_color=("#7a4a00", "#ffc078"), text=(
            "⚠ Si usas Ollama con otros programas, elige 'Solo CorreoIA': se borrarían también para ellos."
        )).pack(fill="x", padx=12, pady=(8, 4))
        gb = info["ollama_models_gb"]
        self.del_models = ctk.CTkCheckBox(self.ollama_box, command=self._update,
                                          text=f"Borrar también los modelos descargados ({gb:.1f} GB)" if gb
                                          else "Borrar también los modelos descargados")
        self.del_models.select()
        self.del_models.pack(anchor="w", padx=12, pady=(0, 10))

        self.del_exe = ctk.CTkCheckBox(b, text="Borrar también el archivo del programa (CorreoIA.exe)", command=self._update)
        if info["frozen"]:
            self.del_exe.select()
            self.del_exe.pack(anchor="w", pady=(8, 0))
        else:
            ctk.CTkLabel(b, text="(Ejecutándose desde el código fuente: el código no se borra.)",
                         text_color=MUTED, anchor="w").pack(fill="x", pady=(8, 0))

        ctk.CTkLabel(b, text="Se eliminará:", font=ctk.CTkFont(weight="bold"), anchor="w").pack(fill="x", pady=(12, 2))
        self.summary = ctk.CTkTextbox(b, height=150, wrap="word")
        self.summary.pack(fill="both", expand=True)

        ctk.CTkLabel(b, justify="left", anchor="w", wraplength=620, text_color=MUTED, text=(
            "No se puede deshacer. Desinstalar no cancela los permisos ya concedidos en tus cuentas: "
            "al final verás enlaces para revocarlos.")).pack(fill="x", pady=(8, 4))

        row = ctk.CTkFrame(b, fg_color="transparent")
        row.pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(row, text=f"Escribe {CONFIRM_WORD} para confirmar:").pack(side="left")
        self.confirm = ctk.CTkEntry(row, width=180)
        self.confirm.pack(side="left", padx=8)
        self.confirm.bind("<KeyRelease>", lambda _e: self._update())

        btns = ctk.CTkFrame(b, fg_color="transparent")
        btns.pack(fill="x", pady=(14, 0))
        ctk.CTkButton(btns, text="Cancelar", width=100, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.destroy).pack(side="left")
        self.go = ctk.CTkButton(btns, text="Desinstalar", width=150, fg_color="#c92a2a", hover_color="#a61e1e",
                                state="disabled", command=self._start)
        self.go.pack(side="right")
        self._update()

    def _selected_options(self) -> uninstaller.Options:
        return uninstaller.Options(
            include_ollama=self.mode.get() == "all",
            delete_models=bool(self.del_models.get()),
            delete_exe=bool(self.del_exe.get()) if self.state_info["frozen"] else False,
        )

    def _update(self) -> None:
        if self.mode.get() == "all":
            self.ollama_box.pack(fill="x", pady=(4, 0), after=self._radio_anchor())
        else:
            self.ollama_box.pack_forget()
        lines = uninstaller.describe(self._selected_options(), self.state_info)
        text_box_set(self.summary, "\n".join(f"• {x}" if not x.startswith("   ") else x for x in lines), readonly=True)
        ok = self.confirm.get().strip().upper() == CONFIRM_WORD
        self.go.configure(state="normal" if ok else "disabled")

    def _radio_anchor(self):
        radios = [w for w in self.body.winfo_children() if isinstance(w, ctk.CTkRadioButton)]
        return radios[-1]

    # ------------------------------------------------------------ ejecución
    def _start(self) -> None:
        opts = self._selected_options()
        self.running = True
        for w in self.body.winfo_children():
            w.destroy()
        ctk.CTkLabel(self.body, text="Desinstalando…", font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        self.progress = ctk.CTkProgressBar(self.body, mode="indeterminate")
        self.progress.pack(fill="x", pady=10)
        self.progress.start()
        self.log_box = ctk.CTkTextbox(self.body, wrap="word")
        self.log_box.pack(fill="both", expand=True)

        def log(text):
            ui_call(self, lambda: (self.log_box.insert("end", text + "\n"), self.log_box.see("end")))

        run_bg(self, lambda: uninstaller.run(self.app.service, opts, log), self._done,
               lambda e: self._done({"removed": [], "warnings": [f"Error inesperado: {e}"]}))

    def _done(self, report: dict) -> None:
        self.running = False
        self.finished = True
        self.progress.stop()
        for w in self.body.winfo_children():
            w.destroy()
        ok = not report["warnings"]
        ctk.CTkLabel(self.body, text="Desinstalación completada" if ok else "Desinstalación completada con avisos",
                     font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        box = ctk.CTkTextbox(self.body, wrap="word", height=220)
        lines = ["Eliminado:"] + [f"  ✔ {x}" for x in report["removed"]]
        if report["warnings"]:
            lines += ["", "Revisa:"] + [f"  ⚠ {x}" for x in report["warnings"]]
        text_box_set(box, "\n".join(lines), readonly=True)
        box.pack(fill="both", expand=True, pady=10)

        ctk.CTkLabel(self.body, justify="left", anchor="w", wraplength=620, text=(
            "Último paso recomendado: revoca los permisos que diste a CorreoIA en tus cuentas.")).pack(fill="x")
        for label, url in REVOKE_LINKS:
            ctk.CTkButton(self.body, text=f"{label} ↗", anchor="w", fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"), command=lambda u=url: webbrowser.open(u)).pack(fill="x", pady=2)
        ctk.CTkLabel(self.body, text="Si creaste accesos directos a CorreoIA, bórralos a mano.",
                     text_color=MUTED, anchor="w").pack(fill="x", pady=(8, 0))
        ctk.CTkButton(self.body, text="Cerrar CorreoIA", fg_color="#c92a2a", hover_color="#a61e1e",
                      command=self.app.quit_app).pack(anchor="e", pady=(12, 0))

    def _on_close(self) -> None:
        if self.running:
            return  # no se puede cancelar a mitad
        if self.finished:
            self.app.quit_app()  # ya no quedan datos: la app no puede seguir abierta
        else:
            self.destroy()
