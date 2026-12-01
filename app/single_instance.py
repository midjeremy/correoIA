"""Evita que se abran dos copias de la app.

La primera copia escucha en un puerto local. Si se abre una segunda copia
(por ejemplo, haciendo doble clic en el .exe con la app ya en la bandeja),
esta avisa a la primera para que muestre su ventana y se cierra.
"""
from __future__ import annotations

import socket
import threading

PORT = 47653  # puerto local fijo, solo accesible desde este PC
_MESSAGE = b"CORREOIA_SHOW"
_ACK = b"CORREOIA_OK"  # respuesta: confirma que al otro lado está CorreoIA y no otro programa


def notify_existing() -> bool:
    """True si ya había una copia abierta (y se le pidió mostrarse)."""
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1) as s:
            s.sendall(_MESSAGE)
            s.settimeout(2)
            return s.recv(64) == _ACK
    except OSError:
        return False


class InstanceServer:
    def __init__(self, on_show) -> None:
        self.on_show = on_show
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: ningún otro programa puede "robar" el puerto
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:  # Linux/Mac: permite reabrir enseguida tras cerrar la app (estado TIME_WAIT)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", PORT))
        self.sock.listen(2)
        threading.Thread(target=self._serve, daemon=True, name="instancia-unica").start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(2)
                try:
                    if conn.recv(64) == _MESSAGE:
                        conn.sendall(_ACK)
                        self.on_show()
                except OSError:
                    pass

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


class _NoServer:
    def close(self) -> None:
        pass


def acquire(on_show):
    """Devuelve un servidor si esta es la única copia; None si ya hay otra copia de CorreoIA abierta."""
    if notify_existing():
        return None
    try:
        return InstanceServer(on_show)
    except OSError:
        # El puerto lo usa otro programa (no CorreoIA): se abre igual, sin protección de copia única
        return _NoServer()
