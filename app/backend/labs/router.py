"""Endpoints /api/labs del generador y corrector de laboratorios CCNA."""

import ipaddress
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from . import export, grader, live, pktbuilder, selftrain, store, validator
from .generator import _normalize_structure, _tidy, generate_lab, resolve_request, use_designer
from .knowledge import format_context
from .llm import LLMError
from .models import ClabInspectRequest, DeployRequest, GenerateRequest, Issue, Lab, LiveRequest, PasteGradeRequest
from .topics import all_topics, labable_topic_ids, load_blueprint

logger = logging.getLogger("uvicorn.error")
router = APIRouter(prefix="/api/labs", tags=["labs"])
store.init()
selftrain.init()

PACKET_TRACER_BRIDGE_HTML = """<!doctype html>
<html lang="es">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Nodo · Packet Tracer</title>
<style>
body{font:14px sans-serif;background:#101827;color:#e5e7eb;padding:16px}
#state{color:#93c5fd}#detail{color:#9ca3af;white-space:pre-wrap}
</style></head>
<body><strong>Nodo · Packet Tracer</strong>
<p id="state">Conectando con Nodo…</p><pre id="detail"></pre>
<script>
var state = document.getElementById("state");
var detail = document.getElementById("detail");
var busy = false;
function show(message, extra) {
  state.textContent = message;
  detail.textContent = extra || "";
}
async function pollChecks() {
  var response = await fetch("/api/labs/packet-tracer/checks/next", {cache: "no-store"});
  if (!response.ok) return false;
  var body = await response.json();
  if (!body.check) return false;
  busy = true;
  show("Corrigiendo el laboratorio abierto…", body.check.commands.length + " comprobaciones");
  webView.ipcCallAsync("getWebViewId", function(id) {
    $se("runChecks", JSON.stringify(body.check), id);
  });
  return true;
}
window.nodoChecksComplete = async function(result) {
  try {
    var response = await fetch("/api/labs/packet-tracer/checks/" + encodeURIComponent(result.id) + "/result", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({outputs: result.outputs || {}, errors: result.errors || {}})
    });
    var body = await response.json();
    if (!response.ok) throw new Error(body.detail || "No se pudo registrar la corrección.");
    show("Corregido: " + body.score + "% (" + body.passed + "/" + body.evaluated + ")", "Mira el resultado en Nodo.");
  } catch (error) {
    show("No se pudo enviar la corrección a Nodo.", error.message);
  } finally {
    busy = false;
  }
};
async function poll() {
  if (busy) return;
  try {
    if (typeof $se === "function" && webView && webView.ipcCallAsync && await pollChecks()) return;
    var response = await fetch("/api/labs/packet-tracer/jobs/next", {cache: "no-store"});
    if (!response.ok) throw new Error("Backend HTTP " + response.status);
    var body = await response.json();
    if (!body.job) {
      show("Conectado. Esperando un laboratorio del chat.");
      return;
    }
    if (typeof $se !== "function" || !webView || !webView.ipcCallAsync) {
      throw new Error("La interfaz de Packet Tracer no tiene acceso al motor del módulo.");
    }
    busy = true;
    show("Creando " + body.job.lab.title + "…", body.job.output_path);
    webView.ipcCallAsync("getWebViewId", function(id) {
      $se("buildLab", JSON.stringify(body.job), id);
    });
  } catch (error) {
    show("Esperando la conexión con Nodo.", error.message);
  }
}
window.nodoJobComplete = async function(result) {
  try {
    var response = await fetch("/api/labs/packet-tracer/jobs/" +
      encodeURIComponent(result.id) + "/result", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({status: result.status, error: result.error || ""})
      });
    var body = await response.json();
    if (!response.ok) throw new Error(body.detail || "No se pudo registrar el resultado.");
    show(result.status === "succeeded" ? "Archivo .pkt creado." : "No se pudo crear el archivo .pkt.",
      result.status === "succeeded" ? body.output_path : (result.error || body.error || ""));
  } catch (error) {
    show("No se pudo comunicar el resultado a Nodo.", error.message);
  } finally {
    busy = false;
  }
};
setInterval(poll, 2000);
poll();
// Nombres antiguos: un módulo de Packet Tracer pegado antes del cambio de nombre sigue llamándolos.
window.adriaChecksComplete = window.nodoChecksComplete;
window.adriaJobComplete = window.nodoJobComplete;
</script></body></html>"""


