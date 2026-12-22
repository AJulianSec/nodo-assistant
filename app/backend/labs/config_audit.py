"""Auditoría determinista (sin IA) de una configuración Cisco IOS pegada en el chat.

El modelo de 9B explica bien, pero «ver» el fallo de una configuración a ojo
es justo donde se equivoca. Aquí lo encuentra el código y el modelo solo lo
explica:

* sintaxis línea a línea (reutiliza el validador de laboratorios): comandos
  inventados, máscaras y wildcards inválidas, prefijos /n en ``ip address``;
* fallos entre líneas: reglas de ACL que nunca se alcanzan, ACL que lo bloquean
  todo, NAT sin ``ip nat inside``/``outside``, SSH sin ``ip domain-name``,
  ``login local`` sin usuarios, subredes repetidas entre interfaces;
* consejos de bastionado (visión blue team): ``enable password``, Telnet,
  VLAN nativa, DTP...

Lo que no puede saber: el resto de la red (otros equipos, cableado, el
estado real). Por eso el resultado lo dice y el modelo no debe inventar más.
"""

from __future__ import annotations

import ipaddress
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from types import SimpleNamespace

from .models import Issue
from .validator import _check_config_line, _mask_ok, _wildcard_ok, clean_config

MAX_CONFIG_CHARS = 20_000
_IP = r"\d{1,3}(?:\.\d{1,3}){3}"


class _Everything(set):
    """Conjunto que lo contiene todo: en una config suelta no hay tabla de VLAN ni de puertos."""

    def __contains__(self, item) -> bool:  # noqa: D105
        return True


class _StandaloneContext:
    """Lo mínimo que necesita ``_check_config_line`` sin un laboratorio detrás."""

    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.roles: dict[str, str] = {}
        self.ports = defaultdict(_Everything)
        self.vlan_ids = _Everything()
        self.addresses: dict = {}
        self.lab = SimpleNamespace(platform="packet_tracer")

    def error(self, where: str, message: str) -> None:
        self.issues.append(Issue(level="error", where=where, message=message))

    def warn(self, where: str, message: str) -> None:
        self.issues.append(Issue(level="warning", where=where, message=message))


@dataclass
class _AclEntry:
    number: int  # línea de la configuración
    text: str
    action: str
    source: ipaddress.IPv4Network | None  # None = no se pudo interpretar
    any_any: bool = False  # extendida «ip any any»: lo cubre todo


@dataclass
class _Parsed:
    lines: list[str]
    interfaces: dict[str, list[tuple[int, str]]] = field(default_factory=dict)
    acls: dict[str, list[_AclEntry]] = field(default_factory=dict)
    acl_kind: dict[str, str] = field(default_factory=dict)
    vty: list[tuple[int, str]] = field(default_factory=list)
    global_lines: list[tuple[int, str]] = field(default_factory=list)


def _network_from(tokens: list[str]) -> tuple[ipaddress.IPv4Network | None, int]:
    """Lee 'any' | 'host X' | 'X W' | 'X' y devuelve (red, tokens consumidos)."""
    if not tokens:
        return None, 0
    if tokens[0] == "any":
        return ipaddress.IPv4Network("0.0.0.0/0"), 1
    if tokens[0] == "host" and len(tokens) > 1:
        try:
            return ipaddress.IPv4Network(f"{tokens[1]}/32"), 2
        except ValueError:
            return None, 2
    if re.fullmatch(_IP, tokens[0]):
        if len(tokens) > 1 and re.fullmatch(_IP, tokens[1]):
            if not _wildcard_ok(tokens[1]):
                return None, 2
            mask = ".".join(str(255 - int(octet)) for octet in tokens[1].split("."))
            try:
                return ipaddress.IPv4Network(f"{tokens[0]}/{mask}", strict=False), 2
            except ValueError:
                return None, 2
        try:
            return ipaddress.IPv4Network(f"{tokens[0]}/32"), 1
        except ValueError:
            return None, 1
    return None, 0


def _acl_entry(number: int, text: str, tokens: list[str], kind: str) -> _AclEntry | None:
    """tokens empieza en permit/deny (sin el número de secuencia)."""
    if not tokens or tokens[0] not in {"permit", "deny"}:
        return None
    action, rest = tokens[0], tokens[1:]
    if kind == "standard":
        source, _ = _network_from(rest)
        return _AclEntry(number, text, action, source)
    # Extendida: permit <protocolo> <origen> <destino> [...]
    if len(rest) < 3:
        return _AclEntry(number, text, action, None)
    protocol, after = rest[0], rest[1:]
    source, used = _network_from(after)
    destination, used_dst = _network_from(after[used:])
    remaining = after[used + used_dst:]
    covers_all = (
        protocol == "ip"
        and source is not None and source.prefixlen == 0
        and destination is not None and destination.prefixlen == 0
        and not remaining
    )
    return _AclEntry(number, text, action, None, any_any=covers_all)


