"""Exportación de laboratorios: Containerlab (ZIP) y guía de montaje en Markdown."""

import io
import json
import os
import zipfile

from . import interfaces
from .models import Lab, PLATFORM_LABELS
from .validator import clean_config

IOL_IMAGE = os.environ.get("ADRIA_IOL_IMAGE", "vrnetlab/cisco_iol:17.12.01")
IOL_L2_IMAGE = os.environ.get("ADRIA_IOL_L2_IMAGE", "vrnetlab/cisco_iol:L2-17.12.01")
LINUX_IMAGE = os.environ.get("ADRIA_LINUX_IMAGE", "ghcr.io/hellt/network-multitool")


def _q(value: str) -> str:
    """Cadena YAML segura (una cadena JSON es YAML válido)."""
    return json.dumps(value, ensure_ascii=False)


def _host_interface_map(lab: Lab) -> dict[tuple[str, str], str]:
    """Asigna eth1, eth2... a las NIC de PCs/servidores, se llamen como se llamen."""
    roles = {d.name: d.role for d in lab.devices}
    mapping: dict[tuple[str, str], str] = {}
    counters: dict[str, int] = {}
    for link in lab.links:
        for device, port in ((link.a, link.a_if), (link.b, link.b_if)):
            if roles.get(device) in {"pc", "server"} and (device, port) not in mapping:
                counters[device] = counters.get(device, 0) + 1
                mapping[(device, port)] = f"eth{counters[device]}"
    return mapping


def _endpoint(lab: Lab, device: str, port: str, host_map: dict) -> str:
    if (device, port) in host_map:
        return f"{device}:{host_map[(device, port)]}"
    return f"{device}:{interfaces.normalize(port) or port}"


def containerlab_files(lab: Lab, lab_id: str) -> dict[str, str]:
    name = f"adria-{lab_id[:8]}"
    host_map = _host_interface_map(lab)
    initial = {c.device: c.config for c in lab.initial_configs}
    files: dict[str, str] = {}

    lines = [
        f"# {lab.title}",
        "# Generado por ADRIA AI. Despliegue: sudo containerlab deploy -t lab.clab.yml",
        f"name: {name}",
        "topology:",
        "  nodes:",
    ]
    for device in lab.devices:
        lines.append(f"    {device.name}:")
        if device.role == "router":
            lines += ["      kind: cisco_iol", f"      image: {_q(IOL_IMAGE)}"]
        elif device.role in {"switch", "l3switch"}:
            image = IOL_L2_IMAGE if device.role == "switch" else IOL_IMAGE
            lines += ["      kind: cisco_iol", f"      image: {_q(image)}"]
            if device.role == "switch":
                lines.append("      type: L2")
        else:
            lines += ["      kind: linux", f"      image: {_q(LINUX_IMAGE)}"]
            commands = []
            for entry in lab.addressing:
                if entry.device != device.name or not entry.ipv4:
                    continue
                nic = host_map.get((device.name, entry.interface), "eth1")
                commands.append(f"ip addr add {entry.ipv4.strip()} dev {nic}")
                if entry.gateway:
                    commands.append(f"ip route replace default via {entry.gateway.strip()}")
            if commands:
                lines.append("      exec:")
                lines += [f"        - {_q(command)}" for command in commands]
        if device.role in {"router", "switch", "l3switch"}:
            config = "\n".join(clean_config(initial.get(device.name, f"hostname {device.name}")))
            files[f"configs/{device.name}.cfg"] = config + "\n"
            lines.append(f"      startup-config: configs/{device.name}.cfg")

    lines.append("  links:")
    for link in lab.links:
        a = _endpoint(lab, link.a, link.a_if, host_map)
        b = _endpoint(lab, link.b, link.b_if, host_map)
        lines.append(f"    - endpoints: [{_q(a)}, {_q(b)}]")

    files["lab.clab.yml"] = "\n".join(lines) + "\n"
    files["README.md"] = (
        f"# {lab.title}\n\n"
        "1. Copia esta carpeta a tu máquina Linux o WSL2 con Docker y Containerlab.\n"
        "2. Las imágenes IOL salen de Cisco Modeling Labs (refplat) y se preparan con vrnetlab.\n"
        f"   Por defecto se esperan `{IOL_IMAGE}` y `{IOL_L2_IMAGE}`; cámbialas en lab.clab.yml si las tuyas se llaman distinto.\n"
        "3. `sudo containerlab deploy -t lab.clab.yml`\n"
        "4. `sudo containerlab inspect -t lab.clab.yml --format json` y pega la salida en ADRIA para corregir en vivo.\n"
        "5. Al terminar: `sudo containerlab destroy -t lab.clab.yml`\n"
    )
    return files


def containerlab_zip(lab: Lab, lab_id: str) -> bytes:
    buffer = io.BytesIO()
    folder = f"adria-{lab_id[:8]}"
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in containerlab_files(lab, lab_id).items():
            archive.writestr(f"{folder}/{path}", content)
    return buffer.getvalue()