class PacketTracerCheckResult(BaseModel):
    outputs: dict[str, str] = Field(default_factory=dict)
    errors: dict[str, str] = Field(default_factory=dict)


class PacketTracerCheckRequest(BaseModel):
    auto: bool = False


# Lo que se puede consultar en directo: el módulo ejecuta comandos en equipos IOS (no en PCs).
IOS_ROLES = {"router", "switch", "l3switch"}


class PacketTracerJobResult(BaseModel):
    status: Literal["succeeded", "failed"]
    error: str = Field(default="", max_length=2000)


def _load(lab_id: str):
    found = store.get_lab(lab_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Laboratorio no encontrado.")
    return found


def _public(lab, meta, reveal: bool) -> dict:
    """Sin reveal se ocultan la solución, las averías y lo que esperan las comprobaciones."""
    data = lab.model_dump()
    if not reveal:
        data["solution_configs"] = []
        data["faults"] = []
        data["checks"] = [
            {"id": c["id"], "task_id": c["task_id"], "device": c["device"], "command": c["command"]}
            for c in data["checks"]
        ]
    return {
        **meta,
        "lab": data,
        "commands": grader.required_commands(lab),
        "solution_revealed": reveal,
        "native_job": store.get_packet_tracer_job(meta["id"]),
    }


def _knowledge_context(request: GenerateRequest) -> str:
    topics = all_topics()
    topic_titles = " ".join(
        topics[topic_id]["title"]
        for topic_id in request.topic_ids
        if topic_id in topics
    )
    return format_context(f"{request.prompt} {request.notes} {topic_titles}")


async def generate_from_request(request: GenerateRequest) -> tuple[str, Lab, list[Issue]]:
    allowed = labable_topic_ids()
    invalid = [topic_id for topic_id in request.topic_ids if topic_id not in allowed]
    if invalid:
        raise HTTPException(
            status_code=400,
            detail=f"Estos temas no se pueden practicar en un laboratorio de IOS: {', '.join(invalid)}.",
        )

    resolved = resolve_request(request, store.recommended_topics())
    kind = "intent" if use_designer(resolved) else "lab"
    trace: dict = {}
    lab, issues, rounds = await generate_lab(
        resolved,
        store.learning_context(resolved.topic_ids),
        _knowledge_context(resolved),
        experience_context=selftrain.experience_context(kind, resolved.topic_ids),
        trace=trace,
    )
    lab_id = store.save_lab(lab, issues, rounds, bool(resolved.troubleshooting))
    try:
        selftrain.record_generation(trace, lab.topic_ids, f"{resolved.prompt} {resolved.notes}".strip(), issues,
                                    rounds, lab_id=lab_id, devices=len(lab.devices))
    except Exception as error:  # la memoria nunca debe impedir entregar el laboratorio
        logger.warning("No se pudo guardar la experiencia del laboratorio: %s", error)
    if lab.platform == "packet_tracer":
        create_packet_tracer_file(lab_id, lab)
    return lab_id, lab, issues


def create_packet_tracer_file(lab_id: str, lab: Lab) -> dict:
    """Escribe el .pkt directamente; si la plantilla no tiene algún modelo, lo encarga al módulo."""
    output_path = pktbuilder.PT_DIR / f"nodo-{lab_id[:8]}.pkt"
    try:
        pktbuilder.write_pkt(lab, output_path)
    except (pktbuilder.PktError, ValueError, OSError) as error:
        logger.warning("No se pudo crear el .pkt directamente (%s); se usa el módulo de Packet Tracer.", error)
        job = store.enqueue_packet_tracer_job(lab_id)
        job["direct_error"] = str(error)
        # Aprovecha que el módulo va a trabajar para que guarde también la plantilla completa:
        # a partir de entonces este laboratorio y los siguientes se crean sin abrir Packet Tracer.
        try:
            ensure_template_job()
        except (ValueError, OSError) as template_error:
            logger.warning("No se pudo encargar la plantilla: %s", template_error)
        return job
    return store.record_direct_packet_tracer_file(lab_id, str(output_path))


def _reward(lab_id: str, result: dict) -> None:
    """La nota del alumno sube o baja la calidad del ejemplo que generó ese laboratorio."""
    try:
        selftrain.reward(lab_id, int(result.get("score", 0)))
    except Exception as error:
        logger.warning("No se pudo actualizar la experiencia: %s", error)


def _template_lab() -> Lab:
    return Lab(
        title="Plantilla de modelos de Nodo",
        scenario="Un equipo de cada modelo para que Nodo genere archivos .pkt sin abrir Packet Tracer.",
        topic_ids=["2.1"], difficulty="basico", platform="packet_tracer", objectives=["Plantilla"],
        devices=pktbuilder.TEMPLATE_DEVICES, links=[], addressing=[], tasks=[], solution_configs=[],
    )


def ensure_template_job() -> dict | None:
    """Encarga al módulo de Packet Tracer guardar plantilla.pkt si falta algún modelo."""
    template = pktbuilder.template_path()
    if template.is_file() and not pktbuilder.missing_models(_template_lab(), template):
        return None
    existing = store.pending_template_job(str(template))
    if existing:
        return existing
    if template.is_file():
        # Nunca se sobrescribe un archivo existente: se guarda al lado y se sustituye al terminar.
        template = template.with_name("plantilla-nueva.pkt")
    return store.enqueue_template_job(str(template), _template_lab().model_dump())


def _require_local_bridge(request: Request) -> None:
    client_host = request.client.host if request.client else ""
    try:
        is_loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        is_loopback = False
    if not is_loopback:
        raise HTTPException(status_code=403, detail="El puente solo acepta conexiones locales.")

    origin = request.headers.get("origin")
    if origin and origin not in {
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    }:
        raise HTTPException(status_code=403, detail="Origen no permitido para el puente local.")


@router.get("/packet-tracer/bridge", response_class=HTMLResponse)
async def packet_tracer_bridge_page(request: Request):
    _require_local_bridge(request)
    return HTMLResponse(
        PACKET_TRACER_BRIDGE_HTML,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/packet-tracer/status")
async def packet_tracer_bridge_status(request: Request):
    _require_local_bridge(request)
    return store.packet_tracer_bridge_status()


@router.get("/packet-tracer/jobs/next")
async def next_packet_tracer_job(request: Request):
    _require_local_bridge(request)
    return {"job": store.claim_packet_tracer_job()}


@router.get("/packet-tracer/checks/next")
async def next_packet_tracer_check(request: Request):
    _require_local_bridge(request)
    return {"check": store.claim_packet_tracer_check()}


@router.post("/packet-tracer/checks/{check_id}/result")
async def packet_tracer_check_result(check_id: str, body: PacketTracerCheckResult, request: Request):
    _require_local_bridge(request)
    check = store.get_packet_tracer_check(check_id)
    if check is None or check["status"] != "claimed":
        raise HTTPException(status_code=404, detail="Corrección no encontrada o no reclamada.")
    found = store.get_lab(check["lab_id"])
    if found is None:
        store.finish_packet_tracer_check(check_id, body.outputs, body.errors, None)
        raise HTTPException(status_code=404, detail="El laboratorio ya no existe.")
    lab, _ = found
    outputs = {key: value for key, value in body.outputs.items() if value.strip()}
    result = grader.grade(lab, outputs)
    result["connection_errors"] = body.errors
    result["outputs"] = outputs
    store.finish_packet_tracer_check(check_id, outputs, body.errors, result)
    # Las automáticas solo cuentan como intento cuando el laboratorio está completo; las manuales, siempre.
    if result["evaluated"] and (not check["auto"] or result["score"] == 100):
        store.save_attempt(check["lab_id"], "packet_tracer", result)
        _reward(check["lab_id"], result)
    return {"score": result["score"], "passed": result["passed"], "evaluated": result["evaluated"]}


@router.post("/packet-tracer/jobs/{job_id}/result")
async def packet_tracer_job_result(job_id: str, result: PacketTracerJobResult, request: Request):
    _require_local_bridge(request)
    job = store.get_packet_tracer_job_by_id(job_id)
    if job is None or job["status"] != "claimed":
        raise HTTPException(status_code=404, detail="Trabajo nativo no encontrado o no reclamado.")

    if result.status == "succeeded" and not Path(job["output_path"]).is_file():
        raise HTTPException(
            status_code=409,
            detail="Packet Tracer indicó que guardó el archivo, pero no existe en la ruta esperada.",
        )
    if not store.finish_packet_tracer_job(job_id, result.status, result.error):
        raise HTTPException(status_code=409, detail="El trabajo ya no está en estado de ejecución.")
    saved = Path(job["output_path"])
    if result.status == "succeeded" and saved.name == "plantilla-nueva.pkt":
        saved.replace(pktbuilder.template_path())
    return {
        "id": job_id,
        "status": result.status,
        "output_path": job["output_path"],
        "error": result.error,
    }


@router.get("/topics")
async def topics():
    return {"blueprint": load_blueprint(), "labable": sorted(labable_topic_ids())}


@router.get("/progress")
async def progress():
    return store.progress()


@router.get("/status")
async def labs_status():
    """Estado de cada paso para guiar al usuario en la página: qué está listo y qué falta."""
    from . import llm as llm_module

    labs = store.list_labs()
    return {
        "model": await llm_module.model_status(),
        "labs": len(labs),
        "graded": sum(1 for item in labs if item.get("best_score") is not None),
        "bridge": store.packet_tracer_bridge_status(),
        "template": pktbuilder.template_path().is_file(),
        "selftrain": selftrain.stats(),
    }


class SelfTrainRequest(BaseModel):
    rounds: int = Field(default=20, ge=1, le=500)
    include_large: bool = True


@router.get("/selftrain")
async def selftrain_status():
    """Lo que Nodo ha aprendido: ejemplos buenos, errores frecuentes y estado del bucle."""
    return selftrain.stats()


@router.post("/selftrain/start")
async def selftrain_start(request: SelfTrainRequest):
    return selftrain.start(request.rounds, request.include_large)


@router.post("/selftrain/stop")
async def selftrain_stop():
    return selftrain.stop()


@router.get("/selftrain/dataset")
async def selftrain_dataset(min_quality: int = 60):
    """Ejemplos aprendidos en JSONL (formato chat) para un fine-tuning QLoRA."""
    return Response(
        content=selftrain.export_jsonl(min_quality),
        media_type="application/x-ndjson; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="nodo-ccna-dataset.jsonl"'},
    )


@router.get("/packet-tracer/template")
async def packet_tracer_template_status():
    template = pktbuilder.template_path()
    return {
        "path": str(template),
        "exists": template.is_file(),
        "missing_models": pktbuilder.missing_models(_template_lab(), template) if template.is_file() else
        [f"{d.role}:{d.model}" for d in pktbuilder.TEMPLATE_DEVICES],
        "job": store.pending_template_job(str(template)),
    }


@router.post("/packet-tracer/template")
async def packet_tracer_template_create():
    """Encarga al módulo de Packet Tracer la plantilla con un equipo de cada modelo."""
    job = ensure_template_job()
    return {"job": job, "detail": "La plantilla ya está completa." if job is None else
            "Encargada: abre Packet Tracer con el módulo de Nodo y se guardará sola."}


@router.post("/mcp")
async def mcp(request: dict):
    """Punto MCP ligero basado en JSON-RPC para herramientas de laboratorios."""
    rpc_id = request.get("id")
    method = request.get("method")
    params = request.get("params") or {}

    if method == "initialize":
        result = {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "nodo-labs", "version": "1.0"},
        }
    elif method == "tools/list":
        result = {
            "tools": [
                {
                    "name": "labs_generate",
                    "description": "Genera un laboratorio desde una petición en lenguaje natural.",
                    "inputSchema": GenerateRequest.model_json_schema(),
                },
                {
                    "name": "labs_list_topics",
                    "description": "Lista el temario CCNA y los temas que pueden convertirse en laboratorios.",
                    "inputSchema": {"type": "object", "properties": {}},
                },
                {
                    "name": "labs_validate",
                    "description": "Valida un laboratorio guardado y devuelve sus incidencias.",
                    "inputSchema": {"type": "object", "required": ["lab_id"], "properties": {"lab_id": {"type": "string"}}},
                },
            ],
        }
    elif method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            if name == "labs_list_topics":
                content = {"blueprint": load_blueprint(), "labable": sorted(labable_topic_ids())}
            elif name == "labs_generate":
                generation = GenerateRequest.model_validate(arguments)
                lab_id, _, _ = await generate_from_request(generation)
                content = _public(*store.get_lab(lab_id), reveal=False)
            elif name == "labs_validate":
                lab_id = arguments["lab_id"]
                lab, _ = _load(lab_id)
                issues = validator.validate(lab)
                store.update_issues(lab_id, issues)
                content = {"issues": [issue.model_dump() for issue in issues]}
            else:
                return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32602, "message": f"Herramienta desconocida: {name}"}}
        # El detalle va al registro: la respuesta no lleva el texto interno de la excepción.
        except LLMError:
            logger.exception("MCP: el modelo no pudo completar %s", name)
            message = "El modelo local no pudo completar la petición. Comprueba LM Studio y el registro del backend."
        except HTTPException as error:
            logger.warning("MCP: %s rechazada (%s)", name, error.status_code)
            message = "Laboratorio no encontrado." if error.status_code == 404 else "Petición rechazada: revisa los argumentos."
        except (ValueError, KeyError):
            logger.warning("MCP: argumentos no válidos en %s", name, exc_info=True)
            message = "Argumentos no válidos."
        else:
            message = None
        if message:
            return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32000, "message": message}}
        result = {"content": [{"type": "text", "text": __import__("json").dumps(content, ensure_ascii=False)}]}
    else:
        return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32601, "message": f"Método desconocido: {method}"}}
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


