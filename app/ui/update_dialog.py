"""Ventana de actualización disponible."""
from __future__ import annotations

import webbrowser

import customtkinter as ctk

from .. import updater
from ..version import __version__
from .common import run_bg, text_box_set, ui_call

MUTED = ("gray35", "gray65")


def _plain(markdown: str) -> str:
    """Notas de GitHub (Markdown) como texto legible: sin #, ** ni comillas invertidas."""
    out = []
    for line in markdown.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            line = stripped.lstrip("#").strip().upper()
        elif stripped.startswith(("- ", "* ")):
            line = "  • " + stripped[2:]
        elif stripped == "---":
            line = ""
        out.append(line.replace("**", "").replace("`", ""))
    return "\n".join(out).strip()


class UpdateDialog(ctk.CTkToplevel):
    def __init__(self, app, info: dict):
        super().__init__(app)
        self.app = app
        self.info_label = info
        self.busy = False
        self.title("Actualización disponible")
        self.geometry("620x560")
        self.transient(app)
        self.after(100, self.grab_set)
        self.protocol("WM_DELETE_WINDOW", lambda: None if self.busy else self.destroy())

        ctk.CTkLabel(self, text=f"CorreoIA {info['version']} está disponible",
                     font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=20, pady=(16, 2))
        ctk.CTkLabel(self, text=f"Tienes la versión {__version__}"
                     + (f"  ·  publicada el {info['published']}" if info.get("published") else ""),
                     text_color=MUTED).pack(anchor="w", padx=20)
        ctk.CTkLabel(self, text="Novedades", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=20, pady=(12, 2))
        notes = ctk.CTkTextbox(self, wrap="word")
        text_box_set(notes, _plain(info.get("notes") or "") or "Sin notas de versión.", readonly=True)
        notes.pack(fill="both", expand=True, padx=20)

        self.progress = ctk.CTkProgressBar(self)
        self.progress.set(0)
        self.status = ctk.CTkLabel(self, text="", anchor="w", justify="left", wraplength=580)
        self.status.pack(fill="x", padx=20, pady=(8, 0))

        ctk.CTkLabel(self, justify="left", anchor="w", wraplength=580, text_color=MUTED, text=(
            "Tus cuentas, correos y configuración se conservan. Antes de instalar se verifica la huella "
            "SHA-256 del archivo y se ejecuta una autoprueba de la versión nueva.")).pack(fill="x", padx=20, pady=(6, 0))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=14)
        self.later_btn = ctk.CTkButton(btns, text="Más tarde", width=100, fg_color="transparent", border_width=1,
                                       text_color=("gray10", "gray90"), command=self.destroy)
        self.later_btn.pack(side="left")
        self.skip_btn = ctk.CTkButton(btns, text="Omitir esta versión", width=140, fg_color="transparent",
                                      border_width=1, text_color=("gray10", "gray90"), command=self.skip)
        self.skip_btn.pack(side="left", padx=8)
        ctk.CTkButton(btns, text="Ver en GitHub ↗", width=120, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: webbrowser.open(info["page"])).pack(side="left")
        if updater.can_self_update():
            self.install_btn = ctk.CTkButton(btns, text="Descargar e instalar", width=160, command=self.install)
        else:
            self.install_btn = ctk.CTkButton(btns, text="Descargar", width=120,
                                             command=lambda: webbrowser.open(info["page"]))
            self.status.configure(text="Esta copia no es el .exe de Windows: descarga la versión nueva desde GitHub.",
                                  text_color=MUTED)
        self.install_btn.pack(side="right")

    def skip(self) -> None:
        self.app.service.db.set_setting("skipped_version", self.info_label["version"])
        self.app.hide_update_banner()
        self.destroy()

    def _set(self, text: str, frac) -> None:
        self.status.configure(text=text, text_color=("gray10", "gray90"))
        if frac is None:
            if self.progress.cget("mode") != "indeterminate":
                self.progress.configure(mode="indeterminate")
                self.progress.start()
        else:
            if self.progress.cget("mode") != "determinate":
                self.progress.stop()
                self.progress.configure(mode="determinate")
            self.progress.set(frac)

    def install(self) -> None:
        self.busy = True
        for b in (self.install_btn, self.later_btn, self.skip_btn):
            b.configure(state="disabled")
        self.progress.pack(fill="x", padx=20, before=self.status)

        def progress(text, frac):
            ui_call(self, self._set, text, frac)

        def work():
            new_exe = updater.download_and_verify(self.info_label, progress)
            progress("Instalando…", None)
            exe, deferred = updater.install(new_exe)
            updater.update_installer_registry(self.info["version"])
            return exe, deferred

        def done(result):
            exe, deferred = result
            if deferred:
                # Windows no dejó reemplazar el programa abierto: se termina al cerrar y se reabre solo
                self._set("Windows no permitió reemplazar el programa abierto. CorreoIA se cerrará, "
                          "terminará de instalar la versión nueva y se volverá a abrir sola en unos segundos…", 1.0)
                self.after(2500, self.app.finish_deferred_update)
            else:
                self._set("Listo. Reiniciando CorreoIA con la versión nueva…", 1.0)
                self.after(800, lambda: self.app.restart_into(exe))

        def fail(e):
            self.busy = False
            self.progress.stop()
            self.status.configure(text=f"✖ {e}", text_color="#e5484d")
            for b in (self.install_btn, self.later_btn, self.skip_btn):
                b.configure(state="normal")
            self.install_btn.configure(text="Reintentar")

        run_bg(self, work, done, fail)
