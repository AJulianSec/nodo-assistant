"""Lo que pide el usuario, convertido en datos que se pueden comprobar.

1. Detecta los temas del temario a partir de siglas y sinónimos (NAT, ACL, STP...),
   que la búsqueda por palabras largas no encontraba.
2. Extrae requisitos verificables de la petición libre (número de equipos,
   protocolos y redes concretas) para que el validador los compruebe y, si el
   modelo no los cumple, se le pida corregirlos en el bucle de reparación.
"""

import ipaddress
import re
import unicodedata

from .models import Issue, Lab

# Palabra clave (ya normalizada, sin tildes y en minúsculas) -> temas del temario.
TOPIC_KEYWORDS: dict[str, tuple[str, ...]] = {
    # Conmutación
    "vlan": ("2.1",), "vlans": ("2.1",), "trunk": ("2.1",), "trunks": ("2.1",),
    "troncal": ("2.1",), "troncales": ("2.1",), "802.1q": ("2.1",), "dot1q": ("2.1",),
    "router-on-a-stick": ("2.1",), "roas": ("2.1",), "svi": ("2.1",), "intervlan": ("2.1",),
    "etherchannel": ("2.1",), "lacp": ("2.1",), "pagp": ("2.1",),
    "puertos de acceso": ("2.2",), "puerto de acceso": ("2.2",), "modo acceso": ("2.2",),
    "access port": ("2.2",), "vlan de voz": ("2.2",),
    "cdp": ("2.3",), "lldp": ("2.3",),
    "stp": ("2.5",), "rstp": ("2.5",), "pvst": ("2.5",), "spanning-tree": ("2.5",),
    "spanning": ("2.5",), "portfast": ("2.5",), "bpdu": ("2.5",), "bpduguard": ("2.5",),
    "root": ("2.5",),
    # Enrutamiento
    "estatica": ("3.2",), "estaticas": ("3.2",), "static": ("3.2",),
    "ruta por defecto": ("3.2",), "default route": ("3.2",), "flotante": ("3.2",),
    "ospf": ("3.3",), "ospfv2": ("3.3",), "ospfv3": ("3.3",),
    "hsrp": ("3.4",), "vrrp": ("3.4",), "fhrp": ("3.4",), "glbp": ("3.4",),
    "tabla de rutas": ("3.1",), "routing table": ("3.1",),
    # Servicios y direccionamiento
    "dhcp": ("1.7",), "dhcpv4": ("1.7",), "relay": ("1.7",), "helper": ("1.7",),
    "subnetting": ("1.3",), "subredes": ("1.3",), "vlsm": ("1.3",),
    "ipv6": ("1.4",), "eui-64": ("1.4",), "slaac": ("1.4",),
    "cableado": ("1.1",), "duplex": ("1.1",),
    "snmp": ("5.4",), "syslog": ("5.6",), "logging": ("5.6",),
    # Seguridad
    "nat": ("4.3",), "pat": ("4.3",), "overload": ("4.3",),
    "acl": ("4.6",), "acls": ("4.6",), "access-list": ("4.6",), "lista de acceso": ("4.6",),
    "listas de acceso": ("4.6",),
    "ssh": ("4.1",), "aaa": ("4.1",), "tacacs": ("4.1",), "radius": ("4.1",),
    "usuarios locales": ("4.1",),
    "sftp": ("4.2",), "scp": ("4.2",),
    "port-security": ("4.7",), "port security": ("4.7",), "dhcp snooping": ("4.7",),
    "snooping": ("4.7",), "dai": ("4.7",), "arp inspection": ("4.7",), "storm control": ("4.7",),
}

# Protocolo pedido -> texto que debe aparecer en alguna configuración de la solución.
PROTOCOL_EVIDENCE: dict[str, tuple[str, tuple[str, ...]]] = {
    "ospf": ("OSPF", (r"^router ospf\b", r"^ipv6 router ospf\b")),
    "nat": ("NAT/PAT", (r"^ip nat (inside|outside) source\b",)),
    "pat": ("NAT/PAT", (r"^ip nat (inside|outside) source\b",)),
    "acl": ("ACL", (r"^access-list\b", r"^ip access-list\b")),
    "acls": ("ACL", (r"^access-list\b", r"^ip access-list\b")),
    "hsrp": ("HSRP", (r"^standby\b",)),
    "vrrp": ("VRRP", (r"^vrrp\b",)),
    "dhcp": ("DHCP", (r"^ip dhcp pool\b", r"^ip helper-address\b")),
    "ssh": ("SSH", (r"^ip ssh\b", r"^transport input (ssh|all)\b", r"^crypto key generate rsa\b")),
    "vlan": ("VLAN", (r"^vlan \d+",)),
    "vlans": ("VLAN", (r"^vlan \d+",)),
    "trunk": ("trunk 802.1Q", (r"^switchport mode trunk\b", r"^encapsulation dot1q\b")),
    "stp": ("Spanning Tree", (r"^spanning-tree\b",)),
    "rstp": ("Spanning Tree", (r"^spanning-tree\b",)),
    "portfast": ("PortFast", (r"spanning-tree portfast\b",)),
    "etherchannel": ("EtherChannel", (r"^channel-group\b",)),
    "port-security": ("port-security", (r"^switchport port-security\b",)),
    "ipv6": ("IPv6", (r"^ipv6 address\b",)),
    "snmp": ("SNMP", (r"^snmp-server\b",)),
    "syslog": ("syslog", (r"^logging\b",)),
}

