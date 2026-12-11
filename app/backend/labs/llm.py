"""Llamada al modelo local pidiendo una respuesta JSON con esquema fijo.

Usa el mismo proveedor y el mismo modelo que el chat de ADRIA (variables de
entorno ADRIA_LLM_PROVIDER, LMSTUDIO_URL, OLLAMA_URL y la tabla app_settings).
"""

import copy
import json
import logging
import os
import re
import sqlite3
import time
from pathlib import Path

import httpx

logger = logging.getLogger("uvicorn.error")

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATABASE_PATH = PROJECT_ROOT / "database" / "adria_ai.db"

MAX_TOKENS = int(os.environ.get("ADRIA_LABS_MAX_TOKENS", "12000"))
TIMEOUT_SECONDS = float(os.environ.get("ADRIA_LABS_TIMEOUT", "900"))
LAB_TEMPERATURE = float(os.environ.get("ADRIA_LABS_TEMPERATURE", "0.4"))


class LLMError(RuntimeError):
    pass


def _provider() -> str:
    return os.environ.get("ADRIA_LLM_PROVIDER", "lmstudio").strip().lower()


def _model_name() -> str:
    default = os.environ.get("ADRIA_MODEL", "qwen3.5-9b")
    try:
        with sqlite3.connect(DATABASE_PATH) as db:
            row = db.execute("SELECT value FROM app_settings WHERE key = 'model'").fetchone()
        return row[0] if row else default
    except sqlite3.Error:
        return default


def inline_schema(schema: dict) -> dict:
    """Sustituye los $ref por su definición: algunos motores locales no soportan $defs."""
    definitions = schema.get("$defs", {})

    def resolve(node):
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return resolve(copy.deepcopy(definitions[name]))
            return {key: resolve(value) for key, value in node.items() if key != "$defs"}
        if isinstance(node, list):
            return [resolve(item) for item in node]
        return node

    return resolve(schema)


def extract_json(text: str) -> dict:
    """Saca el objeto JSON de la respuesta aunque venga con <think> o bloques ```."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise LLMError("El modelo no devolvió un objeto JSON.")
    try:
        return json.loads(text[start:end + 1])
    except json.JSONDecodeError as error:
        raise LLMError(f"El JSON del modelo no es válido: {error}") from error


async def model_status() -> dict:
    """¿Está el modelo local encendido y cargado? Respuesta rápida para la guía de la página."""
    provider, model = _provider(), _model_name()
    status = {"provider": provider, "model": model, "online": False, "loaded": False, "available": [], "detail": ""}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(3.0)) as client:
            if provider == "lmstudio":
                url = os.environ.get("LMSTUDIO_URL", os.environ.get("ADRIA_LLM_URL", "http://localhost:1234"))
                response = await client.get(f"{url}/v1/models")
                response.raise_for_status()
                names = [item.get("id", "") for item in response.json().get("data", [])]
            else:
                url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
                response = await client.get(f"{url}/api/tags")
                response.raise_for_status()
                names = [item.get("name", "") for item in response.json().get("models", [])]
    except (httpx.HTTPError, ValueError) as error:
        status["detail"] = f"No responde en {url}: {type(error).__name__}"
        return status
    status.update(online=True, available=names[:20])
    status["loaded"] = any(model.lower() in name.lower() for name in names)
    if not status["loaded"]:
        status["detail"] = f"El servidor responde, pero no tiene cargado {model}."
    return status


async def complete_json(messages: list[dict], schema: dict) -> dict:
    started = time.perf_counter()
    provider = _provider()
    model = _model_name()
    flat_schema = inline_schema(schema)
    timeout = httpx.Timeout(TIMEOUT_SECONDS, connect=10.0)

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            if provider == "lmstudio":
                url = os.environ.get("LMSTUDIO_URL", os.environ.get("ADRIA_LLM_URL", "http://localhost:1234"))
                payload = {
                    "model": model,
                    "messages": messages,
                    "temperature": LAB_TEMPERATURE,
                    "max_tokens": MAX_TOKENS,
                    "stream": False,
                    "response_format": {
                        "type": "json_schema",
                        "json_schema": {"name": "ccna_lab", "strict": True, "schema": flat_schema},
                    },
                }
                response = await client.post(f"{url}/v1/chat/completions", json=payload)
                if response.status_code == 400:
                    # Versiones antiguas de LM Studio sin salida estructurada.
                    payload.pop("response_format")
                    response = await client.post(f"{url}/v1/chat/completions", json=payload)
                response.raise_for_status()
                data = response.json()
                choice = data["choices"][0]
                if choice.get("finish_reason") == "length":
                    if not (choice.get("message", {}).get("content") or "").strip():
                        raise LLMError(
                            "El modelo agotó los tokens sin devolver el JSON del laboratorio. "
                            "Carga qwen3.5-9b con al menos 16k de contexto."
                        )
                content = choice["message"].get("content") or ""
                if not content.strip():
                    content = choice["message"].get("reasoning_content") or ""
                finish_reason = choice.get("finish_reason")
                usage = data.get("usage") or {}
            else:
                url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
                payload = {
                    "model": model,
                    "messages": messages,
                    "stream": False,
                    "format": flat_schema,
                    "options": {"temperature": LAB_TEMPERATURE, "num_ctx": 16384, "num_predict": MAX_TOKENS},
                }
                response = await client.post(f"{url}/api/chat", json=payload)
                response.raise_for_status()
                data = response.json()
                if data.get("done_reason") == "length":
                    if not (data.get("message", {}).get("content") or "").strip():
                        raise LLMError("El modelo se quedó sin tokens antes de devolver el laboratorio.")
                content = data["message"].get("content") or data["message"].get("thinking") or ""
                finish_reason = data.get("done_reason")
                usage = {
                    "prompt_tokens": data.get("prompt_eval_count"),
                    "completion_tokens": data.get("eval_count"),
                }
    except httpx.ConnectError as error:
        raise LLMError("No se puede conectar con el modelo local. ¿Está LM Studio u Ollama arrancado?") from error
    except httpx.TimeoutException as error:
        raise LLMError("El modelo local tardó demasiado en generar el laboratorio.") from error
    except httpx.HTTPStatusError as error:
        raise LLMError(f"Error del modelo local ({error.response.status_code}): {error.response.text[:300]}") from error

    logger.info(
        "Generación LLM de laboratorio: provider=%s model=%s elapsed_s=%.1f "
        "prompt_tokens=%s completion_tokens=%s finish_reason=%s",
        provider,
        model,
        time.perf_counter() - started,
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        finish_reason,
    )
    return extract_json(content)
