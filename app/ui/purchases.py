"""Gastos y envíos: lo que la IA detecta en tus facturas, boletas y avisos de despacho."""
from __future__ import annotations

import re
import webbrowser
from datetime import date
from tkinter import filedialog, messagebox

import customtkinter as ctk

import matplotlib

matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from ..search import parse_date  # noqa: E402
from .common import Toast, make_tree, run_bg, unchanged  # noqa: E402

MUTED = ("gray35", "gray65")
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]
KIND_LABELS = {"factura": "Factura", "boleta": "Boleta", "compra": "Compra", "suscripcion": "Suscripción", "otro": "Otro"}
STATUS_LABELS = {"por_pagar": "Por pagar", "pagado": "Pagado"}
NO_DECIMALS = {"CLP", "COP", "ARS", "PYG", "JPY", "KRW", "CRC", "HUF"}
SHIP_LABELS = {"confirmado": "🧾 Confirmado", "preparando": "📦 Preparando", "enviado": "🚚 Enviado",
               "en_camino": "🚚 En camino", "en_reparto": "🛵 En reparto", "entregado": "✅ Entregado",
               "problema": "⚠ Problema"}
# Páginas de seguimiento conocidas; para el resto se usa un buscador de envíos de todo el mundo
TRACKING_URLS = {
    "dhl": "https://www.dhl.com/global-en/home/tracking.html?tracking-id={t}",
    "fedex": "https://www.fedex.com/fedextrack/?trknbr={t}",
    "ups": "https://www.ups.com/track?tracknum={t}",
    "usps": "https://tools.usps.com/go/TrackConfirmAction?tLabels={t}",
}
UNIVERSAL_TRACKING = "https://t.17track.net/es#nums={t}"


def fmt_money(amount: float, currency: str) -> str:
    """Formato en español: 25.990 CLP · 5,95 USD."""
    amount = float(amount or 0)
    decimals = 0 if currency in NO_DECIMALS else 2
    text = f"{amount:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{text} {currency}"


def fmt_totals(totals: dict[str, float]) -> str:
    return "  ·  ".join(fmt_money(v, k) for k, v in sorted(totals.items(), key=lambda kv: -kv[1])) or "—"


def tracking_url(carrier: str, tracking: str) -> str:
    c = (carrier or "").lower()
    for name, url in TRACKING_URLS.items():
        if name in c:
            return url.format(t=tracking)
    return UNIVERSAL_TRACKING.format(t=tracking)


def month_options(today: date | None = None) -> list[tuple[str, str]]:
    """[(etiqueta, "AAAA-MM")] de los últimos 12 meses, más "Todo"."""
    today = today or date.today()
    out = []
    y, m = today.year, today.month
    for i in range(12):
        label = "Este mes" if i == 0 else f"{MONTHS[m - 1].capitalize()} {y}"
        out.append((label, f"{y:04d}-{m:02d}"))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    out.append(("Todo", ""))
    return out


REMIND_OPTIONS = {"No avisar": 0, "1 día antes": 1, "3 días antes": 3, "7 días antes": 7}


def due_label(x: dict, today: date | None = None) -> str:
    due = x.get("due_date") or ""
    if not due:
        return ""
    try:
        left = (date.fromisoformat(due) - (today or date.today())).days
    except ValueError:
        return ""
    text = f"{due[8:10]}/{due[5:7]}/{due[:4]}"
    if x.get("status") == "pagado":
        return text
    if left < 0:
        return f"⚠ {text} (venció)"
    if left == 0:
        return f"⚠ {text} (hoy)"
    if left <= 7:
        return f"{text} ({left} d)"
    return text


def parse_amount(text: str) -> float | None:
    """'25.990' -> 25990 · '5,95' -> 5.95 · '1.234,50' -> 1234.5 · '1,234.50' -> 1234.5"""
    t = re.sub(r"[^\d.,]", "", text or "")
    if not t:
        return None
    if "." in t and "," in t:
        dec = "." if t.rfind(".") > t.rfind(",") else ","
        t = t.replace("," if dec == "." else ".", "").replace(dec, ".")
    elif t.count(",") == 1 and len(t.split(",")[1]) != 3:
        t = t.replace(",", ".")
    elif t.count(".") == 1 and len(t.split(".")[1]) != 3:
        pass
    else:
        t = t.replace(",", "").replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


