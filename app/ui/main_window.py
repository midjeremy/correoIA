"""Ventana principal con barra lateral."""
from __future__ import annotations

import queue

import customtkinter as ctk

from datetime import datetime, timedelta

from .. import autostart, updater
from .. import security
from ..services import MailService
from ..tray import TrayIcon, make_icon_image
from ..version import __version__
from . import appearance
from .common import Toast, run_bg, start_ui_pump, style_treeview

NAV = [
    ("dashboard", "📊  Panel"),
    ("inbox", "📥  Bandeja"),
    ("tasks", "✅  Tareas"),
    ("purchases", "💳  Gastos y envíos"),
    ("ask", "💬  Preguntar"),
    ("digest", "☀  Resumen diario"),
    ("compose", "✉  Redactar"),
    ("bulk", "📨  Envío masivo"),
    ("cleanup", "🧹  Limpieza"),
    ("automations", "🕒  Automatizaciones"),
    ("usage", "💲  Uso de IA"),
    ("settings", "⚙  Configuración"),
]



VIEW_CLASSES = {
    "dashboard": ("dashboard", "DashboardView"), "inbox": ("inbox", "InboxView"), "tasks": ("tasks", "TasksView"),
    "purchases": ("purchases", "PurchasesView"), "ask": ("ask_view", "AskView"), "digest": ("digest", "DigestView"),
    "compose": ("compose", "ComposeView"), "bulk": ("bulk", "BulkView"), "cleanup": ("cleanup", "CleanupView"),
    "automations": ("automations", "AutomationsView"), "usage": ("usage", "UsageView"),
    "settings": ("settings", "SettingsView"),
}


def load_all_views() -> None:
    """Importa todas las pantallas. La usa la autoprueba del .exe; además, estos import escritos aquí
    hacen que PyInstaller incluya los módulos aunque se carguen al primer uso."""
    from . import (ask_view, automations, bulk, cleanup, compose, dashboard, digest, inbox,  # noqa: F401
                   purchases, settings, tasks, usage)


class LazyViews(dict):
    """Pantallas creadas al primer uso: `app.views["inbox"]` la crea (y su módulo se importa) si aún no existe."""

    def __init__(self, app):
        super().__init__()
        self.app = app

    def __missing__(self, key: str):
        import importlib

        module, cls = VIEW_CLASSES[key]
        view = getattr(importlib.import_module(f".{module}", __package__), cls)(self.app.content, self.app)
        view.grid(row=0, column=0, sticky="nsew")
        getattr(view, "_parent_frame", view).lower()  # queda detrás de la pantalla actual
        self[key] = view
        return view


