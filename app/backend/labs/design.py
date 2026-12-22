"""Diseño por intención: la IA describe QUÉ red quiere y el código la construye.

Un modelo local de 9B no puede escribir sin errores 50 equipos con sus IPs,
puertos y configuraciones. Aquí la IA solo rellena una intención corta
(sedes, departamentos, usuarios y servicios) y este módulo genera de forma
determinista la topología jerárquica, el plan VLSM, las configuraciones IOS
completas, las tareas, las comprobaciones y, en modo troubleshooting, las
averías. Así el tamaño no le cuesta al modelo: 3 equipos o 150 salen igual
de correctos.
"""

from __future__ import annotations

import ipaddress
import math
import random
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from naming import env

from .models import Check, Device, DeviceConfig, Fault, Lab, Link, Address, Task, Vlan

MAX_SITES = 8
MAX_ACCESS_SWITCHES = 20
MAX_PCS_TOTAL = 240

# --------------------------------------------------------------------------- intención


class DepartmentIntent(BaseModel):
    name: str = Field(description="Nombre del departamento, p. ej. Ventas")
    users: int = Field(default=20, ge=1, le=4000, description="Usuarios reales: dimensiona la subred (VLSM)")
    pcs: int | None = Field(default=None, ge=0, le=48, description="PCs que se dibujan en Packet Tracer (representativos)")
    isolated: bool = Field(default=False, description="Solo puede salir a Internet (p. ej. invitados)")


class SiteIntent(BaseModel):
    name: str = Field(description="Nombre de la sede, p. ej. Madrid")
    departments: list[DepartmentIntent] = Field(min_length=1, max_length=12)
    servers: int = Field(default=0, ge=0, le=8)
    access_switches: int | None = Field(default=None, ge=1, le=MAX_ACCESS_SWITCHES)


class Intent(BaseModel):
    title: str
    scenario: str
    sites: list[SiteIntent] = Field(min_length=1, max_length=MAX_SITES)
    base_network: str = Field(default="10.0.0.0/8", description="Bloque privado del que sale todo el direccionamiento")
    core: Literal["l3switch", "router_on_a_stick"] = "l3switch"
    redundancy: bool = Field(default=False, description="Segundo core, HSRP y EtherChannel LACP entre cores")
    routing: Literal["ospf", "static"] = "ospf"
    internet: bool = True
    dhcp: bool = True
    ssh: bool = True
    stp: bool = True
    port_security: bool = False
    pcs_per_department: int = Field(default=2, ge=1, le=24)
    company: str = Field(default="norvalia", description="Nombre corto para el dominio, sin espacios")

    @field_validator("company")
    @classmethod
    def _company_as_dns_label(cls, value: str) -> str:
        """El modelo puede devolver «Nóvalia S.L.»; IOS solo acepta ASCII en
        `ip domain-name`, así que se deja una etiqueta DNS válida: «novalia-sl»."""
        label = re.sub(r"[^a-z0-9-]+", "-", _ascii(value).lower()).strip("-")
        return label[:30].strip("-") or "empresa"


class DesignError(ValueError):
    """La intención no se puede construir (p. ej. el bloque de red es pequeño)."""


# --------------------------------------------------------------------------- utilidades


def _ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text)
    return "".join(c for c in folded if not unicodedata.combining(c))


def _code(text: str, length: int, taken: set[str]) -> str:
    base = re.sub(r"[^A-Z0-9]", "", _ascii(text).upper())[:length] or "X"
    code, n = base, 2
    while code in taken:
        code = f"{base[: length - 1]}{n}"
        n += 1
    taken.add(code)
    return code


def _vlan_name(text: str) -> str:
    return (re.sub(r"[^A-Z0-9_]", "_", _ascii(text).upper()).strip("_") or "VLAN")[:32]


def _wild(net: ipaddress.IPv4Network) -> str:
    return str(net.hostmask)


def _prefix_for(hosts: int) -> int:
    return max(8, min(30, 32 - math.ceil(math.log2(hosts + 2))))


class _Allocator:
    """Reparte subredes alineadas de un bloque, de mayor a menor (VLSM)."""

    def __init__(self, block: ipaddress.IPv4Network):
        self.block = block
        self.free = [block]

    def take(self, prefix: int, what: str) -> ipaddress.IPv4Network:
        for index, candidate in enumerate(self.free):
            if candidate.prefixlen <= prefix:
                self.free.pop(index)
                pieces = list(candidate.subnets(new_prefix=prefix))
                chosen, rest = pieces[0], pieces[1:]
                # Lo que sobra vuelve a la lista como bloques lo más grandes posible.
                leftovers = list(ipaddress.collapse_addresses(rest))
                self.free[index:index] = leftovers
                self.free.sort(key=lambda n: (int(n.network_address)))
                return chosen
        raise DesignError(f"El bloque {self.block} no tiene sitio para {what} (/{prefix}). Usa un bloque más grande.")


# --------------------------------------------------------------------------- modelo interno


@dataclass
class _Segment:
    vlan: int
    name: str
    users: int
    network: ipaddress.IPv4Network | None = None
    isolated: bool = False
    pcs: int = 0
    kind: str = "users"  # users | servers | mgmt

    @property
    def gateway(self) -> str:
        return str(self.network.network_address + 1)


@dataclass
class _Site:
    index: int
    name: str
    code: str
    intent: SiteIntent
    segments: list[_Segment] = field(default_factory=list)
    block: ipaddress.IPv4Network | None = None
    router: str = ""
    cores: list[str] = field(default_factory=list)
    dist: str = ""
    access: list[str] = field(default_factory=list)
    p2p: list[ipaddress.IPv4Network] = field(default_factory=list)
    wan_ip: str = ""


