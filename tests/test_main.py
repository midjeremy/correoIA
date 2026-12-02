"""Arranque: si falta un componente por heredar una carpeta temporal ajena, la app se reabre limpia."""
import builtins

import pytest

import main


def _without_tkinter(monkeypatch):
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "tkinter" or name.startswith("tkinter."):
            raise ModuleNotFoundError("No module named '_tkinter'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)


def test_normal_start_continues():
    assert main.ensure_clean_start() is True


def test_missing_tkinter_in_exe_relaunches_clean(monkeypatch):
    _without_tkinter(monkeypatch)
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setattr(main.sys, "argv", ["CorreoIA.exe", "--updated"])
    monkeypatch.delenv(main.RELAUNCH_FLAG, raising=False)
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", r"C:\Temp\_MEI999")
    seen = {}

    class P:
        def __init__(self, cmd, **kw):
            seen["cmd"], seen["env"] = cmd, kw["env"]

    monkeypatch.setattr(main.subprocess, "Popen", P)
    assert main.ensure_clean_start() is False
    assert seen["cmd"][1:] == ["--updated"]
    assert seen["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert seen["env"][main.RELAUNCH_FLAG] == "1"
    assert "_PYI_APPLICATION_HOME_DIR" not in seen["env"]


def test_no_relaunch_loop(monkeypatch):
    """Si ya se reabrió una vez y sigue faltando, se muestra el error en vez de reabrir sin fin."""
    _without_tkinter(monkeypatch)
    monkeypatch.setattr(main.sys, "frozen", True, raising=False)
    monkeypatch.setenv(main.RELAUNCH_FLAG, "1")
    monkeypatch.setattr(main.subprocess, "Popen", lambda *a, **k: pytest.fail("no debía reabrir"))
    with pytest.raises(ImportError):
        main.ensure_clean_start()


def test_not_frozen_raises(monkeypatch):
    _without_tkinter(monkeypatch)
    monkeypatch.delattr(main.sys, "frozen", raising=False)
    with pytest.raises(ImportError):
        main.ensure_clean_start()
