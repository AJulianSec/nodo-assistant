"""Protecciones contra DNS rebinding y CSRF para la API local de Nodo.

Escuchar solo en 127.0.0.1 no basta: el navegador está en este PC y cualquier
web que visites puede intentar hablar con 127.0.0.1:8000.

* DNS rebinding: una web (evil.com) hace que su dominio pase a resolver a
  127.0.0.1. Para el navegador sigue siendo «el mismo origen», así que CORS no
  la frena, pero la petición llega con ``Host: evil.com``. Se corta validando
  la cabecera Host (TrustedHostMiddleware, ver ``allowed_hosts``).
* CSRF: un <form> de otra web puede hacer POST multipart sin preflight de CORS.
  Los navegadores modernos envían siempre la cabecera Origin en las peticiones
  POST/PUT/PATCH/DELETE, así que se rechaza cualquier Origin ajeno.

Los scripts (PowerShell, curl, tests) no envían Origin y siguen funcionando.
Se puede ampliar la lista con las variables de entorno NODO_ALLOWED_HOSTS y
NODO_ALLOWED_ORIGINS (separadas por comas; las antiguas ADRIA_* siguen valiendo).
"""

from __future__ import annotations

import logging
import os

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger("nodo.security")

DEFAULT_ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"]
DEFAULT_ALLOWED_ORIGINS = [
    "http://localhost:3000",  # frontend Next.js
    "http://127.0.0.1:3000",
    "http://localhost:8000",  # página del puente de Packet Tracer (servida por el backend)
    "http://127.0.0.1:8000",
]
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _from_env(name: str, defaults: list[str]) -> list[str]:
    # NODO_<name> y, por compatibilidad, ADRIA_<name>: se suman las dos listas.
    raw = ",".join(os.environ.get(f"{prefix}_{name}", "") for prefix in ("NODO", "ADRIA"))
    extra = [item.strip() for item in raw.split(",") if item.strip()]
    return defaults + extra


def allowed_hosts() -> list[str]:
    return _from_env("ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS)


def allowed_origins() -> list[str]:
    return _from_env("ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS)


class OriginCheckMiddleware:
    """Rechaza (403) peticiones que cambian datos si vienen de otra web."""

    def __init__(self, app: ASGIApp, allowed: list[str]) -> None:
        self.app = app
        self.allowed = {origin.rstrip("/").lower() for origin in allowed}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in UNSAFE_METHODS:
            headers = {key.lower(): value for key, value in scope["headers"]}
            origin = headers.get(b"origin")
            # Sin Origin = no es un navegador (script, curl, test): se permite.
            # Con Origin, incluido "null" (iframes sandbox, file://), debe estar en la lista.
            if origin is not None and origin.decode("latin-1").rstrip("/").lower() not in self.allowed:
                logger.warning(
                    "Bloqueada petición %s %s con Origin no permitido: %r",
                    scope["method"], scope["path"], origin.decode("latin-1", "replace"),
                )
                response = JSONResponse(
                    {"detail": "Origen no permitido: Nodo solo acepta peticiones de su propia interfaz."},
                    status_code=403,
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