@dataclass
class _Build:
    intent: Intent
    devices: list[Device] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    addressing: list[Address] = field(default_factory=list)
    configs: dict[str, list[str]] = field(default_factory=dict)
    tasks: list[Task] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    topics: list[str] = field(default_factory=list)
    used_ports: dict[str, set[str]] = field(default_factory=dict)

    def device(self, name: str, role: str, model: str) -> str:
        self.devices.append(Device(name=name, role=role, model=model))
        self.configs.setdefault(name, []) if role in {"router", "switch", "l3switch"} else None
        self.used_ports[name] = set()
        return name

    def link(self, a: str, a_if: str, b: str, b_if: str) -> None:
        for dev, port in ((a, a_if), (b, b_if)):
            if port in self.used_ports[dev]:
                raise DesignError(f"Puerto {dev} {port} usado dos veces (error interno del diseñador).")
            self.used_ports[dev].add(port)
        self.links.append(Link(a=a, a_if=a_if, b=b, b_if=b_if))

    def addr(self, device: str, interface: str, ip: str, net: ipaddress.IPv4Network, gateway: str | None = None,
             vlan: int | None = None) -> None:
        self.addressing.append(Address(device=device, interface=interface, ipv4=f"{ip}/{net.prefixlen}",
                                       gateway=gateway, vlan=vlan))

    def cfg(self, device: str, *lines: str) -> None:
        self.configs[device].extend(lines)

    def topic(self, *ids: str) -> None:
        for topic_id in ids:
            if topic_id not in self.topics:
                self.topics.append(topic_id)

    def task(self, topic_id: str, title: str, detail: str) -> str:
        task_id = f"T{len(self.tasks) + 1}"
        self.tasks.append(Task(id=task_id, title=title, detail=detail, topic_id=topic_id))
        self.topic(topic_id)
        return task_id

    def check(self, task_id: str, device: str, command: str, expect: list[str], absent: list[str] | None = None,
              description: str = "") -> None:
        self.checks.append(Check(id=f"C{len(self.checks) + 1}", task_id=task_id, device=device, command=command,
                                 expect=expect, expect_absent=absent or [], description=description))


ROUTER_MODEL, SWITCH_MODEL, L3_MODEL = "2911", "2960-24TT", "3650-24PS"
CORE_UPLINK = "GigabitEthernet1/0/24"
CORE_PEER_PORTS = ("GigabitEthernet1/0/22", "GigabitEthernet1/0/23")
# Contraseña de PRÁCTICA que llevan los laboratorios generados (enable secret y usuario admin).
# Es pública a propósito, como el «cisco»/«class» de los apuntes: nunca la uses en un equipo real.
# Se puede cambiar con la variable de entorno NODO_LAB_PASSWORD.
PASSWORD = env("LAB_PASSWORD", "Cisco123!")


# --------------------------------------------------------------------------- planificación


def _plan_sites(intent: Intent) -> list[_Site]:
    if intent.core == "router_on_a_stick" and intent.redundancy:
        raise DesignError("La redundancia (HSRP + dos cores) requiere core de capa 3 (core='l3switch').")
    try:
        base = ipaddress.ip_network(intent.base_network, strict=False)
    except ValueError as error:
        raise DesignError(f"base_network '{intent.base_network}' no es una red IPv4 válida.") from error
    if base.version != 4 or not base.is_private:
        raise DesignError("base_network debe ser un bloque IPv4 privado (10/8, 172.16/12 o 192.168/16).")

    taken: set[str] = set()
    sites: list[_Site] = []
    for index, site_intent in enumerate(intent.sites, start=1):
        site = _Site(index=index, name=site_intent.name, code=_code(site_intent.name, 3, taken), intent=site_intent)
        vlan_ids = iter([10 * i for i in range(1, 9)] + [100 + 10 * i for i in range(1, 20)])
        for dept in site_intent.departments:
            pcs = dept.pcs if dept.pcs is not None else min(intent.pcs_per_department, dept.users)
            site.segments.append(_Segment(vlan=next(vlan_ids), name=_vlan_name(dept.name), users=max(dept.users, pcs),
                                          isolated=dept.isolated, pcs=pcs))
        names = [seg.name for seg in site.segments]
        for seg in site.segments:
            if names.count(seg.name) > 1:
                seg.name = f"{seg.name[:28]}_{seg.vlan}"
        if site_intent.servers:
            site.segments.append(_Segment(vlan=90, name="SERVIDORES", users=max(6, site_intent.servers + 2),
                                          kind="servers", pcs=site_intent.servers))
        sites.append(site)

    total_pcs = sum(seg.pcs for site in sites for seg in site.segments if seg.kind == "users")
    if total_pcs > MAX_PCS_TOTAL:
        raise DesignError(f"Demasiados PCs dibujados ({total_pcs}); el máximo es {MAX_PCS_TOTAL}. "
                          "Baja pcs_per_department: los usuarios reales se siguen usando para dimensionar las subredes.")

    for site in sites:
        endpoints = sum(seg.pcs for seg in site.segments)
        users = sum(seg.users for seg in site.segments if seg.kind == "users")
        # Por defecto un switch de 24 puertos por cada 24 usuarios, con un tope de 8 por sede para que
        # el .pkt siga siendo manejable; access_switches permite pedir hasta 20.
        wanted = site.intent.access_switches or max(min(math.ceil(users / 24), 8), math.ceil(endpoints / 20), 1)
        site.access = [f"SW{n}-{site.code}" for n in range(1, min(wanted, MAX_ACCESS_SWITCHES) + 1)]
        site.segments.append(_Segment(vlan=99, name="GESTION", users=len(site.access) + 4, kind="mgmt"))

    extra = 3 if intent.redundancy else 1
    reserve = {"users": 10, "servers": 4, "mgmt": 2}
    sizes = []
    for site in sites:
        needed = sum(2 ** (32 - _prefix_for(seg.users + extra + reserve[seg.kind])) for seg in site.segments)
        sizes.append((site, max(_prefix_for(needed - 2), 8)))

    allocator = _Allocator(base)
    for site, prefix in sorted(sizes, key=lambda item: item[1]):
        site.block = allocator.take(prefix, f"la sede {site.name}")
    infra = allocator.take(24 if len(sites) > 1 or intent.internet else 28, "los enlaces WAN y punto a punto")
    p2p_pool = _Allocator(infra)
    transit = p2p_pool.take(27, "el tránsito WAN") if (len(sites) > 1 or intent.internet) else None
    for site in sites:
        site_alloc = _Allocator(site.block)
        for seg in sorted(site.segments, key=lambda s: -(s.users + extra + reserve[s.kind])):
            seg.network = site_alloc.take(_prefix_for(seg.users + extra + reserve[seg.kind]), f"la VLAN {seg.vlan} de {site.name}")
        if intent.core == "l3switch":
            site.p2p = [p2p_pool.take(30, "un enlace punto a punto") for _ in range(2 if intent.redundancy else 1)]
    return sites, transit


