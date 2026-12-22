"""Validación determinista (sin IA) de un laboratorio generado.

Un modelo local de 9B se equivoca en detalles: máscaras, subredes que se
solapan, interfaces que no existen o comandos inventados. Aquí se comprueba
todo lo que se puede comprobar con código antes de dar el laboratorio
por bueno.
"""

import ipaddress
import re
from collections import defaultdict

from . import interfaces
from .models import Issue, Lab
from .topics import all_topics

NETWORK_ROLES = {"router", "switch", "l3switch"}

# Primer token de comandos IOS habituales en un CCNA (modo global, interfaz,
# router, línea, VLAN, DHCP...). Lo que no esté aquí se marca como aviso.
KNOWN_COMMANDS = {
    "!", "aaa", "access-class", "access-list", "address", "address-family", "area", "auto-cost", "banner",
    "bandwidth", "cdp", "channel-group", "channel-protocol", "class", "clock",
    "configure", "conf", "copy", "crypto", "default", "default-information",
    "default-router", "deny", "description", "dns-server", "do", "domain-name",
    "duplex", "enable", "encapsulation", "end", "exec-timeout", "exit",
    "hostname", "interface", "ip", "ipv6", "key", "lacp", "lease", "line",
    "lldp", "logging", "login", "mdix", "mls", "mtu", "name", "network",
    "no", "ntp", "passive-interface", "password", "permit", "port-channel",
    "priority", "radius", "radius-server", "remark", "router", "router-id",
    "security", "server", "service", "shutdown", "snmp-server", "spanning-tree",
    "speed", "standby", "storm-control", "switchport", "tacacs", "tacacs-server",
    "transport", "udld", "username", "version", "vlan", "vrrp", "vtp", "wr",
    "write", "maximum-paths", "distance", "redistribute", "timers", "neighbor",
    "summary-address", "ospf", "logging", "archive", "privilege", "secret",
    "netconf-yang", "restconf", "event", "errdisable", "license", "boot",
    "power", "platform", "track", "ipv6-address", "lease",
}

KNOWN_IP_SUBCOMMANDS = {
    "access-group", "access-list", "address", "arp", "cef", "default-gateway",
    "dhcp", "domain", "domain-lookup", "domain-name", "ftp", "helper-address",
    "host", "http", "mtu", "name-server", "nat", "ospf", "proxy-arp", "route",
    "routing", "scp", "source-route", "ssh", "tcp", "verify", "redirects",
    "unreachables", "virtual-reassembly", "summary-address", "pim", "igmp",
    "flow", "sla", "prefix-list", "classless", "authentication", "local",
    "unnumbered", "default-network", "forward-protocol", "dns", "vrf",
    "directed-broadcast", "multicast-routing", "sftp",
}

_CLEAN_PROMPT = re.compile(r"^[A-Za-z0-9_.-]+(\([a-z0-9-]+\))?[#>]\s*")


def clean_config(text: str) -> list[str]:
    """Quita bloques de código Markdown, prompts tipo 'R1(config)#' y líneas vacías."""
    lines = []
    for raw in text.replace("\r", "").split("\n"):
        line = raw.rstrip()
        if line.strip().startswith("```"):
            continue
        line = _CLEAN_PROMPT.sub("", line.strip()) if _CLEAN_PROMPT.match(line.strip()) else line
        if line.strip():
            lines.append(line)
    return lines


def _dotted_to_int(value: str) -> int | None:
    octets = value.split(".")
    if len(octets) != 4 or not all(octet.isdigit() and int(octet) <= 255 for octet in octets):
        return None
    return int.from_bytes(bytes(int(octet) for octet in octets), "big")


# Ojo: ipaddress.IPv4Network("0.0.0.0/<x>") acepta tanto máscaras como wildcards
# (las toma como hostmask), así que no sirve para distinguirlas. Se comprueban los bits.
def _mask_ok(mask: str) -> bool:
    """Máscara de red: unos seguidos y luego ceros (255.255.255.0)."""
    value = _dotted_to_int(mask)
    if value is None:
        return False
    inverted = ~value & 0xFFFFFFFF
    return inverted & (inverted + 1) == 0


def _wildcard_ok(wildcard: str) -> bool:
    """Wildcard contigua: ceros seguidos y luego unos (0.0.0.255)."""
    value = _dotted_to_int(wildcard)
    return value is not None and value & (value + 1) == 0


