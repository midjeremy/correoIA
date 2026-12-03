"""Detecta atributos de las ventanas que se usan pero nunca se definen.

Así se coló un error en la 1.3.x: al renombrar `self.info` quedó una línea que usaba el nombre
viejo y la actualización desde la app fallaba con "'UpdateDialog' object has no attribute 'info'".
"""
import ast
from pathlib import Path

import pytest

ctk = pytest.importorskip("customtkinter")  # necesita Tkinter instalado

UI = Path(__file__).resolve().parent.parent / "app" / "ui"
BASES = {name: getattr(ctk, name) for name in ("CTk", "CTkToplevel", "CTkFrame", "CTkScrollableFrame")}


def _class_attrs(tree: ast.ClassDef) -> tuple[set[str], list[tuple[str, int]]]:
    defined = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    defined |= {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    used = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
            if isinstance(node.ctx, ast.Store):
                defined.add(node.attr)
            else:
                used.append((node.attr, node.lineno))
        # setattr(self, "nombre", ...)
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "setattr" and node.args \
                and isinstance(node.args[0], ast.Name) and node.args[0].id == "self" \
                and isinstance(node.args[1], ast.Constant):
            defined.add(node.args[1].value)
    return defined, used


@pytest.mark.parametrize("path", sorted(UI.glob("*.py")), ids=lambda p: p.name)
def test_every_used_attribute_is_defined(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    problems = []
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
        base_names = [b.attr if isinstance(b, ast.Attribute) else getattr(b, "id", "") for b in cls.bases]
        inherited = set()
        for b in base_names:
            if b in BASES:
                inherited |= set(dir(BASES[b]))
        defined, used = _class_attrs(cls)
        for attr, line in used:
            if attr not in defined and attr not in inherited and not attr.startswith("__"):
                problems.append(f"{path.name}:{line} {cls.name} usa self.{attr} pero nunca lo define")
    assert not problems, "\n".join(problems)
