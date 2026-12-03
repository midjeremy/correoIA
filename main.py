"""Punto de entrada de CorreoIA.

Argumentos:
  --minimized           arranca oculta en la bandeja (lo usa el inicio con Windows)
  --selftest [archivo]  comprueba que el ejecutable incluye todo lo necesario y termina
  --updated             (interno) se acaba de instalar una versión nueva
"""
import os
import subprocess
import sys
import traceback

RELAUNCH_FLAG = "CORREOIA_RELAUNCHED"


def ensure_clean_start() -> bool:
    """True si se puede seguir; False si se reabrió una copia limpia y esta debe terminar.

    Si una versión anterior de la app abrió esta copia heredando su carpeta temporal de
    PyInstaller (y la borró al cerrarse), faltarán componentes como _tkinter. En ese caso
    el .exe se vuelve a abrir solo, con un entorno limpio, una única vez.
    """
    try:
        import tkinter  # noqa: F401
        return True
    except ImportError:
        if not getattr(sys, "frozen", False) or os.environ.get(RELAUNCH_FLAG):
            raise
    from app.updater import independent_env

    env = independent_env()
    env[RELAUNCH_FLAG] = "1"
    detached = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([sys.executable, *sys.argv[1:]], env=env, close_fds=True,
                     creationflags=detached if sys.platform.startswith("win") else 0)
    return False


def main() -> None:
    if "--selftest" in sys.argv:
        from app import selftest

        i = sys.argv.index("--selftest")
        out = sys.argv[i + 1] if len(sys.argv) > i + 1 else None
        sys.exit(selftest.run(out))
    # Antes de tomar la instancia única: si hay que reabrir, la copia nueva debe poder arrancar
    if not ensure_clean_start():
        return
    try:
        from app import single_instance

        holder = {}

        def show_existing():
            win = holder.get("window")
            if win is not None:
                from app.ui.common import ui_call

                ui_call(None, win.show_window)  # desde el hilo del socket: a través de la cola

        server = single_instance.acquire(show_existing)
        if server is None:
            return  # ya había una copia abierta: se le pidió mostrarse

        from app.ui.main_window import MainWindow

        window = MainWindow(start_minimized="--minimized" in sys.argv, just_updated="--updated" in sys.argv)
        window.instance_server = server
        holder["window"] = window
        window.mainloop()
        # Ventana cerrada: guardar lo pendiente y terminar el proceso por completo, aunque quede algún
        # hilo secundario vivo. Así el .exe queda libre (si no, una actualización no puede reemplazarlo).
        try:
            window.service.db.flush()
        finally:
            if getattr(sys, "frozen", False):
                os._exit(0)
    except Exception:
        # En el .exe con --windowed no hay consola: guardamos el error en un archivo
        from app.paths import data_dir

        log = data_dir() / "error.log"
        log.write_text(traceback.format_exc(), encoding="utf-8")
        try:
            from tkinter import messagebox

            messagebox.showerror("CorreoIA", f"Ocurrió un error inesperado.\nDetalles en:\n{log}")
        except Exception:
            print(traceback.format_exc(), file=sys.stderr)
        raise


if __name__ == "__main__":
    main()
