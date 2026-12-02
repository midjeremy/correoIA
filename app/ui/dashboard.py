"""Panel con estadísticas y gráficos."""
from __future__ import annotations

from datetime import date

import customtkinter as ctk
import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from ..database import CATEGORY_LABELS  # noqa: E402
from .common import CAT_COLORS, account_label, fmt_date  # noqa: E402


class StatCard(ctk.CTkFrame):
    def __init__(self, master, title: str, color: str):
        super().__init__(master, corner_radius=12, height=90)
        ctk.CTkFrame(self, width=6, height=40, fg_color=color, corner_radius=3).pack(side="left", fill="y", padx=(10, 0), pady=12)
        box = ctk.CTkFrame(self, fg_color="transparent")
        box.pack(side="left", fill="both", expand=True, padx=12, pady=10)
        ctk.CTkLabel(box, text=title, font=ctk.CTkFont(size=12), text_color=("gray35", "gray65")).pack(anchor="w")
        self.value = ctk.CTkLabel(box, text="0", font=ctk.CTkFont(size=28, weight="bold"))
        self.value.pack(anchor="w")

    def set(self, v) -> None:
        self.value.configure(text=str(v))


class DashboardView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="c")
        self.grid_rowconfigure(2, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 12))
        ctk.CTkLabel(head, text="Panel", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="⟳  Revisar correos ahora", command=app.sync_now, width=200).pack(side="right")

        self.cards = {
            "total": StatCard(self, "Correos recibidos", CAT_COLORS[None]),
            "importante": StatCard(self, "Importantes", CAT_COLORS["importante"]),
            "today": StatCard(self, "Recibidos hoy", "#20c997"),
            "sent": StatCard(self, "Enviados", "#2f9e44"),
        }
        for i, c in enumerate(self.cards.values()):
            c.grid(row=1, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))

        charts = ctk.CTkFrame(self, corner_radius=12)
        charts.grid(row=2, column=0, columnspan=4, sticky="nsew", pady=12)
        self.fig = Figure(figsize=(9, 3.6), dpi=100)
        self.ax_days = self.fig.add_subplot(1, 2, 1)
        self.ax_cat = self.fig.add_subplot(1, 2, 2)
        self.canvas = FigureCanvasTkAgg(self.fig, master=charts)
        self.canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=8)

        bottom = ctk.CTkFrame(self, corner_radius=12)
        bottom.grid(row=3, column=0, columnspan=4, sticky="ew")
        ctk.CTkLabel(bottom, text="Importantes recientes", font=ctk.CTkFont(size=15, weight="bold")).pack(anchor="w", padx=14, pady=(10, 4))
        self.recent = ctk.CTkFrame(bottom, fg_color="transparent")
        self.recent.pack(fill="x", padx=14, pady=(0, 10))
        self.info_label = ctk.CTkLabel(self, text="", text_color=("gray35", "gray65"))
        self.info_label.grid(row=4, column=0, columnspan=4, sticky="w", pady=(8, 0))

    def refresh(self) -> None:
        db = self.app.service.db
        st = db.stats(14)
        self.cards["total"].set(st["total"])
        self.cards["importante"].set(st["by_category"].get("importante", 0))
        self.cards["today"].set(st["today"])
        self.cards["sent"].set(st["sent_ok"])
        self._draw_charts(st)

        for w in self.recent.winfo_children():
            w.destroy()
        important = db.emails(category="importante")[:5]
        if not important:
            ctk.CTkLabel(self.recent, text="No hay correos importantes todavía.", text_color=("gray35", "gray65")).pack(anchor="w")
        for e in important:
            row = ctk.CTkFrame(self.recent, fg_color="transparent", cursor="hand2")
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=fmt_date(e["date"]), width=120, anchor="w", text_color=("gray35", "gray65")).pack(side="left")
            txt = f'{e["subject"][:60]}  —  {e.get("summary", "")[:110]}'
            lbl = ctk.CTkLabel(row, text=txt, anchor="w")
            lbl.pack(side="left", fill="x", expand=True)
            for w in (row, lbl):
                w.bind("<Button-1>", lambda _e, key=e["key"]: self.app.open_email(key))

        accs = db.accounts()
        parts = [f'{account_label(a)}: {st["by_account"].get(a["id"], 0)}' for a in accs]
        sched = st["scheduled_active"]
        self.info_label.configure(text=("   |   ".join(parts) or "Agrega una cuenta en Configuración para empezar.")
                            + f"   |   Envíos programados activos: {sched}   |   Envíos fallidos: {st['sent_failed']}")

    def _draw_charts(self, st: dict) -> None:
        dark = ctk.get_appearance_mode() == "Dark"
        bg = "#2b2b2b" if dark else "#dbdbdb"
        fg = "#e6e6e9" if dark else "#1b1b1f"
        grid = "#444444" if dark else "#bbbbbb"
        self.fig.patch.set_facecolor(bg)

        ax = self.ax_days
        ax.clear()
        days = list(st["per_day"].keys())
        values = list(st["per_day"].values())
        labels = [date.fromisoformat(d).strftime("%d/%m") for d in days]
        ax.bar(labels, values, color="#4c6ef5", width=0.6)
        ax.set_title("Correos recibidos (últimos 14 días)", color=fg, fontsize=11)
        ax.tick_params(colors=fg, labelsize=8)
        ax.tick_params(axis="x", rotation=45)
        ax.yaxis.get_major_locator().set_params(integer=True)
        ax.grid(axis="y", color=grid, linewidth=0.5)
        ax.set_axisbelow(True)

        ax = self.ax_cat
        ax.clear()
        cats = ["importante", "poco_importante", "no_importante", None]
        counts = [st["by_category"].get(c, 0) for c in cats]
        names = [CATEGORY_LABELS[c] for c in cats]
        bars = ax.barh(names[::-1], counts[::-1], color=[CAT_COLORS[c] for c in cats][::-1], height=0.55)
        for b, v in zip(bars, counts[::-1], strict=True):
            ax.text(b.get_width(), b.get_y() + b.get_height() / 2, f" {v}", va="center", color=fg, fontsize=9)
        ax.set_title("Correos por categoría", color=fg, fontsize=11)
        ax.tick_params(colors=fg, labelsize=9)
        ax.xaxis.get_major_locator().set_params(integer=True)
        ax.grid(axis="x", color=grid, linewidth=0.5)
        ax.set_axisbelow(True)

        for a in (self.ax_days, self.ax_cat):
            a.set_facecolor(bg)
            for side, spine in a.spines.items():
                spine.set_visible(side in ("left", "bottom"))
                spine.set_color(grid)
        self.fig.tight_layout()
        self.canvas.draw_idle()