# --------------------------------------------------------------------------- construcción


def _base_config(b: _Build, name: str, intent: Intent) -> None:
    b.cfg(name, f"hostname {name}", "no ip domain-lookup", f"enable secret {PASSWORD}",
          "service password-encryption", "banner motd #Acceso solo para personal autorizado#")
    if intent.ssh:
        b.cfg(name, f"ip domain-name {intent.company}.local", f"username admin privilege 15 secret {PASSWORD}",
              "crypto key generate rsa general-keys modulus 2048", "ip ssh version 2",
              "line vty 0 15", " login local", " transport input ssh", "exit")
    b.cfg(name, "line console 0", " logging synchronous", " exec-timeout 15 0", "exit")


def _build_site(b: _Build, site: _Site, intent: Intent, transit, sites_total: int) -> None:
    code = site.code
    site.router = b.device(f"R-{code}", "router", ROUTER_MODEL)
    _base_config(b, site.router, intent)
    users = [s for s in site.segments if s.kind != "mgmt"]
    mgmt = next(s for s in site.segments if s.kind == "mgmt")
    all_vlans = [s.vlan for s in site.segments]

    # ----- switches de acceso
    for sw in site.access:
        b.device(sw, "switch", SWITCH_MODEL)
        _base_config(b, sw, intent)
        if intent.stp:
            b.cfg(sw, "spanning-tree mode rapid-pvst")
        for seg in site.segments:
            b.cfg(sw, f"vlan {seg.vlan}", f" name {seg.name}", "exit")

    # ----- core
    if intent.core == "l3switch":
        site.cores = [b.device(f"CORE{n}-{code}", "l3switch", L3_MODEL) for n in (1, 2)[: 2 if intent.redundancy else 1]]
        for c_index, core in enumerate(site.cores):
            _base_config(b, core, intent)
            b.cfg(core, "ip routing")
            if intent.stp:
                b.cfg(core, "spanning-tree mode rapid-pvst",
                      f"spanning-tree vlan {','.join(map(str, all_vlans))} root {'primary' if c_index == 0 else 'secondary'}")
            for seg in site.segments:
                b.cfg(core, f"vlan {seg.vlan}", f" name {seg.name}", "exit")
            # enlace con el router
            net = site.p2p[c_index]
            r_port = f"GigabitEthernet0/{c_index}"
            b.link(site.router, r_port, core, CORE_UPLINK)
            r_ip, c_ip = str(net.network_address + 1), str(net.network_address + 2)
            b.addr(site.router, r_port, r_ip, net)
            b.addr(core, CORE_UPLINK, c_ip, net)
            b.cfg(site.router, f"interface {r_port}", f" description Enlace a {core}",
                  f" ip address {r_ip} {net.netmask}", " no shutdown", "exit")
            b.cfg(core, f"interface {CORE_UPLINK}", f" description Enlace a {site.router}", " no switchport",
                  f" ip address {c_ip} {net.netmask}", " no shutdown", "exit")
        if intent.redundancy:
            c1, c2 = site.cores
            for port in CORE_PEER_PORTS:
                b.link(c1, port, c2, port)
            for core in site.cores:
                b.cfg(core, f"interface range {CORE_PEER_PORTS[0]} - 23", " switchport trunk encapsulation dot1q",
                      " switchport mode trunk", " channel-group 1 mode active", "exit",
                      "interface Port-channel1", " description EtherChannel entre cores",
                      " switchport trunk encapsulation dot1q", " switchport mode trunk", "exit")
        # SVI, HSRP y relay DHCP
        for c_index, core in enumerate(site.cores):
            for seg in site.segments:
                net = seg.network
                ip = str(net.network_address + (1 if not intent.redundancy else 2 + c_index))
                b.addr(core, f"Vlan{seg.vlan}", ip, net, vlan=seg.vlan)
                lines = [f"interface Vlan{seg.vlan}", f" description {seg.name}", f" ip address {ip} {net.netmask}"]
                if intent.redundancy:
                    lines += [f" standby {seg.vlan} ip {seg.gateway}", f" standby {seg.vlan} priority {110 if c_index == 0 else 100}",
                              f" standby {seg.vlan} preempt"]
                if intent.dhcp and seg.kind == "users":
                    lines.append(f" ip helper-address {site.p2p[0].network_address + 1}")
                if seg.isolated:
                    lines.append(f" ip access-group AISLAR-{seg.name} in")
                lines += [" no shutdown", "exit"]
                b.cfg(core, *lines)
        # acceso -> cores
        for s_index, sw in enumerate(site.access, start=1):
            for c_index, core in enumerate(site.cores):
                sw_port = f"GigabitEthernet0/{c_index + 1}"
                core_port = f"GigabitEthernet1/0/{s_index}"
                b.link(sw, sw_port, core, core_port)
                b.cfg(sw, f"interface {sw_port}", f" description Uplink a {core}", " switchport mode trunk",
                      " switchport nonegotiate", "exit")
                b.cfg(core, f"interface {core_port}", f" description Downlink a {sw}", " switchport trunk encapsulation dot1q",
                      " switchport mode trunk", " switchport nonegotiate", "exit")
    else:
        # router-on-a-stick: R Gi0/0 -> distribución (o el único switch de acceso)
        if len(site.access) > 1:
            site.dist = b.device(f"DSW-{code}", "switch", SWITCH_MODEL)
            _base_config(b, site.dist, intent)
            if intent.stp:
                b.cfg(site.dist, "spanning-tree mode rapid-pvst",
                      f"spanning-tree vlan {','.join(map(str, all_vlans))} root primary")
            for seg in site.segments:
                b.cfg(site.dist, f"vlan {seg.vlan}", f" name {seg.name}", "exit")
            b.link(site.router, "GigabitEthernet0/0", site.dist, "GigabitEthernet0/1")
            b.cfg(site.dist, "interface GigabitEthernet0/1", f" description Trunk a {site.router}", " switchport mode trunk", "exit")
            for s_index, sw in enumerate(site.access, start=1):
                b.link(sw, "GigabitEthernet0/1", site.dist, f"FastEthernet0/{s_index}")
                b.cfg(sw, "interface GigabitEthernet0/1", f" description Uplink a {site.dist}", " switchport mode trunk", "exit")
                b.cfg(site.dist, f"interface FastEthernet0/{s_index}", f" description Downlink a {sw}", " switchport mode trunk", "exit")
        else:
            b.link(site.router, "GigabitEthernet0/0", site.access[0], "GigabitEthernet0/1")
            b.cfg(site.access[0], "interface GigabitEthernet0/1", f" description Trunk a {site.router}", " switchport mode trunk", "exit")
        b.cfg(site.router, "interface GigabitEthernet0/0", " description Trunk router-on-a-stick", " no shutdown", "exit")
        for seg in site.segments:
            sub = f"GigabitEthernet0/0.{seg.vlan}"
            b.addr(site.router, sub, seg.gateway, seg.network, vlan=seg.vlan)
            lines = [f"interface {sub}", f" description {seg.name}", f" encapsulation dot1Q {seg.vlan}",
                     f" ip address {seg.gateway} {seg.network.netmask}"]
            if seg.isolated:
                lines.append(f" ip access-group AISLAR-{seg.name} in")
            b.cfg(site.router, *lines, "exit")

    # ----- ACL de aislamiento (invitados)
    acl_device = site.cores if intent.core == "l3switch" else [site.router]
    base_net = ipaddress.ip_network(intent.base_network, strict=False)
    for seg in [s for s in users if s.isolated]:
        for dev in acl_device:
            b.cfg(dev, f"ip access-list extended AISLAR-{seg.name}",
                  " remark Solo salida a Internet: sin acceso a las redes internas",
                  " permit udp any any eq bootps",
                  f" deny ip {seg.network.network_address} {_wild(seg.network)} {base_net.network_address} {_wild(base_net)}",
                  " permit ip any any", "exit")

    # ----- puertos de acceso, PCs y servidores
    port_cursor = {sw: 1 for sw in site.access}
    sw_cycle = 0
    for seg in users:
        for n in range(1, seg.pcs + 1):
            sw = site.access[sw_cycle % len(site.access)]
            sw_cycle += 1
            port_no = port_cursor[sw]
            if port_no > 24:
                raise DesignError(f"{sw} se queda sin puertos: sube access_switches en la sede {site.name}.")
            port_cursor[sw] += 1
            port = f"FastEthernet0/{port_no}"
            is_server = seg.kind == "servers"
            host = b.device(f"SRV{n}-{code}" if is_server else f"PC-{code}-{seg.vlan}-{n}",
                            "server" if is_server else "pc", "Server-PT" if is_server else "PC-PT")
            b.link(host, "FastEthernet0", sw, port)
            host_ip = str(seg.network.network_address + 10 + n)
            b.addr(host, "FastEthernet0", host_ip, seg.network, gateway=seg.gateway, vlan=seg.vlan)
            lines = [f"interface {port}", f" description {host}", " switchport mode access",
                     f" switchport access vlan {seg.vlan}"]
            if intent.stp:
                lines += [" spanning-tree portfast", " spanning-tree bpduguard enable"]
            if intent.port_security and not is_server:
                lines += [" switchport port-security", " switchport port-security maximum 2",
                          " switchport port-security violation restrict", " switchport port-security mac-address sticky"]
            b.cfg(sw, *lines, "exit")
    for sw in site.access:
        first_free = port_cursor[sw]
        if first_free <= 24:
            b.cfg(sw, f"interface range FastEthernet0/{first_free} - 24", " description Sin uso",
                  " switchport mode access", " shutdown", "exit")

    # ----- gestión de los switches
    mgmt_offset = 4 if intent.redundancy else 2
    l2_switches = site.access + ([site.dist] if site.dist else [])
    for k, sw in enumerate(l2_switches):
        ip = str(mgmt.network.network_address + mgmt_offset + k)
        b.addr(sw, "Vlan99", ip, mgmt.network, vlan=99)
        b.cfg(sw, "interface Vlan99", " description Gestion", f" ip address {ip} {mgmt.network.netmask}", " no shutdown",
              "exit", f"ip default-gateway {mgmt.gateway}")

    # ----- DHCP en el router de la sede
    if intent.dhcp:
        for seg in [s for s in users if s.kind == "users"]:
            net = seg.network
            last_static = net.network_address + 10 + seg.pcs
            b.cfg(site.router, f"ip dhcp excluded-address {net.network_address + 1} {last_static}")
        for seg in [s for s in users if s.kind == "users"]:
            servers = next((s for s in site.segments if s.kind == "servers"), None)
            lines = [f"ip dhcp pool {seg.name}", f" network {seg.network.network_address} {seg.network.netmask}",
                     f" default-router {seg.gateway}"]
            # Los invitados no pueden llegar al servidor interno (ACL): usan un DNS de Internet.
            internal_dns = servers and not seg.isolated
            lines.append(f" dns-server {servers.network.network_address + 11 if internal_dns else '8.8.8.8'}")
            lines.append(f" domain-name {intent.company}.local")
            b.cfg(site.router, *lines, "exit")


