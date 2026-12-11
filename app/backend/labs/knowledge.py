"""Busqueda lexical en el temario CCNA local y en referencias verificadas."""

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from .topics import load_blueprint

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SOURCES_PATH = PROJECT_ROOT / "cyberlab" / "knowledge" / "sources.json"

_STOPWORDS = {
    "a", "al", "de", "del", "el", "en", "es", "la", "las", "los", "mi",
    "que", "se", "un", "una", "y", "con", "para", "por", "como", "me",
    "quiero", "necesito", "explica", "explicame", "dime", "sobre",
}


def _normalize(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.lower())
    return "".join(char for char in folded if not unicodedata.combining(char))


def _tokens(value: str) -> set[str]:
    return {
        token for token in re.findall(r"[a-z0-9]+", _normalize(value))
        if len(token) > 1 and token not in _STOPWORDS
    }


@lru_cache(maxsize=1)
def _documents() -> tuple[dict[str, str], ...]:
    blueprint = load_blueprint()
    documents = []
    for domain in blueprint["domains"]:
        for topic in domain["topics"]:
            documents.append({
                "title": f"CCNA {blueprint['version']} {topic['id']} {topic['title']}",
                "summary": f"{domain['name']}. {topic.get('lab_hint', '')}".strip(),
                "url": blueprint["source"],
                "keywords": f"CCNA Cisco {domain['id']} {topic['id']} {topic['title']}",
            })

    source_data = json.loads(SOURCES_PATH.read_text(encoding="utf-8"))
    for source in source_data["sources"]:
        documents.append({
            "title": source["title"],
            "summary": source["summary"],
            "url": source["url"],
            "keywords": " ".join(source["keywords"]),
        })
    return tuple(documents)


def retrieve(query: str, limit: int = 5) -> list[dict[str, str]]:
    """Devuelve fragmentos pertinentes con la URL primaria para citarlos."""
    query_tokens = _tokens(query)
    if not query_tokens or limit < 1:
        return []

    matches = []
    for document in _documents():
        title_tokens = _tokens(document["title"])
        keyword_tokens = _tokens(document["keywords"])
        summary_tokens = _tokens(document["summary"])
        score = (
            4 * len(query_tokens & title_tokens)
            + 2 * len(query_tokens & keyword_tokens)
            + len(query_tokens & summary_tokens)
        )
        if score:
            matches.append((score, document))

    matches.sort(key=lambda item: (-item[0], item[1]["title"]))
    return [
        {
            "title": document["title"],
            "summary": document["summary"],
            "url": document["url"],
        }
        for _, document in matches[:limit]
    ]


def format_context(query: str, limit: int = 5) -> str:
    """Prepara referencias breves para el prompt sin copiar los documentos originales."""
    references = retrieve(query, limit)
    if not references:
        return ""
    return "\n\n".join(
        f"[{reference['title']}]\n{reference['summary']}\nFuente: {reference['url']}"
        for reference in references
    )