class _Context:
    def __init__(self, lab: Lab):
        self.lab = lab
        self.issues: list[Issue] = []
        self.roles = {device.name: device.role for device in lab.devices}
        self.ports: dict[str, set[str]] = defaultdict(set)
        self.vlan_ids = {vlan.id for vlan in lab.vlans}
        self.addresses: dict[tuple[str, str], ipaddress.IPv4Interface] = {}

    def error(self, where: str, message: str) -> None:
        self.issues.append(Issue(level="error", where=where, message=message))

    def warn(self, where: str, message: str) -> None:
        self.issues.append(Issue(level="warning", where=where, message=message))


def _check_devices_and_links(ctx: _Context) -> None:
    lab = ctx.lab
    names = [device.name for device in lab.devices]
    for name in {name for name in names if names.count(name) > 1}:
        ctx.error(f"dispositivo {name}", "Nombre de dispositivo repetido.")
    if not any(device.role in NETWORK_ROLES for device in lab.devices):
        ctx.error("topología", "El laboratorio no tiene ningún router ni switch.")

    used: dict[tuple[str, str], int] = {}
    for index, link in enumerate(lab.links, start=1):
        where = f"enlace {index} ({link.a} {link.a_if} - {link.b} {link.b_if})"
        if link.a == link.b:
            ctx.error(where, "Un enlace no puede conectar un equipo consigo mismo.")
        for device, port in ((link.a, link.a_if), (link.b, link.b_if)):
            role = ctx.roles.get(device)
            if role is None:
                ctx.error(where, f"El dispositivo {device} no existe en la lista de equipos.")
                continue
            if role in {"pc", "server"}:
                full = port.strip()
            else:
                full = interfaces.normalize(port)
                if full is None:
                    ctx.error(where, f"'{port}' no es un nombre de interfaz válido.")
                    continue
                problem = interfaces.platform_problem(full, lab.platform, role)
                if problem:
                    ctx.warn(where, f"{device} {full}: {problem}")
            key = (device, full)
            if key in used:
                ctx.error(where, f"La interfaz {device} {full} ya se usa en el enlace {used[key]}.")
            used[key] = index
            ctx.ports[device].add(full)


def _check_vlans(ctx: _Context) -> None:
    seen = set()
    for vlan in ctx.lab.vlans:
        where = f"VLAN {vlan.id}"
        if vlan.id in seen:
            ctx.error(where, "VLAN repetida.")
        seen.add(vlan.id)
        if not 1 <= vlan.id <= 4094:
            ctx.error(where, "El ID de VLAN debe estar entre 1 y 4094.")
        elif 1002 <= vlan.id <= 1005:
            ctx.error(where, "Las VLAN 1002-1005 están reservadas.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", vlan.name):
            ctx.warn(where, "Usa nombres de VLAN sin espacios ni tildes (máx. 32 caracteres).")