def _build_wan(b: _Build, sites: list[_Site], intent: Intent, transit) -> str | None:
    """Tránsito WAN (metro Ethernet simulado con un switch), router de Internet e ISP."""
    if transit is None:
        return None
    wan_sw = b.device("SW-WAN", "switch", SWITCH_MODEL)
    _base_config(b, wan_sw, intent)
    b.cfg(wan_sw, "interface range FastEthernet0/1 - 24", " switchport mode access", " switchport access vlan 1", "exit")
    for k, site in enumerate(sites, start=1):
        site.wan_ip = str(transit.network_address + k)
        port = "GigabitEthernet0/2"
        b.link(site.router, port, wan_sw, f"FastEthernet0/{k}")
        b.addr(site.router, port, site.wan_ip, transit)
        b.cfg(site.router, f"interface {port}", " description WAN corporativa", f" ip address {site.wan_ip} {transit.netmask}",
              " no shutdown", "exit")
    edge = None
    if intent.internet:
        edge = b.device("R-EDGE", "router", ROUTER_MODEL)
        isp = b.device("ISP", "router", ROUTER_MODEL)
        _base_config(b, edge, intent)
        b.cfg(isp, "hostname ISP", "no ip domain-lookup")
        edge_ip = str(transit.broadcast_address - 1)
        b.link(edge, "GigabitEthernet0/1", wan_sw, f"FastEthernet0/{len(sites) + 1}")
        b.addr(edge, "GigabitEthernet0/1", edge_ip, transit)
        public = ipaddress.ip_network("203.0.113.0/30")
        b.link(edge, "GigabitEthernet0/0", isp, "GigabitEthernet0/0")
        b.addr(edge, "GigabitEthernet0/0", "203.0.113.2", public)
        b.addr(isp, "GigabitEthernet0/0", "203.0.113.1", public)
        b.addr(isp, "Loopback0", "8.8.8.8", ipaddress.ip_network("8.8.8.8/32"))
        base = ipaddress.ip_network(intent.base_network, strict=False)
        b.cfg(edge, "interface GigabitEthernet0/1", " description WAN corporativa", f" ip address {edge_ip} {transit.netmask}",
              " ip nat inside", " no shutdown", "exit",
              "interface GigabitEthernet0/0", " description Salida a Internet (ISP)", " ip address 203.0.113.2 255.255.255.252",
              " ip nat outside", " no shutdown", "exit",
              f"access-list 1 permit {base.network_address} {_wild(base)}",
              "ip nat inside source list 1 interface GigabitEthernet0/0 overload",
              "ip route 0.0.0.0 0.0.0.0 203.0.113.1")
        b.cfg(isp, "interface GigabitEthernet0/0", " ip address 203.0.113.1 255.255.255.252", " no shutdown", "exit",
              "interface Loopback0", " description Internet de prueba", " ip address 8.8.8.8 255.255.255.255", "exit")
    return edge


