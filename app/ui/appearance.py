"""Apariencia: tema (oscuro/claro/sistema), tamaño de la letra y color de acento."""
from __future__ import annotations

import customtkinter as ctk

THEMES = {"Oscuro": "dark", "Claro": "light", "Sistema": "system"}
SIZES = {"Pequeña": 0.9, "Normal": 1.0, "Grande": 1.15, "Muy grande": 1.3}
# nombre -> (claro, oscuro, hover claro, hover oscuro)
ACCENTS = {
    "Azul": ("#3a7ebf", "#1f538d", "#325882", "#14375e"),
    "Morado": ("#7048e8", "#5f3dc4", "#5f3dc4", "#4c2fa3"),
    "Verde": ("#2f9e44", "#2b8a3e", "#2b8a3e", "#1f6b30"),
    "Naranja": ("#e8590c", "#d9480f", "#d9480f", "#b03a0b"),
    "Rosa": ("#d6336c", "#c2255c", "#c2255c", "#9c1d4a"),
    "Turquesa": ("#1098ad", "#0c8599", "#0c8599", "#0a6b7c"),
}
# Color fuerte (para gráficos y selección de la lista) de cada acento
ACCENT_STRONG = {"Azul": "#4c6ef5", "Morado": "#845ef7", "Verde": "#40c057", "Naranja": "#fd7e14",
                 "Rosa": "#e64980", "Turquesa": "#15aabf"}
DEFAULT_ACCENT = "Azul"

_state = {"scale": 1.0, "accent": DEFAULT_ACCENT}


def theme_label(value: str) -> str:
    return next((k for k, v in THEMES.items() if v == value), "Oscuro")


def size_label(scale: float) -> str:
    return min(SIZES, key=lambda k: abs(SIZES[k] - float(scale or 1.0)))


def accent_name(name: str | None) -> str:
    return name if name in ACCENTS else DEFAULT_ACCENT


def accent_color(name: str | None = None) -> str:
    return ACCENT_STRONG[accent_name(name or _state["accent"])]


def scale() -> float:
    return _state["scale"]


def apply_accent(name: str | None) -> None:
    """Cambia los colores por defecto de los controles. Los creados después lo toman de inmediato."""
    name = accent_name(name)
    _state["accent"] = name
    light, dark, hl, hd = ACCENTS[name]
    t = ctk.ThemeManager.theme
    if not t:
        return
    pair, hover = [light, dark], [hl, hd]

    def put(widget: str, **values) -> None:
        if widget in t:
            for k, v in values.items():
                if k in t[widget]:
                    t[widget][k] = v

    put("CTkButton", fg_color=pair, hover_color=hover)
    put("CTkCheckBox", fg_color=pair, hover_color=hover)
    put("CTkSwitch", progress_color=pair)
    put("CTkRadioButton", fg_color=pair, hover_color=hover)
    put("CTkProgressBar", progress_color=pair)
    put("CTkSlider", button_color=pair, button_hover_color=hover)
    put("CTkOptionMenu", fg_color=pair, button_color=hover, button_hover_color=hover)
    put("CTkSegmentedButton", selected_color=pair, selected_hover_color=hover)


def apply_scale(value: float) -> None:
    value = float(value or 1.0)
    value = min(max(value, 0.8), 1.5)
    _state["scale"] = value
    ctk.set_widget_scaling(value)


def apply_startup(settings: dict) -> None:
    """Se llama antes de crear la ventana."""
    ctk.set_appearance_mode(settings.get("theme", "dark"))
    ctk.set_default_color_theme("blue")
    apply_accent(settings.get("accent_color"))
    apply_scale(settings.get("ui_scale", 1.0))