def _xml(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def packet_tracer_files(lab: Lab) -> dict[str, str]:
    """Crea un kit de montaje para Packet Tracer; no genera el formato binario .pkt."""
    guide = markdown_guide(lab)
    lines = [
        "device,interface,ipv4,ipv6,gateway,vlan",
        *[
            ",".join(
                '"' + value.replace('"', '""') + '"'
                for value in (entry.device, entry.interface, entry.ipv4 or "", entry.ipv6 or "",
                              entry.gateway or "", str(entry.vlan or ""))
            )
            for entry in lab.addressing
        ],
    ]

    positions = {}
    width = max(800, len(lab.devices) * 190)
    for index, device in enumerate(lab.devices):
        positions[device.name] = (100 + index * 180, 125 + (index % 2) * 110)
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="360" viewBox="0 0 {width} 360">',
        "<rect width=\"100%\" height=\"100%\" fill=\"#f8fafc\"/>",
        f"<text x=\"24\" y=\"32\" font-family=\"Arial\" font-size=\"18\" font-weight=\"bold\">{_xml(lab.title)}</text>",
    ]
    for link in lab.links:
        if link.a not in positions or link.b not in positions:
            continue
        ax, ay = positions[link.a]
        bx, by = positions[link.b]
        svg += [
            f'<line x1="{ax}" y1="{ay}" x2="{bx}" y2="{by}" stroke="#64748b" stroke-width="3"/>',
            f'<text x="{(ax + bx) / 2}" y="{(ay + by) / 2 - 7}" text-anchor="middle" font-family="Arial" font-size="11">'
            f'{_xml(link.a_if)} ↔ {_xml(link.b_if)}</text>',
        ]
    for device in lab.devices:
        x, y = positions[device.name]
        svg += [
            f'<rect x="{x - 55}" y="{y - 25}" width="110" height="50" rx="8" fill="#dbeafe" stroke="#2563eb" stroke-width="2"/>',
            f'<text x="{x}" y="{y - 2}" text-anchor="middle" font-family="Arial" font-size="14" font-weight="bold">{_xml(device.name)}</text>',
            f'<text x="{x}" y="{y + 15}" text-anchor="middle" font-family="Arial" font-size="10">{_xml(device.model or device.role)}</text>',
        ]
    svg.append("</svg>")

    files = {
        "README.md": (
            f"# Kit Packet Tracer: {lab.title}\n\n"
            "> Este kit contiene la guía y recursos para montar el escenario. No es un archivo `.pkt`; "
            "el formato de proyecto de Packet Tracer debe guardarse desde la propia aplicación.\n\n"
            "1. Abre Packet Tracer y coloca los dispositivos indicados en `laboratorio.md`.\n"
            "2. Conecta los puertos siguiendo `topologia.svg` y la tabla de cableado.\n"
            "3. Configura IPs según `direccionamiento.csv` y usa las tareas de la guía.\n"
            "4. Guarda el proyecto desde Packet Tracer como `.pkt`.\n\n"
            "La carpeta `configuracion-inicial` contiene solo la configuración de partida. "
            "La solución no se incluye en el kit del alumno.\n"
        ),
        "laboratorio.md": guide,
        "topologia.svg": "\n".join(svg),
        "direccionamiento.csv": "\n".join(lines) + "\n",
    }
    for config in lab.initial_configs:
        files[f"configuracion-inicial/{config.device}.txt"] = "\n".join(clean_config(config.config)) + "\n"
    return files


def packet_tracer_zip(lab: Lab, lab_id: str) -> bytes:
    buffer = io.BytesIO()
    folder = f"adria-packet-tracer-{lab_id[:8]}"
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in packet_tracer_files(lab).items():
            archive.writestr(f"{folder}/{path}", content)
    return buffer.getvalue()


def markdown_guide(lab: Lab, include_solution: bool = False) -> str:
    out = [
        f"# {lab.title}",
        "",
        f"**Plataforma:** {PLATFORM_LABELS.get(lab.platform, lab.platform)} · **Dificultad:** {lab.difficulty} · "
        f"**Temas CCNA:** {', '.join(lab.topic_ids)}",
        "",
        "## Escenario",
        lab.scenario,
        "",
        "## Objetivos",
        *[f"- {objective}" for objective in lab.objectives],
        "",
        "## Equipos",
        "| Equipo | Tipo | Modelo |",
        "|---|---|---|",
        *[f"| {d.name} | {d.role} | {d.model} |" for d in lab.devices],
        "",
        "## Cableado",
        "| Desde | Interfaz | Hasta | Interfaz |",
        "|---|---|---|---|",
        *[f"| {l.a} | {l.a_if} | {l.b} | {l.b_if} |" for l in lab.links],
        "",
    ]
    if lab.vlans:
        out += ["## VLAN", "| ID | Nombre |", "|---|---|", *[f"| {v.id} | {v.name} |" for v in lab.vlans], ""]
    out += [
        "## Direccionamiento",
        "| Equipo | Interfaz | IPv4 | IPv6 | Puerta de enlace | VLAN |",
        "|---|---|---|---|---|---|",
        *[
            f"| {a.device} | {a.interface} | {a.ipv4 or ''} | {a.ipv6 or ''} | {a.gateway or ''} | {a.vlan or ''} |"
            for a in lab.addressing
        ],
        "",
        "## Tareas",
    ]
    for task in lab.tasks:
        out += [f"### {task.id}. {task.title} ({task.topic_id})", task.detail, ""]
    if lab.initial_configs:
        out.append("## Configuración inicial")
        for config in lab.initial_configs:
            out += [f"### {config.device}", "```", *clean_config(config.config), "```", ""]
    if include_solution:
        out.append("## Solución")
        for config in lab.solution_configs:
            out += [f"### {config.device}", "```", *clean_config(config.config), "```", ""]
        if lab.faults:
            out.append("## Averías introducidas")
            out += [f"- **{f.device}:** {f.description}" for f in lab.faults]
    return "\n".join(out) + "\n"
