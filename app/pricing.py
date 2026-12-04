"""Precios de la API de Claude y estimación de tokens.

Precios en USD por millón de tokens (tarifa estándar de la API de Anthropic,
noviembre 2026). Pueden cambiar: revisa https://claude.com/pricing y, si
cambian, actualiza esta tabla.
"""
from __future__ import annotations

MODEL_PRICES = {
    #  modelo               (entrada, salida) USD / 1M tokens
    "claude-haiku-5-5": (0.10, 0.50),   # prompts <= 100K tokens (siempre es nuestro caso)
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    # Modelos a los que puede derivar el reintento automático si Opus/Sonnet rechazan una petición
    "claude-opus-5": (5.00, 25.00),
    "claude-opus-4-8": (5.00, 25.00),
    "claude-sonnet-5": (2.00, 10.00),
}
MODEL_NAMES = {
    "claude-haiku-5-5": "Claude Haiku 5.5 (económico)",
    "claude-sonnet-5-5": "Claude Sonnet 5.5 (intermedio)",
    "claude-opus-5-5": "Claude Opus 5.5 (máxima precisión)",
}
DEFAULT_MODEL = "claude-haiku-5-5"

# Modelos que admiten el reintento automático con otro modelo si rechazan la petición
SUPPORTS_FALLBACK = {"claude-opus-5-5", "claude-sonnet-5-5"}

# Supuestos para estimar ANTES de llamar a la API (luego se registra el uso real)
CHARS_PER_TOKEN = 3.0          # español: ~3 caracteres por token (conservador)
SYSTEM_PROMPT_TOKENS = 1400    # instrucciones fijas y formato de respuesta, una vez por lote
OVERHEAD_TOKENS_PER_EMAIL = 40  # etiquetas, remitente, fecha…
OUTPUT_TOKENS_PER_EMAIL = 270  # resumen, categoría, tareas, gasto, envío, riesgo y razonamiento breve


def price(model: str) -> tuple[float, float]:
    # Modelo desconocido: se usa la tarifa más cara de la tabla, por prudencia
    return MODEL_PRICES.get(model) or max(MODEL_PRICES.values(), key=lambda p: p[1])


def cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pin, pout = price(model)
    return input_tokens / 1_000_000 * pin + output_tokens / 1_000_000 * pout


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 1


def estimate_emails(emails: list[dict], body_chars: int, batch_size: int) -> tuple[int, int]:
    """(tokens de entrada, tokens de salida) estimados para analizar estos correos."""
    if not emails:
        return 0, 0
    batches = -(-len(emails) // batch_size)
    tin = batches * SYSTEM_PROMPT_TOKENS
    for e in emails:
        text = f'{e.get("from", "")} {e.get("subject", "")} {e.get("body", "")[:body_chars]}'
        tin += estimate_tokens(text) + OVERHEAD_TOKENS_PER_EMAIL
    return tin, len(emails) * OUTPUT_TOKENS_PER_EMAIL


def fmt_usd(value: float) -> str:
    if value == 0:
        return "$0.00"
    if value < 0.01:
        return f"${value:.4f}"
    return f"${value:,.2f}"


def fmt_tokens(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f} M"
    if n >= 1_000:
        return f"{n / 1_000:.1f} K"
    return str(n)