def _routing(b: _Build, sites: list[_Site], intent: Intent, transit, edge: str | None) -> None:
    for site in sites:
        site_net = site.block
        if intent.routing == "ospf":
            rid = f"1.1.{site.index}.1"
            lines = ["router ospf 1", f" router-id {rid}", f" network {site_net.network_address} {_wild(site_net)} area 0"]
            for net in site.p2p:
                lines.append(f" network {net.network_address} {_wild(net)} area 0")
            if transit is not None:
                lines.append(f" network {transit.network_address} {_wild(transit)} area 0")
            if intent.core == "router_on_a_stick":
                # Las subinterfaces de usuarios no hablan OSPF; solo la WAN.
                lines.append(" passive-interface default")
                if transit is not None:
                    lines.append(" no passive-interface GigabitEthernet0/2")
            b.cfg(site.router, *lines, "exit")
            for c_index, core in enumerate(site.cores):
                b.cfg(core, "router ospf 1", f" router-id 1.1.{site.index}.{c_index + 2}",
                      f" network {site_net.network_address} {_wild(site_net)} area 0",
                      f" network {site.p2p[c_index].network_address} {_wild(site.p2p[c_index])} area 0",
                      " passive-interface default", f" no passive-interface {CORE_UPLINK}", "exit")
        else:
            if intent.core == "l3switch":
                for c_index, core in enumerate(site.cores):
                    nh = site.p2p[c_index].network_address + 1
                    b.cfg(core, f"ip route 0.0.0.0 0.0.0.0 {nh}")
                for c_index, core in enumerate(site.cores):
                    nh = site.p2p[c_index].network_address + 2
                    distance = "" if c_index == 0 else " 5"
                    b.cfg(site.router, f"ip route {site_net.network_address} {site_net.netmask} {nh}{distance}")
            if transit is not None:
                for other in sites:
                    if other is not site:
                        b.cfg(site.router, f"ip route {other.block.network_address} {other.block.netmask} {other.wan_ip}")
                if edge:
                    b.cfg(site.router, f"ip route 0.0.0.0 0.0.0.0 {transit.broadcast_address - 1}")
    if edge:
        if intent.routing == "ospf":
            b.cfg(edge, "router ospf 1", " router-id 1.1.0.1", f" network {transit.network_address} {_wild(transit)} area 0",
                  " default-information originate", "exit")
        else:
            for site in sites:
                b.cfg(edge, f"ip route {site.block.network_address} {site.block.netmask} {site.wan_ip}")


# --------------------------------------------------------------------------- tareas y comprobaciones


