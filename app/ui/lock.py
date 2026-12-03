"""Pantalla de bloqueo con PIN."""
from __future__ import annotations

from tkinter import messagebox

import customtkinter as ctk

from .. import security

MUTED = ("gray35", "gray65")


class LockScreen(ctk.CTkFrame):
    """Cubre toda la ventana hasta que se ingresa el PIN correcto."""

    def __init__(self, app, on_unlock):
        super().__init__(app, corner_radius=0)
        self.app = app
        self.on_unlock = on_unlock
        box = ctk.CTkFrame(self, corner_radius=16)
        box.place(relx=0.5, rely=0.45, anchor="center")
        ctk.CTkLabel(box, text="🔒", font=ctk.CTkFont(size=44)).pack(padx=60, pady=(28, 0))
        ctk.CTkLabel(box, text="CorreoIA está bloqueada", font=ctk.CTkFont(size=20, weight="bold")).pack(padx=40)
        ctk.CTkLabel(box, text="Ingresa tu PIN para continuar", text_color=MUTED).pack(pady=(2, 14))
        self.entry = ctk.CTkEntry(box, show="•", width=200, justify="center", font=ctk.CTkFont(size=20))
        self.entry.pack(padx=40)
        self.entry.bind("<Return>", lambda _e: self.try_unlock())
        self.msg = ctk.CTkLabel(box, text="", text_color="#e5484d")
        self.msg.pack(pady=(6, 0))
        ctk.CTkButton(box, text="Desbloquear", width=200, command=self.try_unlock).pack(pady=(8, 6))
        ctk.CTkButton(box, text="Olvidé mi PIN", width=200, fg_color="transparent", text_color=MUTED,
                      hover_color=("gray85", "gray25"), command=self.forgot).pack(pady=(0, 24))

    def show(self) -> None:
        self.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.lift()
        self.entry.delete(0, "end")
        self.msg.configure(text="")
        self.after(100, self.entry.focus_force)

    def try_unlock(self) -> None:
        try:
            ok = self.app.pin.check(self.entry.get().strip())
        except security.PinError as e:
            self.msg.configure(text=str(e))
            return
        if ok:
            self.place_forget()
            self.on_unlock()
        else:
            wait = self.app.pin.wait_seconds()
            self.msg.configure(text="PIN incorrecto." + (f" Espera {wait} s para reintentar." if wait else ""))
            self.entry.delete(0, "end")

    def forgot(self) -> None:
        if not messagebox.askyesno("Olvidé mi PIN", (
                "Puedes quitar el PIN, pero por seguridad también se borrarán tus secretos guardados:\n"
                "• contraseñas de aplicación de Gmail\n• sesiones de Outlook\n• API key de Anthropic\n\n"
                "Tus correos, resúmenes, reglas y configuración se conservan. Después tendrás que volver a "
                "agregar tus cuentas y la API key.\n\n¿Continuar?"), parent=self):
            return
        security.reset_forgotten_pin(self.app.service.env)
        self.place_forget()
        self.on_unlock()
        messagebox.showinfo("PIN quitado", "Se quitó el PIN y se borraron los secretos. "
                                           "Vuelve a agregar tus cuentas en Configuración.", parent=self.app)


class PinDialog(ctk.CTkToplevel):
    """Activar, cambiar o quitar el PIN. mode: "set" | "change" | "remove"."""

    def __init__(self, app, mode: str, on_done=None):
        super().__init__(app)
        self.app = app
        self.mode = mode
        self.on_done = on_done
        titles = {"set": "Activar PIN", "change": "Cambiar PIN", "remove": "Quitar PIN"}
        self.title(titles[mode])
        self.geometry("380x360")
        self.resizable(False, False)
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text=titles[mode], font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(18, 8))
        self.current = self.new = self.confirm = None
        if mode in ("change", "remove"):
            self.current = self._field("PIN actual")
        if mode in ("set", "change"):
            self.new = self._field("PIN nuevo (4 a 8 dígitos)")
            self.confirm = self._field("Repite el PIN nuevo")
        self.msg = ctk.CTkLabel(self, text="", text_color="#e5484d", wraplength=320)
        self.msg.pack(pady=4)
        ctk.CTkButton(self, text="Aceptar", command=self.accept).pack(pady=8)
        if mode == "set":
            ctk.CTkLabel(self, text="El PIN se pedirá al abrir CorreoIA. Si lo olvidas, podrás quitarlo, pero se "
                                    "borrarán tus contraseñas y API key guardadas.", wraplength=320,
                         text_color=MUTED, justify="left").pack(padx=20)

    def _field(self, label: str) -> ctk.CTkEntry:
        ctk.CTkLabel(self, text=label, anchor="w").pack(fill="x", padx=40)
        e = ctk.CTkEntry(self, show="•", justify="center")
        e.pack(fill="x", padx=40, pady=(0, 6))
        e.bind("<Return>", lambda _e: self.accept())
        return e

    def accept(self) -> None:
        pin = self.app.pin
        try:
            if self.current is not None and not pin.check(self.current.get().strip()):
                self.msg.configure(text="El PIN actual no es correcto.")
                return
            if self.mode == "remove":
                pin.remove_pin()
            else:
                pin.set_pin(self.new.get().strip(), self.confirm.get().strip())
        except security.PinError as e:
            self.msg.configure(text=str(e))
            return
        self.destroy()
        if self.on_done:
            self.on_done()
