"""Genera el archivo .pkt de un laboratorio sin abrir Packet Tracer.

Parte de un .pkt de plantilla guardado una vez desde Packet Tracer con un
equipo de cada modelo. Para cada equipo del laboratorio copia el del mismo
modelo, le da nombre, MAC, posición, IP y configuración propios, y crea los
cables. El resultado se cifra con pktcodec y se escribe en disco.
"""

import copy
import ipaddress
import random
import re
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from naming import env

from . import interfaces, layout, pktcodec
from .models import Device, Lab
from .validator import clean_config

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PT_DIR = PROJECT_ROOT / "projects" / "packet-tracer"


def default_template() -> Path:
    """plantilla.pkt; mientras no exista, el primer .pkt de prueba guardado por Packet Tracer."""
    configured = env("PKT_TEMPLATE")
    if configured:
        return Path(configured)
    preferred = PT_DIR / "plantilla.pkt"
    if preferred.is_file():
        return preferred
    smoke = sorted([*PT_DIR.glob("nodo-smoke-*.pkt"), *PT_DIR.glob("adria-smoke-*.pkt")])
    return smoke[0] if smoke else preferred

# Modelos aceptados por rol, en orden de preferencia, tal como los nombra Packet Tracer.
ROLE_MODELS = {
    "router": ("ISR4331", "2911", "1941", "4321"),
    "switch": ("2960-24TT", "2960"),
    "l3switch": ("3650-24PS", "3560-24PS"),
    "pc": ("PC-PT",),
    "server": ("Server-PT",),
}
INFRASTRUCTURE = {"router", "switch", "l3switch"}

# Un equipo de cada modelo: es lo que el puente guarda en plantilla.pkt para que,
# a partir de ahí, Nodo cree cualquier laboratorio sin abrir Packet Tracer.
TEMPLATE_DEVICES = [
    Device(name="T-ISR4331", role="router", model="ISR4331"),
    Device(name="T-2911", role="router", model="2911"),
    Device(name="T-2960", role="switch", model="2960-24TT"),
    Device(name="T-3650", role="l3switch", model="3650-24PS"),
    Device(name="T-PC", role="pc", model="PC-PT"),
    Device(name="T-SERVER", role="server", model="Server-PT"),
]


class PktError(RuntimeError):
    pass


def template_path() -> Path:
    return PT_DIR / "plantilla.pkt"


def missing_models(lab: Lab, path: Path | None = None) -> list[str]:
    """Modelos que el laboratorio necesita y la plantilla no tiene (vacío = se puede crear directo)."""
    try:
        template = _Template(path or default_template())
    except PktError:
        return sorted({f"{d.role}:{d.model or 'por defecto'}" for d in lab.devices})
    missing = set()
    for device in lab.devices:
        try:
            template.prototype(device.role, device.model)
        except PktError:
            missing.add(f"{device.role}:{device.model or 'por defecto'}")
    return sorted(missing)


def _model_key(model: str) -> str:
    return re.sub(r"[^a-z0-9]", "", model.lower().removeprefix("isr"))


class _Template:
    def __init__(self, path: Path):
        if not path.is_file():
            raise PktError(
                f"Falta la plantilla {path}. Créala una vez en Packet Tracer con un equipo de cada modelo."
            )
        self.root = ET.fromstring(pktcodec.decode(path.read_bytes()))
        network = self.root.find("NETWORK")
        self.devices_el = network.find("DEVICES")
        self.links_el = network.find("LINKS")
        self.nodes_by_uuid = {
            node.findtext("UUID_STR"): (node, parent)
            for parent in self.root.iter("CHILDREN")
            for node in parent.findall("NODE")
        }
        self.prototypes: dict[str, tuple[ET.Element, ET.Element | None]] = {}
        for device in list(self.devices_el):
            model = device.find("ENGINE/TYPE").get("model", "")
            if model == "Power Distribution Device":
                continue
            own_uuid = device.findtext("WORKSPACE/PHYSICAL", "").split(",")[-1]
            node = self.nodes_by_uuid.get(own_uuid)
            if node is not None:
                node[1].remove(node[0])
            self.prototypes.setdefault(_model_key(model), (device, node))
            self.devices_el.remove(device)
        for link in list(self.links_el):
            self.links_el.remove(link)

    def prototype(self, role: str, requested: str):
        if requested and role in INFRASTRUCTURE:
            # Otro modelo tendría otros nombres de interfaz: no se sustituye.
            candidates = [requested]
        else:
            candidates = [*([requested] if requested else []), *ROLE_MODELS[role]]
        for model in candidates:
            found = self.prototypes.get(_model_key(model))
            if found:
                return found
        available = ", ".join(sorted(self.prototypes)) or "ninguno"
        raise PktError(
            f"La plantilla no tiene un equipo para {role} ({requested or 'sin modelo'}). "
            f"Modelos en la plantilla: {available}."
        )


