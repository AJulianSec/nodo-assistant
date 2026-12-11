"""Herramientas que el modelo puede llamar durante el chat (tool calling).

Todas se ejecutan en local salvo ``buscar_web`` y ``leer_web``, que solo
existen si el usuario activa el acceso a Internet en Ajustes.
"""

from __future__ import annotations

import ast
import html
import ipaddress
import json
import math
import operator
import re
import socket
from dataclasses import dataclass, field
from datetime import datetime
from typing import Awaitable, Callable
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx

from . import knowledge, memory

MAX_TOOL_RESULT_CHARS = 8000
WEB_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
WEB_HEADERS = {"User-Agent": "Mozilla/5.0 (ADRIA local assistant)"}


@dataclass
class ToolContext:
    db_factory: Callable
    embedder: knowledge.Embedder | None
    web_access: bool = False
    saved_memories: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Calculadora segura (sin eval)
# --------------------------------------------------------------------------- #

_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCTIONS = {
    "sqrt": math.sqrt, "log": math.log, "log2": math.log2, "log10": math.log10,
    "exp": math.exp, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "abs": abs, "round": round, "min": min, "max": max, "floor": math.floor,
    "ceil": math.ceil, "factorial": math.factorial, "radians": math.radians,
    "degrees": math.degrees,
}
_CONSTANTS = {"pi": math.pi, "e": math.e, "tau": math.tau}


def _eval_node(node: ast.AST):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name) and node.id in _CONSTANTS:
        return _CONSTANTS[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("Exponente demasiado grande.")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _FUNCTIONS
        and not node.keywords
    ):
        args = [_eval_node(arg) for arg in node.args]
        if node.func.id == "factorial" and args and args[0] > 1000:
            raise ValueError("Factorial demasiado grande.")
        return _FUNCTIONS[node.func.id](*args)
    raise ValueError("Expresión no permitida: usa números, + - * / // % ** y funciones matemáticas.")


def calcular(expresion: str) -> str:
    expression = str(expresion).replace("^", "**").replace(",", ".").strip()
    if len(expression) > 300:
        return "Error: expresión demasiado larga."
    try:
        result = _eval_node(ast.parse(expression, mode="eval"))
    except ZeroDivisionError:
        return "Error: división entre cero."
    except (SyntaxError, ValueError, TypeError, OverflowError) as error:
        return f"Error: {error}"
    if isinstance(result, float) and result.is_integer() and abs(result) < 1e15:
        result = int(result)
    return f"{expresion} = {result}"


# --------------------------------------------------------------------------- #
# Subredes IPv4/IPv6 (CCNA)
# --------------------------------------------------------------------------- #

def _parse_network(red: str):
    text = str(red).strip()
    parts = text.split()
    if len(parts) == 2:  # "192.168.1.10 255.255.255.0"
        text = f"{parts[0]}/{parts[1]}"
    interface = ipaddress.ip_interface(text)
    return interface, interface.network


def calcular_subred(red: str, nuevo_prefijo: int | None = None) -> str:
    try:
        interface, network = _parse_network(red)
    except ValueError as error:
        return f"Error: no entiendo la red '{red}': {error}"

    data: dict[str, object] = {
        "red": str(network.network_address),
        "prefijo": f"/{network.prefixlen}",
    }
    if network.version == 4:
        total = network.num_addresses
        usable = total - 2 if network.prefixlen < 31 else total
        hosts = list(network.hosts()) if total <= 2 else None
        first = hosts[0] if hosts else network.network_address + (1 if network.prefixlen < 31 else 0)
        last = hosts[-1] if hosts else network.broadcast_address - (1 if network.prefixlen < 31 else 0)
        data.update({
            "mascara": str(network.netmask),
            "wildcard": str(network.hostmask),
            "broadcast": str(network.broadcast_address) if network.prefixlen < 31 else "no aplica (/31 o /32)",
            "primer_host": str(first),
            "ultimo_host": str(last),
            "direcciones_totales": total,
            "hosts_utiles": usable,
            "privada": network.is_private,
            "clase": _ipv4_class(network.network_address),
        })
    else:
        data.update({
            "direcciones_totales": str(network.num_addresses),
            "tipo": _ipv6_kind(network),
        })
    if interface.ip != network.network_address:
        data["ip_consultada"] = str(interface.ip)

    if nuevo_prefijo is not None:
        try:
            new_prefix = int(nuevo_prefijo)
            subnets = network.subnets(new_prefix=new_prefix)
            count = 2 ** (new_prefix - network.prefixlen)
            listed = []
            for index, subnet in enumerate(subnets):
                if index >= 32:
                    break
                entry = {"subred": str(subnet)}
                if subnet.version == 4 and subnet.prefixlen < 31:
                    entry["rango"] = f"{subnet.network_address + 1} - {subnet.broadcast_address - 1}"
                    entry["broadcast"] = str(subnet.broadcast_address)
                listed.append(entry)
            data["division"] = {
                "nuevo_prefijo": f"/{new_prefix}",
                "numero_subredes": count,
                "subredes": listed,
                "nota": "Se muestran como máximo 32." if count > 32 else "",
            }
        except (ValueError, TypeError) as error:
            data["division"] = f"Error: {error}"
    return json.dumps(data, ensure_ascii=False, indent=1)


