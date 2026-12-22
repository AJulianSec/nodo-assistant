"""Exportación de laboratorios: Containerlab (ZIP) y guía de montaje en Markdown."""

import io
import json
import os
import zipfile

from . import interfaces, layout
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
        "# Generado por Nodo. Despliegue: sudo containerlab deploy -t lab.clab.yml",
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
        "4. `sudo containerlab inspect -t lab.clab.yml --format json` y pega la salida en Nodo para corregir en vivo.\n"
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


# Colores por tipo de equipo en el diagrama: (relleno, borde, etiqueta de la leyenda)
_ROLE_STYLE = {
    "router": ("#dbeafe", "#2563eb", "Router"),
    "l3switch": ("#ede9fe", "#7c3aed", "Switch multicapa (core)"),
    "switch": ("#dcfce7", "#16a34a", "Switch de acceso"),
    "server": ("#fef3c7", "#d97706", "Servidor"),
    "pc": ("#f1f5f9", "#64748b", "PC"),
}


def _short_if(name: str) -> str:
    """GigabitEthernet0/1 -> Gi0/1, como lo abrevia IOS."""
    for long, short in (("GigabitEthernet", "Gi"), ("FastEthernet", "Fa"), ("Ethernet", "Eth"),
                        ("Serial", "Se"), ("Port-channel", "Po")):
        if name.startswith(long):
            return short + name[len(long):]
    return name


def topology_svg(lab: Lab) -> list[str]:
    """Dibuja la topología por capas, como un diagrama de red de verdad.

    Reutiliza `layout.positions()`, la misma colocación que se usa para el
    `.pkt`: Internet y borde arriba, después routers de sede, cores, acceso y,
    debajo de cada switch, sus PCs. Los equipos finales se dibujan más pequeños
    y, en redes grandes, se omiten las etiquetas de interfaz para que se lea.
    Devuelve las líneas del SVG.
    """
    top = 50  # espacio para el título y la leyenda
    positions = {name: (x, y + top) for name, (x, y) in layout.positions(lab).items()}
    roles = {d.name: d.role for d in lab.devices}
    xs = [x for x, _ in positions.values()] or [0]
    ys = [y for _, y in positions.values()] or [0]
    width = max(800, max(xs) + 140)
    height = max(360, max(ys) + 90)
    label_links = len(lab.links) <= 25
    hosts = {name for name, role in roles.items() if role in {"pc", "server"}}

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#f8fafc"/>',
        f'<text x="24" y="32" font-family="Arial" font-size="18" font-weight="bold">{_xml(lab.title)}</text>',
        f'<text x="24" y="54" font-family="Arial" font-size="12" fill="#475569">'
        f"{len(lab.devices)} equipos · {len(lab.links)} enlaces · {len(lab.vlans)} VLAN</text>",
    ]
    # Leyenda en una fila bajo el título, solo con los tipos que aparecen
    used = [role for role in _ROLE_STYLE if role in roles.values()]
    for i, role in enumerate(used):
        fill, stroke, label = _ROLE_STYLE[role]
        lx, ly = 24 + i * 190, 66
        svg += [
            f'<rect x="{lx}" y="{ly}" width="14" height="14" rx="3" fill="{fill}" stroke="{stroke}"/>',
            f'<text x="{lx + 20}" y="{ly + 11}" font-family="Arial" font-size="12">{label}</text>',
        ]
    for link in lab.links:
        if link.a not in positions or link.b not in positions:
            continue
        ax, ay = positions[link.a]
        bx, by = positions[link.b]
        svg.append(f'<line x1="{ax}" y1="{ay}" x2="{bx}" y2="{by}" stroke="#94a3b8" stroke-width="2"/>')
        # Solo se rotulan los enlaces entre equipos de red: los de los PCs se amontonarían
        if label_links and link.a not in hosts and link.b not in hosts:
            svg.append(
                f'<text x="{(ax + bx) / 2}" y="{(ay + by) / 2 - 6}" text-anchor="middle" font-family="Arial" '
                f'font-size="11" fill="#334155">{_xml(_short_if(link.a_if))} ↔ {_xml(_short_if(link.b_if))}</text>'
            )
    for device in lab.devices:
        if device.name not in positions:
            continue
        x, y = positions[device.name]
        fill, stroke, _ = _ROLE_STYLE.get(device.role, _ROLE_STYLE["pc"])
        if device.role in {"pc", "server"}:
            svg += [
                f'<rect x="{x - 36}" y="{y - 16}" width="72" height="32" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>',
                f'<text x="{x}" y="{y + 4}" text-anchor="middle" font-family="Arial" font-size="9">{_xml(device.name)}</text>',
            ]
        else:
            svg += [
                f'<rect x="{x - 58}" y="{y - 24}" width="116" height="48" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="2"/>',
                f'<text x="{x}" y="{y - 3}" text-anchor="middle" font-family="Arial" font-size="13" font-weight="bold">{_xml(device.name)}</text>',
                f'<text x="{x}" y="{y + 13}" text-anchor="middle" font-family="Arial" font-size="10">{_xml(device.model or device.role)}</text>',
            ]
    svg.append("</svg>")
    return svg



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

    svg = topology_svg(lab)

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
