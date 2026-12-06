"""Barras de desplazamiento estables y desplazamiento suave.

CustomTkinter trae tres comportamientos que deforman la vista al desplazarse:

1. Los cuadros de texto (CTkTextbox) muestran y esconden su barra cada 0,2 s según haga falta. Al
   aparecer, el texto se angosta y se reacomoda; si justo queda en el límite, la barra parpadea sin
   parar y el texto salta de un lado a otro.
2. Los paneles con desplazamiento (CTkScrollableFrame) mueven el contenido de a pocos píxeles y
   Windows lo redibuja por partes, lo que se ve como "arrastre" o imagen cortada. Con un panel corto,
   el contenido podía quedar movido y dejar un espacio vacío arriba.
3. Las barras siempre dibujan el "botón" aunque no haya nada que desplazar.

install() corrige los tres para toda la app: la barra del texto queda fija (el ancho no cambia), el
botón de la barra se oculta cuando todo cabe, y la rueda del mouse desplaza en pasos parejos, sin
pasarse de los bordes y redibujando todo de una vez.
"""
from __future__ import annotations

import sys

import customtkinter as ctk

WHEEL_STEP_PX = 48   # píxeles por "clic" de la rueda del mouse
_installed = False


# ------------------------------------------------------------------ 1. barra del cuadro de texto fija
def _textbox_scrollbars(self, event=None, continue_loop: bool = False):
    """Reemplaza el chequeo periódico: la barra vertical queda siempre en su lugar (sin bucle)."""
    if not getattr(self, "_scrollbars_activated", False):
        return
    if not self._y_scrollbar.winfo_ismapped() or self._hide_y_scrollbar:
        self._hide_y_scrollbar = False
        self._create_grid_for_text_and_scrollbars(re_grid_y_scrollbar=True)
    # La horizontal solo existe si el texto no se ajusta a la línea (casi nunca en esta app)
    want_x = str(self._textbox.cget("wrap")) == "none" and self._textbox.xview() != (0.0, 1.0)
    if want_x != (not self._hide_x_scrollbar):
        self._hide_x_scrollbar = not want_x
        self._create_grid_for_text_and_scrollbars(re_grid_x_scrollbar=True)


# ------------------------------------------------------------------ 2. botón de la barra solo si hace falta
_orig_scrollbar_draw = ctk.CTkScrollbar._draw


def _scrollbar_draw(self, no_color_updates=False):
    _orig_scrollbar_draw(self, no_color_updates)
    full = self._start_value <= 0.0 and self._end_value >= 1.0
    self._canvas.itemconfigure("scrollbar_parts", state="hidden" if full else "normal")


# ------------------------------------------------------------------ 3. desplazamiento suave en paneles
def wheel_pixels(delta: int, platform: str = sys.platform, num: int = 0) -> int:
    """Píxeles a desplazar por un evento de rueda (positivo = hacia abajo)."""
    if platform.startswith("win"):
        steps = delta / 120  # un clic de rueda = 120; los touchpads mandan fracciones
    elif platform == "darwin":
        steps = delta / 3
    else:
        steps = 1 if num == 4 else -1
    px = -round(steps * WHEEL_STEP_PX)
    if px == 0 and steps:
        px = -1 if steps > 0 else 1
    return px


def _content_fits(canvas) -> bool:
    first, last = canvas.yview()
    return first <= 0.0 and last >= 1.0


def _frame_wheel(self, event):
    if not self._check_if_valid_scroll(event.widget):
        return
    canvas = self._parent_canvas
    horizontal = self._shift_pressed or self._orientation == "horizontal"
    view = canvas.xview if horizontal else canvas.yview
    first, last = view()
    if first <= 0.0 and last >= 1.0:
        return  # todo cabe: no se mueve nada
    px = wheel_pixels(getattr(event, "delta", 0), num=getattr(event, "num", 0))
    if (px < 0 and first <= 0.0) or (px > 0 and last >= 1.0):
        return  # ya está en el borde
    (canvas.xview_scroll if horizontal else canvas.yview_scroll)(px, "units")
    canvas.update_idletasks()  # redibuja todo junto: sin imagen cortada al desplazarse