def _check_addressing(ctx: _Context) -> None:
    lab = ctx.lab
    seen_ips: dict[str, str] = {}
    gateways_to_check = []
    for entry in lab.addressing:
        where = f"direccionamiento {entry.device} {entry.interface}"
        role = ctx.roles.get(entry.device)
        if role is None:
            ctx.error(where, f"El dispositivo {entry.device} no existe.")
            continue
        interface = entry.interface.strip()
        if role in NETWORK_ROLES:
            full = interfaces.normalize(interface)
            if full is None:
                ctx.error(where, f"'{interface}' no es un nombre de interfaz válido.")
                continue
            parent = full.split(".")[0]
            if not interfaces.is_virtual(full) and parent not in ctx.ports[entry.device]:
                ctx.warn(where, f"{full} no aparece en ningún enlace de {entry.device}.")
            interface = full
        if entry.vlan is not None and entry.vlan not in ctx.vlan_ids:
            ctx.error(where, f"La VLAN {entry.vlan} no está definida en la lista de VLAN.")

        if entry.ipv4:
            try:
                iface = ipaddress.IPv4Interface(entry.ipv4.strip())
            except ValueError:
                ctx.error(where, f"'{entry.ipv4}' no es una IPv4 válida en formato A.B.C.D/prefijo.")
                iface = None
            if iface is not None:
                network = iface.network
                if network.prefixlen < 31 and iface.ip in (network.network_address, network.broadcast_address):
                    ctx.error(where, f"{iface.ip} es la dirección de red o de broadcast de {network}.")
                previous = seen_ips.get(str(iface.ip))
                if previous:
                    ctx.error(where, f"IP {iface.ip} duplicada (también en {previous}).")
                seen_ips[str(iface.ip)] = f"{entry.device} {interface}"
                ctx.addresses[(entry.device, interface)] = iface
                if entry.gateway:
                    gateways_to_check.append((where, iface, entry.gateway.strip()))
                elif role in {"pc", "server"}:
                    ctx.warn(where, "El equipo final no tiene puerta de enlace.")
        if entry.ipv6:
            try:
                ipaddress.IPv6Interface(entry.ipv6.strip())
            except ValueError:
                ctx.error(where, f"'{entry.ipv6}' no es una IPv6 válida.")

    all_ips = set(seen_ips)
    # Las IP virtuales de HSRP/VRRP también son puertas de enlace válidas.
    for config in lab.solution_configs:
        for line in config.config.splitlines():
            virtual = re.match(r"^\s*(?:standby|vrrp)\s+\d+\s+ip\s+(\d+\.\d+\.\d+\.\d+)", line, re.I)
            if virtual:
                all_ips.add(virtual.group(1))
    for where, iface, gateway in gateways_to_check:
        try:
            gateway_ip = ipaddress.IPv4Address(gateway)
        except ValueError:
            ctx.error(where, f"La puerta de enlace '{gateway}' no es una IPv4 válida.")
            continue
        if gateway_ip not in iface.network:
            ctx.error(where, f"La puerta de enlace {gateway_ip} no está en la subred {iface.network}.")
        elif str(gateway_ip) not in all_ips:
            ctx.warn(where, f"Ningún equipo del laboratorio tiene la IP de la puerta de enlace {gateway_ip}.")

    # Enlaces entre dos interfaces L3: ambos extremos en la misma subred.
    link_networks = []
    for link in lab.links:
        ends = []
        for device, port in ((link.a, link.a_if), (link.b, link.b_if)):
            full = interfaces.normalize(port) or port.strip()
            ends.append(ctx.addresses.get((device, full)))
        if all(ends):
            where = f"enlace {link.a} {link.a_if} - {link.b} {link.b_if}"
            if ends[0].network != ends[1].network:
                ctx.error(where, f"Los extremos están en subredes distintas ({ends[0].network} y {ends[1].network}).")
            else:
                link_networks.append((where, ends[0].network))

    networks = sorted({iface.network for iface in ctx.addresses.values()}, key=lambda n: (int(n.network_address), n.prefixlen))
    for i, first in enumerate(networks):
        for second in networks[i + 1:]:
            if first != second and first.overlaps(second):
                ctx.error("direccionamiento", f"Las subredes {first} y {second} se solapan.")


def _check_config_line(ctx: _Context, device: str, line: str, state: dict, where: str) -> None:
    stripped = line.strip()
    tokens = stripped.split()
    if not tokens:
        return
    first = tokens[0].lower()
    if first == "no" and len(tokens) > 1:
        tokens = tokens[1:]
        first = tokens[0].lower()

    # hostname y domain-name: IOS solo acepta ASCII (letras, números, guion, punto)
    name_cmd = " ".join(t.lower() for t in tokens[:2])
    if first == "hostname" or name_cmd in ("ip domain-name", "ip domain") or first == "domain-name":
        value = tokens[-1]
        if len(tokens) >= 2 and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", value):
            ctx.error(where, f"'{stripped}': '{value}' no es válido en IOS; usa solo letras sin tilde, números, guion y punto.")
            return

    if "/" in stripped and re.search(r"\bip address \d+\.\d+\.\d+\.\d+/\d+", stripped):
        ctx.error(where, f"'{stripped}': IOS no acepta prefijos /n en 'ip address'; usa máscara (255.255.255.0).")
        return

    if first == "interface" and len(tokens) >= 2:
        if tokens[1].lower() == "range":
            state["interface"] = None
            return
        full = interfaces.normalize(" ".join(tokens[1:]).replace(" ", ""))
        if full is None:
            ctx.error(where, f"'{stripped}': nombre de interfaz no válido.")
            state["interface"] = None
            return
        state["interface"] = full
        if not interfaces.is_virtual(full) and full not in ctx.ports[device]:
            role = ctx.roles.get(device, "router")
            problem = interfaces.platform_problem(full, ctx.lab.platform, role)
            if problem:
                ctx.warn(where, f"'{stripped}': {problem}")
        return

    if first not in KNOWN_COMMANDS:
        ctx.warn(where, f"'{stripped}': comando no reconocido, revísalo.")
        return

    if first == "ip" and len(tokens) >= 2:
        sub = tokens[1].lower()
        if sub not in KNOWN_IP_SUBCOMMANDS:
            ctx.warn(where, f"'{stripped}': subcomando 'ip {sub}' no reconocido.")
            return
        if sub == "address" and len(tokens) >= 4 and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", tokens[2]):
            address, mask = tokens[2], tokens[3]
            if not _mask_ok(mask):
                ctx.error(where, f"'{stripped}': {mask} no es una máscara válida.")
                return
            try:
                configured = ipaddress.IPv4Interface(f"{address}/{mask}")
            except ValueError:
                ctx.error(where, f"'{stripped}': dirección no válida.")
                return
            expected = ctx.addresses.get((device, state.get("interface") or ""))
            if expected is not None and configured != expected and "secondary" not in tokens:
                ctx.error(
                    where,
                    f"'{stripped}' en {state.get('interface')} no coincide con la tabla de direccionamiento ({expected}).",
                )
        if sub == "route" and len(tokens) >= 5 and re.fullmatch(r"\d+\.\d+\.\d+\.\d+", tokens[2]):
            network, mask = tokens[2], tokens[3]
            if not _mask_ok(mask):
                ctx.error(where, f"'{stripped}': {mask} no es una máscara válida.")
            else:
                try:
                    ipaddress.IPv4Network(f"{network}/{mask}")
                except ValueError:
                    ctx.error(where, f"'{stripped}': {network} no es la dirección de red para la máscara {mask}.")

    if first == "network" and len(tokens) >= 5 and tokens[3].lower() == "area":
        if not _wildcard_ok(tokens[2]):
            ctx.error(where, f"'{stripped}': {tokens[2]} no es una wildcard válida.")

    if first == "switchport":
        match = re.search(r"\b(access|voice) vlan (\d+)", stripped)
        if match and int(match.group(2)) not in ctx.vlan_ids and int(match.group(2)) != 1:
            ctx.warn(where, f"'{stripped}': la VLAN {match.group(2)} no está en la lista de VLAN del laboratorio.")

    if first == "encapsulation":
        match = re.search(r"dot1q (\d+)", stripped, re.I)
        if match and int(match.group(1)) not in ctx.vlan_ids and int(match.group(1)) != 1:
            ctx.warn(where, f"'{stripped}': la VLAN {match.group(1)} no está en la lista de VLAN.")


