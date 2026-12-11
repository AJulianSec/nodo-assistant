"""Corrección de un laboratorio a partir de la salida de comandos show.

Hay dos tipos de comprobaciones:
- "auto": se generan con código a partir de la tabla de direccionamiento y
  las VLAN, así que no dependen de que la IA acierte.
- "ia": las que propuso el modelo. Se muestran marcadas para que sepas que
  pueden estar mal planteadas.
"""

import re
from dataclasses import asdict, dataclass, field

from . import interfaces
from .models import Lab

NETWORK_ROLES = {"router", "switch", "l3switch"}


@dataclass
class GradeCheck:
    id: str
    source: str
    device: str
    command: str
    description: str
    task_id: str = ""
    expect: list[str] = field(default_factory=list)
    expect_absent: list[str] = field(default_factory=list)
    regex: bool = False

    @property
    def key(self) -> str:
        return output_key(self.device, self.command)


def output_key(device: str, command: str) -> str:
    return f"{device}|{' '.join(command.split()).lower()}"


def _flex(text: str) -> str:
    """Convierte un texto literal en regex que tolera espacios variables."""
    return r"\s+".join(re.escape(part) for part in text.split())


def build_checks(lab: Lab) -> list[GradeCheck]:
    roles = {device.name: device.role for device in lab.devices}
    checks: list[GradeCheck] = []

    for entry in lab.addressing:
        if roles.get(entry.device) not in NETWORK_ROLES or not entry.ipv4:
            continue
        full = interfaces.normalize(entry.interface)
        if not full:
            continue
        ip = entry.ipv4.split("/")[0].strip()
        checks.append(GradeCheck(
            id=f"auto-ip-{entry.device}-{full}",
            source="auto",
            device=entry.device,
            command="show ip interface brief",
            description=f"{entry.device} {full} tiene la IP {ip} y está up/up",
            expect=[rf"^{re.escape(full)}\s+{re.escape(ip)}\s+\S+\s+\S+\s+up\s+up"],
            regex=True,
        ))

    switches = [device.name for device in lab.devices if device.role in {"switch", "l3switch"}]
    for name in switches:
        for vlan in lab.vlans:
            checks.append(GradeCheck(
                id=f"auto-vlan-{name}-{vlan.id}",
                source="auto",
                device=name,
                command="show vlan brief",
                description=f"{name} tiene la VLAN {vlan.id} ({vlan.name})",
                expect=[rf"^{vlan.id}\s+{re.escape(vlan.name)}\s+active"],
                regex=True,
            ))

    for check in lab.checks:
        if not check.expect and not check.expect_absent:
            continue
        checks.append(GradeCheck(
            id=f"ia-{check.id}",
            source="ia",
            device=check.device,
            command=" ".join(check.command.split()),
            description=check.description or check.command,
            task_id=check.task_id,
            expect=list(check.expect),
            expect_absent=list(check.expect_absent),
        ))
    return checks


def required_commands(lab: Lab) -> list[dict]:
    seen: dict[str, dict] = {}
    for check in build_checks(lab):
        if check.key not in seen:
            seen[check.key] = {"key": check.key, "device": check.device, "command": check.command}
    return list(seen.values())


def _matches(pattern: str, output: str, regex: bool) -> bool:
    expression = pattern if regex else _flex(pattern)
    try:
        return re.search(expression, output, re.I | re.M) is not None
    except re.error:
        return pattern.lower() in output.lower()


def grade(lab: Lab, outputs: dict[str, str]) -> dict:
    normalized = {}
    for key, value in outputs.items():
        device, _, command = key.partition("|")
        normalized[output_key(device, command)] = value or ""

    results = []
    for check in build_checks(lab):
        output = normalized.get(check.key)
        if output is None or not output.strip():
            status, missing = "sin_datos", []
        else:
            missing = [p for p in check.expect if not _matches(p, output, check.regex)]
            present = [p for p in check.expect_absent if _matches(p, output, check.regex)]
            status = "ok" if not missing and not present else "fallo"
            missing = missing + [f"NO debería aparecer: {p}" for p in present]
        item = asdict(check)
        item.update({"status": status, "missing": missing, "key": check.key})
        results.append(item)

    evaluated = [r for r in results if r["status"] != "sin_datos"]
    passed = [r for r in evaluated if r["status"] == "ok"]
    score = round(100 * len(passed) / len(evaluated)) if evaluated else 0
    return {
        "score": score,
        "passed": len(passed),
        "evaluated": len(evaluated),
        "total": len(results),
        "results": results,
    }