NUMBER_WORDS = {
    "un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10, "once": 11, "doce": 12,
    "quince": 15, "veinte": 20, "veinticinco": 25, "treinta": 30, "cuarenta": 40, "cincuenta": 50,
    "sesenta": 60, "cien": 100, "ciento": 100, "doscientos": 200,
}

ROLE_WORDS = {
    "router": "router", "routers": "router", "enrutador": "router", "enrutadores": "router",
    "switch": "switch", "switches": "switch", "switchs": "switch", "conmutador": "switch",
    "conmutadores": "switch",
    "pc": "pc", "pcs": "pc", "ordenador": "pc", "ordenadores": "pc", "equipo final": "pc",
    "equipos finales": "pc", "cliente": "pc", "clientes": "pc",
    "servidor": "server", "servidores": "server", "server": "server", "servers": "server",
}
# "switch(es) l3/capa 3/multicapa" cuenta como l3switch.
L3_SWITCH = re.compile(r"\b(?:switch(?:es|s)?\s+(?:l3|de capa 3|capa 3|multicapa)|(?:l3|multilayer)\s+switch(?:es)?)\b")

SUBNET = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3}/\d{1,2})\b")


def normalise(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in folded if not unicodedata.combining(char))


def _has(text: str, keyword: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(keyword)}(?![\w-])", text) is not None


def keyword_topics(text: str) -> list[str]:
    """Temas encontrados por siglas o sinónimos, en el orden en que aparecen en el texto."""
    text = normalise(text)
    found: list[tuple[int, str]] = []
    for keyword, topic_ids in TOPIC_KEYWORDS.items():
        match = re.search(rf"(?<![\w-]){re.escape(keyword)}(?![\w-])", text)
        if match:
            found.extend((match.start(), topic_id) for topic_id in topic_ids)
    ordered: list[str] = []
    for _, topic_id in sorted(found):
        if topic_id not in ordered:
            ordered.append(topic_id)
    return ordered


def extract(text: str) -> dict:
    """Requisitos explícitos de la petición: equipos por tipo, protocolos y redes."""
    norm = normalise(text)
    counts: dict[str, int] = {}

    number = r"(\d{1,3}|" + "|".join(sorted(NUMBER_WORDS, key=len, reverse=True)) + r")"
    for match in L3_SWITCH.finditer(norm):
        before = re.search(number + r"\s+$", norm[:match.start()])
        if before:
            value = before.group(1)
            counts["l3switch"] = int(value) if value.isdigit() else NUMBER_WORDS[value]
    without_l3 = L3_SWITCH.sub(" ", norm)
    role_alternatives = "|".join(sorted((re.escape(word) for word in ROLE_WORDS), key=len, reverse=True))
    for match in re.finditer(rf"(?<![\w.]){number}\s+({role_alternatives})(?![\w-])", without_l3):
        value, word = match.group(1), match.group(2)
        quantity = int(value) if value.isdigit() else NUMBER_WORDS[value]
        if 0 < quantity <= 500:
            role = ROLE_WORDS[word]
            counts[role] = counts.get(role, 0) + quantity

    protocols: dict[str, tuple[str, ...]] = {}
    for keyword, (label, patterns) in PROTOCOL_EVIDENCE.items():
        if _has(norm, keyword) and label not in protocols:
            protocols[label] = patterns

    subnets = []
    for raw in SUBNET.findall(text):
        try:
            subnets.append(str(ipaddress.ip_network(raw, strict=False)))
        except ValueError:
            continue

    return {"counts": counts, "protocols": protocols, "subnets": subnets}


def describe(requirements: dict) -> list[str]:
    """Requisitos en texto para recordárselos al modelo en el prompt."""
    labels = {"router": "routers", "switch": "switches", "l3switch": "switches de capa 3",
              "pc": "PCs", "server": "servidores"}
    lines = [f"Exactamente {count} {labels[role]}." for role, count in requirements["counts"].items()]
    if requirements["protocols"]:
        lines.append("Debe configurarse: " + ", ".join(requirements["protocols"]) + ".")
    for subnet in requirements["subnets"]:
        lines.append(f"Usa la red {subnet} en el direccionamiento.")
    return lines


def check(lab: Lab, requirements: dict) -> list[Issue]:
    """Errores cuando el laboratorio no cumple lo que pidió el usuario."""
    issues: list[Issue] = []
    where = "petición del usuario"

    for role, wanted in requirements["counts"].items():
        have = sum(1 for device in lab.devices if device.role == role)
        if have != wanted:
            issues.append(Issue(
                level="error", where=where,
                message=f"El usuario pidió {wanted} equipos de tipo {role} y el laboratorio tiene {have}.",
            ))

    lines = [
        line.strip().lower()
        for config in lab.solution_configs
        for line in config.config.splitlines()
        if line.strip()
    ]
    for label, patterns in requirements["protocols"].items():
        if not any(re.search(pattern, line) for pattern in patterns for line in lines):
            issues.append(Issue(
                level="error", where=where,
                message=f"El usuario pidió {label} pero no aparece en solution_configs.",
            ))

    if requirements["subnets"]:
        used = []
        for address in lab.addressing:
            if address.ipv4:
                try:
                    used.append(ipaddress.ip_interface(address.ipv4.strip()).ip)
                except ValueError:
                    continue
        for subnet in requirements["subnets"]:
            network = ipaddress.ip_network(subnet)
            if network.version == 4 and not any(ip in network for ip in used):
                issues.append(Issue(
                    level="error", where=where,
                    message=f"El usuario pidió usar la red {subnet} y ninguna dirección está dentro de ella.",
                ))
    return issues