@router.post("/generate")
async def generate(request: GenerateRequest):
    try:
        lab_id, _, _ = await generate_from_request(request)
    except LLMError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    lab, meta = _load(lab_id)
    return _public(lab, meta, reveal=False)


@router.get("")
async def list_labs():
    return store.list_labs()


@router.get("/{lab_id}")
async def get_lab(lab_id: str, reveal: bool = False):
    lab, meta = _load(lab_id)
    return _public(lab, meta, reveal)


@router.get("/{lab_id}/native-job")
async def get_native_job(lab_id: str):
    _load(lab_id)
    return store.get_packet_tracer_job(lab_id)


@router.delete("/{lab_id}")
async def delete_lab(lab_id: str):
    if not store.delete_lab(lab_id):
        raise HTTPException(status_code=404, detail="Laboratorio no encontrado.")
    return {"deleted": True}


@router.post("/{lab_id}/validate")
async def revalidate(lab_id: str):
    lab, _ = _load(lab_id)
    lab = _tidy(_normalize_structure(lab))
    issues = validator.validate(lab)
    store.update_lab(lab_id, lab, issues)
    return {"issues": [issue.model_dump() for issue in issues]}


@router.post("/{lab_id}/grade")
async def grade_pasted(lab_id: str, request: PasteGradeRequest):
    lab, _ = _load(lab_id)
    result = grader.grade(lab, request.outputs)
    if result["evaluated"] == 0:
        raise HTTPException(status_code=400, detail="Pega al menos la salida de un comando para corregir.")
    store.save_attempt(lab_id, "pegado", result)
    _reward(lab_id, result)
    return result