class ExpenseDialog(ctk.CTkToplevel):
    def __init__(self, app, on_save, expense: dict | None = None):
        super().__init__(app)
        self.app, self.on_save, self.expense = app, on_save, expense or {}
        self.title("Editar gasto" if expense else "Agregar gasto")
        self.geometry("420x490")
        self.transient(app)
        self.after(100, self.grab_set)
        x = self.expense
        self.entries = {}
        for key, label, value in (
                ("company", "Empresa o comercio", x.get("company", "")),
                ("amount", "Monto", fmt_money(x["amount"], x.get("currency", "CLP")).split(" ")[0] if x.get("amount") else ""),
                ("currency", "Moneda (CLP, USD, EUR…)", x.get("currency", "CLP")),
                ("date", "Fecha (dd/mm/aaaa)", date.fromisoformat(x["date"]).strftime("%d/%m/%Y") if x.get("date")
                 else date.today().strftime("%d/%m/%Y")),
                ("due_date", "Vence (dd/mm/aaaa, opcional: te aviso antes)",
                 date.fromisoformat(x["due_date"]).strftime("%d/%m/%Y") if x.get("due_date") else "")):
            ctk.CTkLabel(self, text=label, anchor="w").pack(fill="x", padx=20, pady=(10, 0))
            ent = ctk.CTkEntry(self)
            ent.insert(0, value)
            ent.pack(fill="x", padx=20)
            self.entries[key] = ent
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=12)
        self.kind = ctk.StringVar(value=KIND_LABELS.get(x.get("kind", "otro"), "Otro"))
        ctk.CTkOptionMenu(row, variable=self.kind, values=list(KIND_LABELS.values()), width=150).pack(side="left")
        self.status = ctk.StringVar(value=STATUS_LABELS.get(x.get("status", "por_pagar")))
        ctk.CTkSegmentedButton(row, values=list(STATUS_LABELS.values()), variable=self.status).pack(side="right")
        ctk.CTkButton(self, text="Guardar", command=self.save).pack(pady=10)

    def save(self) -> None:
        company = self.entries["company"].get().strip()
        amount = parse_amount(self.entries["amount"].get())
        currency = re.sub(r"[^A-Za-z]", "", self.entries["currency"].get()).upper()[:3] or "CLP"
        try:
            day = date(*reversed([int(p) for p in self.entries["date"].get().strip().split("/")])).isoformat()
        except (ValueError, TypeError):
            Toast(self.app, "Fecha no válida. Usa dd/mm/aaaa.", "error")
            return
        due_text = self.entries["due_date"].get().strip()
        due = parse_date(due_text)
        if due_text and not due:
            Toast(self.app, "Fecha de vencimiento no válida. Usa dd/mm/aaaa o déjala vacía.", "error")
            return
        if not company or amount is None:
            Toast(self.app, "Indica la empresa y un monto válido.", "error")
            return
        kind = next(k for k, v in KIND_LABELS.items() if v == self.kind.get())
        status = next(k for k, v in STATUS_LABELS.items() if v == self.status.get())
        self.on_save({"company": company, "amount": amount, "currency": currency, "date": day, "kind": kind,
                      "status": status, "due_date": due.isoformat() if due else ""})
        self.destroy()