def _frame_increments(self):
    self._parent_canvas.configure(xscrollincrement=1, yscrollincrement=1)


def _fix_region(frame) -> None:
    """La zona desplazable mide lo que pide el contenido (nunca menos que el panel); si el contenido
    cabe entero, vuelve arriba en vez de quedar desplazado con un hueco."""
    canvas = frame._parent_canvas
    try:
        if frame._orientation == "vertical":
            width = canvas.winfo_width()
            req, view = frame.winfo_reqheight(), canvas.winfo_height()
            # Contenido corto: ocupa todo el panel. Largo: su tamaño natural (así crece al instante)
            canvas.itemconfigure(frame._create_window_id, height=view if req < view else 0)
            height = max(req, view)
            canvas.configure(scrollregion=(0, 0, width, height))
            if frame.winfo_reqheight() <= canvas.winfo_height() and canvas.yview()[0] > 0:
                canvas.yview_moveto(0)
        else:
            width = max(frame.winfo_reqwidth(), canvas.winfo_width())
            canvas.configure(scrollregion=(0, 0, width, canvas.winfo_height()))
            if frame.winfo_reqwidth() <= canvas.winfo_width() and canvas.xview()[0] > 0:
                canvas.xview_moveto(0)
    except Exception:  # noqa: BLE001 - el panel se está cerrando
        pass


def _schedule_fix(frame) -> None:
    # Se espera a que Tk termine de acomodar el contenido (si no, se lee el tamaño anterior)
    if not getattr(frame, "_fix_pending", False):
        frame._fix_pending = True

        def run():
            frame._fix_pending = False
            _fix_region(frame)

        try:
            frame.after_idle(run)
        except Exception:  # noqa: BLE001
            frame._fix_pending = False


_orig_frame_init = ctk.CTkScrollableFrame.__init__


def _watch_size(frame) -> None:
    """Tk no avisa cuando el contenido se achica: se revisa el tamaño pedido cada 0,4 s (solo un número)."""
    try:
        if not frame.winfo_exists():
            return
        size = (frame.winfo_reqwidth(), frame.winfo_reqheight(), frame._parent_canvas.winfo_height())
        if size != getattr(frame, "_last_size", None):
            frame._last_size = size
            _fix_region(frame)
        frame.after(400, lambda: _watch_size(frame))
    except Exception:  # noqa: BLE001 - el panel se cerró
        pass


def _frame_init(self, *args, **kwargs):
    _orig_frame_init(self, *args, **kwargs)
    self.bind("<Configure>", lambda _e: _schedule_fix(self), add="+")
    self._parent_canvas.bind("<Configure>", lambda _e: _schedule_fix(self), add="+")
    self.after(400, lambda: _watch_size(self))


_orig_textbox_init = ctk.CTkTextbox.__init__


def _textbox_init(self, *args, **kwargs):
    _orig_textbox_init(self, *args, **kwargs)
    _textbox_scrollbars(self)  # la barra aparece desde el primer momento, no 50 ms después


def install() -> None:
    """Aplica las correcciones a toda la app (una sola vez, antes de crear las ventanas)."""
    global _installed
    if _installed:
        return
    ctk.CTkTextbox._check_if_scrollbars_needed = _textbox_scrollbars
    ctk.CTkTextbox.__init__ = _textbox_init
    ctk.CTkScrollbar._draw = _scrollbar_draw
    ctk.CTkScrollableFrame._mouse_wheel_all = _frame_wheel
    ctk.CTkScrollableFrame._set_scroll_increments = _frame_increments
    ctk.CTkScrollableFrame.__init__ = _frame_init
    _installed = True
