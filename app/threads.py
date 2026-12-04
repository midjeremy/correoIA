"""Agrupar correos por conversación.

Gmail entrega un identificador de conversación (X-GM-THRID) y Outlook otro (conversationId).
Los correos recibidos antes de la 1.5.0 no lo tienen: se agrupan por asunto, pero solo si
alguno del grupo es una respuesta o reenvío ("Re:", "RV:"…), para no juntar correos que
solo comparten un asunto genérico como "Tu factura".
"""
from __future__ import annotations

from .providers.base import has_reply_prefix, normalize_subject


def group(emails: list[dict]) -> list[list[dict]]:
    """Lista de conversaciones; cada una ordenada del correo más reciente al más antiguo.
    Las conversaciones se ordenan por su correo más reciente. Respeta el orden de entrada."""
    by_id: dict[str, list[dict]] = {}
    by_subject: dict[str, list[dict]] = {}
    order: list[tuple[str, str]] = []
    for e in emails:
        if e.get("thread_id"):
            key = f'{e["account_id"]}:{e["thread_id"]}'
            if key not in by_id:
                by_id[key] = []
                order.append(("id", key))
            by_id[key].append(e)
        else:
            key = f'{e["account_id"]}:{normalize_subject(e.get("subject", ""))}'
            if key not in by_subject:
                by_subject[key] = []
                order.append(("subject", key))
            by_subject[key].append(e)

    out: list[list[dict]] = []
    for kind, key in order:
        members = by_id[key] if kind == "id" else by_subject[key]
        if kind == "subject" and len(members) > 1 and not any(has_reply_prefix(m.get("subject", "")) for m in members):
            out.extend([m] for m in members)  # mismo asunto genérico, pero no es una conversación
            continue
        out.append(sorted(members, key=lambda m: m.get("date") or "", reverse=True))
    out.sort(key=lambda g: g[0].get("date") or "", reverse=True)
    return out
