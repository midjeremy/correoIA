"""Reglas automáticas propias: lista y editor."""
from __future__ import annotations

import customtkinter as ctk

from .. import rules as rulemod
from ..database import CATEGORIES, CATEGORY_LABELS
from .common import Toast, run_bg

MUTED = ("gray35", "gray65")
NO_CAT = "(no cambiar)"
SNOOZE_LABELS = {0: "No posponer", 1: "1 día", 3: "3 días", 7: "1 semana"}


class RuleEditor(ctk.CTkToplevel):
    """Crear o editar una regla. on_saved() se llama al guardar."""

    def __init__(self, app, rule: dict | None = None, on_saved=None, preset: dict | None = None):
        super().__init__(app)
        self.app = app
        self.rule = rule
        self.on_saved = on_saved
        self.title("Editar regla" if rule else "Nueva regla")
        self.geometry("720x600")
        self.transient(app)
        self.after(150, self.grab_set)
        data = rule or preset or {}

        ctk.CTkLabel(self, text="Nombre de la regla", anchor="w").pack(fill="x", padx=16, pady=(14, 2))
        self.name = ctk.CTkEntry(self, placeholder_text="Ej.: Boletas del banco")
        self.name.pack(fill="x", padx=16)
        if data.get("name"):
            self.name.insert(0, data["name"])

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=16, pady=(12, 4))
        ctk.CTkLabel(row, text="Si llega un correo que cumple", font=ctk.CTkFont(weight="bold")).pack(side="left")
        self.match = ctk.StringVar(value="todas" if data.get("match", "all") == "all" else "alguna")
        ctk.CTkSegmentedButton(row, values=["todas", "alguna"], variable=self.match).pack(side="left", padx=6)
        ctk.CTkLabel(row, text="de estas condiciones:", font=ctk.CTkFont(weight="bold")).pack(side="left")

        self.conds_box = ctk.CTkFrame(self, fg_color="transparent")
        self.conds_box.pack(fill="x", padx=16)
        self.cond_rows: list[dict] = []
        for c in data.get("conditions") or [{"field": "from", "value": ""}]:
            self.add_condition(c)
        ctk.CTkButton(self, text="+ Agregar condición", width=10, fg_color="transparent", border_width=1,
                      text_color=("gray10", "gray90"), command=self.add_condition).pack(anchor="w", padx=16, pady=4)

        ctk.CTkLabel(self, text="Entonces:", font=ctk.CTkFont(weight="bold"), anchor="w").pack(fill="x", padx=16,
                                                                                              pady=(12, 4))
        acts = data.get("actions") or {}
        box = ctk.CTkFrame(self, corner_radius=10)
        box.pack(fill="x", padx=16)
        r = ctk.CTkFrame(box, fg_color="transparent")
        r.pack(fill="x", padx=10, pady=(10, 4))
        ctk.CTkLabel(r, text="Categoría:").pack(side="left")
        self.cat = ctk.StringVar(value=CATEGORY_LABELS.get(acts.get("category")) if acts.get("category") else NO_CAT)
        ctk.CTkOptionMenu(r, variable=self.cat, values=[NO_CAT] + [CATEGORY_LABELS[c] for c in CATEGORIES],
                          width=180).pack(side="left", padx=6)
        ctk.CTkLabel(r, text="   Posponer:").pack(side="left")
        self.snooze = ctk.StringVar(value=SNOOZE_LABELS.get(int(acts.get("snooze_days") or 0), "No posponer"))
        ctk.CTkOptionMenu(r, variable=self.snooze, values=list(SNOOZE_LABELS.values()), width=130).pack(side="left", padx=6)
        r = ctk.CTkFrame(box, fg_color="transparent")
        r.pack(fill="x", padx=10, pady=(4, 10))
        self.notify = ctk.BooleanVar(value=bool(acts.get("notify")))
        self.read = ctk.BooleanVar(value=bool(acts.get("read")))
        self.archive = ctk.BooleanVar(value=bool(acts.get("archive")))
        ctk.CTkCheckBox(r, text="🔔 Avisarme", variable=self.notify).pack(side="left")
        ctk.CTkCheckBox(r, text="Marcar como leído en Gmail/Outlook", variable=self.read).pack(side="left", padx=14)
        ctk.CTkCheckBox(r, text="🗄 Archivar en Gmail/Outlook", variable=self.archive).pack(side="left")

        ctk.CTkLabel(self, anchor="w", justify="left", wraplength=680, text_color=MUTED, text=(
            "Las reglas se aplican a los correos nuevos, después del análisis, y ganan sobre la categoría de la IA "
            "(pero no sobre lo que moviste tú a mano). Archivar nunca borra: el correo queda en «Todos» de Gmail o "
            "en «Archivo» de Outlook.")).pack(fill="x", padx=16, pady=10)
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=16, pady=(0, 14), side="bottom")
        ctk.CTkButton(bar, text="Guardar regla", command=self.save).pack(side="right")
        ctk.CTkButton(bar, text="Cancelar", fg_color="transparent", border_width=1, text_color=("gray10", "gray90"),
                      command=self.destroy).pack(side="right", padx=8)

    def add_condition(self, c: dict | None = None) -> None:
        c = c or {"field": "subject", "value": ""}
        labels = {v: k for k, v in rulemod.FIELDS.items()}
        row = ctk.CTkFrame(self.conds_box, fg_color="transparent")
        row.pack(fill="x", pady=2)
        field = ctk.StringVar(value=rulemod.FIELDS.get(c.get("field"), "Asunto"))
        neg = ctk.StringVar(value="no contiene" if c.get("negate") else "contiene")
        value = ctk.CTkEntry(row, placeholder_text="texto (en adjunto: opcional, ej. .pdf)")
        ctk.CTkOptionMenu(row, variable=field, values=list(labels), width=160).pack(side="left")
        ctk.CTkOptionMenu(row, variable=neg, values=["contiene", "no contiene"], width=120).pack(side="left", padx=6)
        value.pack(side="left", fill="x", expand=True)
        if c.get("value"):
            value.insert(0, c["value"])
        item = {"frame": row, "field": field, "neg": neg, "value": value, "labels": labels}

        def remove():
            row.destroy()
            self.cond_rows.remove(item)

        ctk.CTkButton(row, text="✕", width=30, fg_color="transparent", text_color=("gray10", "gray90"),
                      command=remove).pack(side="left", padx=(6, 0))
        self.cond_rows.append(item)

    def collect(self) -> dict:
        cat = next((c for c in CATEGORIES if CATEGORY_LABELS[c] == self.cat.get()), "")
        snooze = next((d for d, label in SNOOZE_LABELS.items() if label == self.snooze.get()), 0)
        return {
            "name": self.name.get(), "enabled": (self.rule or {}).get("enabled", True),
            "match": "all" if self.match.get() == "todas" else "any",
            "conditions": [{"field": it["labels"][it["field"].get()], "value": it["value"].get(),
                            "negate": it["neg"].get() == "no contiene"} for it in self.cond_rows],
            "actions": {"category": cat, "notify": self.notify.get(), "read": self.read.get(),
                        "archive": self.archive.get(), "snooze_days": snooze},
        }

    def save(self) -> None:
        try:
            self.app.service.save_user_rule(self.collect(), (self.rule or {}).get("id"))
        except rulemod.RuleError as e:
            Toast(self, str(e), "error")
            return
        self.destroy()
        Toast(self.app, "Regla guardada. Se aplicará a los correos que lleguen.", "ok")
        if self.on_saved:
            self.on_saved()