def _tasks(b: _Build, sites: list[_Site], intent: Intent, edge: str | None) -> None:
    first = sites[0]
    sw1 = first.access[0]
    names = ", ".join(f"{s.vlan} ({s.name})" for s in first.segments)
    t = b.task("2.1", "VLAN y troncales 802.1Q",
               f"En todas las sedes crea las VLAN {names} en cores y switches de acceso y configura los enlaces entre switches "
               "como troncales 802.1Q sin negociación (DTP desactivado).")
    b.check(t, sw1, "show vlan brief", [s.name for s in first.segments], description="Las VLAN existen con su nombre")
    b.check(t, sw1, "show interfaces trunk", ["Gi0/1", "802.1q"], description="El uplink es troncal")
    t = b.task("2.2", "Puertos de acceso",
               "Asigna cada puerto de PC y servidor a la VLAN de su departamento y apaga los puertos sin uso.")
    b.check(t, sw1, "show interfaces status", ["connected", "disabled"], description="Puertos asignados y sin uso apagados")
    if intent.core == "l3switch":
        core = first.cores[0]
        t = b.task("2.1", "Enrutamiento entre VLAN con SVI",
                   f"En {', '.join(first.cores)} activa ip routing y crea una SVI por VLAN con la IP de la tabla de direccionamiento.")
        b.check(t, core, "show ip interface brief", [f"Vlan{first.segments[0].vlan}", "up"], description="SVI activas")
    else:
        t = b.task("2.1", "Router-on-a-stick",
                   f"En {first.router} crea una subinterfaz 802.1Q por VLAN en GigabitEthernet0/0 con la puerta de enlace de cada red.")
        b.check(t, first.router, "show ip interface brief", [f"GigabitEthernet0/0.{first.segments[0].vlan}"], description="Subinterfaces creadas")
    if intent.redundancy:
        c1, c2 = first.cores
        t = b.task("2.1", "EtherChannel LACP entre cores",
                   f"Agrupa {CORE_PEER_PORTS[0]} y {CORE_PEER_PORTS[1]} de {c1} y {c2} en Port-channel1 con LACP (modo active) como troncal.")
        b.check(t, c1, "show etherchannel summary", ["Po1(SU)", "LACP"], description="Port-channel en uso")
        t = b.task("3.4", "Puerta de enlace redundante con HSRP",
                   f"Configura HSRP en cada VLAN: la IP virtual es la .1 de la red; {c1} es el activo (prioridad 110, preempt) y {c2} el de reserva.")
        b.check(t, c1, "show standby brief", ["Active"], description=f"{c1} es el router activo")
        b.check(t, c2, "show standby brief", ["Standby"], description=f"{c2} está en reserva")
    if intent.stp:
        root = first.cores[0] if first.cores else (first.dist or sw1)
        t = b.task("2.5", "Rapid PVST+ con raíz controlada",
                   f"Activa Rapid PVST+ en todos los switches. {root} debe ser el puente raíz de todas las VLAN"
                   + (f" y {first.cores[1]} el secundario" if intent.redundancy else "")
                   + ". Activa PortFast y BPDU Guard en los puertos de equipos finales.")
        b.check(t, root, f"show spanning-tree vlan {first.segments[0].vlan}", ["This bridge is the root"], description="Raíz correcta")
    if intent.dhcp:
        t = b.task("1.7", "DHCP centralizado con relay",
                   f"En el router de cada sede crea un pool por VLAN de usuarios, excluye las primeras direcciones (puertas de enlace e IPs fijas) "
                   + ("y configura ip helper-address en las SVI del core." if intent.core == "l3switch" else "."))
        b.check(t, first.router, "show ip dhcp pool", [s.name for s in first.segments if s.kind == "users"][:3], description="Pools creados")
    if len(sites) > 1 or edge:
        if intent.routing == "ospf":
            t = b.task("3.3", "OSPFv2 de área única",
                       "Configura OSPF proceso 1, área 0, en routers y cores con router-id fijo y las interfaces hacia usuarios en pasivo."
                       + (" R-EDGE anuncia la ruta por defecto (default-information originate)." if edge else ""))
            b.check(t, first.router, "show ip ospf neighbor", ["FULL"], description="Adyacencias OSPF completas")
            if edge:
                b.check(t, first.router, "show ip route", ["0.0.0.0/0"], description="Ruta por defecto aprendida por OSPF")
        else:
            t = b.task("3.2", "Rutas estáticas y flotantes",
                       "Configura rutas estáticas entre sedes y una ruta por defecto hacia R-EDGE."
                       + (" En el router de cada sede añade una ruta flotante (distancia 5) por el segundo core." if intent.redundancy else ""))
            if edge:
                b.check(t, first.router, "show ip route static", ["S*"], description="Ruta por defecto estática instalada")
        if len(sites) > 1:
            other = sites[1]
            b.check(t, first.router, "show ip route", [str(other.block.network_address)], description=f"Llega la red de {other.name}")
    if edge:
        t = b.task("4.3", "Salida a Internet con PAT",
                   "En R-EDGE traduce todo el bloque interno a la IP de GigabitEthernet0/0 (PAT con access-list 1) y añade la ruta por defecto al ISP.")
        b.check(t, edge, "show ip nat statistics", ["GigabitEthernet0/0"], description="Interfaces inside/outside definidas")
        b.check(t, first.router, "ping 8.8.8.8", ["Success rate is"], ["Success rate is 0 percent"], description="Hay salida a Internet")
    if intent.ssh:
        t = b.task("4.1", "Acceso seguro por SSH",
                   f"En todos los equipos de red: dominio {intent.company}.local, usuario local admin, claves RSA de 2048 bits, SSH versión 2 y solo SSH en las VTY.")
        b.check(t, first.router, "show ip ssh", ["SSH Enabled", "version 2.0"], description="SSH activo")
    if intent.port_security:
        t = b.task("4.7", "Port security",
                   "En los puertos de PC: máximo 2 MAC, aprendizaje sticky y violación en modo restrict.")
        b.check(t, sw1, "show port-security", ["Restrict"], description="Port security activo")
    isolated = [s for site in sites for s in site.segments if s.isolated]
    if isolated:
        names = ", ".join(sorted({s.name for s in isolated}))
        t = b.task("4.6", "Aislar la red de invitados con una ACL extendida",
                   f"Las VLAN {names} solo pueden salir a Internet: crea la ACL extendida AISLAR-<VLAN> (permite DHCP, deniega el bloque interno y permite el resto) y aplícala de entrada en su puerta de enlace.")
        dev = first.cores[0] if first.cores else first.router
        b.check(t, dev, "show access-lists", [f"AISLAR-{isolated[0].name}"], description="ACL creada")


# --------------------------------------------------------------------------- averías (troubleshooting)


def _replace(lines: list[str], old: str, new: str | None) -> bool:
    for i, line in enumerate(lines):
        if line == old:
            if new is None:
                lines.pop(i)
            else:
                lines[i] = new
            return True
    return False