class PurchasesView(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        ctk.CTkLabel(head, text="Gastos y envíos", font=ctk.CTkFont(size=24, weight="bold")).pack(side="left")
        self.tab = ctk.StringVar(value="💳 Gastos")
        ctk.CTkSegmentedButton(head, values=["💳 Gastos", "📦 Envíos"], variable=self.tab,
                               command=lambda _v: self.refresh()).pack(side="left", padx=16)
        ctk.CTkButton(head, text="🔍 Buscar en correos anteriores", width=10, fg_color="#7048e8",
                      hover_color="#5f3dc4", command=self.backfill).pack(side="right")

        self.expenses_frame = self._build_expenses()
        self.ships_frame = self._build_shipments()
        for f in (self.expenses_frame, self.ships_frame):
            f.grid(row=1, column=0, sticky="nsew")

    # ------------------------------------------------------------ gastos
    def _build_expenses(self) -> ctk.CTkFrame:
        f = ctk.CTkFrame(self, fg_color="transparent")
        f.grid_columnconfigure(0, weight=1)
        f.grid_rowconfigure(3, weight=1)
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.months = month_options()
        self.month_var = ctk.StringVar(value=self.months[0][0])
        ctk.CTkLabel(bar, text="Mes:").pack(side="left")
        self.month_menu = ctk.CTkOptionMenu(bar, variable=self.month_var, values=[m[0] for m in self.months],
                                            width=150, command=lambda _v: self.refresh())
        self.month_menu.pack(side="left", padx=(6, 16))
        self.status_var = ctk.StringVar(value="Todos")
        ctk.CTkSegmentedButton(bar, values=["Todos", "Por pagar", "Pagados"], variable=self.status_var,
                               command=lambda _v: self.refresh()).pack(side="left")
        ctk.CTkButton(bar, text="⬇ Exportar a Excel", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.export).pack(side="right")
        ctk.CTkButton(bar, text="+ Agregar gasto", width=10, command=self.add_expense).pack(side="right", padx=6)
        ctk.CTkLabel(bar, text="🔔 Avisar vencimientos:").pack(side="left", padx=(16, 4))
        days = int(self.app.service.db.settings.get("expense_remind_days", 3) or 0)
        self.remind_var = ctk.StringVar(value=next((k for k, v in REMIND_OPTIONS.items() if v == days), "3 días antes"))
        ctk.CTkOptionMenu(bar, variable=self.remind_var, values=list(REMIND_OPTIONS), width=130,
                          command=lambda v: (self.app.service.db.set_setting("expense_remind_days", REMIND_OPTIONS[v]),
                                             self.refresh())).pack(side="left")

        cards = ctk.CTkFrame(f, fg_color="transparent")
        cards.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        self.total_lbl = self._card(cards, "Total del período")
        self.pending_lbl = self._card(cards, "Por pagar")
        self.count_lbl = self._card(cards, "Gastos")

        self.fig = Figure(figsize=(9, 1.9), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.fig, master=f)
        self.canvas.get_tk_widget().grid(row=2, column=0, sticky="ew", pady=(0, 6))

        self.exp_tree = make_tree(f, {"date": ("Fecha", 90), "company": ("Empresa", 200), "kind": ("Tipo", 100),
                                      "amount": ("Monto", 130), "status": ("Estado", 90), "due": ("Vence", 175),
                                      "email": ("Correo", 240)})
        self.exp_tree.container.grid(row=3, column=0, sticky="nsew")
        self.exp_tree.tag_configure("por_pagar", foreground="#f5a524")
        self.exp_tree.tag_configure("due_soon", foreground="#e5484d")
        self.exp_tree.bind("<Double-1>", lambda _e: self.open_expense_email())

        btns = ctk.CTkFrame(f, fg_color="transparent")
        btns.grid(row=4, column=0, sticky="ew", pady=(8, 0))
        for text, cmd, primary in (("✓ Pagado", lambda: self.set_expense_status("pagado"), True),
                                   ("↺ Por pagar", lambda: self.set_expense_status("por_pagar"), False),
                                   ("✎ Editar…", self.edit_expense, False),
                                   ("📨 Abrir el correo", self.open_expense_email, False)):
            kw = {"fg_color": "#2f9e44", "hover_color": "#2b8a3e"} if primary else {
                "fg_color": "transparent", "border_width": 1, "text_color": ("gray10", "gray90")}
            ctk.CTkButton(btns, text=text, width=10, command=cmd, **kw).pack(side="left", padx=(0, 6))
        ctk.CTkButton(btns, text="Eliminar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.remove_expense).pack(side="right")
        ctk.CTkLabel(f, text_color=MUTED, anchor="w", text=(
            "La IA detecta facturas, boletas, cobros y compras al analizar cada correo (también lee los PDF "
            "adjuntos). Para los correos anteriores usa «Buscar en correos anteriores».")).grid(
            row=5, column=0, sticky="ew", pady=(6, 0))
        return f

    @staticmethod
    def _card(parent, title: str) -> ctk.CTkLabel:
        box = ctk.CTkFrame(parent, corner_radius=10)
        box.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkLabel(box, text=title, text_color=MUTED).pack(anchor="w", padx=12, pady=(8, 0))
        lbl = ctk.CTkLabel(box, text="—", font=ctk.CTkFont(size=18, weight="bold"), anchor="w")
        lbl.pack(anchor="w", padx=12, pady=(0, 8))
        return lbl

    def _filtered_expenses(self) -> list[dict]:
        month = dict(self.months).get(self.month_var.get(), "")
        status = {"Por pagar": "por_pagar", "Pagados": "pagado"}.get(self.status_var.get())
        out = []
        for x in self.app.service.db.expenses():
            if month and not (x.get("date") or "").startswith(month):
                continue
            if status and x.get("status") != status:
                continue
            out.append(x)
        return out

    def _refresh_expenses(self) -> None:
        svc = self.app.service
        items = self._filtered_expenses()
        self.total_lbl.configure(text=fmt_totals(svc.expense_totals(items)))
        self.pending_lbl.configure(text=fmt_totals(svc.expense_totals([x for x in items if x.get("status") == "por_pagar"])))
        self.count_lbl.configure(text=str(len(items)))
        selected = set(self.exp_tree.selection())
        self.exp_tree.delete(*self.exp_tree.get_children())
        soon = {x["id"] for x in svc.expenses_due()}
        for x in items:
            day = x.get("date") or ""
            tags = ("due_soon",) if x["id"] in soon else (x.get("status", ""),)
            self.exp_tree.insert("", "end", iid=x["id"], tags=tags, values=(
                f"{day[8:10]}/{day[5:7]}/{day[:4]}" if day else "", x.get("company", ""),
                KIND_LABELS.get(x.get("kind"), "Otro"), fmt_money(x.get("amount", 0), x.get("currency", "CLP")),
                STATUS_LABELS.get(x.get("status"), ""), due_label(x), x.get("email_subject") or "(manual)"))
        keep = [s for s in selected if self.exp_tree.exists(s)]
        if keep:
            self.exp_tree.selection_set(keep)
        self._draw_chart(items)

    def _draw_chart(self, items: list[dict]) -> None:
        dark = ctk.get_appearance_mode() == "Dark"
        bg = "#242424" if dark else "#ebebeb"
        fg = "#e6e6e9" if dark else "#1b1b1f"
        self.fig.clear()
        self.fig.patch.set_facecolor(bg)
        ax = self.fig.add_subplot(1, 1, 1)
        ax.set_facecolor(bg)
        totals = self.app.service.expense_totals(items)
        currency = max(totals, key=totals.get) if totals else ""
        by_company: dict[str, float] = {}
        for x in items:
            if x.get("currency") == currency:
                by_company[x["company"]] = by_company.get(x["company"], 0) + float(x.get("amount") or 0)
        top = sorted(by_company.items(), key=lambda kv: kv[1])[-6:]
        if top:
            ax.barh([c[:28] for c, _ in top], [v for _, v in top], color="#4c6ef5")
            ax.set_title(f"Por empresa ({currency})", color=fg, fontsize=9, loc="left")
            for i, (_c, v) in enumerate(top):
                ax.text(v, i, " " + fmt_money(v, currency).split(" ")[0], va="center", color=fg, fontsize=8)
        else:
            ax.text(0.5, 0.5, "Sin gastos en este período", ha="center", va="center", color=fg, transform=ax.transAxes)
            ax.set_yticks([])
        ax.set_xticks([])
        ax.tick_params(colors=fg, labelsize=8)
        for side in ax.spines.values():
            side.set_visible(False)
        self.fig.tight_layout()
        self.canvas.draw_idle()

    def _selected_expenses(self) -> list[str]:
        return list(self.exp_tree.selection())

    def set_expense_status(self, status: str) -> None:
        for eid in self._selected_expenses():
            self.app.service.db.update_expense(eid, status=status)
        self.refresh()

    def add_expense(self) -> None:
        ExpenseDialog(self.app, lambda data: (self.app.service.db.add_expense(**data), self.refresh()))

    def edit_expense(self) -> None:
        sel = self._selected_expenses()
        if not sel:
            return
        x = next((x for x in self.app.service.db.expenses() if x["id"] == sel[0]), None)
        if x:
            ExpenseDialog(self.app, lambda data: (self.app.service.db.update_expense(x["id"], **data), self.refresh()), x)

    def remove_expense(self) -> None:
        sel = self._selected_expenses()
        if sel and messagebox.askyesno("Eliminar", f"¿Eliminar {len(sel)} gasto(s) de la lista?\n\n"
                                                   "El correo no se toca.", parent=self):
            for eid in sel:
                self.app.service.db.remove_expense(eid)
            self.refresh()

    def open_expense_email(self) -> None:
        sel = self._selected_expenses()
        x = next((x for x in self.app.service.db.expenses() if sel and x["id"] == sel[0]), None)
        if x and x.get("email_key"):
            self.app.open_email(x["email_key"])
        elif x:
            Toast(self.app, "Este gasto se agregó a mano: no tiene correo asociado.", "info")

    def export(self) -> None:
        items = self._filtered_expenses()
        if not items:
            Toast(self.app, "No hay gastos en este período.", "info")
            return
        month = dict(self.months).get(self.month_var.get(), "") or "todos"
        path = filedialog.asksaveasfilename(parent=self, title="Exportar gastos", defaultextension=".xlsx",
                                            initialfile=f"gastos-{month}.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not path:
            return
        run_bg(self, lambda: self.app.service.export_expenses(path, items),
               lambda p: Toast(self.app, f"Exportado: {p}", "ok", 6000),
               lambda e: Toast(self.app, f"No se pudo exportar: {e}", "error", 8000))

    # ------------------------------------------------------------ envíos
    def _build_shipments(self) -> ctk.CTkFrame:
        f = ctk.CTkFrame(self, fg_color="transparent")
        f.grid_columnconfigure(0, weight=1)
        f.grid_rowconfigure(1, weight=1)
        bar = ctk.CTkFrame(f, fg_color="transparent")
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.ship_filter = ctk.StringVar(value="En curso")
        ctk.CTkSegmentedButton(bar, values=["En curso", "Entregados", "Todos"], variable=self.ship_filter,
                               command=lambda _v: self.refresh()).pack(side="left")
        self.ship_count = ctk.CTkLabel(bar, text="", text_color=MUTED)
        self.ship_count.pack(side="left", padx=12)

        self.ship_tree = make_tree(f, {"status": ("Estado", 130), "store": ("Tienda", 150),
                                       "carrier": ("Transporte", 130), "tracking": ("N° de seguimiento", 170),
                                       "eta": ("Llega", 90), "updated": ("Actualizado", 110), "subject": ("Correo", 280)})
        self.ship_tree.container.grid(row=1, column=0, sticky="nsew")
        self.ship_tree.tag_configure("problema", foreground="#e5484d")
        self.ship_tree.tag_configure("en_reparto", foreground="#f5a524")
        self.ship_tree.tag_configure("entregado", foreground="#8b8d98")
        self.ship_tree.bind("<Double-1>", lambda _e: self.track())

        btns = ctk.CTkFrame(f, fg_color="transparent")
        btns.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ctk.CTkButton(btns, text="🔎 Rastrear", width=10, command=self.track).pack(side="left")
        for text, cmd in (("📨 Abrir el correo", self.open_ship_email), ("✓ Marcar entregado", self.mark_delivered)):
            ctk.CTkButton(btns, text=text, width=10, fg_color="transparent", border_width=1,
                          text_color=("gray10", "gray90"), command=cmd).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="Eliminar", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.remove_shipment).pack(side="right")
        ctk.CTkLabel(f, text_color=MUTED, anchor="w", text=(
            "Los envíos se detectan en los avisos de pedidos y despachos. Cada aviso nuevo de la misma compra "
            "actualiza su estado, y CorreoIA te avisa cuando va en reparto, se entregó o tiene un problema.")).grid(
            row=3, column=0, sticky="ew", pady=(6, 0))
        return f

    def _refresh_shipments(self) -> None:
        mode = self.ship_filter.get()
        ships = self.app.service.db.shipments()
        active = [s for s in ships if s.get("status") != "entregado"]
        self.ship_count.configure(text=f"{len(active)} en curso")
        if mode == "En curso":
            ships = active
        elif mode == "Entregados":
            ships = [s for s in ships if s.get("status") == "entregado"]
        selected = set(self.ship_tree.selection())
        self.ship_tree.delete(*self.ship_tree.get_children())
        for s in ships:
            eta, upd = s.get("eta") or "", s.get("updated") or ""
            self.ship_tree.insert("", "end", iid=s["id"], tags=(s.get("status", ""),), values=(
                SHIP_LABELS.get(s.get("status"), s.get("status", "")), s.get("store", ""), s.get("carrier", ""),
                s.get("tracking") or "—", f"{eta[8:10]}/{eta[5:7]}" if eta else "",
                f"{upd[8:10]}/{upd[5:7]} {upd[11:16]}" if upd else "", s.get("subject", "")))
        keep = [x for x in selected if self.ship_tree.exists(x)]
        if keep:
            self.ship_tree.selection_set(keep)

    def _selected_ship(self) -> dict | None:
        sel = self.ship_tree.selection()
        return next((s for s in self.app.service.db.shipments() if sel and s["id"] == sel[0]), None)

    def track(self) -> None:
        s = self._selected_ship()
        if not s:
            return
        if s.get("tracking"):
            webbrowser.open(tracking_url(s.get("carrier", ""), s["tracking"]))
        else:
            Toast(self.app, "Este envío no trae número de seguimiento: revisa el correo de la tienda.", "info")
            self.open_ship_email()

    def open_ship_email(self) -> None:
        s = self._selected_ship()
        if s and s.get("email_keys"):
            self.app.open_email(s["email_keys"][-1])

    def mark_delivered(self) -> None:
        for sid in self.ship_tree.selection():
            self.app.service.db.update_shipment(sid, status="entregado", manual_status=True)
        self.refresh()

    def remove_shipment(self) -> None:
        sel = list(self.ship_tree.selection())
        if sel and messagebox.askyesno("Eliminar", f"¿Quitar {len(sel)} envío(s) de la lista?", parent=self):
            for sid in sel:
                self.app.service.db.remove_shipment(sid)
            self.refresh()

    # ------------------------------------------------------------ común
    def refresh(self) -> None:
        if unchanged(self, self.tab.get(), self.month_var.get(), self.status_var.get(), self.ship_filter.get()):
            return
        if self.tab.get() == "📦 Envíos":
            self.ships_frame.tkraise()
            self._refresh_shipments()
        else:
            self.expenses_frame.tkraise()
            self._refresh_expenses()

    def backfill(self) -> None:
        svc = self.app.service
        keys = svc.expense_candidates()
        if not keys:
            Toast(self.app, "No hay correos anteriores pendientes de revisar (de los últimos 4 meses).", "info")
            return
        an = svc.analyzer()
        if not an.uses_ai:
            Toast(self.app, "Para detectar gastos y envíos hace falta IA: elige Claude u Ollama en Configuración.",
                  "error", 8000)
            return
        if not self.app.views["inbox"]._confirm_cost(svc.estimate_pending(keys), always=True):
            return
        self.app.set_status(f"Buscando gastos y envíos en {len(keys)} correos…")
        run_bg(self, lambda: svc.reanalyze(keys),
               lambda n: (self.app.set_status(f"{n} correo(s) revisados."), self.refresh(),
                          Toast(self.app, f"Listo: se revisaron {n} correos.", "ok")),
               lambda e: Toast(self.app, str(e), "error", 8000))