def _random_mac() -> str:
    raw = "%012X" % random.getrandbits(48)
    raw = "00" + raw[2:]
    return f"{raw[0:4]}.{raw[4:8]}.{raw[8:12]}"


def _link_local(mac: str) -> str:
    raw = bytearray.fromhex(mac.replace(".", ""))
    raw[0] ^= 0x02
    eui = raw[:3] + b"\xff\xfe" + raw[3:]
    groups = [f"{(eui[i] << 8) | eui[i + 1]:X}" for i in range(0, 8, 2)]
    return "FE80::" + ":".join(groups)


def _set(parent: ET.Element, tag: str, value: str) -> None:
    element = parent.find(tag)
    if element is None:
        element = ET.SubElement(parent, tag)
    element.text = value


def _config_lines(hostname: str, config: str) -> list[str]:
    lines = [line for line in clean_config(config) if line.strip()]
    if not any(re.match(r"^hostname\s", line, re.I) for line in lines):
        lines.insert(0, f"hostname {hostname}")
    return ["!", *lines, "!", "end"]


def _write_config(engine: ET.Element, hostname: str, config: str) -> None:
    lines = _config_lines(hostname, config)
    for tag in ("RUNNINGCONFIG", "STARTUPCONFIG"):
        element = engine.find(tag)
        if element is None:
            continue
        original = [line.text or "" for line in element.findall("LINE")]
        element.clear()
        # Se conserva la cabecera del modelo (version, license...) y se añade la del laboratorio.
        header = [line for line in original if not re.match(r"^(hostname|end)\b", line.strip())] if tag == "RUNNINGCONFIG" else []
        for text in [*header, *lines]:
            ET.SubElement(element, "LINE").text = text


def _host_port(engine: ET.Element) -> ET.Element | None:
    for port in engine.iter("PORT"):
        if port.find("IP") is not None and (port.findtext("TYPE") or "").startswith("eCopper"):
            return port
    return None


def _configure_host(engine: ET.Element, lab: Lab, name: str) -> None:
    entry = next((a for a in lab.addressing if a.device == name and a.ipv4), None)
    if entry is None:
        return
    port = _host_port(engine)
    if port is None:
        return
    interface = ipaddress.ip_interface(entry.ipv4.strip())
    _set(port, "IP", str(interface.ip))
    _set(port, "SUBNET", str(interface.netmask))
    if entry.gateway:
        _set(engine, "GATEWAY", entry.gateway.strip())
        _set(port, "PORT_GATEWAY", entry.gateway.strip())


def _cable(role_a: str, role_b: str) -> str:
    same = {"router", "pc", "server"}
    switches = {"switch", "l3switch"}
    if (role_a in switches) == (role_b in switches) or (role_a in same and role_b in same):
        return "eCrossOver"
    return "eStraightThrough"


def _port_name(role: str, name: str) -> str:
    if role in INFRASTRUCTURE:
        return interfaces.normalize(name) or name
    return "FastEthernet0" if re.match(r"^(fa|fastethernet)?0$|^eth|^nic", name.strip(), re.I) else name


