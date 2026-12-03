"""Icono en la bandeja del sistema (junto al reloj de Windows)."""
from __future__ import annotations

import threading

from PIL import Image, ImageDraw


def make_icon_image(size: int = 64, badge: bool = False) -> Image.Image:
    """Dibuja el icono (un sobre) para no depender de archivos externos."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    s = size / 64
    d.rounded_rectangle([2 * s, 2 * s, 62 * s, 62 * s], radius=14 * s, fill=(59, 91, 219, 255))
    d.rectangle([13 * s, 20 * s, 51 * s, 45 * s], fill=(255, 255, 255, 255))
    d.line([13 * s, 20 * s, 32 * s, 35 * s, 51 * s, 20 * s], fill=(59, 91, 219, 255), width=max(1, int(3 * s)))
    if badge:  # punto rojo: hay correos importantes sin ver
        d.ellipse([42 * s, 2 * s, 62 * s, 22 * s], fill=(229, 72, 77, 255), outline=(255, 255, 255, 255),
                  width=max(1, int(2 * s)))
    return img


class TrayIcon:
    """Envuelve pystray. Las acciones se reenvían al hilo de Tk con root.after."""

    def __init__(self, root, on_show, on_sync, on_quit) -> None:
        self.root = root
        self.available = False
        self._icon = None
        import sys

        if not sys.platform.startswith("win"):
            # En Linux/Mac la bandeja no siempre existe; sin ella, ocultar la ventana la dejaría inaccesible
            return
        try:
            import pystray
        except Exception:  # noqa: BLE001
            return

        def ui(callback):
            from .ui.common import ui_call

            return lambda _icon=None, _item=None: ui_call(None, callback)  # desde el hilo de la bandeja

        menu = pystray.Menu(
            pystray.MenuItem("Abrir CorreoIA", ui(on_show), default=True),  # clic izquierdo en el icono
            pystray.MenuItem("Revisar correos ahora", ui(on_sync)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Salir", ui(on_quit)),
        )
        try:
            self._icon = pystray.Icon("CorreoIA", make_icon_image(), "CorreoIA", menu)
            threading.Thread(target=self._icon.run, daemon=True, name="bandeja").start()
            self.available = True
        except Exception:  # noqa: BLE001 - sin bandeja disponible (p. ej. Linux sin entorno)
            self._icon = None

    def notify(self, message: str, title: str = "CorreoIA") -> None:
        if self._icon is not None:
            try:
                self._icon.notify(message, title)
            except Exception:  # noqa: BLE001
                pass

    def set_badge(self, on: bool, tooltip: str = "CorreoIA") -> None:
        if self._icon is not None:
            try:
                self._icon.icon = make_icon_image(badge=on)
                self._icon.title = tooltip
            except Exception:  # noqa: BLE001
                pass

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:  # noqa: BLE001
                pass
