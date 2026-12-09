"""Utilidades de interfaz compartidas."""
from __future__ import annotations

import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

CAT_COLORS = {
    "importante": "#e5484d",
    "poco_importante": "#f5a524",
    "no_importante": "#8b8d98",
    None: "#4c6ef5",
}


# Cola de llamadas para la interfaz. Los hilos secundarios NUNCA tocan la ventana directamente
# (Tkinter no es seguro entre hilos): dejan aquí lo que hay que hacer y la ventana lo ejecuta.
_UI_CALLS: queue.Queue = queue.Queue()


def ui_call(widget, fn, *args) -> None:
    """Pide ejecutar fn(*args) en el hilo de la interfaz. Se puede llamar desde cualquier hilo."""
    _UI_CALLS.put((widget, fn, args))


def start_ui_pump(root, interval_ms: int = 30, idle_ms: int = 120) -> None:
    """Atiende la cola de llamadas desde el hilo de la interfaz (se llama una vez, al crear la ventana).
    Mientras hay trabajo revisa cada `interval_ms`; en reposo se espacia hasta `idle_ms` (menos CPU)."""
    state = {"wait": interval_ms}

    def pump():
        deadline = time.perf_counter() + 0.05  # no acaparar la ventana: máximo 50 ms por vuelta
        handled = False
        while time.perf_counter() < deadline:
            try:
                widget, fn, args = _UI_CALLS.get_nowait()
            except queue.Empty:
                break
            handled = True
            try:
                if widget is None or widget.winfo_exists():
                    fn(*args)
            except tk.TclError:
                pass  # la ventana se cerró mientras tanto
            except Exception:  # noqa: BLE001 - un error en una llamada no debe detener la cola
                import traceback

                traceback.print_exc()
        state["wait"] = interval_ms if handled else min(idle_ms, state["wait"] + 15)
        try:
            root.after(state["wait"], pump)
        except tk.TclError:
            pass  # la app se cerró

    root.after(interval_ms, pump)


def run_bg(widget, func, on_done=None, on_error=None):
    """Ejecuta func en un hilo y llama on_done/on_error en el hilo de la interfaz."""
    def deliver(callback, value):
        ui_call(widget, callback, value)

    def worker():
        try:
            result = func()
        except Exception as e:  # noqa: BLE001
            if on_error:
                deliver(on_error, e)
            return
        if on_done:
            deliver(on_done, result)

    threading.Thread(target=worker, daemon=True).start()


def style_treeview(root) -> None:
    dark = ctk.get_appearance_mode() == "Dark"
    bg = "#1f1f23" if dark else "#ffffff"
    fg = "#e6e6e9" if dark else "#1b1b1f"
    head = "#2b2b31" if dark else "#eceef2"
    from . import appearance

    sel = appearance.accent_color()
    k = appearance.scale()
    size = max(8, round(10 * k))
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg,
                    rowheight=round(30 * k), borderwidth=0, font=("Segoe UI", size))
    style.configure("Treeview.Heading", background=head, foreground=fg, relief="flat",
                    font=("Segoe UI", size, "bold"))
    style.map("Treeview", background=[("selected", sel)], foreground=[("selected", "#ffffff")])
    style.map("Treeview.Heading", background=[("active", head)])


def make_tree(parent, columns: dict[str, tuple[str, int]], tree_column: int = 0) -> ttk.Treeview:
    """columns = {id: (titulo, ancho)}. tree_column > 0 agrega a la izquierda la columna con ▸ para
    desplegar filas hijas (conversaciones) de ese ancho."""
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    tree = ttk.Treeview(frame, columns=list(columns), show="tree headings" if tree_column else "headings",
                        selectmode="extended")
    if tree_column:
        tree.column("#0", width=tree_column, minwidth=tree_column, stretch=False)
    for cid, (title, width) in columns.items():
        tree.heading(cid, text=title)
        tree.column(cid, width=width, anchor="w", stretch=True)
    sb = ctk.CTkScrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    tree.container = frame
    return tree


def unchanged(view, *extra) -> bool:
    """True si la pantalla ya muestra exactamente estos datos (misma versión de la base, día, tema,
    tamaño y acento): así no se vuelve a dibujar en vano. Guarda la marca para la próxima vez."""
    from datetime import date

    from . import appearance

    key = (view.app.service.db.revision, date.today(), ctk.get_appearance_mode(), appearance.scale(),
           appearance.accent_color(), *extra)
    if getattr(view, "_drawn_key", None) == key:
        return True
    view._drawn_key = key
    return False


def account_label(acc: dict) -> str:
    icon = "Gmail" if acc["type"] == "gmail" else "Outlook"
    return f'{acc["email"]}  ·  {icon}'


def fmt_date(iso: str) -> str:
    if not iso:
        return ""
    return iso.replace("T", " ")[:16]


class Toast(ctk.CTkFrame):
    """Mensaje breve en la esquina inferior."""

    def __init__(self, master, text: str, kind: str = "info", ms: int = 4000):
        colors = {"info": "#3b5bdb", "ok": "#2f9e44", "error": "#c92a2a"}
        super().__init__(master, fg_color=colors.get(kind, "#3b5bdb"), corner_radius=8)
        if getattr(master, "locked", False):  # bloqueada con PIN: no mostrar contenido
            self.after(0, self.destroy)
            return
        ctk.CTkLabel(self, text=text, text_color="white", wraplength=420, justify="left").pack(padx=14, pady=10)
        self.place(relx=0.99, rely=0.98, anchor="se")
        self.after(ms, self.destroy)


def text_box_get(box: ctk.CTkTextbox) -> str:
    return box.get("1.0", tk.END).rstrip("\n")


def text_box_set(box: ctk.CTkTextbox, value: str, readonly: bool = False) -> None:
    box.configure(state="normal")
    box.delete("1.0", tk.END)
    box.insert("1.0", value)
    try:
        box._textbox.edit_reset()  # Ctrl+Z no debe borrar un texto puesto por la app
    except (AttributeError, tk.TclError):
        pass
    if readonly:
        box.configure(state="disabled")
