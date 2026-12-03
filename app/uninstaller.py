"""Desinstalación de CorreoIA (y opcionalmente de Ollama) desde la propia app.

CorreoIA es un .exe portable (no tiene instalador), así que "desinstalar" significa:
  1. quitar el inicio automático con Windows,
  2. borrar la clave de cifrado del Administrador de credenciales,
  3. borrar la carpeta de datos (%APPDATA%\\CorreoIA),
  4. borrar el propio .exe (un programa en ejecución no puede borrarse a sí mismo en
     Windows: se deja programado un borrado que se ejecuta segundos después de cerrar).
"""
from __future__ import annotations

import base64
import os
import shutil
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import autostart
from . import ollama_manager as om
from .paths import APP_NAME, data_dir

IS_WINDOWS = sys.platform.startswith("win")


@dataclass
class Options:
    include_ollama: bool = False   # desinstalar también Ollama
    delete_models: bool = True     # borrar los modelos descargados de Ollama
    delete_exe: bool = True        # borrar CorreoIA.exe


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def exe_path() -> Path | None:
    return Path(sys.executable).resolve() if is_frozen() else None


def collect_info(ollama_url: str | None = None) -> dict:
    """Lo que hay instalado, para mostrarlo antes de confirmar."""
    client = om.OllamaClient(ollama_url)
    status = client.status()
    models_gb = (sum(m["size_gb"] for m in status["models"]) if status["running"]
                 else om.folder_size_gb(om.models_dir()))
    return {
        "frozen": is_frozen(),
        "inno": inno_uninstaller() is not None,
        "exe": str(exe_path()) if is_frozen() else None,
        "data_dir": str(data_dir()),
        "autostart": autostart.is_enabled(),
        "ollama_installed": status["installed"],
        "ollama_running": status["running"],
        "ollama_models": [m["name"] for m in status["models"]],
        "ollama_models_gb": models_gb,
        "ollama_uninstaller": om.find_uninstaller() is not None,
        "models_dir": str(om.models_dir()),
        "custom_models_dir": bool(os.environ.get("OLLAMA_MODELS")),
    }


def describe(opts: Options, info: dict) -> list[str]:
    """Lista legible de lo que se va a eliminar."""
    items = [
        f"Datos de CorreoIA: {info['data_dir']}",
        "   (cuentas, correos guardados, resúmenes, envíos programados, historial, .env con secretos)",
        "Clave de cifrado en el Administrador de credenciales de Windows",
    ]
    if info["autostart"]:
        items.append("Inicio automático con Windows")
    if info["frozen"] and opts.delete_exe:
        items.append(f"El programa: {info['exe']}")
        if info.get("inno"):
            items.append("Accesos directos y la entrada en «Agregar o quitar programas»")
    if opts.include_ollama:
        if opts.delete_models:
            gb = info["ollama_models_gb"]
            items.append(f"Modelos de IA de Ollama ({gb:.1f} GB)" if gb else "Modelos de IA de Ollama")
        items.append("Ollama (con su desinstalador oficial)")
    return items


# ------------------------------------------------------------------ utilidades seguras
def _onerror(func, path, _exc):
    # Archivos de solo lectura en Windows: quitar el atributo y reintentar
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _safe_rmtree(path: Path, allowed_names: set[str], must_be_in: Path | None = None) -> bool:
    """Borra una carpeta SOLO si su nombre es el esperado (nunca una raíz ni una carpeta ajena)."""
    path = path.resolve()
    if path.name not in allowed_names or len(path.parts) < 3:
        raise RuntimeError(f"Por seguridad no se borró una carpeta inesperada: {path}")
    if must_be_in is not None and path.parent != must_be_in.resolve():
        raise RuntimeError(f"Por seguridad no se borró una carpeta fuera de su ubicación esperada: {path}")
    if not path.exists():
        return False
    for _ in range(5):  # un archivo puede estar ocupado un instante (antivirus, indexador…)
        shutil.rmtree(path, onerror=_onerror)
        if not path.exists():
            return True
        time.sleep(1)
    return not path.exists()


def inno_uninstaller() -> Path | None:
    """Desinstalador del instalador de Windows (unins000.exe), si la app se instaló con él."""
    exe = exe_path()
    if exe and (exe.parent / "unins000.exe").exists():
        return exe.parent / "unins000.exe"
    return None


def _schedule_after_exit(command: str) -> None:
    """Ejecuta un comando de PowerShell en cuanto CorreoIA se cierre (proceso oculto e independiente)."""
    pids = ",".join(str(p) for p in {os.getpid(), os.getppid()})
    script = f"Wait-Process -Id {pids} -Timeout 60 -ErrorAction SilentlyContinue; {command}"
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()  # admite rutas con tildes o ñ
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    detached = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(powershell), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                      "-EncodedCommand", encoded], creationflags=detached, close_fds=True)


def _schedule_inno_uninstall(uninstaller: Path) -> None:
    """El desinstalador oficial quita el .exe, los accesos directos y la entrada de "Agregar o quitar programas".
    En modo silencioso no pregunta por los datos (CorreoIA ya los borró)."""
    literal = str(uninstaller).replace("'", "''")
    _schedule_after_exit(f"Start-Process -FilePath '{literal}' -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART'")