def _ipv4_class(address: ipaddress.IPv4Address) -> str:
    first = int(str(address).split(".")[0])
    if first < 128:
        return "A"
    if first < 192:
        return "B"
    if first < 224:
        return "C"
    if first < 240:
        return "D (multicast)"
    return "E (experimental)"


def _ipv6_kind(network: ipaddress.IPv6Network) -> str:
    if network.is_link_local:
        return "link-local (fe80::/10)"
    if network.is_private:
        return "unique local / privada"
    if network.is_multicast:
        return "multicast"
    if network.is_global:
        return "global unicast"
    return "especial"


# --------------------------------------------------------------------------- #
# Web (opcional)
# --------------------------------------------------------------------------- #

def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private or address.is_loopback or address.is_link_local
            or address.is_reserved or address.is_multicast or address.is_unspecified
        ):
            return False
    return True


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|noscript|svg|header|footer|nav)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h\d>|</tr>", "\n", raw)
    raw = re.sub(r"<[^>]+>", " ", raw)
    text = html.unescape(raw)
    text = re.sub(r"[ \t\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


async def buscar_web(consulta: str) -> str:
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(str(consulta)[:300])}"
    async with httpx.AsyncClient(timeout=WEB_TIMEOUT, headers=WEB_HEADERS, follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
    results = []
    pattern = re.compile(
        r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?'
        r'(?:<a[^>]+class="result__snippet"[^>]*>(.*?)</a>)?',
        re.S,
    )
    for match in pattern.finditer(response.text):
        href = html.unescape(match.group(1))
        if "uddg=" in href:
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        if "duckduckgo.com/y.js" in href:
            continue  # anuncios
        results.append({
            "titulo": _html_to_text(match.group(2)),
            "url": href,
            "resumen": _html_to_text(match.group(3) or ""),
        })
        if len(results) >= 6:
            break
    if not results:
        return "Sin resultados."
    return json.dumps(results, ensure_ascii=False, indent=1)


async def leer_web(url: str) -> str:
    parsed = urlparse(str(url).strip())
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "Error: solo se pueden leer direcciones http(s)."
    if not _is_public_host(parsed.hostname):
        return "Error: por seguridad no se leen direcciones locales ni privadas."
    async with httpx.AsyncClient(timeout=WEB_TIMEOUT, headers=WEB_HEADERS, follow_redirects=False) as client:
        response = await client.get(parsed.geturl())
        hops = 0
        while response.is_redirect and hops < 4:
            target = urlparse(str(response.next_request.url)) if response.next_request else None
            if not target or target.scheme not in ("http", "https") or not _is_public_host(target.hostname or ""):
                return "Error: la página redirige a una dirección no permitida."
            response = await client.get(target.geturl())
            hops += 1
        response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    if "html" not in content_type and "text" not in content_type and "json" not in content_type:
        return f"Error: tipo de contenido no soportado ({content_type})."
    return _html_to_text(response.text)[:MAX_TOOL_RESULT_CHARS]


# --------------------------------------------------------------------------- #
# Registro
# --------------------------------------------------------------------------- #

def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


LOCAL_TOOLS = [
    _fn(
        "calcular",
        "Calcula una expresión matemática exacta. Úsala siempre para operaciones aritméticas en vez de calcular de cabeza.",
        {"expresion": {"type": "string", "description": "Por ejemplo: (2**10 - 2) * 3 o sqrt(2)"}},
        ["expresion"],
    ),
    _fn(
        "calcular_subred",
        "Calcula datos exactos de una red IPv4 o IPv6: máscara, wildcard, broadcast, rango de hosts, hosts útiles. "
        "Con nuevo_prefijo divide la red en subredes (subnetting/VLSM). Úsala siempre para preguntas de subredes.",
        {
            "red": {"type": "string", "description": "CIDR (192.168.1.0/26), IP con máscara (10.0.0.5 255.255.255.0) o IPv6"},
            "nuevo_prefijo": {"type": "integer", "description": "Opcional: prefijo de las subredes en que dividir la red"},
        },
        ["red"],
    ),
    _fn(
        "buscar_conocimiento",
        "Busca en los documentos y apuntes que el usuario ha subido a la base de conocimiento de ADRIA.",
        {"consulta": {"type": "string", "description": "Qué buscar, con palabras clave concretas"}},
        ["consulta"],
    ),
    _fn(
        "guardar_memoria",
        "Guarda un dato duradero sobre el usuario (preferencias, objetivos, contexto) para recordarlo en futuras "
        "conversaciones. Úsala solo cuando el usuario lo pida o comparta algo claramente útil a largo plazo.",
        {"dato": {"type": "string", "description": "El dato en una frase, en tercera persona"}},
        ["dato"],
    ),
    _fn("fecha_hora", "Devuelve la fecha y hora actuales del PC.", {}, []),
]

WEB_TOOLS = [
    _fn(
        "buscar_web",
        "Busca en Internet información actual. Úsala para noticias, precios, versiones recientes o datos que no sepas.",
        {"consulta": {"type": "string"}},
        ["consulta"],
    ),
    _fn(
        "leer_web",
        "Descarga y lee el texto de una página web pública (por ejemplo, un resultado de buscar_web).",
        {"url": {"type": "string"}},
        ["url"],
    ),
]


def definitions(web_access: bool) -> list[dict]:
    return LOCAL_TOOLS + (WEB_TOOLS if web_access else [])


TOOL_LABELS = {
    "calcular": "Calculando",
    "calcular_subred": "Calculando la subred",
    "buscar_conocimiento": "Buscando en tus documentos",
    "guardar_memoria": "Guardando en memoria",
    "fecha_hora": "Mirando la hora",
    "buscar_web": "Buscando en Internet",
    "leer_web": "Leyendo una página web",
}


async def run(name: str, raw_arguments: str, context: ToolContext) -> str:
    try:
        arguments = json.loads(raw_arguments or "{}")
        if not isinstance(arguments, dict):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        return "Error: los argumentos de la herramienta no son JSON válido."

    try:
        if name == "calcular":
            result = calcular(arguments.get("expresion", ""))
        elif name == "calcular_subred":
            result = calcular_subred(arguments.get("red", ""), arguments.get("nuevo_prefijo"))
        elif name == "buscar_conocimiento":
            hits = await knowledge.search(
                context.db_factory, context.embedder, str(arguments.get("consulta", "")), limit=5
            )
            result = (
                knowledge.format_results(hits)
                if hits
                else "No hay nada relevante en la base de conocimiento (o está vacía)."
            )
        elif name == "guardar_memoria":
            with context.db_factory() as db:
                saved = memory.add(db, str(arguments.get("dato", "")), source="adria")
            context.saved_memories.append(saved["content"])
            result = f"Guardado en memoria: {saved['content']}"
        elif name == "fecha_hora":
            result = datetime.now().astimezone().strftime("%A %d/%m/%Y %H:%M (%Z)")
        elif name in ("buscar_web", "leer_web"):
            if not context.web_access:
                result = "Error: el acceso a Internet está desactivado en Ajustes."
            elif name == "buscar_web":
                result = await buscar_web(arguments.get("consulta", ""))
            else:
                result = await leer_web(arguments.get("url", ""))
        else:
            result = f"Error: la herramienta '{name}' no existe."
    except httpx.HTTPError as error:
        result = f"Error de red: {error}"
    except ValueError as error:
        result = f"Error: {error}"
    return str(result)[:MAX_TOOL_RESULT_CHARS]


ToolRunner = Callable[[str, str, ToolContext], Awaitable[str]]
