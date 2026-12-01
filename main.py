"""Punto de entrada de CorreoIA.

Argumentos:
  --minimized           arranca oculta en la bandeja (lo usa el inicio con Windows)
  --selftest [archivo]  comprueba que el ejecutable incluye todo lo necesario y termina
  --updated             (interno) se acaba de instalar una versión nueva
"""
import sys
import traceback


def main() -> None:
    if "--selftest" in sys.argv:
        from app import selftest

        i = sys.argv.index("--selftest")
        out = sys.argv[i + 1] if len(sys.argv) > i + 1 else None
        sys.exit(selftest.run(out))
    try:
        from app import single_instance

        holder = {}

        def show_existing():
            win = holder.get("window")
            if win is not None:
                win.after(0, win.show_window)

        server = single_instance.acquire(show_existing)
        if server is None:
            return  # ya había una copia abierta: se le pidió mostrarse

        from app.ui.main_window import MainWindow

        window = MainWindow(start_minimized="--minimized" in sys.argv, just_updated="--updated" in sys.argv)
        window.instance_server = server
        holder["window"] = window
        window.mainloop()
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