@router.post("/{lab_id}/grade/live")
async def grade_live(lab_id: str, request: LiveRequest):
    lab, _ = _load(lab_id)
    try:
        outputs, errors = await live.collect_outputs(lab, request.devices)
    except live.LiveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except ImportError as error:
        raise HTTPException(status_code=503, detail="Falta Netmiko: pip install netmiko") from error
    result = grader.grade(lab, outputs)
    result["connection_errors"] = errors
    result["outputs"] = outputs
    if result["evaluated"]:
        store.save_attempt(lab_id, "en_vivo", result)
        _reward(lab_id, result)
    return result


@router.post("/{lab_id}/grade/packet-tracer")
async def grade_packet_tracer(lab_id: str, request: PacketTracerCheckRequest):
    """Pide al módulo de Packet Tracer que ejecute los show en el .pkt abierto y corrija."""
    lab, _ = _load(lab_id)
    if lab.platform != "packet_tracer":
        raise HTTPException(status_code=400, detail="Este laboratorio no es de Packet Tracer.")
    if not store.packet_tracer_bridge_status()["online"]:
        raise HTTPException(status_code=409, detail=(
            "Packet Tracer no está conectado. Ábrelo, abre el .pkt del laboratorio y lanza el módulo "
            "«Nodo — Generador Packet Tracer» (Extensions > Scripting > Configure PT Script Modules > Launch)."))
    roles = {device.name: device.role for device in lab.devices}
    # Las mismas comprobaciones que usa el corrector (las del laboratorio y las automáticas).
    commands = [item for item in grader.required_commands(lab) if roles.get(item["device"]) in IOS_ROLES]
    if not commands:
        raise HTTPException(status_code=400, detail="Este laboratorio no tiene comprobaciones en routers o switches.")
    return store.enqueue_packet_tracer_check(lab_id, commands, request.auto)


