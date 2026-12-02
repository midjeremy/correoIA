"""Gestión de Ollama (IA local, gratuita y privada).

Nada se instala sin que el usuario lo pida desde la app. El instalador se
descarga solo desde el sitio oficial (HTTPS) y, antes de ejecutarlo, se
verifica su firma digital de Windows (Authenticode).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests

from .paths import data_dir

INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"
DOWNLOAD_PAGE = "https://ollama.com/download"
DEFAULT_URL = "http://127.0.0.1:11434"

# Modelos sugeridos: (nombre, tamaño de descarga, RAM recomendada, descripción)
RECOMMENDED_MODELS = [
    ("llama3.2:3b", "2.0 GB", 8, "Rápido y liviano. Para PCs con 8 GB de RAM."),
    ("gemma3:4b", "3.3 GB", 12, "Buen equilibrio entre calidad y velocidad."),
    ("qwen2.5:7b", "4.7 GB", 16, "Mejor calidad y buen español. Requiere 16 GB de RAM."),
]

_NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0  # CREATE_NO_WINDOW


class OllamaError(Exception):
    pass


# ------------------------------------------------------------------ sistema
def total_ram_gb() -> float | None:
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            return stat.ullTotalPhys / 1024 ** 3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except Exception:  # noqa: BLE001
        return None


def suggested_model() -> str:
    ram = total_ram_gb() or 8
    best = RECOMMENDED_MODELS[0][0]
    for name, _size, need, _desc in RECOMMENDED_MODELS:
        if ram >= need - 1:  # Windows reporta algo menos que la RAM instalada (16 GB → ~15.8)
            best = name
    return best


def find_executable() -> Path | None:
    found = shutil.which("ollama")
    if found:
        return Path(found)
    if sys.platform.startswith("win"):
        local = os.getenv("LOCALAPPDATA", "")
        for p in (Path(local) / "Programs" / "Ollama" / "ollama.exe",
                  Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Ollama" / "ollama.exe"):
            if p.exists():
                return p
    return None


# ------------------------------------------------------------------ servidor
class OllamaClient:
    def __init__(self, base_url: str = DEFAULT_URL) -> None:
        self.base = (base_url or DEFAULT_URL).rstrip("/")

    def _url(self, path: str) -> str:
        return self.base + path

    def version(self) -> str | None:
        try:
            r = requests.get(self._url("/api/version"), timeout=3)
            return r.json().get("version") if r.ok else None
        except (requests.RequestException, ValueError):
            return None

    def status(self) -> dict:
        exe = find_executable()
        ver = self.version()
        models = self.models() if ver else []
        return {"installed": exe is not None or ver is not None, "running": ver is not None,
                "version": ver, "exe": str(exe) if exe else None, "models": models}

    def start(self, wait: float = 20) -> None:
        """Arranca Ollama si está instalado pero no en ejecución."""
        if self.version():
            return
        exe = find_executable()
        if not exe:
            raise OllamaError("Ollama no está instalado.")
        app_exe = exe.with_name("ollama app.exe")  # en Windows: la app con icono en la bandeja
        cmd = [str(app_exe)] if app_exe.exists() else [str(exe), "serve"]
        subprocess.Popen(cmd, creationflags=_NO_WINDOW, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        end = time.time() + wait
        while time.time() < end:
            if self.version():
                return
            time.sleep(1)
        raise OllamaError("Ollama no respondió. Ábrelo desde el menú Inicio e inténtalo de nuevo.")

    def models(self) -> list[dict]:
        try:
            r = requests.get(self._url("/api/tags"), timeout=5)
            return [{"name": m["name"], "size_gb": m.get("size", 0) / 1024 ** 3} for m in r.json().get("models", [])]
        except (requests.RequestException, ValueError, KeyError):
            return []

    def pull(self, model: str, progress=None) -> None:
        """Descarga un modelo. progress(texto, fraccion 0..1 o None)."""
        try:
            with requests.post(self._url("/api/pull"), json={"model": model, "stream": True},
                               stream=True, timeout=(10, 600)) as r:
                for line in r.iter_lines():
                    if not line:
                        continue
                    data = json.loads(line)
                    if "error" in data:
                        raise OllamaError(data["error"])
                    if progress:
                        total, done = data.get("total"), data.get("completed")
                        frac = done / total if total and done else None
                        progress(data.get("status", ""), frac)
        except requests.RequestException as e:
            raise OllamaError(f"No se pudo descargar el modelo: {e}") from e

    def delete(self, model: str) -> None:
        r = requests.delete(self._url("/api/delete"), json={"model": model}, timeout=30)
        if not r.ok:
            raise OllamaError(f"No se pudo borrar el modelo: {r.text[:200]}")

    def chat_text(self, model: str, system: str, user: str) -> tuple[str, int, int]:
        """Texto libre. Devuelve (texto, tokens_entrada, tokens_salida)."""
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "options": {"temperature": 0.3, "num_ctx": 8192},
        }
        try:
            r = requests.post(self._url("/api/chat"), json=payload, timeout=(10, 300))
        except requests.RequestException as e:
            raise OllamaError(f"Ollama no responde: {e}") from e
        if r.status_code == 404:
            raise OllamaError(f"El modelo '{model}' no está descargado. Descárgalo en Configuración.")
        if not r.ok:
            raise OllamaError(f"Error de Ollama ({r.status_code}): {r.text[:200]}")
        data = r.json()
        return (data.get("message") or {}).get("content", ""), data.get("prompt_eval_count", 0), data.get("eval_count", 0)

    def chat_json(self, model: str, system: str, user: str, schema: dict) -> tuple[dict, int, int]:
        """Devuelve (json, tokens_entrada, tokens_salida)."""
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "format": schema,  # salida estructurada con el esquema JSON
            "options": {"temperature": 0, "num_ctx": 8192},
        }
        try:
            r = requests.post(self._url("/api/chat"), json=payload, timeout=(10, 300))
        except requests.RequestException as e:
            raise OllamaError(f"Ollama no responde: {e}") from e
        if r.status_code == 404:
            raise OllamaError(f"El modelo '{model}' no está descargado. Descárgalo en Configuración.")
        if not r.ok:
            raise OllamaError(f"Error de Ollama ({r.status_code}): {r.text[:200]}")
        data = r.json()
        try:
            content = json.loads(data["message"]["content"])
        except (KeyError, json.JSONDecodeError) as e:
            raise OllamaError("El modelo local devolvió una respuesta no válida.") from e
        return content, data.get("prompt_eval_count", 0), data.get("eval_count", 0)


# ------------------------------------------------------------------ instalación
def download_installer(progress=None) -> Path:
    if not sys.platform.startswith("win"):
        raise OllamaError("La instalación automática es solo para Windows. Visita " + DOWNLOAD_PAGE)
    folder = data_dir() / "downloads"
    folder.mkdir(exist_ok=True)
    target = folder / "OllamaSetup.exe"
    tmp = target.with_suffix(".part")
    try:
        with requests.get(INSTALLER_URL, stream=True, timeout=(15, 120)) as r:
            r.raise_for_status()
            if not r.url.startswith("https://"):
                raise OllamaError("La descarga no fue por HTTPS; se canceló por seguridad.")
            total = int(r.headers.get("content-length", 0))
            done = 0
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1024 * 256):
                    f.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(f"Descargando instalador… {done / 1024 ** 2:.0f} MB", done / total if total else None)
        os.replace(tmp, target)
        return target
    except requests.RequestException as e:
        raise OllamaError(f"No se pudo descargar el instalador: {e}") from e
    finally:
        if tmp.exists():
            tmp.unlink()


def verify_signature(path: Path) -> tuple[bool, str]:
    """Comprueba la firma digital de Windows. Devuelve (válida, firmante)."""
    literal = str(path).replace("'", "''")
    script = (f"$s = Get-AuthenticodeSignature -LiteralPath '{literal}'; "
              "[pscustomobject]@{Status=[string]$s.Status; Signer=[string]$s.SignerCertificate.Subject} | ConvertTo-Json")
    try:
        # Ruta completa: evita ejecutar un "powershell.exe" falso que alguien haya puesto en el PATH
        system_root = os.environ.get("SystemRoot", r"C:\Windows")
        powershell = Path(system_root) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        out = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, timeout=60, creationflags=_NO_WINDOW, check=False)
        data = json.loads(out.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as e:
        raise OllamaError(f"No se pudo verificar la firma del instalador: {e}") from e
    return data.get("Status") == "Valid", data.get("Signer") or ""


def run_installer(path: Path) -> None:
    """Abre el instalador oficial (el usuario ve y controla la instalación)."""
    proc = subprocess.Popen([str(path)])
    proc.wait()
    try:
        path.unlink()
    except OSError:
        pass


# ------------------------------------------------------------------ desinstalación
def _system_exe(name: str) -> str:
    """Ruta completa a un ejecutable de Windows (evita suplantaciones vía PATH)."""
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name)


def find_uninstaller() -> list[str] | None:
    """Comando del desinstalador oficial de Ollama (registro de Windows o unins000.exe)."""
    if not sys.platform.startswith("win"):
        return None
    import shlex
    import winreg

    roots = [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall")]
    for hive, path in roots:
        try:
            with winreg.OpenKey(hive, path) as base:
                for i in range(winreg.QueryInfoKey(base)[0]):
                    try:
                        with winreg.OpenKey(base, winreg.EnumKey(base, i)) as k:
                            name = winreg.QueryValueEx(k, "DisplayName")[0]
                            if not str(name).lower().startswith("ollama"):
                                continue
                            for value in ("QuietUninstallString", "UninstallString"):
                                try:
                                    cmd = winreg.QueryValueEx(k, value)[0]
                                except OSError:
                                    continue
                                parts = [p.strip('"') for p in shlex.split(cmd, posix=False)]
                                if not parts or not Path(parts[0]).exists():
                                    continue
                                if Path(parts[0]).name.lower().startswith("unins"):  # desinstalador de Inno Setup
                                    flags = {p.upper() for p in parts[1:]}
                                    if not flags & {"/SILENT", "/VERYSILENT"}:
                                        parts.append("/SILENT")  # sin preguntas: el usuario ya confirmó en CorreoIA
                                    if "/NORESTART" not in flags:
                                        parts.append("/NORESTART")
                                return parts
                    except OSError:
                        continue
        except OSError:
            continue
    exe = find_executable()
    if exe and (exe.parent / "unins000.exe").exists():
        return [str(exe.parent / "unins000.exe"), "/SILENT", "/NORESTART"]
    return None


def stop_processes() -> None:
    if not sys.platform.startswith("win"):
        return
    for image in ("ollama app.exe", "ollama.exe"):
        subprocess.run([_system_exe("taskkill.exe"), "/F", "/T", "/IM", image], capture_output=True,
                       creationflags=_NO_WINDOW, check=False, timeout=30)


def models_dir() -> Path:
    custom = os.environ.get("OLLAMA_MODELS")
    return Path(custom) if custom else Path.home() / ".ollama" / "models"


def folder_size_gb(path: Path) -> float:
    total = 0
    if path.exists():
        for root, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += (Path(root) / f).stat().st_size
                except OSError:
                    pass
    return total / 1024 ** 3


def delete_all_models(client: "OllamaClient", log) -> None:
    """Borra los modelos mediante la propia API de Ollama (respeta carpetas personalizadas)."""
    for m in client.models():
        try:
            client.delete(m["name"])
            log(f"  Modelo borrado: {m['name']} ({m['size_gb']:.1f} GB)")
        except OllamaError as e:
            log(f"  No se pudo borrar {m['name']}: {e}")


def uninstall(log, wait: float = 180) -> bool:
    """Ejecuta el desinstalador oficial y espera a que termine. True si Ollama quedó desinstalado."""
    cmd = find_uninstaller()
    if not cmd:
        return False
    exe_before = find_executable()
    log("  Ejecutando el desinstalador oficial de Ollama…")
    subprocess.Popen(cmd, creationflags=_NO_WINDOW)
    # El desinstalador de Inno Setup se relanza desde una copia temporal, así que se espera
    # a que desaparezca ollama.exe en lugar de esperar al proceso.
    end = time.time() + wait
    while time.time() < end:
        if not (exe_before and exe_before.exists()) and not find_executable():
            return True
        time.sleep(2)
    return not find_executable()
