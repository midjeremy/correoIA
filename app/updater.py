"""Actualizaciones: comprueba los Releases de GitHub, descarga, verifica e instala.

Seguridad:
  - Solo se descarga desde GitHub por HTTPS.
  - Cada versión publica la huella SHA-256 del .exe; si no coincide, no se instala.
  - Antes de reemplazar el programa, el .exe nuevo se ejecuta con --selftest;
    si la autoprueba falla, no se instala.
  - El .exe anterior se conserva como CorreoIA.old.exe hasta el siguiente arranque.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests

from .paths import data_dir
from .version import GITHUB_REPO, INSTALLER_UNINSTALL_KEY, __version__

API_LATEST = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases"
EXE_NAME = "CorreoIA.exe"
_NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0


class UpdateError(Exception):
    pass


def independent_env() -> dict:
    """Entorno para abrir otra copia de CorreoIA como programa independiente.

    Un .exe de PyInstaller que abre otra copia de sí mismo le pasa variables internas
    (_PYI_*, _MEIPASS…). Sin esto, la copia nueva reutiliza la carpeta temporal de la
    vieja y, al cerrarse la vieja, Windows muestra "Failed to remove temporary directory".
    """
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def parse_version(text: str) -> tuple[int, int, int]:
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text or "")
    if not m:
        raise ValueError(f"versión no válida: {text!r}")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def is_newer(latest: str, current: str = __version__) -> bool:
    try:
        return parse_version(latest) > parse_version(current)
    except ValueError:
        return False


def can_self_update() -> bool:
    """Solo el .exe de Windows se puede actualizar solo (en desarrollo se usa git)."""
    return bool(getattr(sys, "frozen", False)) and sys.platform.startswith("win")


def check_latest(timeout: float = 15) -> dict:
    """Información de la última versión publicada."""
    try:
        r = requests.get(API_LATEST, timeout=timeout, headers={
            "Accept": "application/vnd.github+json", "User-Agent": f"CorreoIA/{__version__}"})
    except requests.RequestException as e:
        raise UpdateError(f"No se pudo conectar con GitHub: {e}") from e
    if r.status_code == 404:
        raise UpdateError("No hay versiones publicadas, o el repositorio de versiones no es público.")
    if r.status_code == 403:
        raise UpdateError("GitHub limitó las consultas por ahora. Se volverá a intentar más tarde.")
    if not r.ok:
        raise UpdateError(f"GitHub respondió {r.status_code}.")
    data = r.json()
    assets = {a["name"]: a for a in data.get("assets", [])}
    exe = assets.get(EXE_NAME)
    sha = assets.get(EXE_NAME + ".sha256")
    return {
        "version": ".".join(map(str, parse_version(data.get("tag_name", "")))),
        "tag": data.get("tag_name", ""),
        "name": data.get("name") or data.get("tag_name", ""),
        "notes": (data.get("body") or "").strip(),
        "page": data.get("html_url") or RELEASES_PAGE,
        "published": (data.get("published_at") or "")[:10],
        "exe_url": exe["browser_download_url"] if exe else None,
        "exe_size": exe["size"] if exe else 0,
        "sha_url": sha["browser_download_url"] if sha else None,
    }


def _download(url: str, target: Path, progress=None, expected_size: int = 0) -> None:
    if not url.startswith("https://"):
        raise UpdateError("La descarga no es por HTTPS; se canceló por seguridad.")
    tmp = target.with_suffix(target.suffix + ".part")
    try:
        with requests.get(url, stream=True, timeout=(15, 120),
                          headers={"User-Agent": f"CorreoIA/{__version__}"}) as r:
            r.raise_for_status()
            total = int(r.headers.get("content-length") or expected_size or 0)
            done = 0
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1024 * 256):
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(f"Descargando… {done / 1024 ** 2:.1f} MB", done / total if total else None)
        os.replace(tmp, target)
    except requests.RequestException as e:
        raise UpdateError(f"No se pudo descargar: {e}") from e
    finally:
        if tmp.exists():
            tmp.unlink()


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def download_and_verify(info: dict, progress=None) -> Path:
    """Descarga el .exe nuevo, comprueba tamaño, SHA-256 y autoprueba. Devuelve su ruta."""
    if not info.get("exe_url"):
        raise UpdateError("Esta versión no incluye CorreoIA.exe. Descárgala desde la página de GitHub.")
    if not info.get("sha_url"):
        raise UpdateError("Esta versión no publica su huella SHA-256; por seguridad no se instala automáticamente.")
    folder = data_dir() / "downloads"
    folder.mkdir(exist_ok=True)
    new_exe = folder / f"CorreoIA-{info['version']}.exe"
    sha_file = folder / f"CorreoIA-{info['version']}.sha256"

    _download(info["sha_url"], sha_file)
    expected = sha_file.read_text(encoding="utf-8", errors="ignore").split()[0].strip().lower()
    sha_file.unlink(missing_ok=True)
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise UpdateError("La huella SHA-256 publicada no es válida.")

    _download(info["exe_url"], new_exe, progress, info.get("exe_size", 0))
    if info.get("exe_size") and new_exe.stat().st_size != info["exe_size"]:
        new_exe.unlink(missing_ok=True)
        raise UpdateError("El archivo descargado está incompleto.")
    if progress:
        progress("Verificando la huella SHA-256…", None)
    if sha256_of(new_exe) != expected:
        new_exe.unlink(missing_ok=True)
        raise UpdateError("La huella SHA-256 no coincide: el archivo se borró y no se instaló.")

    if progress:
        progress("Probando la versión nueva (autoprueba)…", None)
    report = Path(tempfile.gettempdir()) / f"correoia-selftest-{info['version']}.txt"
    try:
        result = subprocess.run([str(new_exe), "--selftest", str(report)], timeout=180,
                                creationflags=_NO_WINDOW, check=False, env=independent_env())
    except (OSError, subprocess.SubprocessError) as e:
        new_exe.unlink(missing_ok=True)
        raise UpdateError(f"No se pudo ejecutar la autoprueba de la versión nueva: {e}") from e
    if result.returncode != 0:
        detail = report.read_text(encoding="utf-8", errors="ignore")[-600:] if report.exists() else ""
        new_exe.unlink(missing_ok=True)
        raise UpdateError("La versión nueva no pasó la autoprueba; no se instaló.\n" + detail)
    report.unlink(missing_ok=True)
    return new_exe


def _replace_with_retries(src: Path, dst: Path, tries: int = 6, wait: float = 0.5) -> None:
    """os.replace con reintentos: el antivirus o el indexador pueden tener el archivo tomado un instante."""
    for attempt in range(tries):
        try:
            os.replace(src, dst)
            return
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(wait)


def install(new_exe: Path) -> tuple[Path, bool]:
    """Reemplaza el .exe en uso. Devuelve (ruta del programa, diferido).

    Windows permite renombrar un .exe en ejecución, pero no sobrescribirlo: se renombra el actual a
    CorreoIA.old*.exe y se coloca el nuevo en su lugar. Si Windows no lo permite (archivo bloqueado),
    la instalación se termina al cerrar la app (diferido=True) y CorreoIA se vuelve a abrir sola.
    """
    current = Path(sys.executable).resolve()
    old = current.with_name("CorreoIA.old.exe")
    try:
        old.unlink(missing_ok=True)
    except OSError:
        pass
    if old.exists():  # una copia anterior sigue bloqueada (p. ej. una versión vieja que no terminó de cerrarse)
        old = current.with_name(f"CorreoIA.old-{int(time.time())}.exe")
    try:
        _replace_with_retries(current, old)
    except OSError:
        _schedule_replace_after_exit(new_exe, current)
        return current, True
    try:
        _replace_with_retries(new_exe, current)
    except OSError as e:
        try:
            os.replace(old, current)  # deshacer: el programa sigue como estaba
        except OSError:
            pass
        raise UpdateError(f"No se pudo instalar la versión nueva: {e}") from e
    return current, False


def _schedule_replace_after_exit(new_exe: Path, current: Path) -> None:
    """Plan B: un proceso aparte espera a que CorreoIA se cierre, coloca el .exe nuevo y lo abre."""
    import base64

    def lit(p: Path) -> str:
        return str(p).replace("'", "''")

    pids = ",".join(str(p) for p in {os.getpid(), os.getppid()})
    script = (
        f"Wait-Process -Id {pids} -Timeout 90 -ErrorAction SilentlyContinue; "
        f"$new = '{lit(new_exe)}'; $cur = '{lit(current)}'; "
        "for ($i = 0; $i -lt 60; $i++) { "
        "  try { Move-Item -LiteralPath $new -Destination $cur -Force -ErrorAction Stop; break } "
        "  catch { Start-Sleep -Seconds 1 } }; "
        "Start-Process -FilePath $cur -ArgumentList '--updated'"
    )
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    detached = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(powershell), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                      "-EncodedCommand", encoded], creationflags=detached, close_fds=True, env=independent_env())


def update_installer_registry(version: str) -> bool:
    """Si la app se instaló con el instalador, actualiza la versión en "Agregar o quitar programas"."""
    if not sys.platform.startswith("win"):
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INSTALLER_UNINSTALL_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, version)
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "CorreoIA")
        return True
    except OSError:
        return False  # instalada a mano (sin instalador): no hay nada que actualizar


def relaunch(exe: Path) -> None:
    detached = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen([str(exe), "--updated"], creationflags=detached, close_fds=True, env=independent_env())


def cleanup_after_update() -> None:
    """Al arrancar: borra el .exe anterior y las descargas sobrantes."""
    if can_self_update():
        for old in Path(sys.executable).resolve().parent.glob("CorreoIA.old*.exe"):
            try:
                old.unlink()
            except OSError:
                pass  # aún en uso: se borrará en el próximo arranque
    folder = data_dir() / "downloads"
    if folder.exists():
        for f in folder.glob("CorreoIA-*"):
            try:
                f.unlink()
            except OSError:
                pass