@router.get("/{lab_id}/grade/packet-tracer/{check_id}")
async def grade_packet_tracer_status(lab_id: str, check_id: str):
    check = store.get_packet_tracer_check(check_id)
    if check is None or check["lab_id"] != lab_id:
        raise HTTPException(status_code=404, detail="Corrección no encontrada.")
    return {"id": check_id, "status": check["status"], "result": check["result"], "errors": check["errors"]}


@router.post("/{lab_id}/deploy")
async def deploy(lab_id: str, request: DeployRequest):
    if not request.confirm:
        raise HTTPException(
            status_code=400,
            detail="Confirma el despliegue: se sobrescribirá la configuración de los equipos indicados.",
        )
    lab, _ = _load(lab_id)
    try:
        return {"results": await live.deploy(lab, request.devices, request.which)}
    except live.LiveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except ImportError as error:
        raise HTTPException(status_code=503, detail="Falta Netmiko: pip install netmiko") from error


@router.post("/{lab_id}/inventory/containerlab")
async def inventory_from_containerlab(lab_id: str, request: ClabInspectRequest):
    lab, _ = _load(lab_id)
    try:
        return {"devices": live.inventory_from_clab(request.inspect_json, lab, request.username, request.password)}
    except live.LiveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/{lab_id}/export/containerlab")
