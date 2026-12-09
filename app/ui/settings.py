"""Configuración: cuentas, clave de IA y automatización."""
from __future__ import annotations

import webbrowser

import customtkinter as ctk

from .. import autostart
from . import appearance
from .. import secure_env as se
from ..paths import data_dir
from .ai_settings import AISettings
from .backup_dialogs import CreateBackupDialog, choose_and_restore
from .. import signature as sigmod
from .common import Toast, account_label, run_bg
from .templates_ui import SignatureDialog, TemplatesDialog
from .uninstall import UninstallDialog
from ..updater import RELEASES_PAGE
from ..version import __version__



class SettingsView(ctk.CTkScrollableFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(self, text="Configuración", font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 10))

        # ---------------- cuentas
        box = self._section(1, "Cuentas de correo")
        self.acc_list = ctk.CTkFrame(box, fg_color="transparent")
        self.acc_list.pack(fill="x", padx=12)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(6, 12))
        ctk.CTkButton(row, text="+ Agregar Gmail", fg_color="#c92a2a", hover_color="#a61e1e",
                      command=self.add_gmail).pack(side="left")
        ctk.CTkButton(row, text="+ Agregar Outlook / Hotmail", fg_color="#1971c2", hover_color="#1864ab",
                      command=self.add_outlook).pack(side="left", padx=8)
        ctk.CTkButton(row, text="📄 Plantillas de correo…", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=lambda: TemplatesDialog(self.app)).pack(side="right")

        # ---------------- Outlook client id
        box = self._section(2, "Outlook: ID de aplicación de Azure (necesario solo para Outlook)")
        ctk.CTkLabel(box, justify="left", anchor="w", wraplength=760, text_color=("gray35", "gray65"), text=(
            "Microsoft exige inicio de sesión OAuth. Registra una app gratuita en portal.azure.com → "
            "'Registros de aplicaciones' (cuentas personales y de organización), activa 'Permitir flujos de "
            "cliente público' y agrega los permisos Mail.Read y Mail.Send. Pega aquí el 'Id. de aplicación (cliente)'."
        )).pack(fill="x", padx=12)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(6, 12))
        self.client_id = ctk.CTkEntry(row, placeholder_text="00000000-0000-0000-0000-000000000000", width=380)
        self.client_id.pack(side="left")
        ctk.CTkButton(row, text="Guardar", width=90, command=self.save_client_id).pack(side="left", padx=8)
        ctk.CTkButton(row, text="Abrir Azure", width=110, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"),
                      command=lambda: webbrowser.open("https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade")
                      ).pack(side="left")

        # ---------------- IA
        box = self._section(3, "Inteligencia artificial (resumen y categorías)")
        self.ai_box = AISettings(box, app)
        self.ai_box.pack(fill="x")

        st = app.service.db.settings

        # ---------------- aprendizaje
        box = self._section(4, "Aprendizaje de tus correcciones")
        ctk.CTkLabel(box, anchor="w", justify="left", wraplength=760, text_color=("gray35", "gray65"), text=(
            "Cuando mueves un correo a otra categoría, CorreoIA crea una regla para ese remitente y le muestra tus "
            "correcciones a la IA como ejemplos, para que acierte también con correos parecidos."
        )).pack(fill="x", padx=12)
        self.learn_sw = ctk.CTkSwitch(box, text="Aprender de mis correcciones",
                                      command=lambda: app.service.db.set_setting("learn_enabled", bool(self.learn_sw.get())))
        self.learn_sw.pack(anchor="w", padx=12, pady=6)
        if st.get("learn_enabled", True):
            self.learn_sw.select()
        self.rules_box = ctk.CTkFrame(box, fg_color="transparent")
        self.rules_box.pack(fill="x", padx=12)
        ctk.CTkButton(box, text="Olvidar todo lo aprendido", width=190, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.forget_all).pack(anchor="w", padx=12, pady=(6, 12))

        # ---------------- acciones en la bandeja
        box = self._section(5, "Acciones en tu bandeja de Gmail / Outlook")
        ctk.CTkLabel(box, anchor="w", justify="left", wraplength=760, text_color=("gray35", "gray65"), text=(
            "Opcional: CorreoIA puede ordenar también tu bandeja real, no solo la app. Nunca borra correos: "
            "archivar los quita de Recibidos, pero siguen en «Todos» (Gmail) o en «Archivo» (Outlook)."
        )).pack(fill="x", padx=12)
        self.box_switches = {}
        for key, text in (("box_label", "Etiquetar cada correo según su categoría (Gmail: etiquetas «CorreoIA/…»; Outlook: categorías)"),
                          ("box_read_unimportant", "Marcar como leídos los «No importante»"),
                          ("box_archive_unimportant", "Archivar los «No importante» (salen de Recibidos)")):
            sw = ctk.CTkSwitch(box, text=text, command=lambda k=key: self.toggle_box(k))
            sw.pack(anchor="w", padx=12, pady=4)
            if st.get(key):
                sw.select()
            self.box_switches[key] = sw
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(6, 2))
        self.box_btn = ctk.CTkButton(row, text="Aplicar ahora a los correos guardados", width=260, command=self.apply_box_now)
        self.box_btn.pack(side="left")
        self.box_status = ctk.CTkLabel(box, text="", anchor="w", justify="left", wraplength=760,
                                       text_color=("gray35", "gray65"))
        self.box_status.pack(fill="x", padx=12, pady=(0, 12))

        # ---------------- automatización
        box = self._section(6, "Automatización")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(row, text="Revisar correos cada").pack(side="left")
        self.interval_var = ctk.StringVar(value=str(st.get("auto_check_minutes", 10)))
        ctk.CTkOptionMenu(row, variable=self.interval_var, values=["0", "5", "10", "15", "30", "60"], width=80,
                          command=lambda v: app.service.db.set_setting("auto_check_minutes", int(v))).pack(side="left", padx=6)
        ctk.CTkLabel(row, text="minutos (0 = desactivado)").pack(side="left")
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(row, text="Correos a traer por revisión (máx.)").pack(side="left")
        self.limit_var = ctk.StringVar(value=str(st.get("fetch_limit", 50)))
        ctk.CTkOptionMenu(row, variable=self.limit_var, values=["20", "50", "100", "200"], width=80,
                          command=lambda v: app.service.db.set_setting("fetch_limit", int(v))).pack(side="left", padx=6)
        self.auto_analyze = ctk.CTkSwitch(box, text="Analizar automáticamente los correos nuevos",
                                          command=lambda: app.service.db.set_setting("auto_analyze", bool(self.auto_analyze.get())))
        self.auto_analyze.pack(anchor="w", padx=12, pady=6)
        if st.get("auto_analyze", True):
            self.auto_analyze.select()
        self.pdf_sw = ctk.CTkSwitch(box, text="Leer el texto de los PDF adjuntos (facturas, boletas) para resumir y detectar "
                                              "gastos", command=lambda: app.service.db.set_setting("read_pdfs", bool(self.pdf_sw.get())))
        self.pdf_sw.pack(anchor="w", padx=12, pady=6)
        if st.get("read_pdfs", True):
            self.pdf_sw.select()
        self.scam_sw = ctk.CTkSwitch(box, text="Marcar posibles estafas (phishing) con ⚠ y explicar por qué",
                                     command=lambda: app.service.db.set_setting("detect_scams", bool(self.scam_sw.get())))
        self.scam_sw.pack(anchor="w", padx=12, pady=6)
        if st.get("detect_scams", True):
            self.scam_sw.select()
        ctk.CTkFrame(box, height=6, fg_color="transparent").pack()

        # ---------------- apariencia
        box = self._section(7, "Apariencia")
        grid = ctk.CTkFrame(box, fg_color="transparent")
        grid.pack(fill="x", padx=12, pady=(0, 6))
        ctk.CTkLabel(grid, text="Tema:", width=130, anchor="w").grid(row=0, column=0, sticky="w", pady=4)
        self.theme_var = ctk.StringVar(value=appearance.theme_label(st.get("theme", "dark")))
        ctk.CTkSegmentedButton(grid, values=list(appearance.THEMES), variable=self.theme_var,
                               command=lambda v: self.set_theme(appearance.THEMES[v])).grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(grid, text="Tamaño de letra:", width=130, anchor="w").grid(row=1, column=0, sticky="w", pady=4)
        self.size_var = ctk.StringVar(value=appearance.size_label(st.get("ui_scale", 1.0)))
        ctk.CTkSegmentedButton(grid, values=list(appearance.SIZES), variable=self.size_var,
                               command=self.set_size).grid(row=1, column=1, sticky="w")
        ctk.CTkLabel(grid, text="Color de acento:", width=130, anchor="w").grid(row=2, column=0, sticky="w", pady=4)
        dots = ctk.CTkFrame(grid, fg_color="transparent")
        dots.grid(row=2, column=1, sticky="w")
        self.accent_buttons = {}
        for name in appearance.ACCENTS:
            b = ctk.CTkButton(dots, text=name, width=86, height=28, fg_color=appearance.ACCENT_STRONG[name],
                              hover_color=appearance.ACCENTS[name][3], text_color="white", border_width=0,
                              command=lambda n=name: self.set_accent(n))
            b.pack(side="left", padx=(0, 6))
            self.accent_buttons[name] = b
        self._mark_accent(appearance.accent_name(st.get("accent_color")))
        ctk.CTkLabel(box, anchor="w", justify="left", wraplength=760, text_color=("gray35", "gray65"), text=(
            "El tema y el tamaño se aplican al instante. El color de acento se ve en gráficos y listas de inmediato; "
            "los botones lo toman por completo al volver a abrir CorreoIA."
        )).pack(fill="x", padx=12, pady=(0, 12))

        # ---------------- seguridad (PIN)
        box = self._section(8, "Seguridad: PIN para abrir CorreoIA")
        ctk.CTkLabel(box, anchor="w", justify="left", wraplength=760, text_color=("gray35", "gray65"), text=(
            "El PIN impide que otra persona abra CorreoIA en tu PC. Tus contraseñas y API key ya se guardan cifradas; "
            "el PIN protege el acceso a la app (no cifra tus correos guardados en el disco)."
        )).pack(fill="x", padx=12)
        self.pin_status = ctk.CTkLabel(box, text="", anchor="w", font=ctk.CTkFont(weight="bold"))
        self.pin_status.pack(fill="x", padx=12, pady=(6, 2))
        self.pin_buttons = ctk.CTkFrame(box, fg_color="transparent")
        self.pin_buttons.pack(fill="x", padx=12, pady=4)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        ctk.CTkLabel(row, text="Bloquear tras").pack(side="left")
        self.lock_var = ctk.StringVar(value=str(st.get("lock_minutes", 0)))
        ctk.CTkOptionMenu(row, variable=self.lock_var, values=["0", "5", "10", "30", "60"], width=80,
                          command=lambda v: app.service.db.set_setting("lock_minutes", int(v))).pack(side="left", padx=6)
        ctk.CTkLabel(row, text="minutos sin uso (0 = nunca)").pack(side="left")
        self.lock_hide_sw = ctk.CTkSwitch(box, text="Bloquear al ocultar CorreoIA en la bandeja",
                                          command=lambda: app.service.db.set_setting("lock_on_hide", bool(self.lock_hide_sw.get())))
        self.lock_hide_sw.pack(anchor="w", padx=12, pady=(4, 12))
        if st.get("lock_on_hide", True):
            self.lock_hide_sw.select()

        # ---------------- Windows / bandeja
        box = self._section(9, "Windows y bandeja del sistema")
        self.autostart_sw = ctk.CTkSwitch(box, text="Iniciar CorreoIA con Windows (oculta en la bandeja)",
                                          command=self.toggle_autostart)
        self.autostart_sw.pack(anchor="w", padx=12, pady=6)
        if not autostart.supported():
            self.autostart_sw.configure(state="disabled", text=self.autostart_sw.cget("text") + "  — solo en Windows")
        self.tray_sw = ctk.CTkSwitch(box, text="Al cerrar la ventana, seguir funcionando en la bandeja",
                                     command=lambda: app.service.db.set_setting("minimize_to_tray", bool(self.tray_sw.get())))
        self.tray_sw.pack(anchor="w", padx=12, pady=6)
        self.notif_sw = ctk.CTkSwitch(box, text="Avisos de Windows para correos importantes y envíos programados",
                                      command=lambda: app.service.db.set_setting("notifications", bool(self.notif_sw.get())))
        self.notif_sw.pack(anchor="w", padx=12, pady=6)
        for sw, key in ((self.tray_sw, "minimize_to_tray"), (self.notif_sw, "notifications")):
            if st.get(key, True):
                sw.select()
        self.tray_info = ctk.CTkLabel(box, text="", anchor="w", justify="left", wraplength=760,
                                      text_color=("gray35", "gray65"))
        self.tray_info.pack(fill="x", padx=12, pady=(0, 12))

        # ---------------- datos
        box = self._section(10, "Datos")
        sec = "Administrador de credenciales de Windows" if app.service.env.uses_keyring else \
            "archivo .master.key (keyring no disponible)"
        ctk.CTkLabel(box, anchor="w", justify="left", wraplength=760, text=(
            f"Carpeta de datos: {data_dir()}\n"
            f"• data.json → cuentas, resúmenes, categorías, tareas, reglas, programados y ajustes\n"
            f"• cuerpos.jsonl → el texto de los correos guardados\n"
            f"• .env → secretos cifrados (contraseñas de aplicación, tokens, API key)\n"
            f"• Clave de cifrado guardada en: {sec}"
        )).pack(fill="x", padx=12)
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(6, 12))
        ctk.CTkButton(row, text="Abrir carpeta", width=120, command=self.open_folder).pack(side="left")
        ctk.CTkButton(row, text="💾 Crear respaldo…", width=150,
                      command=lambda: CreateBackupDialog(self.app)
                      ).pack(side="left", padx=8)
        ctk.CTkButton(row, text="Restaurar respaldo…", width=150, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"),
                      command=lambda: choose_and_restore(self.app)
                      ).pack(side="left")

        ab = ctk.CTkFrame(box, fg_color=("gray88", "gray19"), corner_radius=10)
        ab.pack(fill="x", padx=12, pady=(0, 12))
        self.auto_backup_sw = ctk.CTkSwitch(ab, text="Respaldo automático en una carpeta (ej.: OneDrive, Google Drive o un pendrive)",
                                            command=self._toggle_auto_backup)
        self.auto_backup_sw.pack(anchor="w", padx=10, pady=(10, 4))
        if st.get("auto_backup_enabled"):
            self.auto_backup_sw.select()
        r = ctk.CTkFrame(ab, fg_color="transparent")
        r.pack(fill="x", padx=10, pady=4)
        self.auto_backup_dir = ctk.CTkLabel(r, text="", anchor="w")
        self.auto_backup_dir.pack(side="left")
        ctk.CTkButton(r, text="Elegir carpeta…", width=130, command=self._choose_backup_dir).pack(side="right")
        r = ctk.CTkFrame(ab, fg_color="transparent")
        r.pack(fill="x", padx=10, pady=4)
        ctk.CTkLabel(r, text="Frecuencia:").pack(side="left")
        self.backup_freq = ctk.StringVar(value=(st.get("auto_backup_freq") or "semanal").capitalize())
        ctk.CTkSegmentedButton(r, values=["Diario", "Semanal"], variable=self.backup_freq,
                               command=lambda v: self.app.service.db.set_setting("auto_backup_freq", v.lower())
                               ).pack(side="left", padx=6)
        ctk.CTkLabel(r, text="   Guardar las últimas").pack(side="left")
        self.backup_keep = ctk.StringVar(value=str(st.get("auto_backup_keep") or 5))
        ctk.CTkOptionMenu(r, variable=self.backup_keep, values=["3", "5", "10", "20"], width=70,
                          command=lambda v: self.app.service.db.set_setting("auto_backup_keep", int(v))
                          ).pack(side="left", padx=6)
        ctk.CTkLabel(r, text="copias").pack(side="left")
        ctk.CTkButton(r, text="Respaldar ahora", width=130, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self._backup_now).pack(side="right")
        self.auto_backup_status = ctk.CTkLabel(ab, text="", anchor="w", justify="left", wraplength=740,
                                               text_color=("gray35", "gray65"))
        self.auto_backup_status.pack(fill="x", padx=10, pady=(2, 10))
        self._render_auto_backup()

        # ---------------- versión y actualizaciones
        box = self._section(11, "Acerca de y actualizaciones")
        ctk.CTkLabel(box, text=f"CorreoIA versión {__version__}", anchor="w",
                     font=ctk.CTkFont(weight="bold")).pack(fill="x", padx=12)
        self.update_sw = ctk.CTkSwitch(box, text="Avisarme cuando haya una versión nueva (se revisa al abrir y una vez al día)",
                                       command=lambda: app.service.db.set_setting("check_updates", bool(self.update_sw.get())))
        self.update_sw.pack(anchor="w", padx=12, pady=6)
        if st.get("check_updates", True):
            self.update_sw.select()
        row = ctk.CTkFrame(box, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 4))
        self.update_btn = ctk.CTkButton(row, text="Buscar actualizaciones", width=180, command=self.check_updates)
        self.update_btn.pack(side="left")
        ctk.CTkButton(row, text="Historial de versiones ↗", width=170, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"),
                      command=lambda: webbrowser.open(RELEASES_PAGE)).pack(side="left", padx=8)
        self.update_status = ctk.CTkLabel(box, text="", anchor="w", justify="left", wraplength=760,
                                          text_color=("gray35", "gray65"))
        self.update_status.pack(fill="x", padx=12, pady=(0, 12))

        # ---------------- desinstalar
        box = self._section(12, "Desinstalar")
        ctk.CTkLabel(box, anchor="w", justify="left", wraplength=760, text_color=("gray35", "gray65"), text=(
            "Elimina CorreoIA de este PC: datos, secretos cifrados, inicio con Windows y el programa. "
            "Si instalaste Ollama desde la app, también puedes quitarlo junto con sus modelos."
        )).pack(fill="x", padx=12)
        ctk.CTkButton(box, text="Desinstalar CorreoIA…", width=200, fg_color="#c92a2a", hover_color="#a61e1e",
                      command=lambda: UninstallDialog(self.app)).pack(anchor="w", padx=12, pady=(6, 12))

    def _section(self, row: int, title: str) -> ctk.CTkFrame:
        box = ctk.CTkFrame(self, corner_radius=12)
        box.grid(row=row, column=0, sticky="ew", pady=6)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=12, pady=(10, 6))
        return box

    # ------------------------------------------------------------
    def refresh(self) -> None:
        svc = self.app.service
        for w in self.acc_list.winfo_children():
            w.destroy()
        accs = svc.db.accounts()
        if not accs:
            ctk.CTkLabel(self.acc_list, text="No hay cuentas todavía.", text_color=("gray35", "gray65")).pack(anchor="w")
        for a in accs:
            r = ctk.CTkFrame(self.acc_list, fg_color=("gray86", "gray20"), corner_radius=8)
            r.pack(fill="x", pady=3)
            last = svc.db.sync_state(a["id"]).get("last_sync", "nunca")
            ctk.CTkLabel(r, text=f'{account_label(a)}    (última revisión: {str(last).replace("T", " ")[:16]})',
                         anchor="w").pack(side="left", padx=10, pady=8)
            ctk.CTkButton(r, text="Eliminar", width=80, fg_color="#c92a2a", hover_color="#a61e1e",
                          command=lambda acc=a: self.remove_account(acc)).pack(side="right", padx=6)
            ctk.CTkButton(r, text="Probar", width=70,
                          command=lambda acc=a: self.test_account(acc)).pack(side="right")
            ctk.CTkButton(r, text="✍ Firma" + (" ✓" if sigmod.has_signature(a) else ""), width=80,
                          fg_color="transparent", border_width=1, text_color=("gray10", "gray90"),
                          command=lambda acc=a: SignatureDialog(self.app, acc, on_saved=self.refresh)).pack(
                side="right", padx=(0, 6))
        self._sync_tray_widgets()
        cid = svc.env.get(se.OUTLOOK_CLIENT_ID) or ""
        self.client_id.delete(0, "end")
        self.client_id.insert(0, cid)
        self.ai_box.refresh()
        self._render_rules()
        self._update_box_status()
        self._render_pin()

    def _render_pin(self) -> None:
        from .lock import PinDialog

        for w in self.pin_buttons.winfo_children():
            w.destroy()
        enabled = self.app.pin.enabled
        self.pin_status.configure(text="🔒 PIN activado" if enabled else "PIN desactivado",
                                  text_color="#2f9e44" if enabled else ("gray35", "gray65"))

        def btn(text, mode):
            ctk.CTkButton(self.pin_buttons, text=text, width=10,
                          command=lambda: PinDialog(self.app, mode, on_done=self._pin_changed)).pack(side="left", padx=(0, 8))

        if enabled:
            btn("Cambiar PIN", "change")
            btn("Quitar PIN", "remove")
            ctk.CTkButton(self.pin_buttons, text="Bloquear ahora", width=10, fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"), command=self.app.lock).pack(side="left")
        else:
            btn("Activar PIN", "set")

    def _pin_changed(self) -> None:
        self._render_pin()
        Toast(self.app, "PIN activado." if self.app.pin.enabled else "PIN quitado.", "ok")

    def toggle_box(self, key: str) -> None:
        from tkinter import messagebox

        sw = self.box_switches[key]
        db = self.app.service.db
        if sw.get() and not db.settings.get("box_confirmed"):
            ok = messagebox.askyesno("Acciones en tu bandeja", (
                "Esto hará cambios en tu bandeja real de Gmail/Outlook (etiquetas, leídos o archivados), "
                "no solo en CorreoIA.\n\nNunca se borra ningún correo, y todo se puede deshacer desde Gmail u Outlook "
                "(quitar la etiqueta o mover el correo de vuelta a Recibidos).\n\nSe aplicará a los correos que "
                "se analicen a partir de ahora; para los que ya tienes, usa «Aplicar ahora».\n\n¿Activar?"), parent=self)
            if not ok:
                sw.deselect()
                return
            db.set_setting("box_confirmed", True)
        db.set_setting(key, bool(sw.get()))
        self._update_box_status()

    def _update_box_status(self) -> None:
        svc = self.app.service
        if not svc.box_actions_enabled():
            self.box_status.configure(text="Desactivado: CorreoIA no modifica tu bandeja.")
            self.box_btn.configure(state="disabled")
            return
        n = svc.pending_box_actions()
        self.box_btn.configure(state="normal" if n else "disabled",
                               text=f"Aplicar ahora a {n} correo(s) guardado(s)" if n else "Todo al día")
        self.box_status.configure(text="Se aplica sola a los correos nuevos después de analizarlos.")

    def apply_box_now(self) -> None:
        from tkinter import messagebox

        n = self.app.service.pending_box_actions()
        if not n or not messagebox.askyesno("Aplicar acciones", f"¿Aplicar las acciones a {n} correo(s) en tu bandeja real?",
                                            parent=self):
            return
        self.box_btn.configure(state="disabled", text="Aplicando…")

        def done(res):
            msg = f"Listo: {res['done']} correo(s) actualizados en tu bandeja."
            if res["errors"]:
                msg += f" {len(res['errors'])} con error. Primero: {res['errors'][0]}"
            Toast(self.app, msg, "error" if res["errors"] and not res["done"] else "ok", 9000)
            self._update_box_status()
            self.app.refresh_all()

        run_bg(self, self.app.service.apply_box_actions, done,
               lambda e: (Toast(self.app, str(e), "error", 8000), self._update_box_status()))

    def _render_rules(self) -> None:
        from ..database import CATEGORY_LABELS
        from .common import CAT_COLORS

        for w in self.rules_box.winfo_children():
            w.destroy()
        rules = self.app.service.db.learned_rules()
        if not rules:
            ctk.CTkLabel(self.rules_box, text="Aún no hay reglas: se crean al mover un correo con «Mover a:» en la Bandeja.",
                         text_color=("gray35", "gray65"), anchor="w").pack(fill="x")
            return
        for r in rules[:50]:
            row = ctk.CTkFrame(self.rules_box, fg_color=("gray86", "gray20"), corner_radius=8)
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=r["address"], anchor="w", width=330).pack(side="left", padx=10, pady=6)
            ctk.CTkLabel(row, text=f"→ {CATEGORY_LABELS.get(r['category'])}", text_color=CAT_COLORS.get(r["category"]),
                         font=ctk.CTkFont(weight="bold"), anchor="w", width=170).pack(side="left")
            ctk.CTkLabel(row, text=f"{r.get('count', 1)} corrección(es)", text_color=("gray35", "gray65")).pack(side="left", padx=8)
            ctk.CTkButton(row, text="Olvidar", width=70, fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"),
                          command=lambda a=r["address"]: (self.app.service.db.forget_rule(a), self._render_rules())
                          ).pack(side="right", padx=6)

    def forget_all(self) -> None:
        from tkinter import messagebox

        if messagebox.askyesno("Olvidar lo aprendido", "¿Borrar todas las reglas y ejemplos aprendidos?", parent=self):
            self.app.service.db.forget_all()
            self._render_rules()

    def check_updates(self) -> None:
        self.update_btn.configure(state="disabled", text="Buscando…")

        def result(info, newer, error=None):
            self.update_btn.configure(state="normal", text="Buscar actualizaciones")
            if error:
                self.update_status.configure(text=f"No se pudo comprobar: {error}")
            elif newer:
                self.update_status.configure(text=f"Hay una versión nueva: {info['version']}.")
            else:
                self.update_status.configure(text=f"Tienes la última versión ({__version__}).")

        self.app.check_updates(manual=True, on_result=result)

    def toggle_autostart(self) -> None:
        try:
            if self.autostart_sw.get():
                autostart.enable()
                Toast(self.app, "CorreoIA se iniciará con Windows.", "ok")
            else:
                autostart.disable()
        except Exception as e:  # noqa: BLE001
            Toast(self.app, f"No se pudo cambiar el inicio automático: {e}", "error")
        self._sync_tray_widgets()

    def _sync_tray_widgets(self) -> None:
        if autostart.is_enabled():
            self.autostart_sw.select()
        else:
            self.autostart_sw.deselect()
        if not getattr(self.app, "tray", None) or not self.app.tray.available:
            self.tray_info.configure(text="La bandeja del sistema no está disponible en este equipo: "
                                          "cerrar la ventana cerrará la app.")
        else:
            self.tray_info.configure(text="Con la app en la bandeja: clic en el icono para abrirla, "
                                          "clic derecho → Salir para cerrarla del todo.")

    def add_gmail(self) -> None:
        GmailDialog(self.app)

    def add_outlook(self) -> None:
        if not self.app.service.env.get(se.OUTLOOK_CLIENT_ID):
            Toast(self.app, "Primero guarda el ID de aplicación de Azure (sección de abajo).", "error", 6000)
            return
        OutlookDialog(self.app)

    def remove_account(self, acc: dict) -> None:
        dlg = ctk.CTkInputDialog(title="Eliminar cuenta",
                                 text=f'Escribe ELIMINAR para quitar {acc["email"]} y sus correos guardados:')
        if (dlg.get_input() or "").strip().upper() == "ELIMINAR":
            self.app.service.remove_account(acc["id"])
            self.app.refresh_all()

    def test_account(self, acc: dict) -> None:
        def test():
            self.app.service.provider(acc).test()
        run_bg(self, test, lambda _r: Toast(self.app, f'{acc["email"]}: conexión correcta.', "ok"),
               lambda e: Toast(self.app, f'{acc["email"]}: {e}', "error", 8000))

    def save_client_id(self) -> None:
        value = self.client_id.get().strip()
        if value:
            self.app.service.env.set(se.OUTLOOK_CLIENT_ID, value)
        else:
            self.app.service.env.delete(se.OUTLOOK_CLIENT_ID)
        Toast(self.app, "ID de aplicación guardado.", "ok")

    # ------------------------------------------------------------ respaldo automático
    def _render_auto_backup(self) -> None:
        st = self.app.service.db.settings
        folder = st.get("auto_backup_dir") or ""
        self.auto_backup_dir.configure(text=f"Carpeta: {folder}" if folder else "Carpeta: (sin elegir)")
        res = st.get("last_auto_backup_result") or {}
        if res.get("error"):
            text = f'⚠ Último respaldo falló ({str(res.get("date", ""))[:16].replace("T", " ")}): {res["error"]}'
        elif res.get("path"):
            text = f'Último respaldo: {str(res.get("date", ""))[:16].replace("T", " ")} → {res["path"]}'
        else:
            text = "Aún no se ha hecho ningún respaldo automático."
        text += ("\nLos respaldos automáticos no incluyen contraseñas ni la API key (por seguridad). "
                 "Para mudarte de PC con todo, usa «Crear respaldo…» con contraseña.")
        self.auto_backup_status.configure(text=text)

    def _toggle_auto_backup(self) -> None:
        db = self.app.service.db
        on = bool(self.auto_backup_sw.get())
        if on and not db.settings.get("auto_backup_dir"):
            if not self._choose_backup_dir():
                self.auto_backup_sw.deselect()
                return
        db.set_setting("auto_backup_enabled", on)
        self._render_auto_backup()

    def _choose_backup_dir(self) -> bool:
        from tkinter import filedialog

        folder = filedialog.askdirectory(parent=self, title="Carpeta para los respaldos automáticos")
        if not folder:
            return False
        self.app.service.db.set_setting("auto_backup_dir", folder)
        self._render_auto_backup()
        return True

    def _backup_now(self) -> None:
        if not self.app.service.db.settings.get("auto_backup_dir") and not self._choose_backup_dir():
            return

        def done(res):
            self._render_auto_backup()
            if res["error"]:
                Toast(self.app, f'No se pudo respaldar: {res["error"]}', "error", 8000)
            else:
                Toast(self.app, "Respaldo creado.", "ok")

        run_bg(self, self.app.service.run_auto_backup, done)

    def set_size(self, label: str) -> None:
        value = appearance.SIZES[label]
        self.app.service.db.set_setting("ui_scale", value)
        appearance.apply_scale(value)
        self.app.apply_theme()

    def set_accent(self, name: str) -> None:
        self.app.service.db.set_setting("accent_color", name)
        appearance.apply_accent(name)
        self._mark_accent(name)
        self.app.apply_theme()
        Toast(self.app, f"Color de acento: {name}. Los botones lo toman por completo al volver a abrir CorreoIA.", "ok")

    def _mark_accent(self, name: str) -> None:
        for n, b in self.accent_buttons.items():
            b.configure(border_width=3 if n == name else 0, border_color=("gray10", "white"),
                        text=("✓ " if n == name else "") + n)

    def set_theme(self, value: str) -> None:
        self.app.service.db.set_setting("theme", value)
        ctk.set_appearance_mode(value)
        self.app.apply_theme()

    def open_folder(self) -> None:
        import os
        import subprocess
        import sys

        path = str(data_dir())
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])


