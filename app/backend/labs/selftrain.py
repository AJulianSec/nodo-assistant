"""Autoentrenamiento por experiencia para el CCNA.

No cambia los pesos del modelo: le da memoria. Cada laboratorio que se genera
deja dos huellas en la base de datos:

* Los errores que el validador (sin IA) le encontró, normalizados y contados
  por tema. Antes de la siguiente generación del mismo tema se le recuerdan
  los más frecuentes ("errores que sueles cometer").
* Si el resultado final no tiene errores, se guarda como ejemplo. Los mejores
  ejemplos del tema (los que no necesitaron reparaciones y luego aprobaron
  los alumnos) se le enseñan como referencia.

El bucle de autoentrenamiento recorre el temario del CCNA generando
laboratorios en segundo plano, para que la memoria se llene sin esperar a que
el alumno los pida. Todo lo aprendido se puede exportar en JSONL (formato
chat) para un fine-tuning real con QLoRA cuando haya ejemplos suficientes.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from . import llm

logger = logging.getLogger("uvicorn.error")

MAX_EXAMPLE_CHARS = 7000


@contextmanager
def _db():
    llm.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(llm.DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def init() -> None:
    with _db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS lab_examples (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                lab_id TEXT,
                topic_ids TEXT NOT NULL,
                prompt TEXT NOT NULL,
                data TEXT NOT NULL,
                devices INTEGER NOT NULL DEFAULT 0,
                quality INTEGER NOT NULL,
                origin TEXT NOT NULL DEFAULT 'usuario',
                created_at TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS lab_mistakes (
                topic_id TEXT NOT NULL,
                pattern TEXT NOT NULL,
                count INTEGER NOT NULL DEFAULT 0,
                example TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (topic_id, pattern)
            )
        """)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------- errores


_DEVICE = re.compile(r"\b(?:R|SW|PC|SRV|CORE|DSW|S|L)\d+[A-Z0-9-]*\b|\b(?:R|SW|PC|SRV|CORE|DSW)-[A-Z0-9-]+\b|\bISP\b")


def normalise_mistake(text: str) -> str:
    """Quita lo concreto (IPs, nombres, números) para contar el mismo error una sola vez."""
    text = re.sub(r"^\[[^\]]*\]\s*", "", text.strip())
    text = re.sub(r"\d+\.\d+\.\d+\.\d+(/\d+)?", "<IP>", text)
    text = re.sub(r"'[^']*'", "'<X>'", text)
    text = _DEVICE.sub("<EQ>", text)
    text = re.sub(r"\b(?:GigabitEthernet|FastEthernet|Ethernet|Serial|Vlan)[\d/.]+", "<IF>", text)
    text = re.sub(r"\d+", "<N>", text)
    return re.sub(r"\s+", " ", text)[:220]


def record_mistakes(topic_ids: list[str], errors: list[str]) -> None:
    if not errors:
        return
    init()
    now = _now()
    with _db() as db:
        for topic_id in topic_ids or ["general"]:
            for error in errors:
                pattern = normalise_mistake(error)
                db.execute(
                    """INSERT INTO lab_mistakes (topic_id, pattern, count, example, updated_at)
                       VALUES (?, ?, 1, ?, ?)
                       ON CONFLICT(topic_id, pattern) DO UPDATE SET count = count + 1, example = excluded.example,
                       updated_at = excluded.updated_at""",
                    (topic_id, pattern, error[:300], now),
                )


def mistakes_context(topic_ids: list[str], limit: int = 8) -> str:
    init()
    if not topic_ids:
        return ""
    marks = ",".join("?" * len(topic_ids))
    with _db() as db:
        rows = db.execute(
            f"""SELECT pattern, SUM(count) AS total, MAX(example) AS example FROM lab_mistakes
                WHERE topic_id IN ({marks}) GROUP BY pattern ORDER BY total DESC LIMIT ?""",
            (*topic_ids, limit),
        ).fetchall()
    if not rows:
        return ""
    lines = [f"- ({row['total']} veces) {row['example']}" for row in rows]
    return ("Errores que has cometido antes en estos temas y que el validador detectó. NO los repitas:\n"
            + "\n".join(lines))


# --------------------------------------------------------------------------- ejemplos


