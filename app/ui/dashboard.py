"""Panel con estadísticas y gráficos: cuánto correo llega, cuándo, de quién y cuánto tardas en responder."""
from __future__ import annotations

from datetime import date

import customtkinter as ctk
import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from .. import stats as statmod
from ..database import CATEGORY_LABELS
from .common import CAT_COLORS, account_label, fmt_date, unchanged

MUTED = ("gray35", "gray65")


class StatCard(ctk.CTkFrame):
    def __init__(self, master, title: str, color: str):
        super().__init__(master, corner_radius=12, height=90)
        ctk.CTkFrame(self, width=6, height=40, fg_color=color, corner_radius=3).pack(side="left", fill="y", padx=(10, 0), pady=12)
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(side="left", fill="both", expand=True, padx=12, pady=10)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=12), text_color=MUTED).pack(anchor="w")
        self.value = ctk.CTkLabel(box, text="0", font=ctk.CTkFont(size=26, weight="bold"))
        self.value.pack(anchor="w")
        self.sub = ctk.CTkLabel(box, text="", font=ctk.CTkFont(size=11), text_color=MUTED)
        self.sub.pack(anchor="w")

    def set(self, v, sub: str = "") -> None:
        self.value.configure(text=str(v))
        self.sub.configure(text=sub)


