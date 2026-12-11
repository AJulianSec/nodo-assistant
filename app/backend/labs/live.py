"""Conexión real a los equipos del laboratorio con Netmiko.

Por seguridad solo se permite conectar a direcciones privadas, de loopback
o link-local: ADRIA nunca debe tocar equipos de producción ni de Internet.
Las credenciales llegan en cada petición y no se guardan.
"""

import asyncio
import ipaddress
import json
import re

from .grader import build_checks
from .models import DeviceAccess, Lab
from .validator import clean_config

ALLOWED_DEVICE_TYPES = {"cisco_ios", "cisco_ios_telnet", "cisco_xe", "cisco_nxos"}


class LiveError(RuntimeError):
    pass


def check_host_allowed(host: str) -> None:
    if host.strip().lower() == "localhost":
        return
    try:
        address = ipaddress.ip_address(host.strip())
    except ValueError as error:
        raise LiveError(f"'{host}' no es una IP. Usa la IP de gestión del equipo del laboratorio.") from error
    if not (address.is_private or address.is_loopback or address.is_link_local):
        raise LiveError(
            f"{host} no es una dirección privada. Por seguridad ADRIA solo se conecta a equipos de laboratorio."
        )


def _validate_access(devices: dict[str, DeviceAccess], lab: Lab) -> None:
    known = {device.name for device in lab.devices}
    for name, access in devices.items():
        if name not in known:
            raise LiveError(f"El dispositivo {name} no forma parte del laboratorio.")
        if access.device_type not in ALLOWED_DEVICE_TYPES:
            raise LiveError(f"Tipo de dispositivo no permitido: {access.device_type}.")
        check_host_allowed(access.host)


def _connect(access: DeviceAccess):
    from netmiko import ConnectHandler  # importación tardía: netmiko es opcional

    params = {
        "device_type": access.device_type,
        "host": access.host,
        "port": access.port,
        "username": access.username,
        "password": access.password,
        "secret": access.secret or access.password,
        "conn_timeout": 15,
        "fast_cli": False,
    }
    return ConnectHandler(**params)


def _run_commands(access: DeviceAccess, commands: list[str]) -> dict[str, str]:
    outputs: dict[str, str] = {}
    connection = _connect(access)
    try:
        if not connection.check_enable_mode():
            connection.enable()
        for command in commands:
            outputs[command] = connection.send_command(command, read_timeout=60)
    finally:
        connection.disconnect()
    return outputs


def _push_config(access: DeviceAccess, lines: list[str]) -> str:
    connection = _connect(access)
    try:
        if not connection.check_enable_mode():
            connection.enable()
        output = connection.send_config_set(lines, read_timeout=120)
        output += connection.save_config()
    finally:
        connection.disconnect()
    return output


async def collect_outputs(lab: Lab, devices: dict[str, DeviceAccess]) -> tuple[dict[str, str], dict[str, str]]:
    """Ejecuta los show necesarios en cada equipo. Devuelve (salidas, errores por equipo)."""
    _validate_access(devices, lab)
    needed: dict[str, list[str]] = {}
    for check in build_checks(lab):
        if check.device in devices and check.command not in needed.setdefault(check.device, []):
            needed[check.device].append(check.command)

    async def run(name: str, commands: list[str]):
        try:
            return name, await asyncio.to_thread(_run_commands, devices[name], commands), None
        except Exception as error:  # netmiko lanza muchos tipos distintos
            return name, {}, f"{type(error).__name__}: {error}"

    results = await asyncio.gather(*(run(name, commands) for name, commands in needed.items()))
    outputs: dict[str, str] = {}
    errors: dict[str, str] = {}
    for name, device_outputs, error in results:
        if error:
            errors[name] = error
        for command, text in device_outputs.items():
            outputs[f"{name}|{command}"] = text
    return outputs, errors


_SKIP_LINES = re.compile(r"^(enable|conf(igure)?( t(erminal)?)?|end|exit|wr(ite)?( mem(ory)?)?|copy run.*)$", re.I)


def config_lines(text: str) -> list[str]:
    """Líneas listas para send_config_set (sin enable/conf t/end/write)."""
    return [line for line in clean_config(text) if not _SKIP_LINES.match(line.strip())]


async def deploy(lab: Lab, devices: dict[str, DeviceAccess], which: str) -> dict[str, dict]:
    _validate_access(devices, lab)
    configs = {c.device: c.config for c in (lab.initial_configs if which == "initial" else lab.solution_configs)}

    async def push(name: str):
        if name not in configs:
            return name, {"status": "omitido", "detail": "No hay configuración para este equipo."}
        try:
            output = await asyncio.to_thread(_push_config, devices[name], config_lines(configs[name]))
            return name, {"status": "ok", "detail": output[-3000:]}
        except Exception as error:
            return name, {"status": "error", "detail": f"{type(error).__name__}: {error}"}

    return dict(await asyncio.gather(*(push(name) for name in devices)))


def inventory_from_clab(inspect_json: str, lab: Lab, username: str, password: str) -> dict[str, dict]:
    """Convierte la salida de `containerlab inspect --format json` en el inventario de ADRIA."""
    try:
        data = json.loads(inspect_json)
    except json.JSONDecodeError as error:
        raise LiveError("El texto pegado no es JSON. Usa: containerlab inspect --format json") from error

    containers: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            if "name" in node and ("ipv4_address" in node or "IPv4Address" in node):
                containers.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    roles = {device.name: device.role for device in lab.devices}
    inventory: dict[str, dict] = {}
    for container in containers:
        name = str(container["name"])
        # clab-<lab>-R1 -> R1 (se compara con los nombres del laboratorio, que pueden llevar guiones)
        matches = [d for d in roles if name == d or name.endswith(f"-{d}")]
        if not matches:
            continue
        short = max(matches, key=len)
        if roles[short] not in {"router", "switch", "l3switch"}:
            continue
        address = str(container.get("ipv4_address") or container.get("IPv4Address") or "").split("/")[0]
        if not address:
            continue
        inventory[short] = {
            "host": address, "port": 22, "device_type": "cisco_ios",
            "username": username, "password": password, "secret": "",
        }
    if not inventory:
        raise LiveError("No se encontró ningún router o switch del laboratorio en la salida de containerlab.")
    return inventory
