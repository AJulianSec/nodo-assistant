"""Base de conocimiento local (RAG) con búsqueda híbrida.

Cada documento se parte en fragmentos que se indexan dos veces:

* FTS5 de SQLite (BM25): encuentra coincidencias exactas de palabras,
  comandos IOS, siglas...
* Embeddings del modelo local de LM Studio (nomic-embed): encuentra
  fragmentos que dicen lo mismo con otras palabras.

Las dos listas se combinan con Reciprocal Rank Fusion. Si el modelo de
embeddings no está cargado, la búsqueda sigue funcionando solo con BM25.
Todo se queda en el PC.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import sqlite3
import uuid
from array import array
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

logger = logging.getLogger("uvicorn.error")

CHUNK_CHARS = 1000
CHUNK_OVERLAP = 150
EMBED_BATCH = 32
MIN_SEMANTIC_SCORE = 0.55
MAX_DOCUMENT_CHARS = 2_000_000


def init(db: sqlite3.Connection) -> None:
    db.execute("""
        CREATE TABLE IF NOT EXISTS kb_documents (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            source TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            chars INTEGER NOT NULL,
            chunks INTEGER NOT NULL,
            embedded INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS kb_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id TEXT NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
            idx INTEGER NOT NULL,
            text TEXT NOT NULL,
            embedding BLOB
        )
    """)
    db.execute("CREATE INDEX IF NOT EXISTS idx_kb_chunks_doc ON kb_chunks(doc_id)")
    db.execute("""
        CREATE VIRTUAL TABLE IF NOT EXISTS kb_fts USING fts5(
            text, chunk_id UNINDEXED, tokenize = 'unicode61 remove_diacritics 2'
        )
    """)


# --------------------------------------------------------------------------- #
# Embeddings
# --------------------------------------------------------------------------- #

@dataclass
class Embedder:
    url: str
    model: str
    enabled: bool = True

    async def embed(self, texts: list[str], kind: str) -> list[list[float]] | None:
        """``kind`` es "document" o "query" (nomic usa prefijos distintos)."""
        if not self.enabled or not texts or not self.model:
            return None
        prefix = "search_query: " if kind == "query" else "search_document: "
        if "nomic" not in self.model.lower():
            prefix = ""
        vectors: list[list[float]] = []
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=5.0)) as client:
                for start in range(0, len(texts), EMBED_BATCH):
                    batch = [prefix + text for text in texts[start:start + EMBED_BATCH]]
                    response = await client.post(
                        f"{self.url}/v1/embeddings",
                        json={"model": self.model, "input": batch},
                    )
                    response.raise_for_status()
                    data = sorted(response.json()["data"], key=lambda item: item["index"])
                    vectors.extend(_normalize(item["embedding"]) for item in data)
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
            logger.info("Embeddings no disponibles, se usará solo BM25: %s", error)
            return None
        return vectors if len(vectors) == len(texts) else None


def _normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def _pack(vector: list[float]) -> bytes:
    return array("f", vector).tobytes()


def _unpack(blob: bytes) -> array:
    values = array("f")
    values.frombytes(blob)
    return values


# --------------------------------------------------------------------------- #
# Ingesta
# --------------------------------------------------------------------------- #

def chunk_text(text: str) -> list[str]:
    text = re.sub(r"\r\n?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return []
    paragraphs = [part.strip() for part in text.split("\n\n") if part.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        while len(paragraph) > CHUNK_CHARS:
            cut = paragraph.rfind(" ", 0, CHUNK_CHARS)
            cut = cut if cut > CHUNK_CHARS // 2 else CHUNK_CHARS
            if current:
                chunks.append(current)
                current = ""
            chunks.append(paragraph[:cut].strip())
            paragraph = paragraph[max(0, cut - CHUNK_OVERLAP):].strip()
        if len(current) + len(paragraph) + 2 <= CHUNK_CHARS:
            current = f"{current}\n\n{paragraph}" if current else paragraph
        else:
            if current:
                chunks.append(current)
            tail = current[-CHUNK_OVERLAP:] if current else ""
            tail = tail[tail.find(" ") + 1:] if " " in tail else tail
            current = f"{tail}\n\n{paragraph}".strip() if tail else paragraph
    if current:
        chunks.append(current)
    return chunks


async def ingest(
    db_factory,
    embedder: Embedder | None,
    name: str,
    text: str,
    source: str = "upload",
) -> dict:
    """Indexa un documento. Si ya existe uno igual (mismo contenido), lo devuelve."""
    text = text[:MAX_DOCUMENT_CHARS]
    content_hash = hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest()
    with db_factory() as db:
        existing = db.execute(
            "SELECT * FROM kb_documents WHERE content_hash = ?", (content_hash,)
        ).fetchone()
        if existing:
            return {**dict(existing), "duplicate": True}

    chunks = chunk_text(text)
    if not chunks:
        raise ValueError("El documento no tiene texto que indexar.")
    vectors = await embedder.embed(chunks, "document") if embedder else None

    doc_id = str(uuid.uuid4())
    row = {
        "id": doc_id,
        "name": name[:200],
        "source": source,
        "content_hash": content_hash,
        "chars": len(text),
        "chunks": len(chunks),
        "embedded": 1 if vectors else 0,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with db_factory() as db:
        db.execute(
            """INSERT INTO kb_documents
               (id, name, source, content_hash, chars, chunks, embedded, created_at)
               VALUES (:id, :name, :source, :content_hash, :chars, :chunks, :embedded, :created_at)""",
            row,
        )
        for index, chunk in enumerate(chunks):
            cursor = db.execute(
                "INSERT INTO kb_chunks (doc_id, idx, text, embedding) VALUES (?, ?, ?, ?)",
                (doc_id, index, chunk, _pack(vectors[index]) if vectors else None),
            )
            db.execute(
                "INSERT INTO kb_fts (text, chunk_id) VALUES (?, ?)",
                (f"{name}\n{chunk}", cursor.lastrowid),
            )
    return {**row, "duplicate": False}


async def reembed_missing(db_factory, embedder: Embedder) -> int:
    """Calcula embeddings de documentos que se indexaron sin el modelo cargado."""
    with db_factory() as db:
        rows = db.execute(
            "SELECT id, text FROM kb_chunks WHERE embedding IS NULL ORDER BY id LIMIT 2000"
        ).fetchall()
    if not rows:
        return 0
    vectors = await embedder.embed([row["text"] for row in rows], "document")
    if not vectors:
        return 0
    with db_factory() as db:
        db.executemany(
            "UPDATE kb_chunks SET embedding = ? WHERE id = ?",
            [(_pack(vector), row["id"]) for vector, row in zip(vectors, rows)],
        )
        db.execute("""
            UPDATE kb_documents SET embedded = 1
            WHERE NOT EXISTS (
                SELECT 1 FROM kb_chunks c
                WHERE c.doc_id = kb_documents.id AND c.embedding IS NULL
            )
        """)
    return len(rows)


def list_documents(db: sqlite3.Connection) -> list[dict]:
    return [
        dict(row)
        for row in db.execute(
            "SELECT id, name, source, chars, chunks, embedded, created_at "
            "FROM kb_documents ORDER BY created_at DESC"
        )
    ]


def delete_document(db: sqlite3.Connection, doc_id: str) -> bool:
    db.execute(
        "DELETE FROM kb_fts WHERE chunk_id IN (SELECT id FROM kb_chunks WHERE doc_id = ?)",
        (doc_id,),
    )
    db.execute("DELETE FROM kb_chunks WHERE doc_id = ?", (doc_id,))
    return db.execute("DELETE FROM kb_documents WHERE id = ?", (doc_id,)).rowcount > 0


def has_documents(db: sqlite3.Connection) -> bool:
    return db.execute("SELECT 1 FROM kb_documents LIMIT 1").fetchone() is not None


# --------------------------------------------------------------------------- #
# Búsqueda
# --------------------------------------------------------------------------- #

def _fts_query(query: str) -> str:
    words = re.findall(r"[\wÀ-ÿ./-]{2,}", query.lower())
    words = [word.strip("./-") for word in words if len(word.strip("./-")) >= 2]
    return " OR ".join(f'"{word}"' for word in dict.fromkeys(words))[:1000]


def _keyword_hits(db: sqlite3.Connection, query: str, limit: int) -> list[int]:
    fts = _fts_query(query)
    if not fts:
        return []
    try:
        rows = db.execute(
            "SELECT chunk_id FROM kb_fts WHERE kb_fts MATCH ? ORDER BY bm25(kb_fts) LIMIT ?",
            (fts, limit),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    return [int(row[0]) for row in rows]


def _semantic_hits(
    db: sqlite3.Connection, query_vector: list[float], limit: int
) -> list[tuple[int, float]]:
    scored: list[tuple[float, int]] = []
    for row in db.execute("SELECT id, embedding FROM kb_chunks WHERE embedding IS NOT NULL"):
        vector = _unpack(row["embedding"])
        if len(vector) != len(query_vector):
            continue
        score = sum(a * b for a, b in zip(vector, query_vector))
        scored.append((score, int(row["id"])))
    scored.sort(reverse=True)
    return [(chunk_id, score) for score, chunk_id in scored[:limit]]


async def search(
    db_factory,
    embedder: Embedder | None,
    query: str,
    limit: int = 5,
    require_relevance: bool = False,
) -> list[dict]:
    """Devuelve los fragmentos más relevantes con su documento y puntuación.

    Con ``require_relevance`` solo se devuelven fragmentos con coincidencia de
    palabras o con similitud semántica alta (para inyectarlos sin preguntar).
    """
    with db_factory() as db:
        if not has_documents(db):
            return []
    query_vector = None
    if embedder:
        vectors = await embedder.embed([query], "query")
        query_vector = vectors[0] if vectors else None

    with db_factory() as db:
        keyword = _keyword_hits(db, query, limit * 4)
        semantic = _semantic_hits(db, query_vector, limit * 4) if query_vector else []
        semantic_score = dict(semantic)

        fused: dict[int, float] = {}
        for rank, chunk_id in enumerate(keyword):
            fused[chunk_id] = fused.get(chunk_id, 0) + 1 / (60 + rank)
        for rank, (chunk_id, score) in enumerate(semantic):
            if require_relevance and score < MIN_SEMANTIC_SCORE:
                continue
            fused[chunk_id] = fused.get(chunk_id, 0) + 1 / (60 + rank)

        best = sorted(fused.items(), key=lambda item: item[1], reverse=True)[:limit]
        results = []
        for chunk_id, score in best:
            row = db.execute(
                """SELECT c.id, c.text, c.idx, d.name, d.id AS doc_id
                   FROM kb_chunks c JOIN kb_documents d ON d.id = c.doc_id
                   WHERE c.id = ?""",
                (chunk_id,),
            ).fetchone()
            if row:
                results.append({
                    "document": row["name"],
                    "doc_id": row["doc_id"],
                    "chunk": row["idx"],
                    "text": row["text"],
                    "score": round(score, 4),
                    "similarity": round(semantic_score.get(chunk_id, 0.0), 3),
                    "keyword_match": chunk_id in keyword,
                })
        return results


def format_results(results: list[dict], max_chars: int = 6000) -> str:
    parts: list[str] = []
    used = 0
    for result in results:
        block = f"[{result['document']} · fragmento {result['chunk'] + 1}]\n{result['text']}"
        if used + len(block) > max_chars:
            break
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)
