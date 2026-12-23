"""Iconos planos de equipos de red para los diagramas SVG.

Dibujos propios con los símbolos habituales: router redondo con flechas,
switch multicapa con estrella y switch de acceso con flechas opuestas. Están
centrados en (0, 0), así que se colocan con `<use x= y=>`.
"""

import math

# Color por tipo de equipo: (cara principal, cara superior, lateral)
COLORS = {
    "router": ("#2f7fc1", "#5aa5e0", "#24659b"),
    "l3switch": ("#129c8a", "#3cc4b1", "#0d7a6c"),
    "switch": ("#4f7f96", "#7ba7bb", "#3d6478"),
    "server": ("#b7791f", "#dda544", "#8f5e17"),
    "pc": ("#5f7885", "#8aa1ad", "#4a606c"),
}


def _arrow(x1: float, y1: float, x2: float, y2: float, head: float = 4.5) -> str:
    """Flecha de (x1, y1) a (x2, y2) como trazo SVG."""
    angle = math.atan2(y2 - y1, x2 - x1)
    wings = [(x2 - head * math.cos(angle + turn), y2 - head * math.sin(angle + turn)) for turn in (0.6, -0.6)]
    (ax, ay), (bx, by) = wings
    return f"M{x1:.1f} {y1:.1f}L{x2:.1f} {y2:.1f}M{ax:.1f} {ay:.1f}L{x2:.1f} {y2:.1f}L{bx:.1f} {by:.1f}"


def _glyph(arrows: list[str], width: float = 2.2) -> str:
    return (f'<path d="{"".join(arrows)}" fill="none" stroke="#fff" stroke-width="{width}" '
            'stroke-linecap="round" stroke-linejoin="round"/>')


def _router() -> str:
    face, top, _ = COLORS["router"]
    return (
        f'<path d="M-34 -8V10A34 14 0 0 0 34 10V-8Z" fill="{face}"/><ellipse cy="-8" rx="34" ry="14" fill="{top}"/>'
        + _glyph([_arrow(-22, -14, -7, -10), _arrow(22, -2, 7, -6), _arrow(-6, -5, -20, -1.5), _arrow(6, -11, 20, -14.5)])
    )


def _l3switch() -> str:
    face, top, side = COLORS["l3switch"]
    rays = []
    for step in range(8):
        cos, sin = math.cos(step * math.pi / 4), math.sin(step * math.pi / 4)
        rays.append(_arrow(-4 + 6 * cos, 5 + 6 * sin, -4 + 16 * cos, 5 + 16 * sin, 4))
    return (
        f'<path d="M-30 -15L-19 -26H33L22 -15Z" fill="{top}"/><path d="M22 -15L33 -26V14L22 25Z" fill="{side}"/>'
        f'<path d="M-30 -15H22V25H-30Z" fill="{face}"/>' + _glyph(rays, 2) + '<circle cx="-4" cy="5" r="3" fill="#fff"/>'
    )


def _switch() -> str:
    face, top, side = COLORS["switch"]
    ports = "".join(f'<circle cx="{x}" cy="9" r="1.9" fill="#fff"/>' for x in range(-32, 21, 8))
    return (
        f'<path d="M-39 3L-23 -15H39L23 3Z" fill="{top}"/><path d="M23 3L39 -15V-3L23 15Z" fill="{side}"/>'
        f'<path d="M-39 3H23V15H-39Z" fill="{face}"/>'
        + _glyph([_arrow(-10, -10, 20, -10), _arrow(10, -3, -20, -3)]) + ports
    )


def _server() -> str:
    face, top, side = COLORS["server"]
    slots = "".join(f'<path d="M-10 {y}H4" stroke="#fff" stroke-width="2.2" stroke-linecap="round"/>' for y in (-9, -2, 5))
    return (
        f'<path d="M-16 -17L-8 -24H18L10 -17Z" fill="{top}"/><path d="M10 -17L18 -24V15L10 22Z" fill="{side}"/>'
        f'<path d="M-16 -17H10V22H-16Z" fill="{face}"/>{slots}<circle cx="-3" cy="14" r="2" fill="#fff"/>'
    )


def _pc() -> str:
    face, top, _ = COLORS["pc"]
    return (
        f'<path d="M-5 9H5L7 17H-7Z" fill="{top}"/><rect x="-13" y="16" width="26" height="3.4" rx="1.7" fill="{face}"/>'
        f'<rect x="-20" y="-17" width="40" height="27" rx="3" fill="{face}"/>'
        '<rect x="-16.5" y="-13.5" width="33" height="20" rx="1" fill="#e8f1f5"/>'
    )


ICONS = {"router": _router(), "l3switch": _l3switch(), "switch": _switch(), "server": _server(), "pc": _pc()}

# Distancia del centro a la línea base de la etiqueta
LABEL_OFFSET = {"router": 42, "l3switch": 44, "switch": 33, "server": 38, "pc": 35}


def defs(roles) -> str:
    """Definiciones SVG solo de los iconos que se van a usar."""
    return "<defs>" + "".join(f'<g id="ico-{role}">{ICONS[role]}</g>' for role in ICONS if role in roles) + "</defs>"
