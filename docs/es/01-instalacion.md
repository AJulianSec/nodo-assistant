🌐 **Español** · [English](../en/01-installation.md) · 📍 Paso 1 de 8 · [🏠 Índice](README.md)

# 1. Instalación

Al terminar esta página tendrás Nodo abierto en tu navegador y respondiendo con el modelo local.

> ✅ **Probado desde cero**: estos pasos se han seguido en un clon limpio del repositorio (entorno nuevo, dependencias nuevas): los 151 tests pasan y la interfaz compila.

## Qué necesitas

| Requisito | Versión | Para qué |
|---|---|---|
| **Windows 10 / 11** | — | Los scripts de arranque son de PowerShell |
| **Git** | cualquiera reciente | Descargar el proyecto |
| **Python** | 3.13 | El backend (FastAPI) |
| **Node.js** | 20.9 o superior, con el instalador oficial | La interfaz (Next.js). El script lo busca en `C:\Program Files\nodejs` |
| **LM Studio** | reciente | Ejecuta el modelo de IA en tu PC |

**Equipo orientativo:** el modelo de 9B ocupa unos 6 GB. Con una tarjeta gráfica de 8 GB va fluido; solo con CPU funciona, pero más lento.

## Paso a paso

### Paso 1 · Descarga los modelos en LM Studio

1. Abre LM Studio y busca en **Discover** estos dos modelos:
   - `qwen3.5-9b` → el que conversa.
   - `text-embedding-nomic-embed-text-v1.5` → el que entiende el significado de tus apuntes (búsqueda semántica).
2. Descárgalos. No hace falta cargarlos a mano: el script de arranque lo hace por ti.

> **¿Por qué dos modelos?** El primero genera texto. El segundo convierte cada fragmento de tus apuntes en un vector de números para encontrar los que «dicen lo mismo con otras palabras». Si el segundo falta, Nodo sigue buscando por palabras exactas.

### Paso 2 · Descarga el proyecto

```powershell
git clone https://github.com/AJulianSec/nodo-assistant.git
cd nodo-assistant
```

### Paso 3 · Prepara el backend (Python)

```powershell
cd app\backend
python -m venv .venv                                    # crea un entorno aislado solo para Nodo
.\.venv\Scripts\python -m pip install -r requirements.txt
```

> Si tienes el lanzador `py`, también vale `py -3.13 -m venv .venv`. Si Windows dice que `py` no existe, usa `python` como arriba.

**¿Por qué un entorno virtual (`.venv`)?** Las librerías de Nodo se instalan dentro de su carpeta y no se mezclan con otros proyectos de Python de tu PC. Es lo que se hace en cualquier empresa.

### Paso 4 · Prepara la interfaz (Node.js)

```powershell
cd ..\frontend
npm ci              # instala las versiones exactas del package-lock.json
npx next build      # compila la interfaz (tarda 1-2 minutos)
```

### Paso 5 · Arranca Nodo

Desde la carpeta raíz del proyecto:

```powershell
cd ..\..
powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1
```

El script hace, por orden:

1. Arranca el servidor de LM Studio en el puerto **1234**.
2. Carga `qwen3.5-9b` con **16K de contexto** (los laboratorios necesitan espacio).
3. Arranca el backend en **http://127.0.0.1:8000**.
4. Arranca la interfaz en **http://127.0.0.1:3000**.

> `-ExecutionPolicy Bypass` solo afecta a este proceso: permite ejecutar el script sin cambiar la configuración de seguridad de Windows.
> Los agentes y la voz (OpenJarvis) están **apagados** por defecto. Añade `-ConOpenJarvis` solo si los vas a usar: exponen herramientas potentes y conviene tenerlos apagados el resto del tiempo.

### Paso 6 · Comprueba que funciona

Abre **http://127.0.0.1:3000**. Abajo a la izquierda debe aparecer **«LM Studio conectado»**. Despliega **«Diagnóstico de servicios»** para ver el estado de cada pieza:

<p align="center"><img src="../img/diagnostico.png" alt="Panel de diagnóstico de servicios" width="300"></p>

| Línea | Qué debe poner | Si no |
|---|---|---|
| Nodo API | En línea | El backend no arrancó → [Problemas frecuentes](08-problemas-frecuentes.md#el-backend-no-arranca) |
| LM Studio | 2 modelos | LM Studio cerrado o sin modelos → [Problemas frecuentes](08-problemas-frecuentes.md#lm-studio-sin-conexión) |
| DAX · API / interfaz | Sin conexión | **Es normal**: son los agentes opcionales (OpenJarvis) |

Escribe «hola» en la caja de mensaje. Si responde, **ya está**. 🎉

### Paso 7 (opcional) · Pasa los tests

```powershell
cd app\backend
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```

Debe terminar con `151 passed`. Los tests no necesitan el modelo: simulan sus respuestas.

## Dónde guarda Nodo tus datos

| Qué | Dónde |
|---|---|
| Conversaciones, memoria, documentos y laboratorios | `database/nodo.db` (SQLite) |
| Archivos para la base de conocimiento | `shared/knowledge/` |
| Archivos `.pkt` generados | `projects/packet-tracer/` |
| Registros de arranque | `%LOCALAPPDATA%\Nodo\logs\` |

Ninguna de estas carpetas se sube a GitHub (están en `.gitignore`).

> **¿Vienes de una versión anterior?** El proyecto se llamó ADRIA. Nodo sigue usando tu base `database/adria_ai.db` si es la única que existe, acepta las variables antiguas `ADRIA_*` (las nuevas `NODO_*` tienen prioridad) y lee las conversaciones guardadas con el formato antiguo. No tienes que migrar nada.

---

| ← [Anterior: Bienvenida](README.md) | [🏠 Índice](README.md) | [Siguiente: Primer vistazo](02-primer-vistazo.md) → |
|:---|:---:|---:|
