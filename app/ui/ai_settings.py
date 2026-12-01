"""Configuración del motor de IA: Claude (API), Ollama (local) o solo reglas."""
from __future__ import annotations

import webbrowser
from tkinter import messagebox

import customtkinter as ctk

from .. import ollama_manager as om
from .. import pricing
from .. import secure_env as se
from ..ai import Analyzer
from .common import Toast, run_bg

PROVIDERS = {"Claude (API de pago)": "claude", "Ollama (local, gratis)": "ollama", "Solo reglas (sin IA)": "rules"}
MUTED = ("gray35", "gray65")


def _model_label(model: str) -> str:
    pin, pout = pricing.price(model)
    return f"{pricing.MODEL_NAMES[model]} — ${pin:g} / ${pout:g} por millón de tokens"


class AISettings(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app

        ctk.CTkLabel(self, text="Motor para resumir y categorizar:").pack(anchor="w", padx=12)
        self.provider_var = ctk.StringVar()
        ctk.CTkSegmentedButton(self, values=list(PROVIDERS), variable=self.provider_var,
                               command=self.set_provider).pack(anchor="w", padx=12, pady=6)

        # ================= Claude
        self.claude = ctk.CTkFrame(self, fg_color=("gray86", "gray20"), corner_radius=8)
        ctk.CTkLabel(self.claude, justify="left", anchor="w", wraplength=740, text=(
            "La mejor calidad. Se paga por uso (tokens). Con Claude Haiku cuesta muy poco. "
            "Puedes ver el consumo y poner un límite mensual en la sección 'Uso de IA'.\n"
            "🔒 Privacidad: Anthropic no usa por defecto los datos enviados por la API para entrenar sus modelos."
        )).pack(fill="x", padx=12, pady=(10, 6))
        row = ctk.CTkFrame(self.claude, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=4)
        self.api_key = ctk.CTkEntry(row, placeholder_text="sk-ant-…", show="•", width=340)
        self.api_key.pack(side="left")
        ctk.CTkButton(row, text="Guardar y probar", width=130, command=self.save_api_key).pack(side="left", padx=8)
        ctk.CTkButton(row, text="Quitar", width=70, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.remove_api_key).pack(side="left")
        ctk.CTkButton(row, text="Crear API key ↗", width=120, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"),
                      command=lambda: webbrowser.open("https://platform.claude.com/settings/keys")).pack(side="left", padx=8)
        self.ai_status = ctk.CTkLabel(self.claude, text="", anchor="w")
        self.ai_status.pack(fill="x", padx=12)
        row = ctk.CTkFrame(self.claude, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(4, 12))
        ctk.CTkLabel(row, text="Modelo:").pack(side="left")
        self.model_labels = {_model_label(m): m for m in pricing.MODEL_NAMES}
        self.model_var = ctk.StringVar()
        ctk.CTkOptionMenu(row, variable=self.model_var, values=list(self.model_labels), width=470,
                          command=self.set_model).pack(side="left", padx=6)

        # ================= Ollama
        self.ollama = ctk.CTkFrame(self, fg_color=("gray86", "gray20"), corner_radius=8)
        ram = om.total_ram_gb()
        ctk.CTkLabel(self.ollama, justify="left", anchor="w", wraplength=740, text=(
            "Gratis y privado: el modelo de IA corre en tu PC y los correos nunca salen de tu equipo. "
            "Es más lento y algo menos preciso que Claude, y necesita espacio en disco (2–5 GB por modelo) "
            "y memoria RAM." + (f"\nTu PC tiene {ram:.0f} GB de RAM → modelo sugerido: {om.suggested_model()}." if ram else "")
        )).pack(fill="x", padx=12, pady=(10, 6))
        self.ollama_status = ctk.CTkLabel(self.ollama, text="Comprobando…", anchor="w", font=ctk.CTkFont(weight="bold"))
        self.ollama_status.pack(fill="x", padx=12)
        self.ollama_actions = ctk.CTkFrame(self.ollama, fg_color="transparent")
        self.ollama_actions.pack(fill="x", padx=12, pady=6)

        self.model_box = ctk.CTkFrame(self.ollama, fg_color="transparent")
        self.model_box.pack(fill="x", padx=12, pady=(0, 4))
        ctk.CTkLabel(self.model_box, text="Modelo local:").pack(side="left")
        self.local_model = ctk.CTkComboBox(self.model_box, width=220, values=[m[0] for m in om.RECOMMENDED_MODELS],
                                           command=self.set_local_model)
        self.local_model.pack(side="left", padx=6)
        self.pull_btn = ctk.CTkButton(self.model_box, text="Descargar modelo", width=130, command=self.pull_model)
        self.pull_btn.pack(side="left")
        ctk.CTkButton(self.model_box, text="Probar", width=70, command=self.test_ollama).pack(side="left", padx=6)
        ctk.CTkButton(self.model_box, text="Borrar modelo", width=110, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.delete_model).pack(side="left")
        self.models_info = ctk.CTkLabel(self.ollama, text="", anchor="w", justify="left", text_color=MUTED, wraplength=740)
        self.models_info.pack(fill="x", padx=12)
        self.progress = ctk.CTkProgressBar(self.ollama)
        self.progress_text = ctk.CTkLabel(self.ollama, text="", anchor="w", text_color=MUTED)
        ctk.CTkLabel(self.ollama, text="", height=4).pack()

        # ================= Reglas
        self.rules = ctk.CTkFrame(self, fg_color=("gray86", "gray20"), corner_radius=8)
        ctk.CTkLabel(self.rules, justify="left", anchor="w", wraplength=740, text=(
            "Sin IA: clasifica por palabras clave (factura, urgente, oferta…) y el resumen son las primeras frases "
            "del correo. Gratis e instantáneo, pero bastante menos preciso.")).pack(fill="x", padx=12, pady=10)

        self._busy = False

    # ------------------------------------------------------------ estado
    def refresh(self) -> None:
        svc = self.app.service
        st = svc.db.settings
        provider = svc.ai_provider()
        self.provider_var.set(next(k for k, v in PROVIDERS.items() if v == provider))
        model = st.get("ai_model") or pricing.DEFAULT_MODEL
        self.model_var.set(_model_label(model) if model in pricing.MODEL_NAMES else next(iter(self.model_labels)))
        has_key = svc.env.has(se.ANTHROPIC_KEY)
        self.ai_status.configure(text="✔ API key configurada (guardada cifrada)" if has_key
                                 else "Sin API key: pégala arriba para usar Claude.",
                                 text_color="#2f9e44" if has_key else MUTED)
        self.local_model.set(st.get("ollama_model") or om.suggested_model())
        self._show_panel(provider)
        if provider == "ollama":
            self.refresh_ollama()

    def _show_panel(self, provider: str) -> None:
        for frame in (self.claude, self.ollama, self.rules):
            frame.pack_forget()
        {"claude": self.claude, "ollama": self.ollama, "rules": self.rules}[provider].pack(fill="x", padx=12, pady=(0, 12))

    def set_provider(self, label: str) -> None:
        provider = PROVIDERS[label]
        if provider == "claude" and not self.app.service.env.has(se.ANTHROPIC_KEY):
            Toast(self.app, "Pega tu API key de Anthropic para activar Claude.", "info")
        self.app.service.db.set_setting("ai_provider", provider)
        self._show_panel(provider)
        if provider == "ollama":
            self.refresh_ollama()

    def set_model(self, label: str) -> None:
        model = self.model_labels[label]
        self.app.service.db.set_setting("ai_model", model)
        if model != "claude-haiku-5-5":
            Toast(self.app, "Ojo: este modelo cuesta bastante más que Haiku. Revisa el simulador en 'Uso de IA'.", "info", 6000)

    # ------------------------------------------------------------ Claude
    def save_api_key(self) -> None:
        key = self.api_key.get().strip()
        if not key:
            return
        self.ai_status.configure(text="Probando la clave (una petición mínima)…", text_color=MUTED)
        svc = self.app.service
        model = svc.db.settings.get("ai_model") or pricing.DEFAULT_MODEL

        def ok(_r):
            svc.env.set(se.ANTHROPIC_KEY, key)
            svc.db.set_setting("ai_provider", "claude")
            self.api_key.delete(0, "end")
            self.refresh()
            Toast(self.app, "API key guardada (cifrada). Claude está activo.", "ok")

        def fail(e):
            self.ai_status.configure(text=f"✖ {e}", text_color="#e5484d")

        run_bg(self, lambda: Analyzer("claude", api_key=key, model=model, on_usage=svc.db.add_ai_usage).test(), ok, fail)

    def remove_api_key(self) -> None:
        self.app.service.env.delete(se.ANTHROPIC_KEY)
        if self.app.service.db.settings.get("ai_provider") == "claude":
            self.app.service.db.set_setting("ai_provider", "rules")
        self.refresh()

    # ------------------------------------------------------------ Ollama
    def _client(self) -> om.OllamaClient:
        return om.OllamaClient(self.app.service.db.settings.get("ollama_url"))

    def refresh_ollama(self) -> None:
        run_bg(self, lambda: self._client().status(), self._render_ollama,
               lambda e: self.ollama_status.configure(text=f"Error: {e}"))

    def _render_ollama(self, s: dict) -> None:
        for w in self.ollama_actions.winfo_children():
            w.destroy()

        def btn(text, cmd, primary=True):
            kw = {} if primary else {"fg_color": "transparent", "border_width": 1, "text_color": ("gray10", "gray90")}
            ctk.CTkButton(self.ollama_actions, text=text, command=cmd, width=10, **kw).pack(side="left", padx=(0, 8))

        if s["running"]:
            self.ollama_status.configure(text=f'✔ Ollama en ejecución (versión {s["version"]})', text_color="#2f9e44")
            # after=: si no, al volver a mostrarse quedaría al final, debajo de la lista de modelos
            self.model_box.pack(fill="x", padx=12, pady=(0, 4), after=self.ollama_actions)
        elif s["installed"]:
            self.ollama_status.configure(text="● Ollama está instalado pero no se está ejecutando", text_color="#f5a524")
            btn("Iniciar Ollama", self.start_ollama)
            self.model_box.pack_forget()
        else:
            self.ollama_status.configure(text="○ Ollama no está instalado (opcional)", text_color=MUTED)
            btn("Instalar Ollama…", lambda: OllamaInstallDialog(self.app, on_finish=self.refresh_ollama))
            btn("Página oficial ↗", lambda: webbrowser.open(om.DOWNLOAD_PAGE), primary=False)
            self.model_box.pack_forget()
        btn("Actualizar estado", self.refresh_ollama, primary=False)

        names = [m["name"] for m in s["models"]]
        if s["running"]:
            values = names + [m[0] for m in om.RECOMMENDED_MODELS if m[0] not in names]
            self.local_model.configure(values=values)
            current = self.local_model.get()
            downloaded = current in names or f"{current}:latest" in names
            self.pull_btn.configure(state="disabled" if downloaded else "normal",
                                    text="✔ Descargado" if downloaded else "Descargar modelo")
            rec = "\n".join(f"• {n} ({size}, recomienda {ram} GB RAM): {d}" for n, size, ram, d in om.RECOMMENDED_MODELS)
            have = ", ".join(f'{m["name"]} ({m["size_gb"]:.1f} GB)' for m in s["models"]) or "ninguno"
            self.models_info.configure(text=f"Modelos descargados: {have}\nSugeridos:\n{rec}\n"
                                            "También puedes escribir el nombre de cualquier modelo de ollama.com/library.")
        else:
            self.models_info.configure(text="")

    def start_ollama(self) -> None:
        self.ollama_status.configure(text="Iniciando Ollama…")
        run_bg(self, lambda: self._client().start(), lambda _r: self.refresh_ollama(),
               lambda e: Toast(self.app, str(e), "error", 7000))

    def set_local_model(self, value: str) -> None:
        value = value.strip()
        if value:
            self.app.service.db.set_setting("ollama_model", value)
            self.refresh_ollama()

    def _show_progress(self, text: str, frac) -> None:
        self.progress_text.configure(text=text)
        if frac is None:
            if self.progress.cget("mode") != "indeterminate":
                self.progress.configure(mode="indeterminate")
                self.progress.start()
        else:
            if self.progress.cget("mode") != "determinate":
                self.progress.stop()
                self.progress.configure(mode="determinate")
            self.progress.set(frac)

    def pull_model(self) -> None:
        model = self.local_model.get().strip()
        if not model or self._busy:
            return
        size = next((m[1] for m in om.RECOMMENDED_MODELS if m[0] == model), "varios GB")
        if not messagebox.askyesno("Descargar modelo",
                                   f"Se descargará el modelo '{model}' ({size}) desde los servidores de Ollama.\n\n"
                                   "Puede tardar varios minutos. ¿Continuar?", parent=self):
            return
        self._busy = True
        self.app.service.db.set_setting("ollama_model", model)
        self.progress.pack(fill="x", padx=12, pady=(6, 0))
        self.progress_text.pack(fill="x", padx=12)
        self.pull_btn.configure(state="disabled", text="Descargando…")

        def progress(text, frac):
            label = f"{text}  {frac * 100:.0f} %" if frac is not None else text
            self.after(0, lambda: self._show_progress(label, frac))

        def done(_r):
            self._busy = False
            self.progress.stop()
            self.progress.pack_forget()
            self.progress_text.pack_forget()
            Toast(self.app, f"Modelo {model} listo.", "ok")
            self.refresh_ollama()

        def fail(e):
            self._busy = False
            self.progress.stop()
            self.progress.pack_forget()
            self.progress_text.pack_forget()
            Toast(self.app, str(e), "error", 8000)
            self.refresh_ollama()

        run_bg(self, lambda: self._client().pull(model, progress), done, fail)

    def delete_model(self) -> None:
        model = self.local_model.get().strip()
        if model and messagebox.askyesno("Borrar modelo", f"¿Borrar el modelo '{model}' del disco?", parent=self):
            run_bg(self, lambda: self._client().delete(model), lambda _r: self.refresh_ollama(),
                   lambda e: Toast(self.app, str(e), "error"))

    def test_ollama(self) -> None:
        st = self.app.service.db.settings
        Toast(self.app, "Probando el modelo local… (la primera vez puede tardar en cargar)", "info")
        an = Analyzer("ollama", ollama_url=st.get("ollama_url"), ollama_model=self.local_model.get().strip())
        run_bg(self, an.test, lambda _r: Toast(self.app, "El modelo local responde correctamente.", "ok"),
               lambda e: Toast(self.app, str(e), "error", 8000))


class OllamaInstallDialog(ctk.CTkToplevel):
    """El usuario decide si instala Ollama. Se explica qué se instala y cómo se verifica."""

    def __init__(self, app, on_finish=None):
        super().__init__(app)
        self.app = app
        self.on_finish = on_finish
        self.title("Instalar Ollama (opcional)")
        self.geometry("640x600")
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="¿Instalar Ollama?", font=ctk.CTkFont(size=20, weight="bold")).pack(anchor="w", padx=20, pady=(16, 6))
        ram = om.total_ram_gb()
        info = (
            "Ollama es un programa gratuito y de código abierto que ejecuta modelos de IA en tu propio PC.\n\n"
            "Qué se instalará\n"
            "  • El instalador oficial de Ollama (descargado de ollama.com por HTTPS).\n"
            "  • Después, un modelo de IA que eliges tú (2–5 GB).\n\n"
            "Requisitos\n"
            "  • Windows 10/11 · 8 GB de RAM mínimo, 16 GB recomendado"
            + (f" (tu PC: {ram:.0f} GB)" if ram else "") + "\n"
            "  • 5–10 GB libres en disco · Tarjeta gráfica opcional (acelera mucho)\n\n"
            "Seguridad\n"
            "  • Antes de ejecutar el instalador se verifica su firma digital de Windows; si no es válida, se borra y no se ejecuta.\n"
            "  • Verás el asistente de instalación oficial: tú controlas cada paso.\n"
            "  • Ollama solo escucha en tu PC (127.0.0.1); no queda abierto a Internet.\n"
            "  • Se desinstala como cualquier programa: Configuración de Windows → Aplicaciones → Ollama.\n\n"
            "Privacidad\n"
            "  • Con Ollama, el contenido de tus correos no sale de tu equipo."
        )
        box = ctk.CTkTextbox(self, wrap="word", height=330)
        box.insert("1.0", info)
        box.configure(state="disabled")
        box.pack(fill="both", expand=True, padx=20)
        self.agree = ctk.CTkCheckBox(self, text="Entiendo lo anterior y quiero instalar Ollama", command=self._toggle)
        self.agree.pack(anchor="w", padx=20, pady=10)
        self.progress = ctk.CTkProgressBar(self)
        self.progress.set(0)
        self.status = ctk.CTkLabel(self, text="", anchor="w", wraplength=600, justify="left")
        self.status.pack(fill="x", padx=20)
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=12)
        ctk.CTkButton(btns, text="Cancelar", fg_color="transparent", border_width=1, text_color=("gray10", "gray90"),
                      width=90, command=self.destroy).pack(side="left")
        ctk.CTkButton(btns, text="Instalar manualmente (abrir ollama.com)", fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"),
                      command=lambda: webbrowser.open(om.DOWNLOAD_PAGE)).pack(side="left", padx=8)
        self.install_btn = ctk.CTkButton(btns, text="Descargar e instalar", state="disabled", command=self.install)
        self.install_btn.pack(side="right")

    def _toggle(self) -> None:
        self.install_btn.configure(state="normal" if self.agree.get() else "disabled")

    def _set(self, text: str, frac=None) -> None:
        self.status.configure(text=text)
        if frac is not None:
            self.progress.set(frac)

    def install(self) -> None:
        self.install_btn.configure(state="disabled", text="Instalando…")
        self.agree.configure(state="disabled")
        self.progress.pack(fill="x", padx=20, before=self.status)

        def step(text, frac=None):
            self.after(0, lambda: self._set(text, frac))

        def work():
            path = om.download_installer(step)
            step("Verificando la firma digital del instalador…", 1.0)
            valid, signer = om.verify_signature(path)
            if not valid:
                path.unlink(missing_ok=True)
                raise om.OllamaError("La firma digital del instalador NO es válida. Se borró y no se ejecutó.")
            return path, signer

        def verified(res):
            path, signer = res
            if "ollama" not in signer.lower():
                if not messagebox.askyesno("Firmante inesperado",
                                           f"El instalador tiene una firma válida, pero el firmante es:\n\n{signer}\n\n"
                                           "¿Quieres ejecutarlo de todas formas?", parent=self):
                    path.unlink(missing_ok=True)
                    self._set("Instalación cancelada.")
                    return
            self._set(f"Firma válida ✔ ({signer[:80]})\nSe abrió el instalador oficial: sigue sus pasos…")
            run_bg(self, lambda: (om.run_installer(path), om.OllamaClient().start(wait=30)), installed, installed_fail)

        def installed(_r):
            Toast(self.app, "Ollama instalado y en ejecución. Ahora descarga un modelo.", "ok", 7000)
            self.app.service.db.set_setting("ai_provider", "ollama")
            if self.on_finish:
                self.on_finish()
            self.destroy()

        def installed_fail(e):
            self._set(f"El instalador terminó, pero Ollama no responde aún: {e}\n"
                      "Si cancelaste la instalación, puedes intentarlo de nuevo.")
            self.install_btn.configure(state="normal", text="Reintentar")
            if self.on_finish:
                self.on_finish()

        def fail(e):
            self._set(f"✖ {e}")
            self.install_btn.configure(state="normal", text="Reintentar")
            self.agree.configure(state="normal")

        run_bg(self, work, verified, fail)