def _check_configs(ctx: _Context) -> None:
    lab = ctx.lab
    network_devices = {d.name for d in lab.devices if d.role in NETWORK_ROLES}
    solution_devices = {c.device for c in lab.solution_configs}
    for missing in sorted(network_devices - solution_devices):
        ctx.error(f"solución {missing}", "Falta la configuración de solución de este equipo.")

    for label, configs in (("configuración inicial", lab.initial_configs), ("solución", lab.solution_configs)):
        for config in configs:
            where = f"{label} {config.device}"
            if config.device not in ctx.roles:
                ctx.error(where, f"El dispositivo {config.device} no existe.")
                continue
            if ctx.roles[config.device] not in NETWORK_ROLES:
                continue
            state: dict = {"interface": None}
            for line in clean_config(config.config):
                _check_config_line(ctx, config.device, line, state, where)


def _check_tasks_and_checks(ctx: _Context) -> None:
    lab = ctx.lab
    known_topics = all_topics()
    for topic_id in lab.topic_ids:
        if topic_id not in known_topics:
            ctx.error("temas", f"El tema {topic_id} no existe en el temario del CCNA.")
    if not lab.tasks:
        ctx.error("tareas", "El laboratorio no tiene tareas.")
    task_ids = {task.id for task in lab.tasks}
    for task in lab.tasks:
        if task.topic_id not in known_topics:
            ctx.warn(f"tarea {task.id}", f"El tema {task.topic_id} no existe en el temario.")
    checked_tasks = {check.task_id for check in lab.checks if check.expect or check.expect_absent}
    for task in lab.tasks:
        if task.id not in checked_tasks:
            ctx.warn(f"tarea {task.id}", "La tarea no tiene una comprobación IA con resultados esperados.")
    for check in lab.checks:
        where = f"comprobación {check.id}"
        if check.device not in ctx.roles:
            ctx.error(where, f"El dispositivo {check.device} no existe.")
        if check.task_id not in task_ids:
            ctx.warn(where, f"La tarea {check.task_id} no existe.")
        if not re.match(r"^(show|ping|traceroute)\b", check.command.strip(), re.I):
            ctx.error(where, "Las comprobaciones solo pueden usar comandos show, ping o traceroute.")
        if not check.expect and not check.expect_absent:
            ctx.warn(where, "La comprobación no indica qué debe aparecer en la salida; se ignorará.")
    if lab.faults and not lab.initial_configs:
        ctx.error("averías", "Hay averías descritas pero no hay configuración inicial que las contenga.")


def validate(lab: Lab) -> list[Issue]:
    ctx = _Context(lab)
    _check_devices_and_links(ctx)
    _check_vlans(ctx)
    _check_addressing(ctx)
    _check_configs(ctx)
    _check_tasks_and_checks(ctx)
    return ctx.issues


def has_errors(issues: list[Issue]) -> bool:
    return any(issue.level == "error" for issue in issues)
