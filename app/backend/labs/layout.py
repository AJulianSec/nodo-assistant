"""Colocación de los equipos en el área lógica de Packet Tracer.

Dibuja la red por capas, como un diagrama de red de verdad:
Internet/borde arriba, routers de sede, cores, switches de acceso y, debajo
de cada switch, sus equipos finales en bloques de hasta 6 por fila.
Sirve igual para un laboratorio de 3 equipos que para uno de 150.
"""

from __future__ import annotations

from .models import Lab

TIER = {"router": 1, "l3switch": 2, "switch": 3, "server": 4, "pc": 4}
ROW_HEIGHT = 170
HOST_ROW = 75
HOST_WIDTH = 85
NODE_WIDTH = 150
HOSTS_PER_ROW = 6
MARGIN_X, MARGIN_Y = 120, 80


def _tier(name: str, role: str) -> int:
    upper = name.upper()
    if role == "router" and (upper in {"ISP", "INTERNET"} or "EDGE" in upper or "ISP" in upper):
        return 0
    if role == "switch" and "WAN" in upper:
        return 0.5
    if role == "switch" and (upper.startswith("DSW") or "DIST" in upper):
        return 2.5
    return TIER.get(role, 4)


def positions(lab: Lab) -> dict[str, tuple[int, int]]:
    roles = {d.name: d.role for d in lab.devices}
    tiers = {d.name: _tier(d.name, d.role) for d in lab.devices}
    order = {d.name: i for i, d in enumerate(lab.devices)}
    neighbours: dict[str, list[str]] = {d.name: [] for d in lab.devices}
    for link in lab.links:
        if link.a in neighbours and link.b in neighbours:
            neighbours[link.a].append(link.b)
            neighbours[link.b].append(link.a)

    # Padre de cada equipo: el primer vecino de una capa superior.
    parent: dict[str, str | None] = {}
    for name in neighbours:
        upper = [n for n in neighbours[name] if tiers[n] < tiers[name]]
        upper.sort(key=lambda n: (-tiers[n], order[n]))  # el más cercano por encima
        parent[name] = upper[0] if upper else None
    children: dict[str, list[str]] = {name: [] for name in neighbours}
    for name, up in parent.items():
        if up:
            children[up].append(name)
    for kids in children.values():
        kids.sort(key=lambda n: order[n])

    def is_host(name: str) -> bool:
        return roles[name] in {"pc", "server"}

    width: dict[str, int] = {}

    def measure(name: str) -> int:
        hosts = [c for c in children[name] if is_host(c)]
        others = [c for c in children[name] if not is_host(c)]
        host_w = min(len(hosts), HOSTS_PER_ROW) * HOST_WIDTH
        inner = sum(measure(c) for c in others)
        width[name] = max(NODE_WIDTH, host_w, inner)
        return width[name]

    roots = sorted((n for n, p in parent.items() if p is None), key=lambda n: (tiers[n], order[n]))
    for root in roots:
        measure(root)

    result: dict[str, tuple[int, int]] = {}
    tier_rows = sorted(set(tiers.values()))
    y_of = {t: MARGIN_Y + i * ROW_HEIGHT for i, t in enumerate(tier_rows)}

    def place(name: str, left: int) -> None:
        w = width[name]
        result[name] = (int(left + w / 2), y_of[tiers[name]])
        others = [c for c in children[name] if not is_host(c)]
        hosts = [c for c in children[name] if is_host(c)]
        cursor = left + (w - sum(width[c] for c in others)) / 2
        for child in others:
            place(child, int(cursor))
            cursor += width[child]
        if hosts:
            per_row = min(len(hosts), HOSTS_PER_ROW)
            start = left + (w - per_row * HOST_WIDTH) / 2 + HOST_WIDTH / 2
            base_y = y_of[tiers[name]] + ROW_HEIGHT
            for i, host in enumerate(hosts):
                result[host] = (int(start + (i % per_row) * HOST_WIDTH), int(base_y + (i // per_row) * HOST_ROW))

    # Raíces de la misma capa una al lado de otra; las de capas inferiores sin padre, también.
    cursor = MARGIN_X
    for root in roots:
        place(root, cursor)
        cursor += width[root] + 40
    return result
