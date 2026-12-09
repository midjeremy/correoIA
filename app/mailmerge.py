"""Envío masivo: leer Excel/CSV, validar destinatarios y combinar la plantilla por fila."""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from pathlib import Path


EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
PLACEHOLDER_RE = re.compile(r"\{([^{}\n]{1,60})\}")
EMAIL_HEADERS = ("correo", "email", "e-mail", "mail", "correo electrónico", "correo electronico", "destinatario")
BUILTIN_VARS = ("fecha", "hora", "dia", "mes", "anio")
MAX_ROWS = 2000

# Límites diarios aproximados de destinatarios de cada proveedor (cuentas personales)
DAILY_LIMITS = {"gmail": 500, "outlook": 300}


class MergeError(Exception):
    pass


def norm(name: str) -> str:
    """Nombre de variable comparable: sin espacios a los lados y en minúsculas."""
    return re.sub(r"\s+", " ", str(name or "")).strip().lower()


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y") if value.time() == datetime.min.time() else value.strftime("%d/%m/%Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value).strip()


def _headers(raw: list) -> list[str]:
    out, seen = [], {}
    for i, h in enumerate(raw, start=1):
        name = _cell_text(h) or f"columna_{i}"
        key = norm(name)
        if key in seen:
            seen[key] += 1
            name = f"{name}_{seen[key]}"
        else:
            seen[key] = 1
        out.append(name)
    return out


def sheet_names(path: str | Path) -> list[str]:
    if Path(path).suffix.lower() not in (".xlsx", ".xlsm"):
        return []
    import openpyxl  # se carga solo al importar un Excel (arranque más rápido)

    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        return list(wb.sheetnames)
    finally:
        wb.close()


def load_table(path: str | Path, sheet: str | None = None) -> tuple[list[str], list[dict]]:
    """Lee la tabla. La primera fila son los encabezados. Devuelve (columnas, filas)."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        import openpyxl

        try:
            wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001
            raise MergeError(f"No se pudo abrir el Excel: {e}") from e
        try:
            ws = wb[sheet] if sheet else wb.worksheets[0]
            rows_iter = ws.iter_rows(values_only=True)
            header = next(rows_iter, None)
            if not header:
                raise MergeError("La hoja está vacía.")
            columns = _headers(list(header))
            rows = []
            for values in rows_iter:
                cells = [_cell_text(v) for v in values]
                if any(cells):
                    rows.append({c: (cells[i] if i < len(cells) else "") for i, c in enumerate(columns)})
        finally:
            wb.close()
    elif ext in (".csv", ".txt"):
        raw = path.read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ";" if text.split("\n", 1)[0].count(";") > text.split("\n", 1)[0].count(",") else ","
        reader = csv.reader(io.StringIO(text), delimiter=delimiter)
        header = next(reader, None)
        if not header:
            raise MergeError("El archivo está vacío.")
        columns = _headers(header)
        rows = []
        for values in reader:
            cells = [v.strip() for v in values]
            if any(cells):
                rows.append({c: (cells[i] if i < len(cells) else "") for i, c in enumerate(columns)})
    else:
        raise MergeError("Formato no soportado. Usa un archivo .xlsx o .csv.")
    if not rows:
        raise MergeError("El archivo no tiene filas de datos debajo de los encabezados.")
    if len(rows) > MAX_ROWS:
        raise MergeError(f"El archivo tiene {len(rows)} filas; el máximo por envío es {MAX_ROWS}.")
    return columns, rows


def detect_email_column(columns: list[str], rows: list[dict]) -> str | None:
    for c in columns:
        if norm(c) in EMAIL_HEADERS:
            return c
    best, best_hits = None, 0
    for c in columns:
        hits = sum(1 for r in rows[:50] if EMAIL_RE.match(r.get(c, "")))
        if hits > best_hits:
            best, best_hits = c, hits
    return best


def validate(rows: list[dict], email_col: str) -> list[dict]:
    """Agrega a cada fila: _email, _status (ok | invalido | duplicado | vacio)."""
    seen: set[str] = set()
    out = []
    for r in rows:
        email = (r.get(email_col) or "").strip()
        key = email.lower()
        if not email:
            status = "vacio"
        elif not EMAIL_RE.match(email):
            status = "invalido"
        elif key in seen:
            status = "duplicado"
        else:
            status = "ok"
            seen.add(key)
        out.append({**r, "_email": email, "_status": status})
    return out


STATUS_LABELS = {"ok": "Válido", "invalido": "Correo inválido", "duplicado": "Repetido", "vacio": "Sin correo"}


def placeholders(*texts: str) -> list[str]:
    found = []
    for t in texts:
        for m in PLACEHOLDER_RE.finditer(t or ""):
            if m.group(1) not in found:
                found.append(m.group(1))
    return found


def missing_placeholders(subject: str, body: str, columns: list[str]) -> list[str]:
    known = {norm(c) for c in columns} | set(BUILTIN_VARS)
    return [p for p in placeholders(subject, body) if norm(p) not in known]


def render(text: str, row: dict) -> str:
    """Reemplaza {columna} por el valor de la fila (sin distinguir mayúsculas)."""
    values = {norm(k): v for k, v in row.items() if not str(k).startswith("_")}

    def repl(m):
        key = norm(m.group(1))
        return values[key] if key in values else m.group(0)

    from .services import render_template  # {fecha}, {hora}…

    return render_template(PLACEHOLDER_RE.sub(repl, text or ""))


def custom_vars(*texts: str) -> list[str]:
    """Variables propias de una plantilla ({nombre}, {monto}…), sin las de fecha y hora, en orden."""
    out: list[str] = []
    for text in texts:
        for m in PLACEHOLDER_RE.finditer(text or ""):
            name = m.group(1).strip()
            if name and norm(name) not in BUILTIN_VARS and norm(name) not in [norm(x) for x in out]:
                out.append(name)
    return out


def fill(text: str, values: dict) -> str:
    """Reemplaza solo las variables propias indicadas; deja {fecha}, {hora}… para el momento del envío."""
    lookup = {norm(k): v for k, v in values.items()}
    return PLACEHOLDER_RE.sub(lambda m: lookup.get(norm(m.group(1)), m.group(0)), text or "")


def example_csv() -> str:
    return ("nombre;correo;monto;vencimiento\n"
            "Ana Pérez;ana@ejemplo.com;$120;15/12/2026\n"
            "Luis Soto;luis@ejemplo.com;$80;20/12/2026\n")
