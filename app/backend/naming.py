"""El nombre del proyecto es Nodo. Antes se llamaba ADRIA, y lo antiguo se sigue aceptando.

Así, quien ya tenía Nodo instalado no pierde nada al actualizar:

* Variables de entorno: se lee ``NODO_<NOMBRE>`` y, si no existe, ``ADRIA_<NOMBRE>``.
* Base de datos: ``database/nodo.db``. Si solo existe la antigua ``adria_ai.db``, se usa esa
  (no se renombra sola: tus conversaciones siguen exactamente donde estaban).
* Marcas dentro de los mensajes guardados: se escriben como ``<!-- NODO_... -->`` y se
  reconocen también las ``<!-- ADRIA_... -->`` de las conversaciones antiguas.
"""

from __future__ import annotations

import os
from pathlib import Path

NEW_PREFIX = "NODO"
LEGACY_PREFIX = "ADRIA"


def env(name: str, default: str | None = None) -> str | None:
    """Valor de NODO_<name>, o de ADRIA_<name> si solo está la variable antigua."""
    value = os.environ.get(f"{NEW_PREFIX}_{name}")
    if value is not None:
        return value
    return os.environ.get(f"{LEGACY_PREFIX}_{name}", default)


def database_file(directory: Path) -> Path:
    """database/nodo.db, salvo que solo exista la base antigua adria_ai.db."""
    new, legacy = directory / "nodo.db", directory / "adria_ai.db"
    return legacy if legacy.exists() and not new.exists() else new


def marker(kind: str) -> str:
    """Nombre de una marca nueva, p. ej. marker("TOOLS") -> "NODO_TOOLS"."""
    return f"{NEW_PREFIX}_{kind}"


def marker_pattern(kind: str) -> str:
    """Patrón regex que reconoce la marca nueva y la antigua."""
    return f"(?:{NEW_PREFIX}|{LEGACY_PREFIX})_{kind}"


APP_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Nodo"