# Comandos de modo global: cierran el bloque (interface, line, ACL con nombre...) en curso.
# Hace falta porque la configuración pegada en el chat a menudo va sin sangría.
_GLOBAL_COMMAND = re.compile(
    r"^(interface|router|line|ip access-list|access-list|hostname|enable|username|service|crypto"
    r"|ip route|ip nat (inside|outside) source|ip nat pool|ip domain|ip ssh|ip dhcp|ip name-server"
    r"|ip default-gateway|ip routing|ipv6 unicast-routing|ipv6 route|vlan|banner|spanning-tree"
    r"|snmp-server|logging|ntp|aaa|vtp|cdp run|lldp run|clock|archive|version|end|exit|!)\b"
)


def _parse(lines: list[str]) -> _Parsed:
    parsed = _Parsed(lines=lines)
    block: tuple[str, str] | None = None  # ("interface", nombre) | ("acl", nombre) | ("vty", "")
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        lower = line.lower()
        tokens = lower.split()
        if _GLOBAL_COMMAND.match(lower):
            block = None
        if lower.startswith("router "):
            block = ("router", lower)
            continue
        if lower.startswith("interface "):
            block = ("interface", line.split(None, 1)[1].replace(" ", ""))
            parsed.interfaces.setdefault(block[1], [])
            continue
        if lower.startswith("line vty"):
            block = ("vty", "")
            continue
        named = re.match(r"^ip access-list (standard|extended) (\S+)", lower)
        if named:
            block = ("acl", named.group(2))
            parsed.acl_kind[named.group(2)] = named.group(1)
            parsed.acls.setdefault(named.group(2), [])
            continue
        numbered = re.match(r"^access-list (\d+) (permit|deny)\b", lower)
        if numbered:
            name = numbered.group(1)
            value = int(name)
            kind = "standard" if 1 <= value <= 99 or 1300 <= value <= 1999 else "extended"
            parsed.acl_kind[name] = kind
            entry = _acl_entry(number, line, tokens[2:], kind)
            if entry:
                parsed.acls.setdefault(name, []).append(entry)
            block = None
            continue
        if block and block[0] == "interface":
            parsed.interfaces[block[1]].append((number, line))
        elif block and block[0] == "vty":
            parsed.vty.append((number, line))
        elif block and block[0] == "acl":
            entry_tokens = tokens[1:] if tokens and tokens[0].isdigit() else tokens
            entry = _acl_entry(number, line, entry_tokens, parsed.acl_kind[block[1]])
            if entry:
                parsed.acls[block[1]].append(entry)
        else:
            parsed.global_lines.append((number, line))
    return parsed


class _Report:
    def __init__(self) -> None:
        self.errors: list[dict] = []
        self.warnings: list[dict] = []
        self.tips: list[dict] = []

    @staticmethod
    def _item(line: int | None, text: str | None, reason: str) -> dict:
        item = {"motivo": reason}
        if line is not None:
            item["linea"] = line
        if text:
            item["texto"] = text
        return item

    def error(self, reason: str, line: int | None = None, text: str | None = None) -> None:
        self.errors.append(self._item(line, text, reason))

    def warn(self, reason: str, line: int | None = None, text: str | None = None) -> None:
        self.warnings.append(self._item(line, text, reason))

    def tip(self, reason: str, line: int | None = None, text: str | None = None) -> None:
        self.tips.append(self._item(line, text, reason))


def _has(parsed: _Parsed, pattern: str) -> tuple[int, str] | None:
    regex = re.compile(pattern, re.I)
    for number, line in enumerate(parsed.lines, 1):
        if regex.search(line.strip()):
            return number, line.strip()
    return None


def _check_syntax(parsed: _Parsed, report: _Report) -> None:
    ctx = _StandaloneContext()
    state: dict = {"interface": None}
    for number, raw in enumerate(parsed.lines, 1):
        line = raw.strip()
        tokens = line.split()
        # OSPF: una máscara donde va una wildcard es el error típico de examen; mensaje específico.
        if len(tokens) >= 5 and tokens[0].lower() == "network" and tokens[3].lower() == "area":
            if not _wildcard_ok(tokens[2]) and _mask_ok(tokens[2]):
                inverted = ".".join(str(255 - int(octet)) for octet in tokens[2].split("."))
                report.error(
                    f"{tokens[2]} es una máscara, pero 'network' de OSPF usa wildcard (máscara inversa): "
                    f"debería ser {tokens[1]} {inverted}.",
                    number, line,
                )
                continue
        before = len(ctx.issues)
        _check_config_line(ctx, "R", line, state, "")
        for issue in ctx.issues[before:]:
            (report.error if issue.level == "error" else report.warn)(issue.message, number, line)