class RulesDialog(ctk.CTkToplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Reglas automáticas propias")
        self.geometry("860x560")
        self.transient(app)
        self.after(150, self.grab_set)
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(head, text="⚡ Reglas propias", font=ctk.CTkFont(size=18, weight="bold")).pack(side="left")
        ctk.CTkButton(head, text="+ Nueva regla", width=120,
                      command=lambda: RuleEditor(self.app, on_saved=self.render)).pack(side="right")
        ctk.CTkLabel(self, anchor="w", justify="left", wraplength=820, text_color=MUTED, text=(
            "Ej.: «si el remitente contiene banco → Importante y avisarme», «si el asunto contiene newsletter → "
            "No importante y archivar». Se aplican en orden; si dos ponen categoría, gana la de más abajo.")
        ).pack(fill="x", padx=16)
        self.list = ctk.CTkScrollableFrame(self)
        self.list.pack(fill="both", expand=True, padx=16, pady=10)
        self.render()

    def render(self) -> None:
        for w in self.list.winfo_children():
            w.destroy()
        items = self.app.service.db.user_rules()
        if not items:
            ctk.CTkLabel(self.list, text="Aún no tienes reglas. Crea una con «+ Nueva regla» o desde un correo en la "
                                         "Bandeja (botón «⚡ Regla»).", text_color=MUTED).pack(anchor="w", pady=10)
        for r in items:
            card = ctk.CTkFrame(self.list, corner_radius=10, fg_color=("gray88", "gray19"))
            card.pack(fill="x", pady=4)
            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(8, 0))
            sw = ctk.CTkSwitch(top, text=r["name"], font=ctk.CTkFont(weight="bold"))
            sw.configure(command=lambda rid=r["id"], s=sw: self.app.service.db.update_user_rule(rid, enabled=bool(s.get())))
            if r.get("enabled", True):
                sw.select()
            sw.pack(side="left")
            ctk.CTkButton(top, text="Eliminar", width=70, fg_color="#c92a2a", hover_color="#a61e1e",
                          command=lambda rid=r["id"]: self.delete(rid)).pack(side="right")
            ctk.CTkButton(top, text="Editar", width=60,
                          command=lambda x=r: RuleEditor(self.app, x, on_saved=self.render)).pack(side="right", padx=6)
            if (r.get("actions") or {}).get("category"):
                ctk.CTkButton(top, text="Aplicar a los guardados", width=10, fg_color="transparent", border_width=1,
                              text_color=("gray10", "gray90"),
                              command=lambda rid=r["id"]: self.apply_existing(rid)).pack(side="right")
            hits = int(r.get("hits") or 0)
            ctk.CTkLabel(card, text=rulemod.describe(r) + (f"   ·   usada {hits} {'vez' if hits == 1 else 'veces'}"
                                                           if hits else ""),
                         anchor="w", justify="left", wraplength=780, text_color=MUTED).pack(fill="x", padx=10, pady=(2, 8))

    def delete(self, rule_id: str) -> None:
        self.app.service.db.remove_user_rule(rule_id)
        self.render()

    def apply_existing(self, rule_id: str) -> None:
        def done(n):
            Toast(self, f"Se cambió la categoría de {n} correo{'s' if n != 1 else ''}." if n else
                  "Ningún correo guardado cambió.", "ok")
            self.app.refresh_all()

        run_bg(self, lambda: self.app.service.apply_rule_to_existing(rule_id), done)


def preset_from_email(e: dict) -> dict:
    from ..ai import sender_address

    addr = sender_address(e.get("from", "")) or e.get("from", "")
    return {"name": f"Correos de {addr}"[:60], "match": "all",
            "conditions": [{"field": "from", "value": addr}], "actions": {"category": e.get("category") or ""}}
