"""Ventana principal con barra lateral."""
from __future__ import annotations

import queue

import customtkinter as ctk

from .. import autostart
from ..services import MailService
from ..tray import TrayIcon, make_icon_image
from .automations import AutomationsView
from .common import Toast, run_bg, style_treeview
from .compose import ComposeView
from .dashboard import DashboardView
from .inbox import InboxView
from .settings import SettingsView
from .usage import UsageView

NAV = [
    ("dashboard", "📊  Panel"),
    ("inbox", "📥  Bandeja"),
    ("compose", "✉  Redactar"),
    ("automations", "🕒  Automatizaciones"),
    ("usage", "💲  Uso de IA"),
    ("settings", "⚙  Configuración"),
]


class MainWindow(ctk.CTk):
    def __init__(self, start_minimized: bool = False):
        self.service = MailService()
        ctk.set_appearance_mode(self.service.db.settings.get("theme", "dark"))
        ctk.set_default_color_theme("blue")
        super().__init__()
        self.title("CorreoIA — Gmail y Outlook con resúmenes inteligentes")
        self.geometry("1280x800")
        self.minsize(1050, 680)
        style_treeview(self)
        try:
            from PIL import ImageTk

            self._icon_img = ImageTk.PhotoImage(make_icon_image(64))
            self.iconphoto(True, self._icon_img)
        except Exception:  # noqa: BLE001
            pass

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        side = ctk.CTkFrame(self, width=220, corner_radius=0)
        side.grid(row=0, column=0, rowspan=2, sticky="nsw")
        side.grid_propagate(False)
        ctk.CTkLabel(side, text="CorreoIA", font=ctk.CTkFont(size=22, weight="bold")).pack(pady=(24, 4))
        ctk.CTkLabel(side, text="Gmail · Outlook", text_color=("gray35", "gray65")).pack(pady=(0, 20))
        self.nav_buttons = {}
        for key, label in NAV:
            b = ctk.CTkButton(side, text=label, anchor="w", height=40, corner_radius=8,
                              fg_color="transparent", text_color=("gray10", "gray90"),
                              hover_color=("gray75", "gray25"), command=lambda k=key: self.show(k))
            b.pack(fill="x", padx=12, pady=3)
            self.nav_buttons[key] = b

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=20, pady=(20, 6))
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.views = {
            "dashboard": DashboardView(self.content, self),
            "inbox": InboxView(self.content, self),
            "compose": ComposeView(self.content, self),
            "automations": AutomationsView(self.content, self),
            "usage": UsageView(self.content, self),
            "settings": SettingsView(self.content, self),
        }
        for v in self.views.values():
            v.grid(row=0, column=0, sticky="nsew")

        self.status = ctk.CTkLabel(self, text="Listo", anchor="w", text_color=("gray35", "gray65"))
        self.status.grid(row=1, column=1, sticky="ew", padx=20, pady=(0, 8))

        self.current = None
        self.show("dashboard" if self.service.db.accounts() else "settings")

        self.tray = TrayIcon(self, on_show=self.show_window, on_sync=self.sync_now, on_quit=self.quit_app)
        autostart.refresh_if_enabled()
        if start_minimized:
            if self.tray.available:
                self.withdraw()  # arranque con Windows: solo el icono de la bandeja
            else:
                self.iconify()

        self.service.start_background()
        self.after(500, self._poll_events)
        if self.service.db.accounts():
            self.after(1500, self.sync_now)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ------------------------------------------------------------ navegación
    def show(self, key: str) -> None:
        self.current = key
        for k, b in self.nav_buttons.items():
            b.configure(fg_color=("gray75", "gray25") if k == key else "transparent")
        view = self.views[key]
        view.refresh()
        # CTkScrollableFrame vive dentro de un marco contenedor: hay que traer ese al frente
        getattr(view, "_parent_frame", view).tkraise()

    def refresh_all(self) -> None:
        if self.current:
            self.views[self.current].refresh()

    def apply_theme(self) -> None:
        style_treeview(self)
        self.refresh_all()

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    # ------------------------------------------------------------ ventana / bandeja
    def is_hidden(self) -> bool:
        try:
            return self.state() in ("withdrawn", "iconic")
        except Exception:  # noqa: BLE001
            return False

    def show_window(self) -> None:
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.after(200, lambda: self.attributes("-topmost", False))
        self.focus_force()
        self.tray.set_badge(False)
        self.refresh_all()

    def hide_to_tray(self) -> None:
        self.withdraw()
        st = self.service.db.settings
        if not st.get("tray_hint_shown"):
            self.tray.notify("CorreoIA sigue funcionando en la bandeja del sistema. "
                             "Usa clic derecho en el icono → Salir para cerrarla del todo.")
            self.service.db.set_setting("tray_hint_shown", True)

    def on_close(self) -> None:
        if self.service.db.settings.get("minimize_to_tray", True) and self.tray.available:
            self.hide_to_tray()
        else:
            self.quit_app()

    def quit_app(self) -> None:
        self.service.stop_background()
        self.tray.stop()
        if getattr(self, "instance_server", None):
            self.instance_server.close()
        self.destroy()

    def _notify(self, message: str, title: str = "CorreoIA") -> None:
        """Aviso de Windows solo si la ventana no está visible (si está visible ya hay un Toast)."""
        if self.is_hidden() and self.service.db.settings.get("notifications", True):
            self.tray.notify(message, title)

    # ------------------------------------------------------------ acciones
    def sync_now(self) -> None:
        if not self.service.db.accounts():
            Toast(self, "Agrega una cuenta primero.", "error")
            return
        self.set_status("Revisando bandejas…")
        run_bg(self, self.service.sync_all, None, lambda e: Toast(self, str(e), "error"))

    def open_email(self, key: str) -> None:
        self.show("inbox")
        self.views["inbox"].select(key)

    def compose_reply(self, email: dict) -> None:
        import re

        m = re.search(r"<([^>]+)>", email["from"])
        to = m.group(1) if m else email["from"]
        subj = email["subject"]
        if not subj.lower().startswith(("re:", "re ")):
            subj = "Re: " + subj
        quoted = "\n".join("> " + line for line in email.get("body", "").splitlines()[:40])
        body = f"\n\n\nEl {email['date'].replace('T', ' ')[:16]}, {email['from']} escribió:\n{quoted}"
        self.show("compose")
        self.views["compose"].prefill(email["account_id"], to, subj, body)

    # ------------------------------------------------------------ eventos del hilo
    def _poll_events(self) -> None:
        try:
            while True:
                kind, data = self.service.events.get_nowait()
                self._handle_event(kind, data)
        except queue.Empty:
            pass
        self.after(500, self._poll_events)

    def _handle_event(self, kind: str, data) -> None:
        if kind == "status":
            self.set_status(data)
        elif kind == "synced":
            msg = f'Revisión completa: {data["new"]} nuevos, {data["analyzed"]} analizados.'
            self.set_status(msg)
            if data["errors"]:
                Toast(self, "Errores al revisar:\n" + "\n".join(data["errors"][:3]), "error", 9000)
            elif data["new"]:
                Toast(self, f'{data["new"]} correo(s) nuevo(s).', "info")
            important = data.get("important") or []
            if important:
                if len(important) == 1:
                    e = important[0]
                    self._notify(e["summary"] or e["subject"], f'Importante: {e["subject"][:60]}')
                else:
                    subjects = "\n".join("• " + e["subject"][:50] for e in important[:3])
                    self._notify(subjects, f"{len(important)} correos importantes nuevos")
                if self.is_hidden():
                    self.tray.set_badge(True, f"CorreoIA — {len(important)} importante(s) sin ver")
            self.refresh_all()
        elif kind == "budget":
            Toast(self, data["message"], "error" if data["level"] >= 100 else "info", 10000)
            if self.service.db.settings.get("notifications", True):
                self.tray.notify(data["message"], "CorreoIA — Uso de IA")
            self.refresh_all()
        elif kind == "error":
            Toast(self, data, "error", 7000)
        elif kind == "job_done":
            if data["errors"]:
                Toast(self, f'Envío programado "{data["subject"]}" con errores:\n' + "\n".join(data["errors"][:2]), "error", 9000)
                self._notify("\n".join(data["errors"][:2]), f'Falló el envío programado "{data["subject"][:40]}"')
            else:
                Toast(self, f'Envío programado "{data["subject"]}" realizado.', "ok")
                self._notify(f'Enviado: "{data["subject"]}"', "Envío programado realizado")
            self.refresh_all()
        elif kind == "sent":
            self.refresh_all()

