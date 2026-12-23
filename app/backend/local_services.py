"""Servicios locales: estado de LM Studio/Ollama y del asistente OpenJarvis (DAX).

Rutas /api/services/* y /api/openjarvis/*, separadas de main.py en un APIRouter.
main.py llama a configure() con las funciones del proveedor del modelo. Se pasan
como funciones, no como valores, para que lean la configuración en cada petición.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from naming import APP_DATA_DIR

router = APIRouter()
logger = logging.getLogger(__name__)

_llm_list_endpoint: Callable[[], str] = lambda: ""
_llm_provider_name: Callable[[], str] = lambda: ""
_normalize_model_list: Callable[[Any], list] = lambda payload: []
AgentTaskRequest: type[BaseModel] = BaseModel


def configure(*, list_endpoint, provider_name, normalize_model_list, agent_task_model) -> None:
    """Conecta el router con la configuración del modelo que vive en main.py."""
    global _llm_list_endpoint, _llm_provider_name, _normalize_model_list, AgentTaskRequest
    _llm_list_endpoint, _llm_provider_name = list_endpoint, provider_name
    _normalize_model_list, AgentTaskRequest = normalize_model_list, agent_task_model


OPENJARVIS_HOME = Path(
    os.environ.get(
        "OPENJARVIS_HOME",
        Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        / "OpenJarvis",
    )
)
OPENJARVIS_SOURCE_DIR = OPENJARVIS_HOME / "src"
OPENJARVIS_API_URL = "http://127.0.0.1:8001"
OPENJARVIS_FRONTEND_URL = "http://127.0.0.1:5173"
OPENJARVIS_LOG_PATH = APP_DATA_DIR / "logs" / "openjarvis-gui.log"
LOCAL_LOG_DIRECTORY = APP_DATA_DIR / "logs"
# Tarea programada de Windows que arranca LM Studio, Nodo y DAX. "ADRIA AI Local Services"
# es el nombre que tenía en instalaciones anteriores al cambio de nombre.
SERVICE_TASK_NAMES = ("Nodo Local Services", "ADRIA AI Local Services")
openjarvis_gui_process: subprocess.Popen | None = None


async def _openjarvis_service_ready(client: httpx.AsyncClient, url: str) -> bool:
    try:
        response = await client.get(url)
    except httpx.RequestError:
        return False
    return response.is_success


async def _openjarvis_json(
    client: httpx.AsyncClient, url: str
) -> tuple[dict | None, str | None]:
    try:
        response = await client.get(url)
        response.raise_for_status()
        result = response.json()
    except httpx.RequestError:
        logger.warning("OpenJarvis no responde en %s", url, exc_info=True)
        return None, "No se pudo conectar con el servicio."
    except httpx.HTTPStatusError as error:
        return None, f"HTTP {error.response.status_code}"
    except ValueError:
        logger.warning("Respuesta JSON no válida de %s", url, exc_info=True)
        return None, "Respuesta JSON no válida."

    if not isinstance(result, dict):
        return None, "La respuesta del servicio no es un objeto JSON."
    return result, None


def _speech_capability(
    info: dict | None, error: str | None
) -> dict:
    if info is None:
        return {"available": None, "reason": error or "No se pudo comprobar."}
    return {
        "available": bool(info.get("available")),
        "reason": info.get("reason"),
        "backend": info.get("backend"),
    }


@router.get("/api/services/status")
async def services_status():
    async with httpx.AsyncClient(timeout=2.0) as client:
        llm_result, jarvis_api_result, jarvis_web_result, speech_result, tts_result = (
            await asyncio.gather(
                _openjarvis_json(client, _llm_list_endpoint()),
                _openjarvis_json(client, f"{OPENJARVIS_API_URL}/health"),
                _openjarvis_json(client, OPENJARVIS_FRONTEND_URL),
                _openjarvis_json(
                    client, f"{OPENJARVIS_API_URL}/v1/speech/health"
                ),
                _openjarvis_json(
                    client, f"{OPENJARVIS_API_URL}/v1/speech/tts/health"
                ),
            )
        )

    installed = (
        (OPENJARVIS_SOURCE_DIR / "pyproject.toml").is_file()
        and (OPENJARVIS_SOURCE_DIR / "frontend" / "package.json").is_file()
    )
    llm_info, _ = llm_result
    jarvis_api, jarvis_api_error = jarvis_api_result
    jarvis_web, jarvis_web_error = jarvis_web_result
    speech_info, speech_error = speech_result
    tts_info, tts_error = tts_result

    models = _normalize_model_list(llm_info) if llm_info else []
    return {
        "nodo": {"online": True},
        "llm": {
            "provider": _llm_provider_name(),
            "online": llm_info is not None,
            "model_count": len(models) if isinstance(models, list) else 0,
        },
        "dax": {
            "installed": installed,
            "api_online": jarvis_api is not None,
            "web_online": jarvis_web is not None,
            "api_error": jarvis_api_error,
            "web_error": jarvis_web_error,
            "speech_input": _speech_capability(speech_info, speech_error),
            "speech_output": _speech_capability(tts_info, tts_error),
        },
    }


def _read_log_tail(path: Path, limit: int = 12_000) -> str:
    try:
        with path.open("rb") as log_file:
            log_file.seek(0, os.SEEK_END)
            size = log_file.tell()
            log_file.seek(max(0, size - limit))
            content = log_file.read(limit).decode("utf-8", errors="replace")
    except FileNotFoundError:
        return "Todavía no hay registros para este servicio."
    except OSError:
        logger.exception("No se pudo leer el registro %s", path)
        return "No se pudo leer el registro. El motivo está en el registro del backend."
    return content.strip() or "El registro está vacío."


@router.get("/api/services/logs")
async def services_logs():
    log_files = {
        "inicio": LOCAL_LOG_DIRECTORY / "startup.log",
        "llm": LOCAL_LOG_DIRECTORY / "lmstudio-error.log",
        "nodo": LOCAL_LOG_DIRECTORY / "nodo-backend-error.log",
        "dax_api": OPENJARVIS_LOG_PATH,
        "dax_web": LOCAL_LOG_DIRECTORY / "openjarvis-frontend-error.log",
    }
    return {name: _read_log_tail(path) for name, path in log_files.items()}


@router.post("/api/services/retry")
async def retry_local_services():
    if os.name != "nt":
        raise HTTPException(
            status_code=501,
            detail="El reinicio automático solo está disponible en Windows.",
        )

    schtasks = shutil.which("schtasks.exe") or shutil.which("schtasks")
    if not schtasks:
        raise HTTPException(
            status_code=503,
            detail="No se encuentra el Programador de tareas de Windows.",
        )

    result = None
    for task_name in SERVICE_TASK_NAMES:  # el nombre nuevo primero; si no existe, el de instalaciones antiguas
        try:
            result = subprocess.run(
                [schtasks, "/Run", "/TN", task_name],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise HTTPException(
                status_code=504,
                detail="Windows tardó demasiado en iniciar la tarea de servicios.",
            ) from error
        except OSError as error:
            raise HTTPException(
                status_code=503,
                detail=f"No se pudo ejecutar la tarea de inicio: {error}",
            ) from error
        if result.returncode == 0:
            break

    if result is None or result.returncode != 0:
        detail = ((result.stderr or result.stdout).strip() if result else "")
        raise HTTPException(
            status_code=503,
            detail=detail or f"No se pudo iniciar la tarea {SERVICE_TASK_NAMES[0]}.",
        )

    return {"started": True, "message": "Se solicitó la comprobación e inicio de servicios."}


@router.get("/api/openjarvis/status")
async def openjarvis_status():
    async with httpx.AsyncClient(timeout=2.0) as client:
        api_ready, frontend_ready = await asyncio.gather(
            _openjarvis_service_ready(client, f"{OPENJARVIS_API_URL}/health"),
            _openjarvis_service_ready(client, OPENJARVIS_FRONTEND_URL),
        )
        speech_result, tts_result, managed_agents_result = await asyncio.gather(
            _openjarvis_json(client, f"{OPENJARVIS_API_URL}/v1/speech/health"),
            _openjarvis_json(client, f"{OPENJARVIS_API_URL}/v1/speech/tts/health"),
            _openjarvis_json(
                client, f"{OPENJARVIS_API_URL}/v1/managed-agents"
            ),
        )

    installed = (
        (OPENJARVIS_SOURCE_DIR / "pyproject.toml").is_file()
        and (OPENJARVIS_SOURCE_DIR / "frontend" / "package.json").is_file()
    )
    managed_agents_info, managed_agents_error = managed_agents_result
    managed_agents = (
        managed_agents_info.get("agents") if managed_agents_info is not None else None
    )
    if managed_agents_info is not None and not isinstance(managed_agents, list):
        managed_agents_error = "La respuesta no contiene una lista de agentes."
        managed_agents = None

    startup_error = None
    if openjarvis_gui_process and openjarvis_gui_process.poll() is not None:
        if not frontend_ready:
            try:
                startup_error = OPENJARVIS_LOG_PATH.read_text(
                    encoding="utf-8", errors="replace"
                )[-2000:].strip()
            except OSError:
                logger.exception("No se pudo leer el registro de OpenJarvis")
                startup_error = "OpenJarvis se cerró y no se pudo leer su registro."
            if not startup_error:
                startup_error = (
                    "El proceso de OpenJarvis terminó con código "
                    f"{openjarvis_gui_process.returncode}."
                )

    return {
        "installed": installed,
        "api_ready": api_ready,
        "frontend_ready": frontend_ready,
        "speech_input": _speech_capability(*speech_result),
        "speech_output": _speech_capability(*tts_result),
        "managed_agents_count": (
            len(managed_agents) if managed_agents is not None else None
        ),
        "managed_agents_error": managed_agents_error,
        "startup_error": startup_error,
    }


@router.post("/api/openjarvis/start")
async def start_openjarvis():
    global openjarvis_gui_process

    status = await openjarvis_status()
    if status["frontend_ready"]:
        return {"started": False, **status}
    if not status["installed"]:
        raise HTTPException(
            status_code=409,
            detail=(
                "OpenJarvis no está instalado. Sigue las instrucciones "
                "de instalación de su espacio en Nodo."
            ),
        )
    if openjarvis_gui_process and openjarvis_gui_process.poll() is None:
        return {"started": False, **status}

    uv = shutil.which("uv")
    if not uv and os.name == "nt":
        local_uv = Path.home() / ".local" / "bin" / "uv.exe"
        if local_uv.is_file():
            uv = str(local_uv)
    if not uv:
        raise HTTPException(
            status_code=503,
            detail="No se encuentra uv. Reinstala OpenJarvis con su instalador oficial.",
        )

    if not (OPENJARVIS_SOURCE_DIR / "frontend" / "package.json").is_file():
        raise HTTPException(
            status_code=409,
            detail="No se encuentra la interfaz web de OpenJarvis en su carpeta de instalación.",
        )

    try:
        OPENJARVIS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with OPENJARVIS_LOG_PATH.open("w", encoding="utf-8") as log_file:
            creationflags = (
                subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                if os.name == "nt"
                else 0
            )
            openjarvis_gui_process = subprocess.Popen(
                [
                    uv,
                    "run",
                    "--extra",
                    "desktop",
                    "jarvis",
                    "gui",
                    "--frontend-port",
                    "5173",
                    "--api-port",
                    "8001",
                    "--no-browser",
                ],
                cwd=OPENJARVIS_SOURCE_DIR,
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
    except OSError as error:
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo iniciar OpenJarvis: {error}",
        ) from error

    return {"started": True, **status}


@router.get("/api/openjarvis/agents")
async def list_openjarvis_agents():
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(
                f"{OPENJARVIS_API_URL}/v1/managed-agents"
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=503,
            detail=f"No se pudo consultar OpenJarvis: {error}",
        ) from error
    except httpx.HTTPStatusError as error:
        raise HTTPException(
            status_code=502,
            detail=(
                "OpenJarvis devolvió un error "
                f"({error.response.status_code}): {error.response.text[:500]}"
            ),
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=502,
            detail="OpenJarvis devolvió una respuesta JSON no válida.",
        ) from error

    agents = payload.get("agents") if isinstance(payload, dict) else None
    if not isinstance(agents, list) or any(
        not isinstance(agent, dict)
        or not isinstance(agent.get("id"), str)
        or not isinstance(agent.get("name"), str)
        or not isinstance(agent.get("status"), str)
        for agent in agents
    ):
        raise HTTPException(
            status_code=502,
            detail="OpenJarvis devolvió una lista de agentes no válida.",
        )
    return {"agents": agents}


async def _openjarvis_agent_action(agent_id: str, action: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", agent_id):
        raise HTTPException(status_code=400, detail="Identificador de agente no válido.")

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{OPENJARVIS_API_URL}/v1/managed-agents/{agent_id}/{action}"
            )
            response.raise_for_status()
            if not response.content:
                return {"status": "ok"}
            payload = response.json()
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=503,
            detail=f"No se pudo conectar con OpenJarvis: {error}",
        ) from error
    except httpx.HTTPStatusError as error:
        raise HTTPException(
            status_code=502,
            detail=(
                "OpenJarvis devolvió un error "
                f"({error.response.status_code}): {error.response.text[:500]}"
            ),
        ) from error
    except ValueError as error:
        raise HTTPException(
            status_code=502,
            detail="OpenJarvis devolvió una respuesta JSON no válida.",
        ) from error

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=502,
            detail="OpenJarvis devolvió una respuesta no válida.",
        )
    return payload


@router.post("/api/openjarvis/agents/{agent_id}/run")
async def run_openjarvis_agent(agent_id: str):
    return await _openjarvis_agent_action(agent_id, "run")


@router.post("/api/openjarvis/agents/{agent_id}/task")
async def create_openjarvis_agent_task(
    agent_id: str,
    request: AgentTaskRequest,
):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", agent_id):
        raise HTTPException(status_code=400, detail="Identificador de agente no válido.")

    description = request.description.strip()
    if not description:
        raise HTTPException(status_code=400, detail="Describe la tarea del agente.")

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            task_response = await client.post(
                f"{OPENJARVIS_API_URL}/v1/managed-agents/{agent_id}/tasks",
                json={"description": description},
            )
            task_response.raise_for_status()
            task_payload = task_response.json()

            run_response = await client.post(
                f"{OPENJARVIS_API_URL}/v1/managed-agents/{agent_id}/run"
            )
            run_response.raise_for_status()
            run_payload = run_response.json()
    except httpx.RequestError as error:
        raise HTTPException(
            status_code=503,
            detail=f"No se pudo iniciar la tarea en OpenJarvis: {error}",
        ) from error
    except httpx.HTTPStatusError as error:
        detail = error.response.text[:500]
        raise HTTPException(
            status_code=502,
            detail=f"OpenJarvis rechazó la tarea ({error.response.status_code}): {detail}",
        ) from error
    except json.JSONDecodeError as error:
        raise HTTPException(
            status_code=502,
            detail="OpenJarvis devolvió una respuesta JSON no válida.",
        ) from error

    return {"task": task_payload, "run": run_payload}


@router.post("/api/openjarvis/agents/{agent_id}/pause")
async def pause_openjarvis_agent(agent_id: str):
    return await _openjarvis_agent_action(agent_id, "pause")


@router.post("/api/openjarvis/agents/{agent_id}/resume")
async def resume_openjarvis_agent(agent_id: str):
    return await _openjarvis_agent_action(agent_id, "resume")
