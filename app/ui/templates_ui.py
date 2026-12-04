"""Plantillas de correo y firma por cuenta."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from .. import mailmerge
from .. import signature as sigmod
from .common import Toast, account_label, text_box_get, text_box_set

MUTED = ("gray35", "gray65")


# ------------------------------------------------------------------ plantillas
def templates_menu(anchor, app, on_pick, on_save=None) -> None:
    """Menú desplegable bajo `anchor`: usar una plantilla, guardar la actual o administrarlas."""
    menu = tk.Menu(anchor, tearoff=0)
    items = app.service.db.templates()
    for t in items:
        menu.add_command(label=t["name"][:60], command=lambda x=t: on_pick(x))
    if not items:
        menu.add_command(label="(todavía no tienes plantillas)", state="disabled")
    menu.add_separator()
    if on_save:
        menu.add_command(label="💾  Guardar este correo como plantilla…", command=on_save)
    menu.add_command(label="⚙  Administrar plantillas…", command=lambda: TemplatesDialog(app, on_use=on_pick))
    menu.tk_popup(anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height())


def save_as_template(app, subject: str, body: str, parent=None) -> dict | None:
    if not subject.strip() and not body.strip():
        Toast(app, "Escribe un asunto o un mensaje para guardarlo como plantilla.", "info")
        return None
    dlg = ctk.CTkInputDialog(title="Guardar plantilla", text="Nombre de la plantilla (por ejemplo: «Cotización»):")
    name = (dlg.get_input() or "").strip()
    if not name:
        return None
    db = app.service.db
    old = next((t for t in db.templates() if t["name"].lower() == name.lower()), None)
    if old:
        if not messagebox.askyesno("Guardar plantilla", f"Ya existe «{old['name']}». ¿Reemplazarla?",
                                   parent=parent or app):
            return None
        db.update_template(old["id"], subject=subject, body=body)
        tpl = {**old, "subject": subject, "body": body}
    else:
        tpl = db.add_template(name, subject, body)
    Toast(app, f"Plantilla «{tpl['name']}» guardada.", "ok")
    return tpl


class TemplateVarsDialog(ctk.CTkToplevel):
    """Pide el valor de las variables propias de una plantilla ({nombre}, {monto}…)."""

    def __init__(self, app, names: list[str], on_done):
        super().__init__(app)
        self.on_done = on_done
        self.title("Completar plantilla")
        self.geometry(f"400x{170 + 62 * min(len(names), 8)}")
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="Esta plantilla tiene datos para completar:", anchor="w").pack(
            fill="x", padx=20, pady=(14, 4))
        box = ctk.CTkScrollableFrame(self, fg_color="transparent") if len(names) > 8 else \
            ctk.CTkFrame(self, fg_color="transparent")
        box.pack(fill="both", expand=True, padx=12)
        self.entries: dict[str, ctk.CTkEntry] = {}
        for n in names:
            ctk.CTkLabel(box, text="{" + n + "}", anchor="w").pack(fill="x", padx=8, pady=(6, 0))
            ent = ctk.CTkEntry(box)
            ent.pack(fill="x", padx=8)
            self.entries[n] = ent
        ctk.CTkLabel(self, text="Lo que dejes vacío queda como {variable} para que lo completes después.",
                     text_color=MUTED, wraplength=360, justify="left", anchor="w").pack(fill="x", padx=20, pady=(8, 0))
        ctk.CTkButton(self, text="Usar plantilla", command=self.done).pack(pady=12)
        first = next(iter(self.entries.values()), None)
        if first:
            self.after(150, first.focus_set)
        self.bind("<Return>", lambda _e: self.done())

    def done(self) -> None:
        values = {n: e.get().strip() for n, e in self.entries.items() if e.get().strip()}
        self.destroy()
        self.on_done(values)


def fill_template(app, tpl: dict, on_ready, ask_vars: bool = True) -> None:
    """Llama on_ready(asunto, cuerpo) con las variables propias completadas (si ask_vars)."""
    names = mailmerge.custom_vars(tpl.get("subject", ""), tpl.get("body", "")) if ask_vars else []
    if not names:
        on_ready(tpl.get("subject", ""), tpl.get("body", ""))
        return
    TemplateVarsDialog(app, names, lambda values: on_ready(mailmerge.fill(tpl.get("subject", ""), values),
                                                           mailmerge.fill(tpl.get("body", ""), values)))


class TemplatesDialog(ctk.CTkToplevel):
    """Crear, editar y borrar plantillas."""

    def __init__(self, app, on_use=None):
        super().__init__(app)
        self.app, self.on_use = app, on_use
        self.title("Plantillas de correo")
        self.geometry("820x520")
        self.minsize(700, 420)
        self.transient(app)
        self.after(100, self.grab_set)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.current: str | None = None

        left = ctk.CTkFrame(self, width=230)
        left.grid(row=0, column=0, sticky="nsw", padx=(12, 6), pady=12)
        left.grid_propagate(False)
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(left, text="＋ Nueva plantilla", command=self.new).grid(row=0, column=0, sticky="ew", padx=8, pady=8)
        self.listbox = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self.listbox.grid(row=1, column=0, sticky="nsew")

        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=12)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(5, weight=1)
        ctk.CTkLabel(right, text="Nombre", anchor="w").grid(row=0, column=0, sticky="ew")
        self.name = ctk.CTkEntry(right)
        self.name.grid(row=1, column=0, sticky="ew")
        ctk.CTkLabel(right, text="Asunto", anchor="w").grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.subject = ctk.CTkEntry(right)
        self.subject.grid(row=3, column=0, sticky="ew")
        ctk.CTkLabel(right, anchor="w", justify="left", text_color=MUTED, wraplength=520, text=(
            "Mensaje. Puedes usar variables: {nombre}, {monto} o las que quieras (al usar la plantilla en Redactar "
            "se te piden; en el envío masivo salen de las columnas del Excel). {fecha} {hora} {dia} {mes} {anio} "
            "se completan solas al enviar.")).grid(row=4, column=0, sticky="ew", pady=(8, 2))
        self.body = ctk.CTkTextbox(right, wrap="word")
        self.body.grid(row=5, column=0, sticky="nsew")
        btns = ctk.CTkFrame(right, fg_color="transparent")
        btns.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        self.del_btn = ctk.CTkButton(btns, text="Eliminar", width=90, fg_color="#c92a2a", hover_color="#a61e1e",
                                     command=self.delete)
        self.del_btn.pack(side="left")
        if on_use:
            ctk.CTkButton(btns, text="Usar", width=90, fg_color="#7048e8", hover_color="#5f3dc4",
                          command=self.use).pack(side="right", padx=(6, 0))
        ctk.CTkButton(btns, text="Guardar", width=100, command=self.save).pack(side="right")
        self.render_list()
        items = app.service.db.templates()
        self.select(items[0]) if items else self.new()

    def render_list(self) -> None:
        for w in self.listbox.winfo_children():
            w.destroy()
        items = self.app.service.db.templates()
        if not items:
            ctk.CTkLabel(self.listbox, text="Sin plantillas todavía.", text_color=MUTED).pack(pady=10)
        for t in items:
            selected = t["id"] == self.current
            ctk.CTkButton(self.listbox, text=t["name"][:30], anchor="w",
                          fg_color=("gray75", "gray30") if selected else "transparent",
                          text_color=("gray10", "gray90"), hover_color=("gray80", "gray25"),
                          command=lambda x=t: self.select(x)).pack(fill="x", pady=1)

    def _fill(self, t: dict) -> None:
        for ent, value in ((self.name, t.get("name", "")), (self.subject, t.get("subject", ""))):
            ent.delete(0, "end")
            ent.insert(0, value)
        text_box_set(self.body, t.get("body", ""))

    def select(self, t: dict) -> None:
        self.current = t["id"]
        self._fill(t)
        self.del_btn.configure(state="normal")
        self.render_list()

    def new(self) -> None:
        self.current = None
        self._fill({})
        self.del_btn.configure(state="disabled")
        self.render_list()
        self.name.focus_set()

    def _values(self) -> dict | None:
        name = self.name.get().strip()
        if not name:
            Toast(self.app, "Ponle un nombre a la plantilla.", "error")
            return None
        return {"name": name, "subject": self.subject.get(), "body": text_box_get(self.body)}

    def save(self) -> dict | None:
        v = self._values()
        if not v:
            return None
        db = self.app.service.db
        same = next((t for t in db.templates() if t["name"].lower() == v["name"].lower() and t["id"] != self.current),
                    None)
        if same:
            Toast(self.app, f"Ya hay otra plantilla llamada «{same['name']}».", "error")
            return None
        if self.current:
            db.update_template(self.current, **v)
            tpl = {"id": self.current, **v}
        else:
            tpl = db.add_template(**v)
            self.current = tpl["id"]
        self.del_btn.configure(state="normal")
        self.render_list()
        Toast(self.app, f"Plantilla «{v['name']}» guardada.", "ok")
        return tpl

    def delete(self) -> None:
        if not self.current:
            return
        if not messagebox.askyesno("Eliminar plantilla", f"¿Eliminar «{self.name.get().strip()}»?", parent=self):
            return
        self.app.service.db.remove_template(self.current)
        items = self.app.service.db.templates()
        self.current = None
        self.select(items[0]) if items else self.new()

    def use(self) -> None:
        tpl = self.save() if self.name.get().strip() else None
        if tpl and self.on_use:
            self.destroy()
            self.on_use(tpl)


# ------------------------------------------------------------------ firma
class SignatureDialog(ctk.CTkToplevel):
    def __init__(self, app, account: dict, on_saved=None):
        super().__init__(app)
        self.app, self.account, self.on_saved = app, account, on_saved
        sig = sigmod.clean(account.get("signature"))
        self.title(f"Firma de {account_label(account)}")
        self.geometry("560x470")
        self.transient(app)
        self.after(100, self.grab_set)
        ctk.CTkLabel(self, text="Firma", font=ctk.CTkFont(size=18, weight="bold"), anchor="w").pack(
            fill="x", padx=20, pady=(14, 0))
        ctk.CTkLabel(self, anchor="w", justify="left", text_color=MUTED, wraplength=520, text=(
            "Se agrega al final de los correos que envías desde esta cuenta (antes del texto citado si es una "
            "respuesta). Puedes desactivarla en cada correo.")).pack(fill="x", padx=20)
        self.text = ctk.CTkTextbox(self, height=130, wrap="word")
        self.text.pack(fill="x", padx=20, pady=(8, 4))
        text_box_set(self.text, sig["text"] or (account.get("name") or ""))
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=4)
        self.formatted = ctk.CTkSwitch(row, text="Con formato (nombre en negrita y color, enlaces)",
                                       command=self.update_preview)
        self.formatted.pack(side="left")
        if sig["formatted"]:
            self.formatted.select()
        self.color = ctk.StringVar(value=sig["color"])
        self.color_menu = ctk.CTkOptionMenu(row, variable=self.color, values=list(sigmod.COLORS), width=110,
                                            command=lambda _v: self.update_preview())
        self.color_menu.pack(side="right")
        ctk.CTkLabel(self, text="Vista previa", anchor="w", font=ctk.CTkFont(weight="bold")).pack(
            fill="x", padx=20, pady=(10, 2))
        self.preview = ctk.CTkFrame(self, fg_color=("white", "gray92"), corner_radius=8)
        self.preview.pack(fill="x", padx=20)
        self.prev_line = ctk.CTkFrame(self.preview, height=2, fg_color="#1c7ed6")
        self.prev_line.pack(fill="x", padx=12, pady=(12, 6))
        self.prev_name = ctk.CTkLabel(self.preview, text="", anchor="w", justify="left")
        self.prev_name.pack(fill="x", padx=12)
        self.prev_rest = ctk.CTkLabel(self.preview, text="", anchor="w", justify="left", text_color="#555555",
                                      wraplength=480)
        self.prev_rest.pack(fill="x", padx=12, pady=(0, 12))
        self.text.bind("<KeyRelease>", lambda _e: self.update_preview())
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=20, pady=14)
        ctk.CTkButton(btns, text="Quitar firma", width=110, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.remove).pack(side="left")
        ctk.CTkButton(btns, text="Guardar", width=120, command=self.save).pack(side="right")
        self.update_preview()

    def _sig(self) -> dict:
        return sigmod.clean({"text": text_box_get(self.text), "formatted": bool(self.formatted.get()),
                             "color": self.color.get()})

    def update_preview(self) -> None:
        sig = self._sig()
        lines = sig["text"].split("\n") if sig["text"] else ["(sin firma)"]
        rest = "\n".join(lines[1:])
        for w in (self.prev_line, self.prev_name, self.prev_rest):
            w.pack_forget()
        if sig["formatted"]:
            color = sigmod.COLORS[sig["color"]]
            self.color_menu.configure(state="normal")
            self.prev_line.configure(fg_color=color)
            self.prev_line.pack(fill="x", padx=12, pady=(12, 6))
            self.prev_name.configure(text=lines[0], text_color=color, font=ctk.CTkFont(size=15, weight="bold"))
            self.prev_name.pack(fill="x", padx=12)
            self.prev_rest.configure(text=rest, text_color="#555555")
        else:
            self.color_menu.configure(state="disabled")
            self.prev_name.configure(text=lines[0], text_color="#222222", font=ctk.CTkFont(size=13))
            self.prev_name.pack(fill="x", padx=12, pady=(12, 0))
            self.prev_rest.configure(text=rest, text_color="#222222")
        if rest:
            self.prev_rest.pack(fill="x", padx=12, pady=(0, 12))
        else:
            self.prev_name.pack_configure(pady=(0, 12) if sig["formatted"] else (12, 12))

    def save(self) -> None:
        sig = self._sig()
        self.app.service.db.update_account(self.account["id"], signature=sig)
        Toast(self.app, "Firma guardada." if sig["text"].strip() else "Firma quitada.", "ok")
        self.destroy()
        if self.on_saved:
            self.on_saved()

    def remove(self) -> None:
        text_box_set(self.text, "")
        self.save()