def save_example(kind: str, topic_ids: list[str], prompt: str, data: dict, *, devices: int, repair_rounds: int,
                 warnings: int, lab_id: str | None = None, origin: str = "usuario") -> str:
    """Guarda un resultado sin errores como ejemplo de referencia."""
    init()
    quality = max(10, 100 - 15 * repair_rounds - 3 * warnings)
    example_id = str(uuid.uuid4())
    with _db() as db:
        db.execute(
            """INSERT INTO lab_examples (id, kind, lab_id, topic_ids, prompt, data, devices, quality, origin, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (example_id, kind, lab_id, json.dumps(topic_ids), prompt[:2000], json.dumps(data, ensure_ascii=False),
             devices, quality, origin, _now()),
        )
    return example_id


def reward(lab_id: str, score: int) -> None:
    """La nota del alumno ajusta la calidad del ejemplo: lo que se aprueba se enseña más."""
    init()
    delta = 10 if score >= 80 else -10 if score < 50 else 0
    if not delta:
        return
    with _db() as db:
        db.execute("UPDATE lab_examples SET quality = MAX(0, MIN(150, quality + ?)) WHERE lab_id = ?", (delta, lab_id))


def best_examples(kind: str, topic_ids: list[str], limit: int = 2) -> list[dict]:
    init()
    with _db() as db:
        rows = db.execute(
            "SELECT * FROM lab_examples WHERE kind = ? AND quality >= 40 ORDER BY quality DESC, created_at DESC LIMIT 200",
            (kind,),
        ).fetchall()
    wanted = set(topic_ids)
    scored = []
    for row in rows:
        topics = set(json.loads(row["topic_ids"]))
        overlap = len(wanted & topics)
        if wanted and not overlap:
            continue
        if len(row["data"]) > MAX_EXAMPLE_CHARS:
            continue
        scored.append((overlap, row["quality"], row["created_at"], row))
    scored.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    return [{"prompt": r["prompt"], "data": json.loads(r["data"]), "quality": r["quality"]} for *_, r in scored[:limit]]


def examples_context(kind: str, topic_ids: list[str], limit: int = 2) -> str:
    examples = best_examples(kind, topic_ids, limit)
    if not examples:
        return ""
    what = "intenciones de diseño" if kind == "intent" else "laboratorios"
    parts = [f"Ejemplos de {what} tuyos que pasaron el validador sin errores (úsalos como referencia de formato y calidad, "
             "no los copies; la petición actual manda):"]
    for n, example in enumerate(examples, start=1):
        parts.append(f"Ejemplo {n} — petición: {example['prompt'] or '(sin texto)'}\n"
                     + json.dumps(example["data"], ensure_ascii=False, separators=(",", ":")))
    return "\n".join(parts)


def experience_context(kind: str, topic_ids: list[str]) -> str:
    """Todo lo aprendido que conviene enseñar al modelo antes de generar."""
    blocks = [block for block in (mistakes_context(topic_ids), examples_context(kind, topic_ids)) if block]
    return "\n\n".join(blocks)


def record_generation(trace: dict, topic_ids: list[str], prompt: str, final_issues: list, repair_rounds: int,
                      lab_id: str | None = None, origin: str = "usuario", devices: int = 0) -> str | None:
    """Apunta los errores de cada ronda y, si el final es limpio, guarda el ejemplo."""
    errors = [text for round_errors in trace.get("round_errors", []) for text in round_errors]
    record_mistakes(topic_ids, errors)
    final_errors = [i for i in final_issues if getattr(i, "level", "") == "error"]
    if final_errors or not trace.get("artifact") or trace.get("no_ai"):
        return None
    warnings = sum(1 for i in final_issues if getattr(i, "level", "") == "warning")
    return save_example(trace.get("kind", "lab"), topic_ids, prompt, trace["artifact"], devices=devices,
                        repair_rounds=repair_rounds, warnings=warnings, lab_id=lab_id, origin=origin)


# --------------------------------------------------------------------------- estadísticas y dataset


def stats() -> dict:
    init()
    with _db() as db:
        examples = db.execute(
            "SELECT kind, COUNT(*) AS n, AVG(quality) AS q, MAX(devices) AS big FROM lab_examples GROUP BY kind"
        ).fetchall()
        mistakes = db.execute(
            "SELECT topic_id, SUM(count) AS total FROM lab_mistakes GROUP BY topic_id ORDER BY total DESC"
        ).fetchall()
        top = db.execute(
            "SELECT pattern, SUM(count) AS total FROM lab_mistakes GROUP BY pattern ORDER BY total DESC LIMIT 10"
        ).fetchall()
    return {
        "examples": {row["kind"]: {"count": row["n"], "avg_quality": round(row["q"] or 0), "largest": row["big"]}
                     for row in examples},
        "mistakes_by_topic": {row["topic_id"]: row["total"] for row in mistakes},
        "top_mistakes": [{"pattern": row["pattern"], "count": row["total"]} for row in top],
        "dataset_ready": sum(row["n"] for row in examples) >= 200,
        "training": dict(_state),
    }


def export_jsonl(min_quality: int = 60) -> str:
    """Dataset en formato chat (system/user/assistant) para fine-tuning QLoRA."""
    from .design import Intent  # import diferido para evitar ciclos
    from .generator import INTENT_SYSTEM_PROMPT, SYSTEM_PROMPT

    init()
    with _db() as db:
        rows = db.execute(
            "SELECT kind, prompt, data, topic_ids FROM lab_examples WHERE quality >= ? ORDER BY created_at",
            (min_quality,),
        ).fetchall()
    lines = []
    for row in rows:
        system = INTENT_SYSTEM_PROMPT if row["kind"] == "intent" else SYSTEM_PROMPT
        user = row["prompt"] or f"Laboratorio CCNA de los temas {', '.join(json.loads(row['topic_ids']))}."
        lines.append(json.dumps({"messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
            {"role": "assistant", "content": row["data"]},
        ]}, ensure_ascii=False))
    _ = Intent  # el esquema queda documentado junto al dataset
    return "\n".join(lines) + ("\n" if lines else "")


# --------------------------------------------------------------------------- bucle de autoentrenamiento

_state: dict = {"running": False, "done": 0, "total": 0, "accepted": 0, "failed": 0, "last": "", "error": "",
                "started_at": None, "finished_at": None}
_task: asyncio.Task | None = None
_stop = False

LARGE_PROMPTS = [
    "Empresa con {sites} sedes y {users} empleados, OSPF, salida a Internet con PAT y red de invitados aislada",
    "Campus con alta disponibilidad: HSRP, EtherChannel LACP entre cores, {users} usuarios y servidores",
    "{sites} sedes con rutas estáticas y flotantes, {users} usuarios, DHCP centralizado y SSH",
    "Oficina con router-on-a-stick, {users} usuarios en Ventas, Administracion y Almacen, port-security",
]


def _training_plan(rounds: int, include_large: bool, rng: random.Random) -> list[dict]:
    from .topics import all_topics, labable_topic_ids

    topics = all_topics()
    labable = sorted(labable_topic_ids())
    with _db() as db:
        counts = {row["topic_id"]: row["total"] for row in db.execute(
            "SELECT topic_id, SUM(count) AS total FROM lab_mistakes GROUP BY topic_id")}
        have = {}
        for row in db.execute("SELECT topic_ids FROM lab_examples"):
            for topic_id in json.loads(row["topic_ids"]):
                have[topic_id] = have.get(topic_id, 0) + 1
    # Primero los temas con más errores y menos ejemplos.
    labable.sort(key=lambda t: (-(counts.get(t, 0) + 1) / (have.get(t, 0) + 1), t))
    plan = []
    for n in range(rounds):
        if include_large and n % 3 == 2:
            text = rng.choice(LARGE_PROMPTS).format(sites=rng.choice([2, 3, 4]), users=rng.choice([60, 150, 300, 600]))
            plan.append({"prompt": text, "scale": "large", "troubleshooting": rng.random() < 0.4, "topic_ids": []})
        else:
            topic_id = labable[n % len(labable)]
            plan.append({
                "prompt": f"Laboratorio CCNA para practicar: {topics[topic_id]['title']}",
                "topic_ids": [topic_id],
                "difficulty": rng.choice(["basico", "intermedio", "avanzado"]),
                "troubleshooting": rng.random() < 0.35,
                "scale": "small",
            })
    return plan


async def _run(rounds: int, include_large: bool) -> None:
    global _stop
    from .generator import generate_lab, resolve_request
    from .llm import LLMError
    from .models import GenerateRequest

    init()
    rng = random.Random()
    plan = _training_plan(rounds, include_large, rng)
    _state.update(running=True, done=0, total=len(plan), accepted=0, failed=0, last="", error="",
                  started_at=_now(), finished_at=None)
    try:
        for item in plan:
            if _stop:
                _state["last"] = "Detenido por el usuario."
                break
            request = resolve_request(GenerateRequest(platform="packet_tracer", **item))
            trace: dict = {}
            kind = "intent" if item.get("scale") == "large" else "lab"
            try:
                lab, issues, rounds_used = await generate_lab(
                    request, experience_context=experience_context(kind, request.topic_ids), trace=trace,
                    allow_offline_design=False)
            except LLMError as error:
                _state["failed"] += 1
                _state["error"] = str(error)
                if "conectar" in str(error).lower() or "arrancado" in str(error).lower():
                    break  # sin modelo local no tiene sentido seguir
                continue
            finally:
                _state["done"] += 1
            saved = record_generation(trace, lab.topic_ids, item["prompt"], issues, rounds_used,
                                      origin="autoentrenamiento", devices=len(lab.devices))
            errors = sum(1 for i in issues if i.level == "error")
            _state["accepted"] += 1 if saved else 0
            _state["last"] = (f"{lab.title[:70]} · {len(lab.devices)} equipos · "
                              f"{rounds_used} reparaciones · {'aceptado' if saved else f'{errors} errores'}")
            logger.info("Autoentrenamiento %s/%s: %s", _state["done"], _state["total"], _state["last"])
    finally:
        _state.update(running=False, finished_at=_now())
        _stop = False


def start(rounds: int = 20, include_large: bool = True) -> dict:
    global _task, _stop
    if _task and not _task.done():
        return {"started": False, "detail": "El autoentrenamiento ya está en marcha.", **_state}
    _stop = False
    _task = asyncio.get_running_loop().create_task(_run(max(1, min(rounds, 500)), include_large))
    return {"started": True, **_state}


def stop() -> dict:
    global _stop
    _stop = True
    return {"stopping": bool(_task and not _task.done()), **_state}