async def export_containerlab(lab_id: str):
    lab, _ = _load(lab_id)
    if lab.platform != "iol":
        raise HTTPException(
            status_code=400,
            detail="Este laboratorio es para Packet Tracer. Genera uno con plataforma IOL para Containerlab.",
        )
    return Response(
        content=export.containerlab_zip(lab, lab_id),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="nodo-{lab_id[:8]}.zip"'},
    )


@router.get("/{lab_id}/export/packet-tracer")
async def export_packet_tracer(lab_id: str):
    lab, _ = _load(lab_id)
    if lab.platform != "packet_tracer":
        raise HTTPException(
            status_code=400,
            detail="Este laboratorio no es para Packet Tracer. Genera uno para Cisco Packet Tracer.",
        )
    return Response(
        content=export.packet_tracer_zip(lab, lab_id),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="nodo-packet-tracer-{lab_id[:8]}.zip"'},
    )


@router.get("/{lab_id}/export/pkt")
async def export_pkt(lab_id: str):
    lab, _ = _load(lab_id)
    try:
        content = pktbuilder.build_pkt(lab)
    except pktbuilder.PktError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="nodo-{lab_id[:8]}.pkt"'},
    )


@router.get("/{lab_id}/export/markdown")
async def export_markdown(lab_id: str, solution: bool = False):
    lab, _ = _load(lab_id)
    return Response(
        content=export.markdown_guide(lab, include_solution=solution),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="laboratorio-{lab_id[:8]}.md"'},
    )