def _inject_faults(configs: dict[str, list[str]], sites: list[_Site], intent: Intent, count: int,
                   rng: random.Random) -> list[Fault]:
    site = sites[0]
    candidates = []
    sw = site.access[-1]
    seg = next(s for s in site.segments if s.kind == "users")
    other = next((s for s in site.segments if s.kind == "users" and s is not seg), None)

    def wrong_access_vlan():
        target = f" switchport access vlan {seg.vlan}"
        lines = configs[sw]
        for i, line in enumerate(lines):
            if line == target:
                lines[i] = f" switchport access vlan {other.vlan if other else 999}"
                return Fault(device=sw, description=f"Un puerto de PC de {seg.name} en {sw} está en la VLAN {other.vlan if other else 999}.",
                             hint="Compara show vlan brief con la tabla de direccionamiento.")
    candidates.append(wrong_access_vlan)

    if intent.core == "l3switch":
        core = site.cores[0]

        def trunk_pruned():
            allowed = ",".join(str(s.vlan) for s in site.segments if s.vlan != seg.vlan)
            lines = configs[core]
            port = "interface GigabitEthernet1/0/1"
            index = lines.index(port)
            lines.insert(index + 3, f" switchport trunk allowed vlan {allowed}")
            return Fault(device=core, description=f"El troncal GigabitEthernet1/0/1 de {core} hacia {site.access[0]} no permite la VLAN {seg.vlan}.",
                         hint="show interfaces trunk en ambos extremos.")
        candidates.append(trunk_pruned)

        if intent.dhcp:
            def helper_missing():
                if _replace(configs[core], f" ip helper-address {site.p2p[0].network_address + 1}", None):
                    return Fault(device=core, description=f"Falta ip helper-address en una SVI de {core}: los PCs de esa VLAN no reciben IP por DHCP.",
                                 hint="Los clientes DHCP están en otra subred que el servidor: hace falta relay.")
            candidates.append(helper_missing)

        def uplink_shutdown():
            lines = configs[core]
            index = lines.index(f"interface {CORE_UPLINK}")
            if lines[index + 4] != " no shutdown":
                return None
            lines[index + 4] = " shutdown"
            return Fault(device=core, description=f"{CORE_UPLINK} de {core} (enlace con {site.router}) está en shutdown.",
                         hint="show ip interface brief: administratively down.")
        candidates.append(uplink_shutdown)

        if intent.redundancy:
            def hsrp_vip():
                c2 = site.cores[1]
                if _replace(configs[c2], f" standby {seg.vlan} ip {seg.gateway}",
                            f" standby {seg.vlan} ip {seg.network.network_address + 9}"):
                    return Fault(device=c2, description=f"La IP virtual HSRP del grupo {seg.vlan} en {c2} no coincide con la de {site.cores[0]}.",
                                 hint="show standby brief en los dos cores.")
            candidates.append(hsrp_vip)

    if intent.routing == "ospf" and (len(sites) > 1 or intent.internet):
        def ospf_area():
            lines = configs[site.router]
            transit_lines = [i for i, line in enumerate(lines) if line.startswith(" network ") and line.endswith("area 0")]
            if transit_lines:
                i = transit_lines[-1]
                lines[i] = lines[i].replace("area 0", "area 1")
                return Fault(device=site.router, description=f"{site.router} anuncia la red de tránsito WAN en el área 1: no forma adyacencia con el resto.",
                             hint="show ip ospf neighbor y show ip ospf interface brief.")
        candidates.append(ospf_area)

    if intent.internet:
        def nat_inside():
            lines = configs.get("R-EDGE")
            if lines and _replace(lines, " ip nat inside", None):
                return Fault(device="R-EDGE", description="A GigabitEthernet0/1 de R-EDGE le falta ip nat inside: no se traduce nada.",
                             hint="show ip nat statistics: revisa las interfaces inside/outside.")
        candidates.append(nat_inside)

    rng.shuffle(candidates)
    faults: list[Fault] = []
    for fn in candidates:
        if len(faults) >= count:
            break
        try:
            result = fn()
        except (ValueError, IndexError):
            result = None
        if result:
            faults.append(result)
    return faults


# --------------------------------------------------------------------------- API pública


def estimate_devices(intent: Intent) -> int:
    sites, _ = _plan_sites(intent)
    extra = (3 if intent.internet else 1) if len(sites) > 1 or intent.internet else 0
    per_site = sum(1 + len(s.access) + (2 if intent.redundancy else 1 if intent.core == "l3switch" else 0)
                   + sum(seg.pcs for seg in s.segments if seg.kind != "mgmt") for s in sites)
    return per_site + extra


def expand(intent: Intent, *, platform: str = "packet_tracer", difficulty: str = "avanzado",
           troubleshooting: bool = False, faults: int = 3, seed: int | None = None,
           topic_ids: list[str] | None = None) -> Lab:
    """Convierte la intención en un laboratorio completo y coherente."""
    if platform != "packet_tracer":
        raise DesignError("El diseñador de infraestructuras grandes genera laboratorios para Packet Tracer.")
    sites, transit = _plan_sites(intent)
    b = _Build(intent=intent)
    for site in sites:
        _build_site(b, site, intent, transit, len(sites))
    edge = _build_wan(b, sites, intent, transit)
    _routing(b, sites, intent, transit, edge)
    _tasks(b, sites, intent, edge)

    vlans: dict[int, str] = {}
    for site in sites:
        for seg in site.segments:
            vlans.setdefault(seg.vlan, seg.name)

    solution = {name: list(lines) for name, lines in b.configs.items()}
    fault_list: list[Fault] = []
    if troubleshooting:
        broken = {name: list(lines) for name, lines in b.configs.items()}
        fault_list = _inject_faults(broken, sites, intent, max(1, min(faults, 4)), random.Random(seed))
        initial = broken
    else:
        initial = {name: [f"hostname {name}"] for name in b.configs}

    topics = list(dict.fromkeys([*(topic_ids or []), *b.topics]))
    summary = ", ".join(f"{s.name} ({sum(seg.users for seg in s.segments if seg.kind == 'users')} usuarios)" for s in sites)
    objectives = [
        f"Desplegar la red de {len(sites)} sede(s): {summary}.",
        "Aplicar un plan VLSM sin solapes y documentado en la tabla de direccionamiento.",
        "Verificar cada servicio con comandos show y ping.",
    ]
    if troubleshooting:
        objectives.append(f"Encontrar y corregir {len(fault_list)} averías sin que se indique dónde están.")
    return Lab(
        title=intent.title,
        scenario=intent.scenario,
        topic_ids=topics,
        difficulty=difficulty,
        platform="packet_tracer",
        objectives=objectives,
        devices=b.devices,
        links=b.links,
        vlans=[Vlan(id=vid, name=name) for vid, name in sorted(vlans.items())],
        addressing=b.addressing,
        tasks=b.tasks,
        initial_configs=[DeviceConfig(device=n, config="\n".join(lines)) for n, lines in initial.items()],
        solution_configs=[DeviceConfig(device=n, config="\n".join(lines)) for n, lines in solution.items()],
        checks=b.checks,
        faults=fault_list,
    )