def _schedule_self_delete(exe: Path) -> None:
    """Deja programado el borrado del .exe para cuando el programa se cierre."""
    literal = str(exe).replace("'", "''")
    pids = ",".join(str(p) for p in {os.getpid(), os.getppid()})  # onefile: proceso cargador + proceso Python
    script = (
        f"Wait-Process -Id {pids} -Timeout 60 -ErrorAction SilentlyContinue; "
        f"$p = '{literal}'; "
        "for ($i = 0; $i -lt 60; $i++) { "
        "  try { Remove-Item -LiteralPath $p -Force -ErrorAction Stop; break } "
        "  catch { if (-not (Test-Path -LiteralPath $p)) { break }; Start-Sleep -Seconds 1 } }"
    )
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()  # admite rutas con tildes o ñ
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    detached = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(powershell), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                      "-EncodedCommand", encoded], creationflags=detached, close_fds=True)


# ------------------------------------------------------------------ desinstalación
def run(service, opts: Options, log) -> dict:
    """Ejecuta la desinstalación. log(texto) informa el progreso. Devuelve un resumen."""
    removed: list[str] = []
    warnings: list[str] = []

    log("Deteniendo las automatizaciones…")
    service.shutdown(30)

    try:
        if autostart.is_enabled():
            autostart.disable()
            removed.append("Inicio automático con Windows")
            log("✔ Inicio automático con Windows quitado")
    except OSError as e:
        warnings.append(f"No se pudo quitar el inicio automático: {e}")

    # ---------- Ollama
    if opts.include_ollama:
        client = om.OllamaClient(service.db.settings.get("ollama_url"))
        had_ollama = bool(om.find_executable() or client.version())
        if opts.delete_models:
            log("Borrando modelos de IA de Ollama…")
            try:
                if not client.version() and om.find_executable():
                    client.start(wait=20)  # la API de Ollama es la forma segura de borrar sus modelos
            except om.OllamaError:
                pass
            if client.version():
                om.delete_all_models(client, log)
                removed.append("Modelos de IA de Ollama")
            else:
                warnings.append("No se pudieron borrar los modelos mediante Ollama.")
        log("Cerrando Ollama…")
        om.stop_processes()
        if had_ollama:
            if om.find_executable() and om.uninstall(log):
                removed.append("Ollama")
                log("✔ Ollama desinstalado")
            else:
                warnings.append("No se pudo desinstalar Ollama automáticamente (no se encontró su desinstalador). "
                                "Hazlo en Configuración de Windows → Aplicaciones → Ollama.")
        if opts.delete_models:
            home_ollama = Path.home() / ".ollama"
            try:
                if _safe_rmtree(home_ollama, {".ollama"}, must_be_in=Path.home()):
                    log(f"✔ Carpeta {home_ollama} borrada")
            except (RuntimeError, OSError) as e:
                warnings.append(str(e))
            if os.environ.get("OLLAMA_MODELS") and om.models_dir().exists():
                warnings.append(f"Tus modelos están en una carpeta personalizada que no se tocó: {om.models_dir()}")

    # ---------- CorreoIA
    service.db.close()   # a partir de aquí nada vuelve a escribir (ni a recrear la carpeta)
    service.env.close()

    try:
        import keyring

        keyring.delete_password(APP_NAME, "master_key")
        removed.append("Clave de cifrado del Administrador de credenciales")
        log("✔ Clave de cifrado borrada")
    except Exception:  # noqa: BLE001 - no existe o no hay keyring: nada que borrar
        pass

    folder = data_dir()
    try:
        if _safe_rmtree(folder, {APP_NAME, "data"}):
            removed.append(f"Datos de CorreoIA ({folder})")
            log(f"✔ Carpeta de datos borrada: {folder}")
        else:
            warnings.append(f"No se pudo borrar por completo {folder}. Bórrala a mano.")
    except (RuntimeError, OSError) as e:
        warnings.append(str(e))

    exe = exe_path()
    inno = inno_uninstaller()
    if exe and opts.delete_exe and inno and IS_WINDOWS:
        try:
            _schedule_inno_uninstall(inno)
            removed.append("El programa, sus accesos directos y su entrada en «Agregar o quitar programas», al cerrarse")
            log("✔ El desinstalador de Windows terminará de quitar CorreoIA al cerrar la app")
        except OSError as e:
            warnings.append(f"No se pudo iniciar el desinstalador de Windows ({inno}): {e}")
    elif exe and opts.delete_exe:
        if IS_WINDOWS:
            try:
                _schedule_self_delete(exe)
                removed.append(f"El programa ({exe.name}), al cerrarse")
                log(f"✔ {exe.name} se borrará unos segundos después de cerrar la app")
            except OSError as e:
                warnings.append(f"No se pudo programar el borrado de {exe}: {e}. Bórralo a mano.")
        else:
            warnings.append(f"Borra a mano el programa: {exe}")

    return {"removed": removed, "warnings": warnings}