class DashboardView(ctk.CTkScrollableFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure((0, 1, 2, 3, 4), weight=1, uniform="c")

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=5, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(head, text="Panel", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="⟳  Revisar correos ahora", command=app.sync_now, width=200).pack(side="right")
        self.period_var = ctk.StringVar(value=app.service.db.settings.get("dashboard_period", "30 días"))
        if self.period_var.get() not in statmod.PERIODS:
            self.period_var.set("30 días")
        ctk.CTkSegmentedButton(head, values=list(statmod.PERIODS), variable=self.period_var,
                               command=self._period_changed).pack(side="right", padx=12)

        self.cards = {
            "total": StatCard(self, "Correos recibidos", CAT_COLORS[None]),
            "importante": StatCard(self, "Importantes", CAT_COLORS["importante"]),
            "today": StatCard(self, "Recibidos hoy", "#20c997"),
            "sent": StatCard(self, "Enviados", "#2f9e44"),
            "reply": StatCard(self, "Tardas en responder", "#7048e8"),
        }
        for i, c in enumerate(self.cards.values()):
            c.grid(row=1, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))

        self.insight = ctk.CTkLabel(self, text="", anchor="w", justify="left", wraplength=1000,
                                    font=ctk.CTkFont(size=13))
        self.insight.grid(row=2, column=0, columnspan=5, sticky="ew", pady=(10, 0))

        charts = ctk.CTkFrame(self, corner_radius=12)
        charts.grid(row=3, column=0, columnspan=5, sticky="ew", pady=10)
        self.fig = Figure(figsize=(10, 6.2), dpi=90)
        self.ax_days = self.fig.add_subplot(2, 2, 1)
        self.ax_cat = self.fig.add_subplot(2, 2, 2)
        self.ax_hour = self.fig.add_subplot(2, 2, 3)
        self.ax_week = self.fig.add_subplot(2, 2, 4)
        self.canvas = FigureCanvasTkAgg(self.fig, master=charts)
        self.canvas.get_tk_widget().configure(height=560)
        self.canvas.get_tk_widget().pack(fill="x", expand=True, padx=8, pady=8)

        senders = ctk.CTkFrame(self, corner_radius=12)
        senders.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=(0, 8))
        ctk.CTkLabel(senders, text="Quién te escribe más", font=ctk.CTkFont(size=15, weight="bold")).pack(
            anchor="w", padx=14, pady=(10, 0))
        ctk.CTkLabel(senders, text="Clic para ver sus correos", text_color=MUTED, font=ctk.CTkFont(size=11)).pack(
            anchor="w", padx=14)
        self.senders_box = ctk.CTkFrame(senders, fg_color="transparent")
        self.senders_box.pack(fill="x", padx=14, pady=(4, 10))

        bottom = ctk.CTkFrame(self, corner_radius=12)
        bottom.grid(row=4, column=2, columnspan=3, sticky="nsew")
        ctk.CTkLabel(bottom, text="Importantes recientes", font=ctk.CTkFont(size=15, weight="bold")).pack(
            anchor="w", padx=14, pady=(10, 4))
        self.recent = ctk.CTkFrame(bottom, fg_color="transparent")
        self.recent.pack(fill="x", padx=14, pady=(0, 10))
        self.info_label = ctk.CTkLabel(self, text="", text_color=MUTED, anchor="w", justify="left", wraplength=1000)
        self.info_label.grid(row=5, column=0, columnspan=5, sticky="ew", pady=(8, 0))

    def _period_changed(self, value: str) -> None:
        self.app.service.db.set_setting("dashboard_period", value)
        self.refresh()

    def refresh(self) -> None:
        if unchanged(self, self.period_var.get()):
            return
        svc = self.app.service
        db = svc.db
        days = statmod.PERIODS.get(self.period_var.get(), 30)
        st = statmod.compute(db.emails(), db.sent_log(100000), days, own=svc._own_addresses())
        totals = db.stats(14)
        period = self.period_var.get()
        self.cards["total"].set(st["total"], f"en {period}")
        self.cards["importante"].set(st["by_category"].get("importante", 0), f"en {period}")
        self.cards["today"].set(st["today"])
        self.cards["sent"].set(st["sent"], f"en {period}")
        self.cards["reply"].set(statmod.fmt_hours(st["reply_median"]),
                                f"según {st['replies']} respuesta{'s' if st['replies'] != 1 else ''}"
                                if st["replies"] else "aún sin respuestas para medir")
        self.insight.configure(text="💡 " + statmod.insight(st))
        self._draw_charts(st)
        self._render_senders(st)

        for w in self.recent.winfo_children():
            w.destroy()
        important = db.emails(category="importante")[:6]
        if not important:
            ctk.CTkLabel(self.recent, text="No hay correos importantes todavía.", text_color=MUTED).pack(anchor="w")
        for e in important:
            row = ctk.CTkFrame(self.recent, fg_color="transparent", cursor="hand2")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=fmt_date(e["date"]), width=120, anchor="w", text_color=MUTED).pack(side="left")
            txt = f'{e["subject"][:50]}  —  {e.get("summary", "")[:80]}'
            lbl = ctk.CTkLabel(row, text=txt, anchor="w")
            lbl.pack(side="left", fill="x", expand=True)
            for w in (row, lbl):
                w.bind("<Button-1>", lambda _e, key=e["key"]: self.app.open_email(key))

        accs = db.accounts()
        parts = [f'{account_label(a)}: {totals["by_account"].get(a["id"], 0)}' for a in accs]
        self.info_label.configure(text=("   |   ".join(parts) or "Agrega una cuenta en Configuración para empezar.")
                                  + f"   |   Envíos programados activos: {totals['scheduled_active']}"
                                  + f"   |   Envíos fallidos: {totals['sent_failed']}")

    def _render_senders(self, st: dict) -> None:
        for w in self.senders_box.winfo_children():
            w.destroy()
        if not st["top_senders"]:
            ctk.CTkLabel(self.senders_box, text="Sin correos en este periodo.", text_color=MUTED).pack(anchor="w")
            return
        top = st["top_senders"][0]["count"]
        for s in st["top_senders"]:
            row = ctk.CTkFrame(self.senders_box, fg_color="transparent", cursor="hand2")
            row.pack(fill="x", pady=2)
            name = ctk.CTkLabel(row, text=s["name"][:30], anchor="w", width=190)
            name.pack(side="left")
            ctk.CTkLabel(row, text=str(s["count"]), width=36, anchor="e").pack(side="right")
            bar = ctk.CTkProgressBar(row, height=10, progress_color=self._accent())
            bar.set(s["count"] / top)
            bar.pack(side="left", fill="x", expand=True, padx=6)
            for w in (row, name):
                w.bind("<Button-1>", lambda _e, a=s["address"]: self._show_sender(a))

    def _accent(self) -> str:
        return self.app.accent_color() if hasattr(self.app, "accent_color") else "#4c6ef5"

    def _show_sender(self, address: str) -> None:
        inbox = self.app.views["inbox"]
        self.app.show("inbox")
        inbox.show_search(address)

    def _draw_charts(self, st: dict) -> None:
        dark = ctk.get_appearance_mode() == "Dark"
        bg = "#2b2b2b" if dark else "#dbdbdb"
        fg = "#e6e6e9" if dark else "#1b1b1f"
        grid = "#444444" if dark else "#bbbbbb"
        accent = self._accent()
        self.fig.patch.set_facecolor(bg)

        ax = self.ax_days
        ax.clear()
        days = list(st["per_day"].keys())
        values = list(st["per_day"].values())
        if len(days) > 31:  # periodo largo: por semana para que se lea
            weeks, wvals = [], []
            for i in range(0, len(days), 7):
                weeks.append(date.fromisoformat(days[i]).strftime("%d/%m"))
                wvals.append(sum(values[i:i + 7]))
            labels, values, title = weeks, wvals, f"Correos recibidos por semana ({self.period_var.get()})"
        else:
            labels = [date.fromisoformat(d).strftime("%d/%m") for d in days]
            title = f"Correos recibidos por día ({self.period_var.get()})"
        ax.bar(range(len(labels)), values, color=accent, width=0.7)
        step = max(1, len(labels) // 12)
        ax.set_xticks(range(0, len(labels), step), labels[::step])
        ax.set_title(title, color=fg, fontsize=11)
        ax.tick_params(axis="x", rotation=45)

        ax = self.ax_cat
        ax.clear()
        cats = ["importante", "poco_importante", "no_importante", None]
        counts = [st["by_category"].get(c, 0) for c in cats]
        names = [CATEGORY_LABELS[c] for c in cats]
        bars = ax.barh(names[::-1], counts[::-1], color=[CAT_COLORS[c] for c in cats][::-1], height=0.55)
        for b, v in zip(bars, counts[::-1], strict=True):
            ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f" {v}", va="center", color=fg, fontsize=9)
        ax.set_title("Por categoría", color=fg, fontsize=11)

        ax = self.ax_hour
        ax.clear()
        peak = st["busiest_hour"]
        ax.bar(range(24), st["per_hour"], width=0.8,
               color=["#f5a524" if h == peak else accent for h in range(24)])
        ax.set_xticks(range(0, 24, 3), [f"{h:02d}h" for h in range(0, 24, 3)])
        ax.set_title("A qué hora llega tu correo", color=fg, fontsize=11)

        ax = self.ax_week
        ax.clear()
        peak = st["busiest_day"]
        ax.bar(statmod.WEEKDAYS, st["per_weekday"], width=0.6,
               color=["#f5a524" if d == peak else accent for d in range(7)])
        ax.set_title("Qué día de la semana", color=fg, fontsize=11)

        for a in (self.ax_days, self.ax_cat, self.ax_hour, self.ax_week):
            a.set_facecolor(bg)
            a.tick_params(colors=fg, labelsize=8)
            a.grid(axis="x" if a is self.ax_cat else "y", color=grid, linewidth=0.5)
            a.set_axisbelow(True)
            (a.xaxis if a is self.ax_cat else a.yaxis).get_major_locator().set_params(integer=True)
            for side, spine in a.spines.items():
                spine.set_visible(side in ("left", "bottom"))
                spine.set_color(grid)
        self.fig.tight_layout()
        self.canvas.draw_idle()