# --------------------------------------------------------------------------- intención sin IA

_NUM_WORDS = {"un": 1, "una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
              "ocho": 8, "nueve": 9, "diez": 10, "doce": 12, "quince": 15, "veinte": 20, "treinta": 30,
              "cuarenta": 40, "cincuenta": 50, "cien": 100, "doscientos": 200, "quinientos": 500, "mil": 1000}
_NUM = r"(\d{1,4}|" + "|".join(_NUM_WORDS) + r")"
DEFAULT_DEPARTMENTS = ["Administracion", "Ventas", "Almacen", "IT"]
CITY_NAMES = ["Madrid", "Valencia", "Sevilla", "Bilbao", "Zaragoza", "Malaga", "Murcia", "Vigo"]


def _num(value: str) -> int:
    return int(value) if value.isdigit() else _NUM_WORDS[value]


def _norm(text: str) -> str:
    return _ascii(text.lower())


def wants_large(text: str, counts: dict[str, int] | None = None) -> bool:
    """¿La petición describe una infraestructura que conviene construir con el diseñador?"""
    norm = _norm(text)
    if counts and sum(counts.values()) > 10:
        return True
    if re.search(_NUM + r"\s+(usuarios|empleados|puestos|trabajadores)", norm):
        if any(_num(m.group(1)) >= 20 for m in re.finditer(_NUM + r"\s+(usuarios|empleados|puestos|trabajadores)", norm)):
            return True
    return bool(re.search(r"\b(sedes?|sucursal(es)?|delegacion(es)?|campus|infraestructura|empresa grande|"
                          r"gran empresa|data ?center|cpd|multisede|core redundante|alta disponibilidad)\b", norm))


def heuristic_intent(text: str, counts: dict[str, int] | None = None) -> Intent:
    """Intención razonable deducida solo con reglas (sirve sin IA y como pista para la IA)."""
    norm = _norm(text)
    sites_n = 1
    m = re.search(_NUM + r"\s+(sedes|sucursales|oficinas|delegaciones|edificios)", norm)
    if m:
        sites_n = max(1, min(MAX_SITES, _num(m.group(1))))
    elif re.search(r"\b(sede central|central)\b.*\b(sucursal|delegacion)\b", norm):
        sites_n = 2
    users = None
    m = re.search(_NUM + r"\s+(usuarios|empleados|puestos|trabajadores)", norm)
    if m:
        users = _num(m.group(1))
    depts_found = [d for d in ("administracion", "ventas", "comercial", "almacen", "rrhh", "contabilidad", "marketing",
                               "it", "informatica", "direccion", "produccion", "logistica", "invitados", "soporte")
                   if re.search(rf"\b{d}\b", norm)]
    dept_names = [d.capitalize() if d not in {"it", "rrhh"} else d.upper() for d in depts_found if d != "invitados"]
    dept_names = dept_names or list(DEFAULT_DEPARTMENTS)
    guests = bool(re.search(r"\b(invitados|guest|visitas)\b", norm))
    if guests and "Invitados" not in dept_names:
        dept_names.append("Invitados")
    per_dept = max(5, (users or 25 * len(dept_names) * sites_n) // (len(dept_names) * sites_n))
    pcs_total_wanted = (counts or {}).get("pc")
    pcs_per = 2
    if pcs_total_wanted:
        pcs_per = max(1, min(24, round(pcs_total_wanted / (len(dept_names) * sites_n))))
    redundancy = bool(re.search(r"\b(hsrp|vrrp|redundan|alta disponibilidad|dos cores|etherchannel)", norm))
    roas = bool(re.search(r"router.on.a.stick|roas|subinterfaces", norm)) and not redundancy
    sites = [
        SiteIntent(name=("Central" if i == 0 and sites_n > 1 else CITY_NAMES[i % len(CITY_NAMES)]),
                   departments=[DepartmentIntent(name=d, users=per_dept, isolated=(d == "Invitados")) for d in dept_names],
                   servers=2 if i == 0 and re.search(r"servidor|server|cpd|data ?center", norm) else 0)
        for i in range(sites_n)
    ]
    base = "10.0.0.0/8"
    m = re.search(r"\b(\d{1,3}(?:\.\d{1,3}){3}/\d{1,2})\b", text)
    if m:
        try:
            net = ipaddress.ip_network(m.group(1), strict=False)
            if net.is_private and net.prefixlen <= 22:
                base = str(net)
        except ValueError:
            pass
    total_users = sum(d.users for s in sites for d in s.departments)
    return Intent(
        title=f"Red corporativa de {sites_n} sede(s) y {total_users} usuarios",
        scenario=("La empresa necesita desplegar su red desde cero: segmentar por departamentos, dar salida a Internet "
                  "y dejarla documentada y verificada antes de que lleguen los usuarios."),
        sites=sites,
        base_network=base,
        core="router_on_a_stick" if roas else "l3switch",
        redundancy=redundancy,
        routing="static" if re.search(r"\b(estaticas?|static)\b", norm) and "ospf" not in norm else "ospf",
        internet=not re.search(r"\bsin internet\b", norm),
        dhcp=True,
        ssh=True,
        stp=True,
        port_security=bool(re.search(r"port.?security|seguridad de puertos|seguridad l2", norm)),
        pcs_per_department=pcs_per,
    )


def intent_summary(intent: Intent) -> str:
    """Resumen corto para guardar como ejemplo y enseñárselo al modelo."""
    return intent.model_dump_json(exclude_defaults=False)