class MainWindow(ctk.CTk):
    def __init__(self, start_minimized: bool = False, just_updated: bool = False):
        self.service = MailService()
        appearance.apply_startup(self.service.db.settings)
        super().__init__()
        self.title(f"CorreoIA {__version__} — Gmail y Outlook con resúmenes inteligentes")
        self.geometry("1280x800")
        self.minsize(1050, 680)
        style_treeview(self)
        # El PIN se prepara antes de crear las pantallas: Configuración lo consulta al mostrarse
        self.pin = security.PinLock(self.service.env)
        self.locked = False
        self._last_activity = datetime.now()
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
        ctk.CTkLabel(side, text=f"Gmail · Outlook  ·  v{__version__}", text_color=("gray35", "gray65")).pack(pady=(0, 20))
        self.nav_buttons = {}
        for key, label in NAV:
            b = ctk.CTkButton(side, text=label, anchor="w", height=36, corner_radius=8,
                              fg_color="transparent", text_color=("gray10", "gray90"),
                              hover_color=("gray75", "gray25"), command=lambda k=key: self.show(k))
            b.pack(fill="x", padx=12, pady=2)
            self.nav_buttons[key] = b
        # Aviso de versión nueva (oculto hasta que haya una)
        self.update_info: dict | None = None
        self._update_notified: str | None = None
        self.update_banner = ctk.CTkButton(side, text="", height=48, corner_radius=8, fg_color="#2f9e44",
                                           hover_color="#2b8a3e", command=self.open_update_dialog)

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=20, pady=(20, 6))
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        # Las pantallas se crean la primera vez que se abren (arranque mucho más rápido)
        self.views = LazyViews(self)

        self.status = ctk.CTkLabel(self, text="Listo", anchor="w", text_color=("gray35", "gray65"))
        self.status.grid(row=1, column=1, sticky="ew", padx=20, pady=(0, 8))

        self.current = None
        self.show("dashboard" if self.service.db.accounts() else "settings")

        self.tray = TrayIcon(self, on_show=self.show_window, on_sync=self.sync_now, on_quit=self.quit_app)

        # PIN: bloqueo al abrir, por inactividad y al ocultar en la bandeja
        from .lock import LockScreen

        self.lock_screen = LockScreen(self, on_unlock=self._on_unlock)
        for seq in ("<Any-KeyPress>", "<Any-ButtonPress>", "<Motion>", "<MouseWheel>"):
            self.bind_all(seq, self._touch, add="+")
        if self.pin.enabled:
            self.lock()
        self.after(30_000, self._check_idle)
        autostart.refresh_if_enabled()
        if start_minimized:
            if self.tray.available:
                self.withdraw()  # arranque con Windows: solo el icono de la bandeja
            else:
                self.iconify()

        self.service.start_background()
        updater.cleanup_after_update()
        if just_updated:
            self.after(2000, lambda: Toast(self, f"CorreoIA se actualizó a la versión {__version__}.", "ok", 8000))
        self.after(15000, self._auto_check_updates)
        start_ui_pump(self)
        self.after(500, self._poll_events)
        self.after(4000, self._prewarm_views)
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

    PREWARM = ("inbox", "compose", "settings", "purchases", "tasks", "bulk", "usage", "digest", "automations",
               "cleanup", "ask")

    def _prewarm_views(self) -> None:
        """Con la app en reposo, prepara de a una las pantallas aún no abiertas: así abrirlas luego es instantáneo,
        sin alargar el arranque. Si estás usando la app, espera."""
        pending = [k for k in self.PREWARM if k not in self.views]
        if not pending or self.locked:
            if pending:
                self.after(3000, self._prewarm_views)
            return
        if (datetime.now() - self._last_activity).total_seconds() < 1.5:
            self.after(1500, self._prewarm_views)
            return
        try:
            self.views[pending[0]]
        except Exception:  # noqa: BLE001 - se creará al abrirla (y ahí se verá el error)
            import traceback

            traceback.print_exc()
            self.PREWARM = tuple(k for k in self.PREWARM if k != pending[0])
        self.after(700, self._prewarm_views)

    def refresh_all(self) -> None:
        if self.current:
            self.views[self.current].refresh()

    def accent_color(self) -> str:
        return appearance.accent_color()

    def apply_theme(self) -> None:
        style_treeview(self)
        if "inbox" in self.views:
            self.views["inbox"]._style_unread()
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

    # ------------------------------------------------------------ bloqueo con PIN
    def lock(self) -> None:
        if not self.pin.enabled:
            return
        self.locked = True
        self.lock_screen.show()

    def _on_unlock(self) -> None:
        self.locked = False
        self._last_activity = datetime.now()
        self.refresh_all()

    def _touch(self, _event=None) -> None:
        self._last_activity = datetime.now()

    def _check_idle(self) -> None:
        self.after(30_000, self._check_idle)
        minutes = int(self.service.db.settings.get("lock_minutes") or 0)
        if (minutes > 0 and not self.locked and self.pin.enabled
                and datetime.now() - self._last_activity > timedelta(minutes=minutes)):
            self.lock()

    def hide_to_tray(self) -> None:
        if self.pin.enabled and self.service.db.settings.get("lock_on_hide", True):
            self.lock()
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

    # ------------------------------------------------------------ actualizaciones
    def _auto_check_updates(self, startup: bool = True) -> None:
        """Al arrancar y luego una vez al día (si está activado)."""
        self.after(60 * 60 * 1000, lambda: self._auto_check_updates(startup=False))  # se re-evalúa cada hora
        st = self.service.db.settings
        if not st.get("check_updates", True):
            return
        if not startup:
            try:
                last = datetime.fromisoformat(st.get("last_update_check") or "")
                if datetime.now() - last < timedelta(hours=24):
                    return
            except ValueError:
                pass
        self.check_updates(manual=False)

    def check_updates(self, manual: bool = False, on_result=None) -> None:
        def done(info):
            self.service.db.set_setting("last_update_check", datetime.now().replace(microsecond=0).isoformat())
            newer = updater.is_newer(info["version"])
            skipped = info["version"] == self.service.db.settings.get("skipped_version")
            if newer and (manual or not skipped):
                self.show_update_banner(info)
                if manual:
                    self.open_update_dialog()
            elif manual:
                Toast(self, f"Tienes la última versión ({__version__}).", "ok")
            if on_result:
                on_result(info, newer)

        def fail(e):
            if manual:
                Toast(self, f"No se pudo buscar actualizaciones: {e}", "error", 8000)
            if on_result:
                on_result(None, False, str(e))

        run_bg(self, updater.check_latest, done, fail)

    def show_update_banner(self, info: dict) -> None:
        self.update_info = info
        self.update_banner.configure(text=f"⬆  Nueva versión {info['version']}\nHaz clic para actualizar")
        self.update_banner.pack(side="bottom", fill="x", padx=12, pady=16)
        if self._update_notified != info["version"]:
            self._update_notified = info["version"]
            Toast(self, f"Hay una versión nueva de CorreoIA: {info['version']}.", "info", 8000)
            if self.service.db.settings.get("notifications", True):
                self.tray.notify(f"Versión {info['version']} disponible. Ábrela para actualizar.", "CorreoIA")

    def hide_update_banner(self) -> None:
        self.update_banner.pack_forget()

    def open_update_dialog(self) -> None:
        if self.update_info:
            from .update_dialog import UpdateDialog

            self.show_window()
            UpdateDialog(self, self.update_info)

    def restart_into(self, exe) -> None:
        """Cierra esta copia y abre la versión recién instalada."""
        self.service.shutdown(20)
        if getattr(self, "instance_server", None):
            self.instance_server.close()  # liberar el puerto para que la nueva copia arranque
            self.instance_server = None
        updater.relaunch(exe)
        self.quit_app()

    def restart_app(self) -> None:
        """Reiniciar CorreoIA (p. ej. tras restaurar un respaldo)."""
        import subprocess
        import sys as _sys

        if getattr(self, "instance_server", None):
            self.instance_server.close()
            self.instance_server = None
        if getattr(_sys, "frozen", False):
            detached = 0x00000008 | 0x00000200
            subprocess.Popen([_sys.executable], env=updater.independent_env(), close_fds=True,
                             creationflags=detached if _sys.platform.startswith("win") else 0)
        else:
            from tkinter import messagebox

            messagebox.showinfo("Reiniciar", "Vuelve a abrir CorreoIA para ver los datos restaurados.", parent=self)
        self.quit_app()

    def finish_deferred_update(self) -> None:
        """Cerrar del todo para que el proceso aparte coloque la versión nueva y la abra."""
        self.service.shutdown(20)
        if getattr(self, "instance_server", None):
            self.instance_server.close()  # liberar el puerto para que la versión nueva arranque
            self.instance_server = None
        self.quit_app()

    def quit_app(self) -> None:
        self.service.stop_background()
        self.service.db.flush()  # guardar lo pendiente antes de cerrar
        self.tray.stop()
        if getattr(self, "instance_server", None):
            self.instance_server.close()
        self.destroy()

    def _notify(self, message: str, title: str = "CorreoIA") -> None:
        """Aviso de Windows solo si la ventana no está visible (si está visible ya hay un Toast)."""
        if self.is_hidden() and self.service.db.settings.get("notifications", True):
            if getattr(self, "locked", False):
                # Bloqueada con PIN: no mostrar asuntos ni contenido en el aviso
                message, title = "Tienes novedades en CorreoIA. Ábrela e ingresa tu PIN para verlas.", "CorreoIA"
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

    def compose_reply(self, email: dict, body: str = "") -> None:
        import re

        m = re.search(r"<([^>]+)>", email["from"])
        to = m.group(1) if m else email["from"]
        subj = email["subject"]
        if not subj.lower().startswith(("re:", "re ")):
            subj = "Re: " + subj
        quoted = "\n".join("> " + line for line in email.get("body", "").splitlines()[:40])
        body = f"{body}\n\n\nEl {email['date'].replace('T', ' ')[:16]}, {email['from']} escribió:\n{quoted}"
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
                    if e.get("risk") == "alto":
                        self._notify("Parece una estafa: no abras sus enlaces ni adjuntos. " + (e["summary"] or ""),
                                     f'⚠ Posible estafa: {e["subject"][:50]}')
                    else:
                        self._notify(e["summary"] or e["subject"], f'Importante: {e["subject"][:60]}')
                else:
                    subjects = "\n".join("• " + e["subject"][:50] for e in important[:3])
                    self._notify(subjects, f"{len(important)} correos importantes nuevos")
                if self.is_hidden():
                    self.tray.set_badge(True, f"CorreoIA — {len(important)} importante(s) sin ver")
            self.refresh_all()
        elif kind == "tasks_due":
            tasks = data["tasks"]
            today = data["today"]
            overdue = sum(1 for t in tasks if t["due"] < today)
            first = tasks[0]["description"]
            msg = (f"Tienes {len(tasks)} tarea(s) que vencen pronto" + (f" ({overdue} vencida(s))" if overdue else "")
                   + f": {first}" + ("…" if len(tasks) > 1 else ""))
            Toast(self, msg, "info", 9000)
            self._notify(msg, "Tareas de CorreoIA")
            if self.current == "tasks":
                self.refresh_all()
        elif kind == "snoozed_due":
            first = data[0]["subject"][:60]
            msg = f"Recordatorio: «{first}»" + (f" y {len(data) - 1} más" if len(data) > 1 else "") + \
                  " volvió a tu bandeja."
            Toast(self, msg, "info", 9000)
            self._notify(msg, "⏰ Correo pospuesto")
            if self.current == "inbox":
                self.refresh_all()
        elif kind == "followups_due":
            first = data[0]
            msg = (f"Sin respuesta: «{first['subject'][:50]}» (a {', '.join(first.get('to', []))[:40]})"
                   + (f" y {len(data) - 1} más" if len(data) > 1 else "") + ". Míralo en Tareas → Esperando respuesta.")
            Toast(self, msg, "info", 10000)
            self._notify(msg, "⏳ Correos sin respuesta")
            if self.current == "tasks":
                self.refresh_all()
        elif kind == "shipment":
            from .purchases import SHIP_LABELS

            what = data.get("store") or data.get("carrier") or "tu compra"
            msg = f"{SHIP_LABELS.get(data.get('status'), data.get('status'))}: envío de {what}"
            Toast(self, msg, "error" if data.get("status") == "problema" else "info", 8000)
            self._notify(msg, "📦 Seguimiento de envío")
            if self.current == "purchases":
                self.refresh_all()
        elif kind == "campaign":
            if data.get("done") and data.get("note") and "Pausado" in data["note"]:
                Toast(self, data["note"], "error", 10000)
                self._notify(data["note"], "Envío masivo en pausa")
            elif data.get("done") and "sent" in data:
                msg = f'Envío masivo «{data["name"]}» terminado: {data["sent"]} enviados, {data["failed"]} con error.'
                Toast(self, msg, "ok" if not data["failed"] else "info", 8000)
                self._notify(msg, "Envío masivo terminado")
            if self.current in ("bulk", "automations", "dashboard"):
                self.refresh_all()
        elif kind == "expenses_due":
            first = data[0]
            when = ("venció" if first["days_left"] < 0 else "vence hoy" if first["days_left"] == 0
                    else f'vence en {first["days_left"]} día{"s" if first["days_left"] != 1 else ""}')
            msg = f'💳 {first["company"]} {when}' + (f" (y {len(data) - 1} cuenta(s) más)" if len(data) > 1 else "") + \
                  ". Míralo en Gastos y envíos."
            Toast(self, msg, "info", 10000)
            self._notify(msg, "Cuenta por pagar")
            if self.current == "purchases":
                self.refresh_all()
        elif kind == "rule_notify":
            first = data[0]
            msg = f'Regla «{first["rule"]}»: llegó «{first["subject"][:60]}»' + \
                  (f" y {len(data) - 1} más" if len(data) > 1 else "") + "."
            Toast(self, msg, "info", 9000)
            self._notify(msg, "⚡ Regla propia")
        elif kind == "auto_backup":
            if data.get("error"):
                Toast(self, f'No se pudo hacer el respaldo automático: {data["error"]}', "error", 10000)
            if self.current == "settings" and "settings" in self.views:
                self.views["settings"]._render_auto_backup()
        elif kind == "digest":
            n = len(data["important"])
            msg = (f"Tu resumen del día está listo: {n} correo{'s' if n != 1 else ''} importante{'s' if n != 1 else ''}."
                   if n else "Tu resumen del día está listo: no llegaron correos importantes.")
            Toast(self, msg, "info", 8000)
            if self.service.db.settings.get("notifications", True):
                self.tray.notify("Tu resumen del día está listo." if self.locked else msg + " Abre CorreoIA → Resumen diario.",
                                 "CorreoIA")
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

