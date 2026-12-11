"""Persistencia de laboratorios e intentos en la misma base SQLite de ADRIA."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from . import layout, llm
from .models import Issue, Lab
from .topics import all_topics, load_blueprint


@contextmanager
def _db():
    llm.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(llm.DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init() -> None:
    with _db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS labs (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                topic_ids TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                platform TEXT NOT NULL,
                troubleshooting INTEGER NOT NULL DEFAULT 0,
                data TEXT NOT NULL,
                issues TEXT NOT NULL,
                repair_rounds INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS lab_attempts (
                id TEXT PRIMARY KEY,
                lab_id TEXT NOT NULL,
                mode TEXT NOT NULL,
                score INTEGER NOT NULL,
                result TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (lab_id) REFERENCES labs(id) ON DELETE CASCADE
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS packet_tracer_jobs (
                id TEXT PRIMARY KEY,
                lab_id TEXT NOT NULL,
                status TEXT NOT NULL,
                output_path TEXT NOT NULL,
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (lab_id) REFERENCES labs(id) ON DELETE CASCADE
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS packet_tracer_bridge (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                last_seen TEXT NOT NULL
            )
        """)
        # Correcciones en directo: el módulo ejecuta los show en el .pkt abierto y devuelve las salidas.
        db.execute("""
            CREATE TABLE IF NOT EXISTS packet_tracer_checks (
                id TEXT PRIMARY KEY,
                lab_id TEXT NOT NULL,
                status TEXT NOT NULL,
                auto INTEGER NOT NULL DEFAULT 0,
                commands TEXT NOT NULL,
                outputs TEXT NOT NULL DEFAULT '{}',
                errors TEXT NOT NULL DEFAULT '{}',
                result TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        # La plantilla de modelos no es un laboratorio del alumno: va en su propia cola.
        db.execute("""
            CREATE TABLE IF NOT EXISTS packet_tracer_template_jobs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                output_path TEXT NOT NULL,
                data TEXT NOT NULL,
                error TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_lab(lab: Lab, issues: list[Issue], repair_rounds: int, troubleshooting: bool) -> str:
    lab_id = str(uuid.uuid4())
    with _db() as db:
        db.execute(
            """INSERT INTO labs (id, title, topic_ids, difficulty, platform, troubleshooting,
                                 data, issues, repair_rounds, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                lab_id, lab.title, json.dumps(lab.topic_ids), lab.difficulty, lab.platform,
                int(troubleshooting), lab.model_dump_json(),
                json.dumps([issue.model_dump() for issue in issues], ensure_ascii=False),
                repair_rounds, _now(),
            ),
        )
    return lab_id


def update_issues(lab_id: str, issues: list[Issue]) -> None:
    with _db() as db:
        db.execute(
            "UPDATE labs SET issues = ? WHERE id = ?",
            (json.dumps([issue.model_dump() for issue in issues], ensure_ascii=False), lab_id),
        )


def update_lab(lab_id: str, lab: Lab, issues: list[Issue]) -> None:
    with _db() as db:
        db.execute(
            "UPDATE labs SET data = ?, issues = ? WHERE id = ?",
            (
                lab.model_dump_json(),
                json.dumps([issue.model_dump() for issue in issues], ensure_ascii=False),
                lab_id,
            ),
        )


def _best_scores(db) -> dict[str, int]:
    return {
        row["lab_id"]: row["best"]
        for row in db.execute("SELECT lab_id, MAX(score) AS best FROM lab_attempts GROUP BY lab_id")
    }


def list_labs() -> list[dict]:
    with _db() as db:
        best = _best_scores(db)
        rows = db.execute(
            "SELECT id, title, topic_ids, difficulty, platform, troubleshooting, issues, created_at "
            "FROM labs ORDER BY created_at DESC"
        ).fetchall()
    result = []
    for row in rows:
        issues = json.loads(row["issues"])
        result.append({
            "id": row["id"],
            "title": row["title"],
            "topic_ids": json.loads(row["topic_ids"]),
            "difficulty": row["difficulty"],
            "platform": row["platform"],
            "troubleshooting": bool(row["troubleshooting"]),
            "errors": sum(1 for issue in issues if issue["level"] == "error"),
            "warnings": sum(1 for issue in issues if issue["level"] == "warning"),
            "best_score": best.get(row["id"]),
            "created_at": row["created_at"],
        })
    return result


def get_lab(lab_id: str) -> tuple[Lab, dict] | None:
    with _db() as db:
        row = db.execute("SELECT * FROM labs WHERE id = ?", (lab_id,)).fetchone()
        if row is None:
            return None
        attempts = db.execute(
            "SELECT id, mode, score, created_at FROM lab_attempts WHERE lab_id = ? ORDER BY created_at DESC",
            (lab_id,),
        ).fetchall()
    meta = {
        "id": row["id"],
        "troubleshooting": bool(row["troubleshooting"]),
        "issues": json.loads(row["issues"]),
        "repair_rounds": row["repair_rounds"],
        "created_at": row["created_at"],
        "attempts": [dict(attempt) for attempt in attempts],
    }
    return Lab.model_validate_json(row["data"]), meta


def enqueue_packet_tracer_job(lab_id: str) -> dict:
    job_id = str(uuid.uuid4())
    output_path = str(
        llm.PROJECT_ROOT / "projects" / "packet-tracer" / f"adria-{job_id[:8]}.pkt"
    )
    now = _now()
    with _db() as db:
        row = db.execute("SELECT data FROM labs WHERE id = ?", (lab_id,)).fetchone()
        if row is None:
            raise ValueError(f"No existe el laboratorio {lab_id}.")
        lab = Lab.model_validate_json(row["data"])
        if lab.platform != "packet_tracer":
            raise ValueError("Solo se pueden crear archivos nativos de Packet Tracer.")
        db.execute(
            """INSERT INTO packet_tracer_jobs
               (id, lab_id, status, output_path, created_at, updated_at)
               VALUES (?, ?, 'pending', ?, ?, ?)""",
            (job_id, lab_id, output_path, now, now),
        )
    return {
        "id": job_id,
        "lab_id": lab_id,
        "status": "pending",
        "output_path": output_path,
        "created_at": now,
        "updated_at": now,
    }


def record_direct_packet_tracer_file(lab_id: str, output_path: str) -> dict:
    """Registra un .pkt escrito directamente por ADRIA, sin pasar por Packet Tracer."""
    job_id = str(uuid.uuid4())
    now = _now()
    with _db() as db:
        db.execute(
            """INSERT INTO packet_tracer_jobs
               (id, lab_id, status, output_path, created_at, updated_at)
               VALUES (?, ?, 'succeeded', ?, ?, ?)""",
            (job_id, lab_id, output_path, now, now),
        )
    return {"id": job_id, "lab_id": lab_id, "status": "succeeded", "output_path": output_path,
            "created_at": now, "updated_at": now}


def claim_packet_tracer_job() -> dict | None:
    with _db() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT OR REPLACE INTO packet_tracer_bridge (id, last_seen) VALUES (1, ?)",
            (_now(),),
        )
        row = db.execute(
            """SELECT j.id, j.lab_id, j.output_path, l.data
               FROM packet_tracer_jobs j
               JOIN labs l ON l.id = j.lab_id
               WHERE j.status = 'pending'
               ORDER BY j.created_at
               LIMIT 1"""
        ).fetchone()
        table, lab_id = "packet_tracer_jobs", None
        if row is None:
            row = db.execute(
                """SELECT id, output_path, data FROM packet_tracer_template_jobs
                   WHERE status = 'pending' ORDER BY created_at LIMIT 1"""
            ).fetchone()
            if row is None:
                return None
            table = "packet_tracer_template_jobs"
        else:
            lab_id = row["lab_id"]
        now = _now()
        updated = db.execute(
            f"""UPDATE {table}
               SET status = 'claimed', updated_at = ?
               WHERE id = ? AND status = 'pending'""",
            (now, row["id"]),
        )
        if updated.rowcount != 1:
            return None
        lab_data = json.loads(row["data"])
        try:
            positions = layout.positions(Lab.model_validate(lab_data))
        except Exception:  # la colocación es cosmética: sin ella el módulo usa su rejilla
            positions = {}
        return {
            "id": row["id"],
            "lab_id": lab_id,
            "output_path": row["output_path"],
            "lab": lab_data,
            "positions": positions,
        }


def enqueue_packet_tracer_check(lab_id: str, commands: list[dict], auto: bool = False) -> dict:
    check_id = f"check-{uuid.uuid4()}"
    now = _now()
    with _db() as db:
        # Una comprobación pendiente vieja (el módulo estaba cerrado) ya no sirve: la sustituye la nueva.
        db.execute("UPDATE packet_tracer_checks SET status = 'expired', updated_at = ? WHERE lab_id = ? AND status = 'pending'",
                   (now, lab_id))
        db.execute(
            """INSERT INTO packet_tracer_checks (id, lab_id, status, auto, commands, created_at, updated_at)
               VALUES (?, ?, 'pending', ?, ?, ?, ?)""",
            (check_id, lab_id, int(auto), json.dumps(commands, ensure_ascii=False), now, now),
        )
    return {"id": check_id, "lab_id": lab_id, "status": "pending", "created_at": now}


def claim_packet_tracer_check() -> dict | None:
    with _db() as db:
        db.execute("INSERT OR REPLACE INTO packet_tracer_bridge (id, last_seen) VALUES (1, ?)", (_now(),))
        row = db.execute(
            "SELECT id, lab_id, commands FROM packet_tracer_checks WHERE status = 'pending' ORDER BY created_at LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        updated = db.execute(
            "UPDATE packet_tracer_checks SET status = 'claimed', updated_at = ? WHERE id = ? AND status = 'pending'",
            (_now(), row["id"]),
        )
        if updated.rowcount != 1:
            return None
    return {"id": row["id"], "lab_id": row["lab_id"], "commands": json.loads(row["commands"])}


def finish_packet_tracer_check(check_id: str, outputs: dict, errors: dict, result: dict | None) -> bool:
    with _db() as db:
        updated = db.execute(
            """UPDATE packet_tracer_checks SET status = ?, outputs = ?, errors = ?, result = ?, updated_at = ?
               WHERE id = ? AND status = 'claimed'""",
            ("done" if result is not None else "failed", json.dumps(outputs, ensure_ascii=False),
             json.dumps(errors, ensure_ascii=False), json.dumps(result, ensure_ascii=False) if result is not None else None,
             _now(), check_id),
        )
    return updated.rowcount == 1


def get_packet_tracer_check(check_id: str) -> dict | None:
    with _db() as db:
        row = db.execute("SELECT * FROM packet_tracer_checks WHERE id = ?", (check_id,)).fetchone()
    if row is None:
        return None
    data = dict(row)
    for key in ("commands", "outputs", "errors"):
        data[key] = json.loads(data[key])
    data["result"] = json.loads(data["result"]) if data["result"] else None
    data["auto"] = bool(data["auto"])
    return data


def enqueue_template_job(output_path: str, lab_data: dict) -> dict:
    job_id = f"template-{uuid.uuid4()}"
    now = _now()
    with _db() as db:
        db.execute(
            """INSERT INTO packet_tracer_template_jobs (id, status, output_path, data, created_at, updated_at)
               VALUES (?, 'pending', ?, ?, ?, ?)""",
            (job_id, output_path, json.dumps(lab_data, ensure_ascii=False), now, now),
        )
    return {"id": job_id, "lab_id": None, "status": "pending", "output_path": output_path,
            "created_at": now, "updated_at": now}


def pending_template_job(template_path: str) -> dict | None:
    """Trabajo de plantilla aún sin terminar (para no encargarlo dos veces)."""
    with _db() as db:
        row = db.execute(
            """SELECT id, status, output_path, error, created_at, updated_at FROM packet_tracer_template_jobs
               WHERE status IN ('pending', 'claimed') ORDER BY created_at DESC LIMIT 1"""
        ).fetchone()
    return {**dict(row), "lab_id": None} if row else None


def finish_packet_tracer_job(job_id: str, status: str, error: str) -> bool:
    if status not in {"succeeded", "failed"}:
        raise ValueError("El estado final debe ser succeeded o failed.")
    table = "packet_tracer_template_jobs" if job_id.startswith("template-") else "packet_tracer_jobs"
    with _db() as db:
        updated = db.execute(
            f"""UPDATE {table}
               SET status = ?, error = ?, updated_at = ?
               WHERE id = ? AND status = 'claimed'""",
            (status, error, _now(), job_id),
        )
    return updated.rowcount == 1


def get_packet_tracer_job_by_id(job_id: str) -> dict | None:
    with _db() as db:
        if job_id.startswith("template-"):
            row = db.execute(
                """SELECT id, status, output_path, error, created_at, updated_at
                   FROM packet_tracer_template_jobs WHERE id = ?""",
                (job_id,),
            ).fetchone()
            return {**dict(row), "lab_id": None} if row else None
        row = db.execute(
            """SELECT id, lab_id, status, output_path, error, created_at, updated_at
               FROM packet_tracer_jobs WHERE id = ?""",
            (job_id,),
        ).fetchone()
    return dict(row) if row else None


def get_packet_tracer_job(lab_id: str) -> dict | None:
    with _db() as db:
        row = db.execute(
            """SELECT id, lab_id, status, output_path, error, created_at, updated_at
               FROM packet_tracer_jobs
               WHERE lab_id = ?
               ORDER BY created_at DESC
               LIMIT 1""",
            (lab_id,),
        ).fetchone()
    return dict(row) if row else None


def packet_tracer_bridge_status() -> dict:
    with _db() as db:
        row = db.execute(
            "SELECT last_seen FROM packet_tracer_bridge WHERE id = 1"
        ).fetchone()
    if row is None:
        return {"online": False, "last_seen": None}
    last_seen = datetime.fromisoformat(row["last_seen"])
    online = (datetime.now(timezone.utc) - last_seen).total_seconds() <= 20
    return {"online": online, "last_seen": row["last_seen"]}


def delete_lab(lab_id: str) -> bool:
    with _db() as db:
        cursor = db.execute("DELETE FROM labs WHERE id = ?", (lab_id,))
    return cursor.rowcount > 0


def save_attempt(lab_id: str, mode: str, result: dict) -> str:
    attempt_id = str(uuid.uuid4())
    with _db() as db:
        db.execute(
            "INSERT INTO lab_attempts (id, lab_id, mode, score, result, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (attempt_id, lab_id, mode, result["score"], json.dumps(result, ensure_ascii=False), _now()),
        )
    return attempt_id


def progress() -> dict:
    """Progreso por tema y dominio: laboratorios hechos y mejor nota."""
    topics = all_topics()
    per_topic = {
        topic_id: {"labs": 0, "completed": 0, "best_score": None}
        for topic_id in topics
    }
    with _db() as db:
        best = _best_scores(db)
        rows = db.execute("SELECT id, topic_ids FROM labs").fetchall()
    for row in rows:
        score = best.get(row["id"])
        for topic_id in json.loads(row["topic_ids"]):
            if topic_id not in per_topic:
                continue
            entry = per_topic[topic_id]
            entry["labs"] += 1
            if score is not None:
                entry["best_score"] = max(entry["best_score"] or 0, score)
                if score >= 80:
                    entry["completed"] += 1

    domains = []
    for domain in load_blueprint()["domains"]:
        labable = [t["id"] for t in domain["topics"] if t.get("labable")]
        mastered = [t for t in labable if per_topic[t]["completed"] > 0]
        domains.append({
            "id": domain["id"],
            "name": domain["name"],
            "weight": domain["weight"],
            "labable_topics": len(labable),
            "mastered_topics": len(mastered),
        })
    return {"topics": per_topic, "domains": domains}


def _recent_scores_by_topic(topic_ids: set[str] | None = None) -> dict[str, list[int]]:
    scores_by_topic: dict[str, list[int]] = {}
    with _db() as db:
        rows = db.execute(
            """SELECT l.topic_ids, a.score
               FROM lab_attempts a
               JOIN labs l ON l.id = a.lab_id
               ORDER BY a.created_at DESC
               LIMIT 50"""
        ).fetchall()

    for row in rows:
        for topic_id in set(json.loads(row["topic_ids"])):
            if topic_ids is not None and topic_id not in topic_ids:
                continue
            scores_by_topic.setdefault(topic_id, []).append(row["score"])
    return scores_by_topic


def recommended_topics(limit: int = 2) -> list[str]:
    """Prioriza temas con peores resultados en correcciones recientes."""
    scores_by_topic = _recent_scores_by_topic()
    return sorted(
        scores_by_topic,
        key=lambda topic_id: (
            sum(scores_by_topic[topic_id]) / len(scores_by_topic[topic_id]),
            topic_id,
        ),
    )[:limit]


def learning_context(topic_ids: list[str]) -> str:
    """Resume los resultados recientes para adaptar la próxima práctica."""
    if not topic_ids:
        return ""

    advice = []
    for topic_id, scores in _recent_scores_by_topic(set(topic_ids)).items():
        average = round(sum(scores) / len(scores))
        if average < 70:
            recommendation = "refuerza los fundamentos con tareas progresivas y pasos claros"
        elif average >= 85:
            recommendation = "propón una aplicación práctica algo más retadora, sin saltarte los fundamentos"
        else:
            recommendation = "combina una explicación breve con práctica guiada"
        advice.append(
            f"- Tema {topic_id}: media reciente {average}% en {len(scores)} corrección(es); {recommendation}."
        )

    if not advice:
        return ""
    return (
        "Adaptación basada en las correcciones anteriores del alumno. "
        "Respeta siempre la petición actual, la plataforma y la dificultad solicitadas:\n"
        + "\n".join(advice)
    )
