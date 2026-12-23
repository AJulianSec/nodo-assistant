"""Exportación de laboratorios: Containerlab (ZIP) y guía de montaje en Markdown."""

import io
import json
import math
import zipfile

from . import icons, interfaces, layout
from .models import Lab, PLATFORM_LABELS
from naming import env

from .validator import clean_config

IOL_IMAGE = env("IOL_IMAGE", "vrnetlab/cisco_iol:17.12.01")
IOL_L2_IMAGE = env("IOL_L2_IMAGE", "vrnetlab/cisco_iol:L2-17.12.01")
LINUX_IMAGE = env("LINUX_IMAGE", "ghcr.io/hellt/network-multitool")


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
    name = f"nodo-{lab_id[:8]}"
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
    folder = f"nodo-{lab_id[:8]}"
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in containerlab_files(lab, lab_id).items():
            archive.writestr(f"{folder}/{path}", content)
    return buffer.getvalue()


def _xml(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


# Etiqueta de cada tipo de equipo en la leyenda del diagrama
_ROLE_LABEL = {
    "router": "Router",
    "l3switch": "Switch multicapa (core)",
    "switch": "Switch de acceso",
    "server": "Servidor",
    "pc": "PC",
}

_ICON_SCALE = 1.5


def _short_if(name: str) -> str:
    """GigabitEthernet0/1 -> Gi0/1, como lo abrevia IOS."""
    for long, short in (("GigabitEthernet", "Gi"), ("FastEthernet", "Fa"), ("Ethernet", "Eth"),
                        ("Serial", "Se"), ("Port-channel", "Po")):
        if name.startswith(long):
            return short + name[len(long):]
    return name


def _label(x: float, y: float, text: str, size: int, color: str, bold: bool = False) -> str:
    """Texto centrado con un borde del color del fondo, legible encima de los cables."""
    weight = ' font-weight="bold"' if bold else ""
    return (f'<text x="{x:g}" y="{y:g}" text-anchor="middle" font-family="Arial" font-size="{size}"{weight} fill="{color}" '
            f'stroke="#f8fafc" stroke-width="5" stroke-linejoin="round" paint-order="stroke">{_xml(text)}</text>')


def topology_svg(lab: Lab) -> list[str]:
    """Dibuja la topología por capas, como un diagrama de red de verdad.

    Reutiliza `layout.positions()`, la misma colocación que se usa para el
    `.pkt`: Internet y borde arriba, después routers de sede, cores, acceso y,
    debajo de cada switch, sus PCs. Cada equipo lleva su icono (`icons.py`) y,
    en redes grandes, se omiten las etiquetas de interfaz para que se lea.
    Devuelve las líneas del SVG.
    """
    top = 60  # espacio para el título y la leyenda
    positions = {name: (x, y + top) for name, (x, y) in layout.positions(lab).items()}
    roles = {d.name: d.role for d in lab.devices}
    xs = [x for x, _ in positions.values()] or [0]
    ys = [y for _, y in positions.values()] or [0]
    width = max(800, max(xs) + 140)
    height = max(360, max(ys) + 100)
    label_links = len(lab.links) <= 25
    hosts = {name for name, role in roles.items() if role in {"pc", "server"}}

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#f8fafc"/>',
        f'<text x="24" y="32" font-family="Arial" font-size="22" font-weight="bold">{_xml(lab.title)}</text>',
        f'<text x="24" y="55" font-family="Arial" font-size="14" fill="#475569">'
        f"{len(lab.devices)} equipos · {len(lab.links)} enlaces · {len(lab.vlans)} VLAN</text>",
    ]
    used = [role for role in _ROLE_LABEL if role in roles.values()]
    svg.append(icons.defs(used))
    # Leyenda en una fila bajo el título, solo con los tipos que aparecen
    for i, role in enumerate(used):
        lx, ly = 40 + i * 215, 84
        svg += [
            f'<use href="#ico-{role}" transform="translate({lx} {ly}) scale(.42)"/>',
            f'<text x="{lx + 24}" y="{ly + 5}" font-family="Arial" font-size="14">{_ROLE_LABEL[role]}</text>',
        ]
    # Varios enlaces entre los mismos equipos (EtherChannel) se dibujan en paralelo
    pairs: dict[frozenset, int] = {}
    for link in lab.links:
        key = frozenset((link.a, link.b))
        pairs[key] = pairs.get(key, 0) + 1
    drawn: dict[frozenset, int] = {}
    captions = []
    for link in lab.links:
        if link.a not in positions or link.b not in positions:
            continue
        key = frozenset((link.a, link.b))
        index = drawn[key] = drawn.get(key, -1) + 1
        (ax, ay), (bx, by) = (positions[name] for name in sorted(key)) if len(key) == 2 else (positions[link.a],) * 2
        length = math.hypot(bx - ax, by - ay) or 1
        shift = (index - (pairs[key] - 1) / 2) * 14
        dx, dy = -(by - ay) / length * shift, (bx - ax) / length * shift
        svg.append(
            f'<line x1="{ax + dx:.1f}" y1="{ay + dy:.1f}" x2="{bx + dx:.1f}" y2="{by + dy:.1f}" '
            'stroke="#8fa3b0" stroke-width="2.5"/>'
        )
        # Solo se rotulan los enlaces entre equipos de red: los de los PCs se amontonarían
        if label_links and link.a not in hosts and link.b not in hosts:
            captions.append(_label((ax + bx) / 2, (ay + by) / 2 + 8 + index * 16,
                                   f"{_short_if(link.a_if)} ↔ {_short_if(link.b_if)}", 12, "#334155"))
    for device in lab.devices:
        if device.name not in positions:
            continue
        x, y = positions[device.name]
        role = device.role if device.role in icons.ICONS else "pc"
        base = y + icons.LABEL_OFFSET[role] * _ICON_SCALE
        svg.append(f'<use href="#ico-{role}" transform="translate({x} {y}) scale({_ICON_SCALE})"/>')
        if role in {"pc", "server"}:
            captions.append(_label(x, base, device.name, 12, "#334155"))
        else:
            captions.append(_label(x, base, device.name, 19, "#10212b", bold=True))
    svg += captions  # al final, para que ningún cable tape un nombre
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
    folder = f"nodo-packet-tracer-{lab_id[:8]}"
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