class GmailDialog(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Agregar cuenta de Gmail")
        self.geometry("520x380")
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="Cuenta de Gmail", font=ctk.CTkFont(size=18, weight="bold")).pack(anchor="w", padx=20, pady=(16, 4))
        ctk.CTkLabel(self, justify="left", anchor="w", wraplength=480, text_color=("gray35", "gray65"), text=(
            "Necesitas una 'contraseña de aplicación' (16 letras), no tu contraseña normal. "
            "Requiere la verificación en 2 pasos activada.")).pack(fill="x", padx=20)
        ctk.CTkButton(self, text="Crear contraseña de aplicación ↗", fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"),
                      command=lambda: webbrowser.open("https://myaccount.google.com/apppasswords")).pack(anchor="w", padx=20, pady=8)
        self.email = ctk.CTkEntry(self, placeholder_text="tucorreo@gmail.com", width=480)
        self.email.pack(padx=20, pady=4)
        self.name = ctk.CTkEntry(self, placeholder_text="Nombre a mostrar (opcional)", width=480)
        self.name.pack(padx=20, pady=4)
        self.pwd = ctk.CTkEntry(self, placeholder_text="Contraseña de aplicación", show="•", width=480)
        self.pwd.pack(padx=20, pady=4)
        self.status = ctk.CTkLabel(self, text="", wraplength=480)
        self.status.pack(padx=20, pady=4)
        self.btn = ctk.CTkButton(self, text="Conectar", command=self.connect)
        self.btn.pack(pady=8)

    def connect(self) -> None:
        email, pwd = self.email.get().strip(), self.pwd.get().strip()
        if "@" not in email or not pwd:
            self.status.configure(text="Completa correo y contraseña de aplicación.", text_color="#e5484d")
            return
        self.btn.configure(state="disabled", text="Conectando…")

        def ok(acc):
            Toast(self.app, f'Cuenta {acc["email"]} agregada.', "ok")
            self.destroy()
            self.app.refresh_all()
            self.app.sync_now()

        def fail(e):
            self.btn.configure(state="normal", text="Conectar")
            self.status.configure(text=str(e), text_color="#e5484d")

        run_bg(self, lambda: self.app.service.add_gmail(email, pwd, self.name.get()), ok, fail)


