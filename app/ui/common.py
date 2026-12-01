"""Utilidades de interfaz compartidas."""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk

import customtkinter as ctk

CAT_COLORS = {
    "importante": "#e5484d",
    "poco_importante": "#f5a524",
    "no_importante": "#8b8d98",
    None: "#4c6ef5",
}


def run_bg(widget, func, on_done=None, on_error=None):
    """Ejecuta func en un hilo y llama on_done/on_error en el hilo de la interfaz."""
    root = widget._root()  # ventana principal: sigue viva aunque se cierre un diálogo

    def deliver(callback, value):
        def call():
            try:
                if widget.winfo_exists():
                    callback(value)
            except tk.TclError:
                pass  # la ventana se cerró mientras tanto
        try:
            root.after(0, call)
        except (RuntimeError, tk.TclError):
            pass  # la app se está cerrando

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
    sel = "#3b5bdb"
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Treeview", background=bg, fieldbackground=bg, foreground=fg,
                    rowheight=30, borderwidth=0, font=("Segoe UI", 10))
    style.configure("Treeview.Heading", background=head, foreground=fg, relief="flat",
                    font=("Segoe UI", 10, "bold"))
    style.map("Treeview", background=[("selected", sel)], foreground=[("selected", "#ffffff")])
    style.map("Treeview.Heading", background=[("active", head)])


def make_tree(parent, columns: dict[str, tuple[str, int]]) -> ttk.Treeview:
    """columns = {id: (titulo, ancho)}"""
    frame = ctk.CTkFrame(parent, fg_color="transparent")
    tree = ttk.Treeview(frame, columns=list(columns), show="headings", selectmode="extended")
    for cid, (title, width) in columns.items():
        tree.heading(cid, text=title)
        tree.column(cid, width=width, anchor="w", stretch=True)
    sb = ctk.CTkScrollbar(frame, command=tree.yview)
    tree.configure(yscrollcommand=sb.set)
    tree.pack(side="left", fill="both", expand=True)
    sb.pack(side="right", fill="y")
    tree.container = frame
    return tree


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
        ctk.CTkLabel(self, text=text, text_color="white", wraplength=420, justify="left").pack(padx=14, pady=10)
        self.place(relx=0.99, rely=0.98, anchor="se")
        self.after(ms, self.destroy)


def text_box_get(box: ctk.CTkTextbox) -> str:
    return box.get("1.0", tk.END).rstrip("\n")


def text_box_set(box: ctk.CTkTextbox, value: str, readonly: bool = False) -> None:
    box.configure(state="normal")
    box.delete("1.0", tk.END)
    box.insert("1.0", value)
    if readonly:
        box.configure(state="disabled")
