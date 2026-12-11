"""Nombres de interfaces de Cisco IOS: normalización y reglas por plataforma."""

import re

FULL_NAMES = [
    "GigabitEthernet", "FastEthernet", "TenGigabitEthernet", "Ethernet",
    "Serial", "Loopback", "Vlan", "Port-channel", "Tunnel",
]
ALIASES = {
    "g": "GigabitEthernet", "gi": "GigabitEthernet", "gig": "GigabitEthernet",
    "f": "FastEthernet", "fa": "FastEthernet",
    "te": "TenGigabitEthernet",
    "e": "Ethernet", "et": "Ethernet", "eth": "Ethernet",
    "s": "Serial", "se": "Serial",
    "lo": "Loopback", "vl": "Vlan", "po": "Port-channel", "tu": "Tunnel",
}

_NAME = re.compile(r"^([A-Za-z-]+)\s*(\d+(?:/\d+){0,2}(?:\.\d+)?)$")
VIRTUAL = {"Loopback", "Vlan", "Port-channel", "Tunnel"}


def normalize(name: str) -> str | None:
    """Devuelve el nombre completo (Gi0/1 -> GigabitEthernet0/1) o None si no es válido."""
    match = _NAME.match(name.strip())
    if not match:
        return None
    word, number = match.group(1).lower(), match.group(2)
    full = ALIASES.get(word)
    if full is None:
        candidates = [item for item in FULL_NAMES if item.lower().startswith(word)]
        if len(candidates) != 1:
            return None
        full = candidates[0]
    return f"{full}{number}"


def kind(full_name: str) -> str:
    return re.match(r"^[A-Za-z-]+", full_name).group(0)


def is_virtual(full_name: str) -> bool:
    return kind(full_name) in VIRTUAL or "." in full_name


def is_host_nic(name: str) -> bool:
    """NIC de un PC o servidor (Packet Tracer usa FastEthernet0; Linux eth1...)."""
    return bool(re.match(r"^(eth\d+|ens\d+|nic\d*|FastEthernet0|GigabitEthernet0|Fa0|Gi0)$", name.strip(), re.I))


def platform_problem(full_name: str, platform: str, role: str) -> str | None:
    """Comprueba que la interfaz existe en los equipos típicos de la plataforma."""
    if is_virtual(full_name):
        return None
    base = full_name.split(".")[0]
    if platform == "iol":
        match = re.match(r"^Ethernet(\d+)/(\d+)$", base)
        if not match:
            return "En IOL las interfaces físicas son EthernetX/Y (p. ej. Ethernet0/1)."
        slot, port = int(match.group(1)), int(match.group(2))
        if slot == 0 and port == 0:
            return "Ethernet0/0 es la interfaz de gestión en Containerlab; usa Ethernet0/1 en adelante."
        if port > 3 or slot > 7:
            return "IOL tiene 4 puertos por slot (EthernetX/0 a EthernetX/3)."
        return None
    # Packet Tracer
    if role == "router":
        if re.match(r"^(GigabitEthernet0/[0-2]|GigabitEthernet0/0/[0-2]|Serial0/[0-1]/[0-1]|FastEthernet0/[0-1])$", base):
            return None
        return "Interfaz poco habitual en routers de Packet Tracer (ISR4331: Gi0/0/0-2; 2911: Gi0/0-2)."
    if role in {"switch", "l3switch"}:
        if re.match(r"^(FastEthernet0/([1-9]|1\d|2[0-4])|GigabitEthernet0/[1-2]|GigabitEthernet1/0/([1-9]|1\d|2[0-4]))$", base):
            return None
        return "Interfaz poco habitual en switches de Packet Tracer (2960: Fa0/1-24 y Gi0/1-2; 3650: Gi1/0/1-24)."
    return None