class OutlookDialog(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Agregar cuenta de Outlook")
        self.geometry("520x380")
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="Cuenta de Outlook / Hotmail", font=ctk.CTkFont(size=18, weight="bold")).pack(anchor="w", padx=20, pady=(16, 8))
        self.email = ctk.CTkEntry(self, placeholder_text="tucorreo@outlook.com", width=480)
        self.email.pack(padx=20, pady=4)
        self.name = ctk.CTkEntry(self, placeholder_text="Nombre a mostrar (opcional)", width=480)
        self.name.pack(padx=20, pady=4)
        self.btn = ctk.CTkButton(self, text="Iniciar sesión con Microsoft", command=self.start)
        self.btn.pack(pady=10)
        self.code = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=26, weight="bold"))
        self.code.pack()
        self.status = ctk.CTkLabel(self, text="", wraplength=480, justify="left")
        self.status.pack(padx=20, pady=6)

    def start(self) -> None:
        email = self.email.get().strip()
        if "@" not in email:
            self.status.configure(text="Escribe tu correo de Outlook.", text_color="#e5484d")
            return
        self.btn.configure(state="disabled")
        self.status.configure(text="Solicitando código…", text_color=("gray10", "gray90"))

        def got_flow(res):
            prov, flow = res
            self.code.configure(text=flow["user_code"])
            self.clipboard_clear()
            self.clipboard_append(flow["user_code"])
            self.status.configure(text=(
                f"1. Se abrirá {flow['verification_uri']}\n2. Pega el código de arriba (ya está copiado).\n"
                "3. Inicia sesión y acepta los permisos. Esta ventana se cerrará sola."))
            webbrowser.open(flow["verification_uri"])
            run_bg(self, lambda: self.app.service.outlook_finish(prov, flow, self.name.get()), done, fail)

        def done(acc):
            Toast(self.app, f'Cuenta {acc["email"]} agregada.', "ok")
            self.destroy()
            self.app.refresh_all()
            self.app.sync_now()

        def fail(e):
            self.btn.configure(state="normal")
            self.code.configure(text="")
            self.status.configure(text=str(e), text_color="#e5484d")

        run_bg(self, lambda: self.app.service.outlook_begin(email), got_flow, fail)
