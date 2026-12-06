"""1.7.1: barras de desplazamiento estables y desplazamiento parejo, sin deformar la vista."""
import types

import pytest

import app.ui  # noqa: F401  (aplica las correcciones)
import customtkinter as ctk
from app.ui import scrolling

LONG = "\n".join(f"Línea {i} con algo de texto para ocupar espacio" for i in range(200))


@pytest.fixture
def root():
    r = ctk.CTk()
    r.geometry("500x400")
    yield r
    r.destroy()


def _settle(r, ms=350):
    r.after(ms, r.quit)
    r.mainloop()


def test_wheel_pixels():
    assert scrolling.wheel_pixels(-120, "win32") == scrolling.WHEEL_STEP_PX      # rueda hacia abajo
    assert scrolling.wheel_pixels(120, "win32") == -scrolling.WHEEL_STEP_PX
    assert scrolling.wheel_pixels(-240, "win32") == 2 * scrolling.WHEEL_STEP_PX
    assert scrolling.wheel_pixels(-1, "win32") == 1                               # touchpad: nunca 0
    assert scrolling.wheel_pixels(0, "linux", num=5) == scrolling.WHEEL_STEP_PX
    assert scrolling.wheel_pixels(0, "linux", num=4) == -scrolling.WHEEL_STEP_PX


def test_textbox_scrollbar_is_fixed_and_text_width_does_not_change(root):
    box = ctk.CTkTextbox(root, wrap="word")
    box.pack(fill="both", expand=True)
    box.insert("1.0", "corto")
    _settle(root)
    assert box._y_scrollbar.winfo_ismapped() and not box._x_scrollbar.winfo_ismapped()
    width_short = box._textbox.winfo_width()
    box.insert("end", LONG)
    _settle(root)
    assert box._y_scrollbar.winfo_ismapped()
    assert box._textbox.winfo_width() == width_short  # el texto no se angosta ni salta
    box.delete("1.0", "end")
    _settle(root)
    assert box._y_scrollbar.winfo_ismapped() and box._textbox.winfo_width() == width_short


def test_scrollbar_button_hidden_when_everything_fits(root):
    sb = ctk.CTkScrollbar(root)
    sb.pack()
    sb.set(0, 1)
    assert sb._canvas.itemcget("scrollbar_parts", "state") == "hidden"
    sb.set(0.2, 0.6)
    assert sb._canvas.itemcget("scrollbar_parts", "state") == "normal"


def _wheel(frame, down=True):
    ev = types.SimpleNamespace(widget=frame._parent_canvas, delta=-120 if down else 120, num=5 if down else 4)
    frame._mouse_wheel_all(ev)


def test_short_panel_does_not_move(root):
    frame = ctk.CTkScrollableFrame(root)
    frame.pack(fill="both", expand=True)
    ctk.CTkLabel(frame, text="poco contenido").pack()
    _settle(root)
    _wheel(frame)
    assert frame._parent_canvas.yview()[0] == 0.0


def test_long_panel_scrolls_evenly_and_stops_at_edges(root):
    frame = ctk.CTkScrollableFrame(root)
    frame.pack(fill="both", expand=True)
    labels = [ctk.CTkLabel(frame, text=f"Fila {i}") for i in range(80)]
    for lb in labels:
        lb.pack(anchor="w")
    _settle(root)
    canvas = frame._parent_canvas
    _wheel(frame, down=False)
    assert canvas.yview()[0] == 0.0          # arriba del todo: no se pasa del borde
    _wheel(frame)
    assert canvas.canvasy(0) == scrolling.WHEEL_STEP_PX
    for _ in range(500):
        _wheel(frame)
    assert canvas.yview()[1] == 1.0
    bottom = canvas.canvasy(0)
    _wheel(frame)
    assert canvas.canvasy(0) == bottom       # abajo del todo: no se pasa
    # si el contenido se achica, el panel vuelve arriba en vez de quedar con un hueco
    for lb in labels[3:]:
        lb.destroy()
    _settle(root, 900)
    assert canvas.yview() == (0.0, 1.0)
    # y si vuelve a crecer, se puede desplazar de nuevo
    for i in range(80):
        ctk.CTkLabel(frame, text=f"Nueva {i}").pack(anchor="w")
    _settle(root, 900)
    _wheel(frame)
    assert canvas.canvasy(0) == scrolling.WHEEL_STEP_PX