def _check_acls(parsed: _Parsed, report: _Report) -> None:
    for name, entries in parsed.acls.items():
        for index, entry in enumerate(entries):
            for earlier in entries[:index]:
                covered = earlier.any_any or (
                    earlier.source is not None and entry.source is not None
                    and entry.source.subnet_of(earlier.source)
                )
                if not covered:
                    continue
                if earlier.action != entry.action:
                    report.error(
                        f"Esta regla de la ACL {name} nunca se aplicará: la línea {earlier.number} "
                        f"('{earlier.text}') ya coincide antes con ese tráfico. Las ACL se evalúan de "
                        "arriba abajo y se detienen en la primera coincidencia; pon las reglas más "
                        "específicas primero.",
                        entry.number, entry.text,
                    )
                else:
                    report.warn(
                        f"Esta regla de la ACL {name} es redundante: la línea {earlier.number} ya la cubre.",
                        entry.number, entry.text,
                    )
                break
        if entries and all(entry.action == "deny" for entry in entries):
            report.error(
                f"La ACL {name} solo tiene reglas deny: con el 'deny any' implícito del final, "
                "bloquea TODO el tráfico. Añade al final un permit para lo que sí debe pasar.",
                entries[0].number, entries[0].text,
            )

    references = [
        (r"ip access-group (\S+)", "ip access-group"),
        (r"access-class (\S+)", "access-class"),
        (r"ip nat inside source list (\S+)", "NAT"),
    ]
    for pattern, label in references:
        for number, raw in enumerate(parsed.lines, 1):
            match = re.search(pattern, raw.strip(), re.I)
            if match and match.group(1).lower() not in parsed.acls:
                report.warn(
                    f"{label} usa la ACL {match.group(1)}, que no aparece en esta configuración. "
                    "Una ACL inexistente en un access-group deja pasar todo; si está definida en otra "
                    "parte, ignora este aviso.",
                    number, raw.strip(),
                )


def _check_nat(parsed: _Parsed, report: _Report) -> None:
    rule = _has(parsed, r"^ip nat inside source\b")
    if not rule:
        return
    inside = [name for name, lines in parsed.interfaces.items()
              if any(re.fullmatch(r"ip nat inside", text, re.I) for _, text in lines)]
    outside = [name for name, lines in parsed.interfaces.items()
               if any(re.fullmatch(r"ip nat outside", text, re.I) for _, text in lines)]
    with_ip = [name for name, lines in parsed.interfaces.items()
               if any(text.lower().startswith("ip address ") for _, text in lines)]
    if not inside:
        candidates = [name for name in with_ip if name not in outside]
        hint = f" (probablemente en {', '.join(candidates)})" if candidates else ""
        report.error(
            f"Hay una regla de NAT pero ninguna interfaz tiene 'ip nat inside'{hint}: "
            "sin ella el router no traduce nada.",
            *rule,
        )
    if not outside:
        report.error("Hay una regla de NAT pero ninguna interfaz tiene 'ip nat outside'.", *rule)
    overload = re.search(r"interface (\S+(?: \S+)?) overload", rule[1], re.I)
    if overload and outside:
        target = overload.group(1).replace(" ", "").lower()
        if not any(name.lower() == target for name in outside):
            report.warn(
                f"El NAT sale por {overload.group(1)}, pero esa interfaz no tiene 'ip nat outside'.",
                *rule,
            )


def _check_ssh(parsed: _Parsed, report: _Report) -> None:
    wants_ssh = _has(parsed, r"^(crypto key generate rsa|ip ssh |transport input (ssh|all))")
    if not wants_ssh:
        return
    if not _has(parsed, r"^ip domain[- ]name \S+|^ip domain name \S+"):
        report.error(
            "Falta 'ip domain-name <dominio>': en IOS clásico la clave RSA se genera con "
            "hostname + dominio, y sin dominio 'crypto key generate rsa' falla y SSH no funciona.",
            *wants_ssh,
        )
    if not _has(parsed, r"^hostname \S+") or _has(parsed, r"^hostname (router|switch)$"):
        report.warn("Configura un 'hostname' propio antes de generar la clave RSA (forma parte de su nombre).")
    modulus = _has(parsed, r"crypto key generate rsa.*modulus (\d+)")
    if modulus:
        bits = int(re.search(r"modulus (\d+)", modulus[1], re.I).group(1))
        if bits < 768:
            report.error(f"Una clave de {bits} bits no permite SSH versión 2 (mínimo 768; usa 2048).", *modulus)
        elif bits < 2048:
            report.tip(f"Clave RSA de {bits} bits: funciona, pero lo recomendado hoy es 2048.", *modulus)
    if not _has(parsed, r"^ip ssh version 2"):
        report.tip("Añade 'ip ssh version 2': SSHv1 tiene vulnerabilidades conocidas.")


