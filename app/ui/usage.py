"""Uso de IA: tokens, costos, presupuesto mensual y simulador."""
from __future__ import annotations

from datetime import date

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from .. import pricing
from .common import Toast, make_tree, run_bg, unchanged
from .dashboard import StatCard

DEFAULT_IN_PER_EMAIL = 1500
DEFAULT_OUT_PER_EMAIL = pricing.OUTPUT_TOKENS_PER_EMAIL


class UsageView(ctk.CTkScrollableFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="c")

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(head, text="Uso de IA", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        self.engine = ctk.CTkLabel(head, text="", text_color=("gray35", "gray65"))
        self.engine.pack(side="right")

        # ---------- alerta
        self.alert = ctk.CTkLabel(self, text="", corner_radius=8, anchor="w", justify="left", wraplength=900,
                                  text_color="white")
        self.alert.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(0, 8))

        # ---------- tarjetas
        self.cards = {
            "tok_today": StatCard(self, "Tokens de la API hoy", "#4c6ef5"),
            "cost_today": StatCard(self, "Costo hoy (estimado)", "#20c997"),
            "cost_month": StatCard(self, "Costo este mes", "#f5a524"),
            "projection": StatCard(self, "Proyección del mes", "#7048e8"),
        }
        for i, c in enumerate(self.cards.values()):
            c.grid(row=2, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))

        # ---------- presupuesto
        box = ctk.CTkFrame(self, corner_radius=12)
        box.grid(row=3, column=0, columnspan=4, sticky="ew", pady=10)
        box.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(box, text="Presupuesto mensual de la API", font=ctk.CTkFont(size=15, weight="bold")).grid(
            row=0, column=0, columnspan=3, sticky="w", padx=12, pady=(10, 4))
        self.bar = ctk.CTkProgressBar(box, height=16)
        self.bar.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12)
        self.bar_text = ctk.CTkLabel(box, text="", width=220, anchor="e")
        self.bar_text.grid(row=1, column=2, padx=12)

        row = ctk.CTkFrame(box, fg_color="transparent")
        row.grid(row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=(10, 4))
        ctk.CTkLabel(row, text="Límite mensual (USD):").pack(side="left")
        self.budget = ctk.CTkEntry(row, width=80)
        self.budget.pack(side="left", padx=(6, 16))
        ctk.CTkLabel(row, text="Al llegar al límite:").pack(side="left")
        self.action_var = ctk.StringVar()
        self.action_map = {"Pausar la IA de pago": "stop", "Solo avisar": "warn"}
        ctk.CTkSegmentedButton(row, values=list(self.action_map), variable=self.action_var).pack(side="left", padx=6)
        row2 = ctk.CTkFrame(box, fg_color="transparent")
        row2.grid(row=3, column=0, columnspan=3, sticky="ew", padx=12, pady=(4, 12))
        ctk.CTkLabel(row2, text="Pedir confirmación si un análisis manual cuesta más de (USD):").pack(side="left")
        self.confirm = ctk.CTkEntry(row2, width=80)
        self.confirm.pack(side="left", padx=6)
        ctk.CTkButton(row2, text="Guardar", width=90, command=self.save_budget).pack(side="right")

        # ---------- pendientes
        self.pending = ctk.CTkLabel(self, text="", anchor="w", justify="left")
        self.pending.grid(row=4, column=0, columnspan=4, sticky="ew", pady=(0, 6))

        # ---------- gráfico
        chart = ctk.CTkFrame(self, corner_radius=12)
        chart.grid(row=5, column=0, columnspan=4, sticky="ew")
        self.fig = Figure(figsize=(9, 2.6), dpi=100)
        self.ax = self.fig.add_subplot(1, 1, 1)
        self.canvas = FigureCanvasTkAgg(self.fig, master=chart)
        self.canvas.get_tk_widget().configure(height=240)
        self.canvas.get_tk_widget().pack(fill="x", padx=8, pady=8)

        # ---------- por modelo
        ctk.CTkLabel(self, text="Detalle de este mes por modelo", font=ctk.CTkFont(size=15, weight="bold")).grid(
            row=6, column=0, columnspan=4, sticky="w", pady=(12, 6))
        self.table = make_tree(self, {
            "model": ("Modelo", 230), "calls": ("Peticiones", 90), "emails": ("Correos", 80),
            "in": ("Tokens entrada", 120), "out": ("Tokens salida", 120), "cost": ("Costo", 100),
        })
        self.table.configure(height=4)
        self.table.container.grid(row=7, column=0, columnspan=4, sticky="ew")

        # ---------- simulador
        sim = ctk.CTkFrame(self, corner_radius=12)
        sim.grid(row=8, column=0, columnspan=4, sticky="ew", pady=12)
        ctk.CTkLabel(sim, text="Simulador de costo mensual", font=ctk.CTkFont(size=15, weight="bold")).pack(
            anchor="w", padx=12, pady=(10, 2))
        self.sim_info = ctk.CTkLabel(sim, text="", anchor="w", justify="left", text_color=("gray35", "gray65"),
                                     wraplength=900)
        self.sim_info.pack(fill="x", padx=12)
        row = ctk.CTkFrame(sim, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=6)
        ctk.CTkLabel(row, text="Correos que recibo al día:").pack(side="left")
        self.per_day = ctk.CTkEntry(row, width=80)
        self.per_day.pack(side="left", padx=6)
        ctk.CTkButton(row, text="Calcular", width=90, command=self.simulate).pack(side="left")
        self.sim_rows = ctk.CTkFrame(sim, fg_color="transparent")
        self.sim_rows.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkLabel(self, anchor="w", justify="left", wraplength=900, text_color=("gray35", "gray65"), text=(
            "Los costos son estimaciones a partir de los tokens que informa la API y de los precios públicos "
            "(archivo app/pricing.py). La factura real y los límites de gasto oficiales están en "
            "platform.claude.com → Billing. Ollama (local) no tiene costo: solo usa tu PC."
        )).grid(row=9, column=0, columnspan=4, sticky="ew", pady=(0, 10))

    # ------------------------------------------------------------
    def refresh(self) -> None:
        svc = self.app.service
        if unchanged(self, svc.analyzer().label):
            return
        st = svc.db.settings
        u = svc.db.ai_usage_summary(30)
        b = svc.budget_state()
        an = svc.analyzer()
        self.engine.configure(text=f"Motor actual: {an.label}")

        api_today = [r for m, r in u["today"]["by_model"].items() if not m.startswith("ollama:")]
        self.cards["tok_today"].set(pricing.fmt_tokens(sum(r["in"] + r["out"] for r in api_today)))
        self.cards["cost_today"].set(pricing.fmt_usd(u["today"]["cost"]))
        self.cards["cost_month"].set(pricing.fmt_usd(u["month"]["cost"]))
        self.cards["projection"].set(pricing.fmt_usd(u["projection_month"]))

        # barra de presupuesto
        pct = b["pct"]
        color = "#2f9e44" if pct < 80 else "#f5a524" if pct < 100 else "#e5484d"
        self.bar.configure(progress_color=color)
        self.bar.set(min(pct / 100, 1.0) if b["budget"] > 0 else 0)
        self.bar_text.configure(text=f'{pricing.fmt_usd(b["spent"])} de {pricing.fmt_usd(b["budget"])} ({pct:.0f} %)'
                                if b["budget"] > 0 else "Sin límite configurado")
        self.budget.delete(0, "end")
        self.budget.insert(0, f'{float(st.get("monthly_budget_usd") or 0):g}')
        self.confirm.delete(0, "end")
        self.confirm.insert(0, f'{float(st.get("confirm_over_usd") or 0):g}')
        self.action_var.set(next(k for k, v in self.action_map.items() if v == st.get("budget_action", "stop")))

        # alerta
        msg, bg = "", None
        if b["budget"] <= 0 and an.provider == "claude":
            msg, bg = "⚠ No has puesto un límite mensual: el gasto de la API no tiene tope dentro de la app.", "#c92a2a"
        elif b["exceeded"] and b["blocked"]:
            msg, bg = ("⛔ Presupuesto del mes agotado: la IA de pago está en pausa y se usan reglas básicas "
                       "hasta el día 1. Sube el límite si quieres continuar."), "#c92a2a"
        elif b["exceeded"]:
            msg, bg = "⚠ Superaste el presupuesto del mes. Elegiste 'Solo avisar', así que la API sigue en uso.", "#c92a2a"
        elif pct >= 80:
            msg, bg = f"⚠ Llevas el {pct:.0f} % del presupuesto mensual.", "#e8590c"
        elif u["projection_month"] > b["budget"] > 0:
            msg, bg = (f'⚠ A este ritmo gastarás ~{pricing.fmt_usd(u["projection_month"])} este mes, '
                       f'más que tu límite de {pricing.fmt_usd(b["budget"])}.'), "#e8590c"
        if msg:
            self.alert.configure(text="  " + msg, fg_color=bg, height=36)
            self.alert.grid()
        else:
            self.alert.grid_remove()

        # pendientes
        est = svc.estimate_pending()
        if est["count"]:
            cost = f' ≈ {pricing.fmt_usd(est["cost"])}' if est["provider"] == "claude" else " (sin costo)"
            self.pending.configure(text=(f'Pendientes de analizar: {est["count"]} correos → ≈ '
                                         f'{pricing.fmt_tokens(est["tokens_in"] + est["tokens_out"])} tokens{cost}'))
        else:
            self.pending.configure(text="No hay correos pendientes de analizar.")

        self._draw_chart(u["series"])

        self.table.delete(*self.table.get_children())
        for model, r in sorted(u["month"]["by_model"].items(), key=lambda kv: -kv[1]["cost"]):
            name = (f'{model.split(":", 1)[1]} (local, gratis)' if model.startswith("ollama:")
                    else pricing.MODEL_NAMES.get(model, model))
            self.table.insert("", "end", values=(name, r["calls"], r["emails"], pricing.fmt_tokens(r["in"]),
                                                 pricing.fmt_tokens(r["out"]), pricing.fmt_usd(r["cost"])))

        if not self.per_day.get().strip():
            per_day = svc.db.stats(14)["per_day"]
            avg = round(sum(per_day.values()) / max(len(per_day), 1)) or 50
            self.per_day.insert(0, str(avg))
        self.simulate()

    def _draw_chart(self, series: dict) -> None:
        dark = ctk.get_appearance_mode() == "Dark"
        bg = "#2b2b2b" if dark else "#dbdbdb"
        fg = "#e6e6e9" if dark else "#1b1b1f"
        grid = "#444444" if dark else "#bbbbbb"
        self.fig.patch.set_facecolor(bg)
        ax = self.ax
        ax.clear()
        days = list(series)
        ax.bar([date.fromisoformat(d).strftime("%d/%m") for d in days], list(series.values()), color="#20c997", width=0.6)
        ax.set_title("Costo por día (últimos 30 días, USD)", color=fg, fontsize=11)
        ax.tick_params(colors=fg, labelsize=7)
        ax.tick_params(axis="x", rotation=60)
        ax.set_facecolor(bg)
        ax.grid(axis="y", color=grid, linewidth=0.5)
        ax.set_axisbelow(True)
        for side, spine in ax.spines.items():
            spine.set_visible(side in ("left", "bottom"))
            spine.set_color(grid)
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def simulate(self) -> None:
        svc = self.app.service
        u = svc.db.ai_usage_summary(1)
        try:
            n = max(0, int(float(self.per_day.get().strip() or 0)))
        except ValueError:
            Toast(self.app, "Escribe un número de correos.", "error")
            return
        real = u["avg_in_per_email"] is not None
        tin = u["avg_in_per_email"] or DEFAULT_IN_PER_EMAIL
        tout = u["avg_out_per_email"] or DEFAULT_OUT_PER_EMAIL
        self.sim_info.configure(text=(
            f"Basado en {'tu uso real' if real else 'valores típicos'}: ~{tin:.0f} tokens de entrada y "
            f"~{tout:.0f} de salida por correo."))
        for w in self.sim_rows.winfo_children():
            w.destroy()
        budget = svc.budget_state()["budget"]
        current = svc.db.settings.get("ai_model") or pricing.DEFAULT_MODEL
        for model in pricing.MODEL_NAMES:
            month = pricing.cost(model, int(tin * n * 30), int(tout * n * 30))
            row = ctk.CTkFrame(self.sim_rows, fg_color=("gray86", "gray20") if model == current else "transparent",
                               corner_radius=6)
            row.pack(fill="x", pady=1)
            mark = "  ← modelo elegido" if model == current else ""
            ctk.CTkLabel(row, text=pricing.MODEL_NAMES[model] + mark, width=380, anchor="w").pack(side="left", padx=8, pady=4)
            ctk.CTkLabel(row, text=f"{pricing.fmt_usd(month / 30)} / día", width=120, anchor="e").pack(side="left")
            warn = budget > 0 and month > budget
            ctk.CTkLabel(row, text=f"{pricing.fmt_usd(month)} / mes" + ("  ⚠ supera tu límite" if warn else ""),
                         anchor="w", text_color="#e5484d" if warn else ("gray10", "gray90")).pack(side="left", padx=16)
        row = ctk.CTkFrame(self.sim_rows, fg_color="transparent")
        row.pack(fill="x", pady=1)
        ctk.CTkLabel(row, text="Ollama (local) / Reglas", width=380, anchor="w").pack(side="left", padx=8, pady=4)
        ctk.CTkLabel(row, text="$0.00 / día", width=120, anchor="e").pack(side="left")
        ctk.CTkLabel(row, text="$0.00 / mes  (usa la CPU/RAM de tu PC)", anchor="w").pack(side="left", padx=16)

    def save_budget(self) -> None:
        try:
            budget = max(0.0, float(self.budget.get().replace(",", ".") or 0))
            confirm = max(0.0, float(self.confirm.get().replace(",", ".") or 0))
        except ValueError:
            Toast(self.app, "Escribe montos válidos, por ejemplo 1.50", "error")
            return
        db = self.app.service.db
        db.set_setting("monthly_budget_usd", budget)
        db.set_setting("confirm_over_usd", confirm)
        db.set_setting("budget_action", self.action_map[self.action_var.get()])
        db.set_setting("budget_warned", "")  # volver a avisar con el nuevo límite
        Toast(self.app, "Presupuesto guardado.", "ok")
        self.refresh()
        run_bg(self, self.app.service.check_budget_warnings)
