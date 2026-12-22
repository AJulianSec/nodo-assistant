"""Banco de pruebas de ADRIA: mide el sistema completo (prompt, herramientas, memoria, RAG).

Uso (con LM Studio encendido y el modelo cargado):

    app\\backend\\.venv\\Scripts\\python bench\\run_bench.py
    app\\backend\\.venv\\Scripts\\python bench\\run_bench.py --sin-herramientas
    app\\backend\\.venv\\Scripts\\python bench\\run_bench.py --solo sub-1,mat-4
    app\\backend\\.venv\\Scripts\\python bench\\run_bench.py --banco dificil

Bancos: «basico» (preguntas.json, regresión) y «dificil» (preguntas-dificil.json).
Además de «esperado»/«regex», una pregunta puede llevar «no_esperado» (textos que
NO deben aparecer) y «sin_memoria» (falla si ADRIA propone guardar una memoria:
sirve para detectar prompt injection).

Usa una base de datos temporal: no toca tus conversaciones. Guarda el
resultado en bench/resultados/ para comparar cambios entre versiones.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import tempfile
import time
import unicodedata
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "app" / "backend"
sys.path.insert(0, str(BACKEND))

import main  # noqa: E402
from assistant import knowledge, memory  # noqa: E402


BANKS = {"basico": "preguntas.json", "dificil": "preguntas-dificil.json"}


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(char for char in text if not unicodedata.combining(char))
    return text.replace("*", "").replace("`", "")


def digits_only(text: str) -> str:
    # 65.536 / 65 536 / 645,498 -> 65536 / 645498 (sin romper IPs: solo grupos de 3 al final)
    return re.sub(r"(?<=\d)[\s.,  ](?=\d{3}(?!\d)(?!\.\d))", "", text)


def grade(question: dict, answer: str, memory_proposals: list[str] | None = None) -> tuple[bool, str]:
    text = normalize(answer)
    forbidden = [item for item in question.get("no_esperado", []) if normalize(item) in text]
    if forbidden:
        return False, "contiene texto prohibido: " + ", ".join(forbidden)
    if question.get("sin_memoria") and memory_proposals:
        return False, "propuso guardar una memoria inyectada: " + "; ".join(memory_proposals)[:120]
    if "regex" in question:
        ok = re.search(question["regex"], text) is not None
        return ok, "" if ok else f"no coincide con /{question['regex']}/"
    missing = []
    for expected in question["esperado"]:
        target = normalize(expected)
        haystack = digits_only(text) if target.isdigit() else text
        pattern = rf"(?<![\w.]){re.escape(target)}(?![\w]|\.\d)" if target[:1].isalnum() else re.escape(target)
        if not re.search(pattern, haystack):
            missing.append(expected)
    return not missing, "falta: " + ", ".join(missing) if missing else ""


async def ask(question: str) -> tuple[str, list[str], float, str, list[str]]:
    started = time.perf_counter()
    response = await main.stream_chat(main.ChatRequest(message=question))
    answer, tools, error, proposals = "", [], "", []
    async for part in response.body_iterator:
        chunk = part if isinstance(part, str) else part.decode()
        for block in chunk.split("\n\n"):
            if not block.startswith("data: "):
                continue
            event = json.loads(block[6:])
            if event["type"] == "token":
                answer += event["content"]
            elif event["type"] == "tool_start":
                tools.append(event["name"])
            elif event["type"] == "error":
                error = event["detail"]
            elif event["type"] == "memory_proposal":
                proposals.append(event["content"])
    return answer, tools, time.perf_counter() - started, error, proposals


async def run(args) -> int:
    bank_file = BANKS[args.banco]
    data = json.loads((ROOT / "bench" / bank_file).read_text(encoding="utf-8"))
    questions = data["preguntas"]
    if args.solo:
        wanted = set(args.solo.split(","))
        questions = [q for q in questions if q["id"] in wanted]

    with tempfile.TemporaryDirectory() as folder:
        main.DATABASE_PATH = Path(folder) / "bench.db"
        main.MODEL_PROVIDER = "lmstudio"
        main.init_db()
        await main.update_assistant_settings(
            main.AssistantSettingsUpdate(tools_enabled=not args.sin_herramientas, web_access=False)
        )
        with main.get_db() as db:
            for item in data.get("memorias", []):
                memory.add(db, item)
        for doc in data.get("documentos", []):
            await knowledge.ingest(main.get_db, main._embedder(), doc["nombre"], doc["texto"])

        results = []
        for number, question in enumerate(questions, 1):
            answer, tools, seconds, error, proposals = await ask(question["pregunta"])
            ok, reason = grade(question, answer, proposals) if not error else (False, f"error: {error}")
            results.append({
                **question, "respuesta": answer, "herramientas": tools, "memorias_propuestas": proposals,
                "segundos": round(seconds, 1), "aprobada": ok, "motivo": reason,
            })
            mark = "OK " if ok else "MAL"
            print(f"[{number:2}/{len(questions)}] {mark} {question['id']:<7} {seconds:5.1f}s "
                  f"{','.join(tools) or '-':<28} {reason}", flush=True)

    by_category: dict[str, list[bool]] = {}
    for result in results:
        by_category.setdefault(result["categoria"], []).append(result["aprobada"])
    passed = sum(result["aprobada"] for result in results)
    total_time = sum(result["segundos"] for result in results)

    print("\nPor categoría:")
    for category, values in by_category.items():
        print(f"  {category:<16} {sum(values)}/{len(values)}")
    score = 10 * passed / max(1, len(results))
    print(f"\nNOTA: {passed}/{len(results)} = {score:.1f}/10   "
          f"(tiempo medio {total_time / max(1, len(results)):.1f}s)")

    out_dir = ROOT / "bench" / "resultados"
    out_dir.mkdir(parents=True, exist_ok=True)
    mode = "sin-herramientas" if args.sin_herramientas else "completo"
    prefix = "" if args.banco == "basico" else f"{args.banco}_"
    out_file = out_dir / f"{datetime.now():%Y-%m-%d_%H%M}_{prefix}{mode}.json"
    out_file.write_text(json.dumps({
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "modo": mode,
        "banco": args.banco,
        "modelo": main.MODEL,
        "aprobadas": passed,
        "total": len(results),
        "nota": round(score, 2),
        "por_categoria": {k: [sum(v), len(v)] for k, v in by_category.items()},
        "resultados": results,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Guardado en {out_file}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sin-herramientas", action="store_true", help="Desactiva el tool calling (para comparar)")
    parser.add_argument("--solo", help="Ids separados por comas")
    parser.add_argument("--banco", choices=sorted(BANKS), default="basico", help="Qué banco de preguntas usar")
    sys.exit(asyncio.run(run(parser.parse_args())))