def _check_lines(parsed: _Parsed, report: _Report) -> None:
    login_local = next(((n, t) for n, t in parsed.vty if re.fullmatch(r"login local", t, re.I)), None)
    has_users = _has(parsed, r"^username \S+ (secret|password|privilege)")
    if login_local and not has_users:
        report.error(
            "La línea vty usa 'login local' pero no hay ningún 'username' definido: nadie podrá entrar.",
            *login_local,
        )
    transport = next(((n, t) for n, t in parsed.vty if t.lower().startswith("transport input")), None)
    if transport and re.search(r"\b(telnet|all)\b", transport[1], re.I):
        report.tip("La vty permite Telnet, que viaja en texto claro: usa 'transport input ssh'.", *transport)
    if parsed.vty and not any(t.lower().startswith("access-class") for _, t in parsed.vty):
        report.tip("Las líneas vty no tienen 'access-class': cualquier IP puede intentar conectarse a la gestión.")


def _check_hardening(parsed: _Parsed, report: _Report) -> None:
    enable_password = _has(parsed, r"^enable password\b")
    if enable_password:
        report.tip("'enable password' se guarda reversible; usa 'enable secret' (hash).", *enable_password)
    if _has(parsed, r"^(username \S+ password|enable password|line .*|password )") and not _has(
        parsed, r"^service password-encryption"
    ) and _has(parsed, r"\bpassword \S+"):
        report.tip("Hay contraseñas en texto claro: añade 'service password-encryption' (o mejor, usa secret).")
    for name, lines in parsed.interfaces.items():
        texts = [text.lower() for _, text in lines]
        if "switchport mode trunk" in texts and not any(t.startswith("switchport trunk native vlan") for t in texts):
            report.tip(
                f"El trunk {name} usa la VLAN nativa por defecto (1): cámbiala a una VLAN sin uso "
                "para evitar ataques de VLAN hopping por doble etiquetado.",
            )
        if any(t.startswith("switchport mode dynamic") for t in texts):
            report.tip(f"{name} negocia el modo con DTP: fija 'switchport mode access' o 'trunk' y 'switchport nonegotiate'.")


def _check_addressing(parsed: _Parsed, report: _Report) -> None:
    networks: dict[ipaddress.IPv4Network, tuple[str, int]] = {}
    addresses: dict[ipaddress.IPv4Address, str] = {}
    for name, lines in parsed.interfaces.items():
        for number, text in lines:
            match = re.fullmatch(rf"ip address ({_IP}) ({_IP})( secondary)?", text, re.I)
            if not match or not _mask_ok(match.group(2)):
                continue
            try:
                interface = ipaddress.IPv4Interface(f"{match.group(1)}/{match.group(2)}")
            except ValueError:
                continue
            if interface.ip == interface.network.network_address and interface.network.prefixlen < 31:
                report.error(f"{interface.ip} es la dirección de red de {interface.network}: no se puede asignar a una interfaz.", number, text)
            elif interface.ip == interface.network.broadcast_address and interface.network.prefixlen < 31:
                report.error(f"{interface.ip} es el broadcast de {interface.network}: no se puede asignar a una interfaz.", number, text)
            if interface.ip in addresses:
                report.error(f"La IP {interface.ip} ya está en {addresses[interface.ip]}.", number, text)
            addresses[interface.ip] = name
            for network, (other, _) in networks.items():
                if other != name and interface.network.overlaps(network):
                    report.error(
                        f"{name} ({interface.network}) se solapa con {other} ({network}): un router no "
                        "admite la misma subred en dos interfaces.",
                        number, text,
                    )
            networks[interface.network] = (name, number)


def audit_config(text: str) -> dict:
    """Devuelve errores, avisos y consejos de una configuración IOS."""
    lines = clean_config(str(text)[:MAX_CONFIG_CHARS])
    report = _Report()
    if not lines:
        report.error("No hay ninguna línea de configuración que analizar.")
    else:
        parsed = _parse(lines)
        _check_syntax(parsed, report)
        _check_acls(parsed, report)
        _check_nat(parsed, report)
        _check_ssh(parsed, report)
        _check_lines(parsed, report)
        _check_addressing(parsed, report)
        _check_hardening(parsed, report)
    return {
        "lineas_analizadas": len(lines),
        "errores": report.errors,
        "avisos": report.warnings,
        "consejos": report.tips,
        "limites": (
            "Análisis con código de esta configuración aislada. No conoce los demás equipos, el "
            "cableado ni el estado real (show). Si no hay errores, puede haber fallos de diseño "
            "entre equipos: dilo, pero no inventes errores que no estén aquí."
        ),
    }


def audit_config_json(text: str) -> str:
    return json.dumps(audit_config(text), ensure_ascii=False, indent=1)
