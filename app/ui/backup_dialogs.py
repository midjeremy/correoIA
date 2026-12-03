"""Ventanas para crear y restaurar respaldos."""
from __future__ import annotations

from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .. import backup
from .common import Toast, fmt_date, run_bg

MUTED = ("gray35", "gray65")


class CreateBackupDialog(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Crear respaldo")
        self.geometry("520x420")
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="Crear respaldo", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=20, pady=(16, 4))
        ctk.CTkLabel(self, justify="left", anchor="w", wraplength=480, text_color=MUTED, text=(
            "Guarda en un archivo tus cuentas, correos guardados, resúmenes, reglas aprendidas, tareas, envíos "
            "programados y configuración. Sirve para pasar CorreoIA a otro PC o recuperarla tras reinstalar.")).pack(fill="x", padx=20)
        self.secrets = ctk.CTkCheckBox(self, text="Incluir contraseñas de aplicación, sesiones de Outlook y API key",
                                       command=self._toggle)
        self.secrets.pack(anchor="w", padx=20, pady=(14, 4))
        self.pw_box = ctk.CTkFrame(self, fg_color="transparent")
        ctk.CTkLabel(self.pw_box, justify="left", anchor="w", wraplength=460, text_color=MUTED, text=(
            "Se cifrarán con una contraseña de respaldo (mínimo 8 caracteres). Guárdala bien: sin ella no se "
            "pueden recuperar los secretos.")).pack(fill="x")
        self.pw = ctk.CTkEntry(self.pw_box, show="•", placeholder_text="Contraseña del respaldo")
        self.pw.pack(fill="x", pady=(6, 4))
        self.pw2 = ctk.CTkEntry(self.pw_box, show="•", placeholder_text="Repite la contraseña")
        self.pw2.pack(fill="x")
        self.msg = ctk.CTkLabel(self, text="", text_color="#e5484d", wraplength=480)
        self.msg.pack(side="bottom", pady=(0, 6))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=20, pady=12)
        ctk.CTkButton(btns, text="Cancelar", width=100, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.destroy).pack(side="left")
        self.go = ctk.CTkButton(btns, text="Guardar respaldo…", width=170, command=self.save)
        self.go.pack(side="right")

    def _toggle(self) -> None:
        if self.secrets.get():
            self.pw_box.pack(fill="x", padx=40, pady=4)
        else:
            self.pw_box.pack_forget()

    def save(self) -> None:
        password = None
        if self.secrets.get():
            try:
                backup.validate_password(self.pw.get(), self.pw2.get())
            except backup.BackupError as e:
                self.msg.configure(text=str(e))
                return
            password = self.pw.get()
        path = filedialog.asksaveasfilename(parent=self, title="Guardar respaldo", defaultextension=backup.EXTENSION,
                                            initialfile=f"CorreoIA-respaldo-{datetime.now():%Y-%m-%d}{backup.EXTENSION}",
                                            filetypes=[("Respaldo de CorreoIA", f"*{backup.EXTENSION}")])
        if not path:
            return
        self.go.configure(state="disabled", text="Guardando…")
        svc = self.app.service

        def done(m):
            Toast(self.app, f"Respaldo guardado: {m['accounts']} cuenta(s), {m['emails']} correos"
                            + (", con secretos cifrados." if m["includes_secrets"] else "."), "ok", 8000)
            self.destroy()

        def fail(e):
            self.go.configure(state="normal", text="Guardar respaldo…")
            self.msg.configure(text=f"No se pudo guardar: {e}")

        run_bg(self, lambda: backup.create(svc.db, svc.env, path, password), done, fail)


class RestoreBackupDialog(ctk.CTkToplevel):
    def __init__(self, app, path: str, manifest: dict):
        super().__init__(app)
        self.app = app
        self.path = path
        self.manifest = manifest
        self.title("Restaurar respaldo")
        self.geometry("520x440")
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="Restaurar respaldo", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=20, pady=(16, 4))
        ctk.CTkLabel(self, justify="left", anchor="w", wraplength=480, text=(
            f"Creado el {fmt_date(manifest.get('created', ''))} con CorreoIA {manifest.get('app_version', '?')}\n"
            f"{manifest.get('accounts', '?')} cuenta(s) · {manifest.get('emails', '?')} correos · "
            + ("incluye secretos cifrados" if manifest.get("includes_secrets") else "sin secretos (habrá que volver a "
               "ingresar las contraseñas)"))).pack(fill="x", padx=20, pady=(4, 8))
        self.pw = None
        if manifest.get("includes_secrets"):
            ctk.CTkLabel(self, text="Contraseña del respaldo (déjala vacía para restaurar sin los secretos):",
                         anchor="w", wraplength=480, justify="left").pack(fill="x", padx=20)
            self.pw = ctk.CTkEntry(self, show="•")
            self.pw.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(self, justify="left", anchor="w", wraplength=480, text_color="#e8590c", text=(
            "⚠ Se reemplazarán tus datos actuales por los del respaldo. Antes se guardará automáticamente una copia "
            "del estado actual en la carpeta de datos, por si quieres volver atrás. CorreoIA se reiniciará al terminar.")
        ).pack(fill="x", padx=20, pady=10)
        self.msg = ctk.CTkLabel(self, text="", text_color="#e5484d", wraplength=480)
        self.msg.pack(side="bottom", pady=(0, 6))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=20, pady=12)
        ctk.CTkButton(btns, text="Cancelar", width=100, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.destroy).pack(side="left")
        self.go = ctk.CTkButton(btns, text="Restaurar", width=150, fg_color="#c92a2a", hover_color="#a61e1e",
                                command=self.restore)
        self.go.pack(side="right")

    def restore(self) -> None:
        password = (self.pw.get() if self.pw else "") or None
        if not messagebox.askyesno("Restaurar", "¿Reemplazar tus datos actuales por los del respaldo?", parent=self):
            return
        self.go.configure(state="disabled", text="Restaurando…")

        def done(res):
            messagebox.showinfo("Respaldo restaurado", (
                "Listo. CorreoIA se reiniciará con los datos del respaldo.\n\n"
                f"Copia de tus datos anteriores: {res['safety_copy']}"), parent=self)
            self.app.restart_app()

        def fail(e):
            self.go.configure(state="normal", text="Restaurar")
            self.msg.configure(text=str(e))

        run_bg(self, lambda: backup.restore(self.app.service, self.path, password), done, fail)


def choose_and_restore(app) -> None:
    path = filedialog.askopenfilename(parent=app, title="Elegir respaldo de CorreoIA",
                                      filetypes=[("Respaldo de CorreoIA", f"*{backup.EXTENSION}"), ("Todos", "*.*")])
    if not path:
        return
    try:
        manifest = backup.read_manifest(path)
    except backup.BackupError as e:
        Toast(app, str(e), "error", 8000)
        return
    RestoreBackupDialog(app, path, manifest)