def build_pkt(lab: Lab, template_path: Path | None = None) -> bytes:
    if lab.platform != "packet_tracer":
        raise PktError("Solo se generan .pkt para laboratorios de Packet Tracer.")
    template = _Template(template_path or default_template())
    roles = {device.name: device.role for device in lab.devices}
    initial = {config.device: config.config for config in lab.initial_configs}
    refs: dict[str, str] = {}
    coords = layout.positions(lab)

    for index, spec in enumerate(lab.devices):
        proto_device, proto_node = template.prototype(spec.role, spec.model)
        device = copy.deepcopy(proto_device)
        engine = device.find("ENGINE")
        engine.find("NAME").text = spec.name
        _set(engine, "SYS_NAME", spec.name)
        ref = f"save-ref-id:{random.getrandbits(63)}"
        engine.find("SAVE_REF_ID").text = ref
        refs[spec.name] = ref
        for port in engine.iter("PORT"):
            if port.find("MACADDRESS") is not None:
                mac = _random_mac()
                _set(port, "MACADDRESS", mac)
                _set(port, "BIA", mac)
                if port.find("IPV6_DEFAULT_LINK_LOCAL") is not None:
                    _set(port, "IPV6_DEFAULT_LINK_LOCAL", _link_local(mac))
                if port.findtext("IPV6_LINK_LOCAL"):
                    _set(port, "IPV6_LINK_LOCAL", _link_local(mac))
        if engine.find("BUILD_IN_ADDR") is not None:
            _set(engine, "BUILD_IN_ADDR", _random_mac())

        if spec.role in INFRASTRUCTURE:
            _write_config(engine, spec.name, initial.get(spec.name, ""))
        else:
            _configure_host(engine, lab, spec.name)

        logical = device.find("WORKSPACE/LOGICAL")
        x, y = coords.get(spec.name, (150 + (index % 4) * 220, 150 + (index // 4) * 200))
        _set(logical, "X", str(x))
        _set(logical, "Y", str(y))
        _set(logical, "MEM_ADDR", str(random.getrandbits(40)))
        _set(logical, "DEV_ADDR", str(random.getrandbits(40)))

        if proto_node is not None:
            node, parent = copy.deepcopy(proto_node[0]), proto_node[1]
            new_uuid = "{" + str(uuid.uuid4()) + "}"
            node.find("UUID_STR").text = new_uuid
            node.find("NAME").text = spec.name
            parent.append(node)
            physical = device.find("WORKSPACE/PHYSICAL")
            physical.text = ",".join([*physical.text.split(",")[:-1], new_uuid])
        template.devices_el.append(device)

    for link in lab.links:
        element = ET.SubElement(template.links_el, "LINK")
        ET.SubElement(element, "TYPE").text = "eCopper"
        cable = ET.SubElement(element, "CABLE")
        ET.SubElement(cable, "LENGTH").text = "45.2756"
        ET.SubElement(cable, "FUNCTIONAL").text = "true"
        ET.SubElement(cable, "FROM").text = refs[link.a]
        ET.SubElement(cable, "PORT").text = _port_name(roles[link.a], link.a_if)
        ET.SubElement(cable, "TO").text = refs[link.b]
        ET.SubElement(cable, "PORT").text = _port_name(roles[link.b], link.b_if)
        for tag in ("FROM_DEVICE_MEM_ADDR", "TO_DEVICE_MEM_ADDR", "FROM_PORT_MEM_ADDR", "TO_PORT_MEM_ADDR"):
            ET.SubElement(cable, tag).text = str(random.getrandbits(40))
        ET.SubElement(cable, "GEO_VIEW_COLOR").text = "#6ba72e"
        ET.SubElement(cable, "IS_MANAGED_IN_RACK_VIEW").text = "false"
        ET.SubElement(cable, "TYPE").text = _cable(roles[link.a], roles[link.b])

    xml = ET.tostring(template.root, encoding="utf-8")
    return pktcodec.encode(xml)


def write_pkt(lab: Lab, output_path: Path, template_path: Path | None = None) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(build_pkt(lab, template_path))
    return output_path
