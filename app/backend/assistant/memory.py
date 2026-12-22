"""Memoria a largo plazo: hechos sobre el usuario que ADRIA recuerda entre conversaciones.

Los recuerdos se guardan cuando el usuario lo pide (herramienta ``guardar_memoria``)
o desde la interfaz, y se añaden al prompt de sistema de cada conversación.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

MAX_MEMORY_CHARS = 500
MAX_MEMORIES = 200
PROMPT_BUDGET_CHARS = 2500


def init(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS memories (
            id TEXT PRIMARY KEY,
            content TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'user',
            created_at TEXT NOT NULL
        )
    """)


def clean(content: str) -> str:
    return " ".join(str(content).split())[:MAX_MEMORY_CHARS]


def add(db: sqlite3.Connection, content: str, source: str = "user") -> dict:
    text = clean(content)
    if not text:
        raise ValueError("El recuerdo está vacío.")
    existing = db.execute(
        "SELECT id, content, source, created_at FROM memories WHERE lower(content) = lower(?)",
        (text,),
    ).fetchone()
    if existing:
        return dict(existing)
    count = db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
    if count >= MAX_MEMORIES:
        raise ValueError(
            f"La memoria está llena ({MAX_MEMORIES} recuerdos). Borra alguno desde Ajustes."
        )
    row = {
        "id": str(uuid.uuid4()),
        "content": text,
        "source": source,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    db.execute(
        "INSERT INTO memories (id, content, source, created_at) VALUES (:id, :content, :source, :created_at)",
        row,
    )
    return row


def list_all(db: sqlite3.Connection) -> list[dict]:
    return [
        dict(row)
        for row in db.execute(
            "SELECT id, content, source, created_at FROM memories ORDER BY created_at DESC"
        )
    ]


def delete(db: sqlite3.Connection, memory_id: str) -> bool:
    return db.execute("DELETE FROM memories WHERE id = ?", (memory_id,)).rowcount > 0


def format_for_prompt(db: sqlite3.Connection) -> str:
    """Los recuerdos más recientes que caben en el presupuesto del prompt."""
    lines: list[str] = []
    used = 0
    for row in list_all(db):
        line = f"- {row['content']}"
        if used + len(line) > PROMPT_BUDGET_CHARS:
            break
        lines.append(line)
        used += len(line)
    return "\n".join(lines)
