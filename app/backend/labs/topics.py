"""Carga del temario oficial del CCNA desde cyberlab/knowledge."""

import json
from functools import lru_cache
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BLUEPRINT_PATH = PROJECT_ROOT / "cyberlab" / "knowledge" / "ccna_200-301_v2.json"


@lru_cache(maxsize=1)
def load_blueprint() -> dict:
    return json.loads(BLUEPRINT_PATH.read_text(encoding="utf-8"))


def all_topics() -> dict[str, dict]:
    topics: dict[str, dict] = {}
    for domain in load_blueprint()["domains"]:
        for topic in domain["topics"]:
            topics[topic["id"]] = {**topic, "domain_id": domain["id"], "domain": domain["name"]}
    return topics


def labable_topic_ids() -> set[str]:
    return {topic_id for topic_id, topic in all_topics().items() if topic.get("labable")}
