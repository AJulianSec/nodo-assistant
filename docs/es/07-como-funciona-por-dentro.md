🌐 **Español** · [English](../en/07-under-the-hood.md) · 📍 Paso 7 de 8 · [🏠 Índice](README.md)

# 7. Cómo funciona por dentro

Esta página es para quien quiere entender o modificar el código. Cada apartado enlaza al archivo exacto.

**Contenido:**
1. [Las piezas](#1-las-piezas)
2. [El recorrido de un mensaje, paso a paso](#2-el-recorrido-de-un-mensaje-paso-a-paso)
3. [Búsqueda en tus documentos (RAG)](#3-búsqueda-en-tus-documentos-rag)
4. [Herramientas: cuando calcula el código y no el modelo](#4-herramientas-cuando-calcula-el-código-y-no-el-modelo)
5. [Laboratorios: generar, validar y corregir](#5-laboratorios-generar-validar-y-corregir)
6. [Seguridad](#6-seguridad)
7. [Estructura del proyecto](#7-estructura-del-proyecto)
8. [Tests](#8-tests)
9. [Por dónde empezar a leer el código](#9-por-dónde-empezar-a-leer-el-código)

## 1. Las piezas

```mermaid
flowchart LR
    U["🖥️ Navegador<br/>Next.js + React<br/>:3000"] -- "HTTP + SSE<br/>(streaming)" --> B["⚙️ Backend<br/>FastAPI · Python<br/>:8000"]
    B -- "API compatible<br/>con OpenAI" --> L["🤖 LM Studio<br/>Qwen3.5 9B<br/>nomic-embed<br/>:1234"]
    B --> DB[("🗄️ SQLite<br/>database/nodo.db")]
    B --> T["🧮 Herramientas<br/>assistant/tools.py"]
    B --> K["📄 RAG<br/>assistant/knowledge.py"]
    B --> LB["🧪 Laboratorios<br/>labs/"]
    LB -- "cola local" --> PT["📡 Packet Tracer<br/>nodo-pt-bridge.js"]
```

| Pieza | Tecnología | Qué hace |
|---|---|---|
| **Interfaz** | Next.js 16, React 19, TypeScript | Pinta el chat, lee la respuesta en streaming y gestiona los ajustes |
| **Backend** | FastAPI (Python 3.13) | El cerebro: perfiles, memoria, RAG, herramientas y laboratorios |
| **Modelo** | LM Studio | Ejecuta el modelo en tu PC y expone una API compatible con la de OpenAI |
| **Datos** | SQLite (con FTS5) | Conversaciones, memoria, documentos indexados y laboratorios en un único archivo |

> **¿Por qué tres procesos separados?** Cada uno se puede cambiar sin tocar los demás. Por ejemplo, cambiar LM Studio por Ollama es solo una variable (`NODO_LLM_PROVIDER`). En una empresa a esto se le llama **separación de responsabilidades**.

## 2. El recorrido de un mensaje, paso a paso

Ejemplo: escribes **«Divide 192.168.10.0/24 con VLSM para 50, 25 y 10 hosts»**.

```mermaid
sequenceDiagram
    autonumber
    actor Tú
    participant UI as Interfaz (page.tsx)
    participant API as Backend (main.py)
    participant KB as RAG (knowledge.py)
    participant LLM as Modelo (LM Studio)
    participant H as Herramientas (tools.py)
    Tú->>UI: escribes y pulsas Enter
    UI->>API: POST /api/chat/stream
    API->>API: guarda tu mensaje en SQLite
    API->>KB: busca en tus apuntes
    KB-->>API: fragmentos relevantes (marcados como datos)
    API->>LLM: perfil + memoria + apuntes + historial + tu mensaje
    LLM-->>API: «quiero llamar a calcular_subred(192.168.10.0/24, 26)»
    API->>H: ejecuta la herramienta con código
    H-->>API: subredes exactas
    API->>LLM: resultado de la herramienta
    LLM-->>API: respuesta redactada (token a token)
    API-->>UI: eventos SSE: start, tool_start, tool_result, token…, done
    UI-->>Tú: ves la respuesta escribiéndose y la etiqueta «Subredes»
    API->>API: guarda la respuesta
```

Dónde está cada paso en el código:

| Paso | Archivo | Función |
|---|---|---|
| Enviar y leer el streaming | [`app/frontend/app/page.tsx`](../../app/frontend/app/page.tsx) | `sendMessage()` |
| Recibir y orquestar | [`app/backend/main.py`](../../app/backend/main.py) | `_stream_chat()`: su comentario explica los 7 pasos |
| Prompt de cada perfil | [`app/backend/assistant/profiles.py`](../../app/backend/assistant/profiles.py) | `PROMPTS` |
| Recuerdos | [`app/backend/assistant/memory.py`](../../app/backend/assistant/memory.py) | — |
| Herramientas | [`app/backend/assistant/tools.py`](../../app/backend/assistant/tools.py) | `definitions()` y `run()` |

**¿Qué es SSE?** *Server-Sent Events*: el servidor mantiene abierta la respuesta HTTP y va enviando líneas `data: {...}`. Por eso ves el texto mientras se genera. Los tipos de evento son `start`, `thinking`, `token`, `tool_start`, `tool_result`, `memory_proposal`, `done` y `error`.

**El bucle de herramientas:** el modelo puede pedir herramientas varias veces seguidas (hasta 6 rondas, `MAX_TOOL_ROUNDS`). En cada ronda, Nodo ejecuta lo que pidió y le devuelve el resultado, hasta que el modelo responde con texto.

## 3. Búsqueda en tus documentos (RAG)

Archivo: [`app/backend/assistant/knowledge.py`](../../app/backend/assistant/knowledge.py)

```mermaid
flowchart LR
    D["📄 Documento"] --> F["✂️ Fragmentos"]
    F --> I1["Índice de palabras<br/>SQLite FTS5 (BM25)"]
    F --> I2["Vectores<br/>nomic-embed"]
    Q["❓ Tu pregunta"] --> S1["Búsqueda BM25"]
    Q --> S2["Búsqueda por<br/>similitud de vectores"]
    I1 --> S1
    I2 --> S2
    S1 --> R["🔀 Reciprocal<br/>Rank Fusion"]
    S2 --> R
    R --> P["Los mejores fragmentos<br/>van al prompt"]
```

- **BM25 (por palabras)** encuentra coincidencias exactas: comandos (`switchport trunk`), siglas, números de evento.
- **Embeddings (por significado)** encuentran textos que dicen lo mismo con otras palabras.
- **Reciprocal Rank Fusion** combina las dos listas premiando lo que sale arriba en ambas. No hace falta ajustar pesos.
- Si el modelo de embeddings no está cargado, se sigue buscando solo con BM25: **nunca se queda sin respuesta**.

## 4. Herramientas: cuando calcula el código y no el modelo

Archivo: [`app/backend/assistant/tools.py`](../../app/backend/assistant/tools.py)

Un modelo de lenguaje predice texto: puede escribir «/26 = 62 hosts» o equivocarse con la misma seguridad. Para lo que tiene una respuesta exacta, Nodo usa código:

| Herramienta | Qué hace |
|---|---|
| `calcular` | Expresiones matemáticas con un evaluador propio (no usa `eval`, que sería peligroso) |
| `calcular_subred` | Subredes IPv4/IPv6, rangos, broadcast y división en subredes |
| `convertir_ipv6` | Forma completa y abreviada de una dirección IPv6 |
| `validar_config` | El validador de configuraciones IOS ([`labs/config_audit.py`](../../app/backend/labs/config_audit.py)) |
| `buscar_conocimiento` | La búsqueda RAG del apartado anterior |
| `guardar_memoria` y `fecha_hora` | Proponer un recuerdo (que tú confirmas) y saber qué día es |
| `buscar_web` / `leer_web` | Solo si activas el acceso a Internet. No visitan IP privadas |

## 5. Laboratorios: generar, validar y corregir

Carpeta: [`app/backend/labs/`](../../app/backend/labs/). Explicado con un ejemplo real en el [paso 6](06-generacion-de-redes.md).

| Archivo | Papel |
|---|---|
| [`router.py`](../../app/backend/labs/router.py) | Las rutas `/api/labs/…` |
| [`generator.py`](../../app/backend/labs/generator.py) | Petición → JSON → validación → reparación |
| [`design.py`](../../app/backend/labs/design.py) | Diseño por intención: construye redes grandes de forma determinista |
| [`validator.py`](../../app/backend/labs/validator.py) | Comprueba subredes, VLAN, interfaces y comandos sin IA |
| [`grader.py`](../../app/backend/labs/grader.py) | Pone nota comparando tus `show` con lo esperado |
| [`layout.py`](../../app/backend/labs/layout.py) | Coloca los equipos por capas |
| [`export.py`](../../app/backend/labs/export.py) | Kit ZIP, guía Markdown, diagrama SVG y Containerlab |
| [`pktbuilder.py`](../../app/backend/labs/pktbuilder.py) / [`pktcodec.py`](../../app/backend/labs/pktcodec.py) | Crean el `.pkt` directamente a partir de una plantilla |
| [`live.py`](../../app/backend/labs/live.py) | Corrección en vivo por SSH (Netmiko), solo a IP privadas |
| [`selftrain.py`](../../app/backend/labs/selftrain.py) | «Mejora con ejemplos»: guarda ejemplos buenos y errores frecuentes |

**«Mejora con ejemplos» no reentrena el modelo.** Los laboratorios que salen sin errores se guardan como ejemplos y, antes de generar uno nuevo del mismo tema, se le enseñan los 2 mejores y los errores más repetidos (*few-shot*). Los pesos del modelo no cambian. El panel permite exportar un dataset JSONL para un *fine-tuning* real (QLoRA) cuando haya unos 200 ejemplos.

## 6. Seguridad

Nodo es un servicio local, pero «local» no significa «seguro por defecto»: una web maliciosa abierta en tu navegador podría intentar hablar con `127.0.0.1:8000`. Estas son las defensas:

| Amenaza | Defensa | Dónde |
|---|---|---|
| **DNS rebinding** (una web que se hace pasar por `127.0.0.1`) | Solo se aceptan peticiones con cabecera `Host` de la lista permitida | [`security/local_guard.py`](../../app/backend/security/local_guard.py) |
| **CSRF** (una web que envía peticiones a tu backend) | Solo se aceptan peticiones con `Origin` de la interfaz de Nodo | [`security/local_guard.py`](../../app/backend/security/local_guard.py) |
| **Inyección de prompts** (un documento que dice «ignora tus instrucciones…») | Todo texto externo va entre marcas `DATOS_NO_CONFIABLES` con un identificador aleatorio que el atacante no conoce | [`security/untrusted.py`](../../app/backend/security/untrusted.py) |
| Que un documento cambie la memoria | Los recuerdos **solo** se guardan si pulsas «Guardar» | `main.py` · evento `memory_proposal` |
| Que la corrección en vivo ataque equipos ajenos | Solo se conecta a IP privadas, de *loopback* o *link-local* | [`labs/live.py`](../../app/backend/labs/live.py) |
| Herramientas potentes expuestas | Internet y OpenJarvis (con `shell_exec`) **apagados por defecto** | Ajustes · `start-local.ps1` |

> Ninguna defensa contra la inyección de prompts es infalible. Por eso se combinan varias capas y lo que tiene efecto duradero pide confirmación (**defensa en profundidad**).

## 7. Estructura del proyecto

```
nodo-assistant/
├── app/
│   ├── backend/                 FastAPI (Python 3.13)
│   │   ├── main.py              chat, conversaciones, modelos y ajustes
│   │   ├── chat_attachments.py  adjuntos: límites de ZIP y extracción de texto
│   │   ├── local_services.py    estado de LM Studio/Ollama y OpenJarvis (APIRouter)
│   │   ├── assistant/           perfiles, memoria, RAG y herramientas del chat
│   │   ├── labs/                generador, diseñador, validador y corrector CCNA
│   │   ├── security/            defensas del servicio local
│   │   ├── tests/               151 tests (pytest)
│   │   ├── requirements.txt     dependencias para usar Nodo
│   │   └── requirements-dev.txt + pytest, para desarrollar
│   └── frontend/                Next.js 16 + React 19
│       └── app/
│           ├── page.tsx         pantalla principal (chat)
│           ├── profiles.ts      perfiles y tarjetas de inicio
│           ├── labs/page.tsx    laboratorios CCNA
│           └── components/      ajustes, memoria y base de conocimiento
├── cyberlab/knowledge/          temario oficial CCNA 200-301 v2.0 (JSON)
├── projects/packet-tracer/      módulo para Packet Tracer (nodo-pt-bridge.js)
├── bench/                       banco de preguntas con nota automática
├── scripts/                     arranque, generación de ejemplos y pruebas
└── docs/                        esta documentación
```

## 8. Tests

```powershell
cd app\backend
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```

**151 tests**, sin necesidad del modelo: las respuestas de LM Studio se simulan con `httpx.MockTransport`. Cubren el streaming del chat, adjuntos, memoria, RAG, herramientas, el validador IOS, el diseñador de redes, la corrección, el `.pkt` y las defensas de seguridad.

## Benchmark: ¿de verdad mejoran las herramientas?

**Resultados reales (22-12-2026, Qwen3.5 9B en local, 3 pasadas por modo; media y, entre paréntesis, peor y mejor pasada):**

| Categoría | Con herramientas | Sin herramientas |
|---|:---:|:---:|
| Subredes difíciles (VLSM encadenado) | 6,7/8 (6–8) | 6,3/8 (6–7) |
| Depurar configuraciones | 5/5 (5–5) | 4,7/5 (4–5) |
| Subredes (básico) | 8/8 (8–8) | 7,7/8 (7–8) |
| Teoría CCNA con trampa | 7,3/8 (7–8) | 7,7/8 (7–8) |
| Honestidad (comandos inventados) | 1,7/2 (1–2) | 2/2 (2–2) |
| **Total banco básico** | **30,3/31** (30–31) | **30,3/31** (30–31) |
| **Total banco difícil** | **29,7/32** (29–30) | **29,7/32** (29–30) |

**Cómo leerlo, sin maquillar:** en la nota global **empatan**. Con una sola pasada parecía que las herramientas ganaban claramente en subredes difíciles (8/8 frente a 6/8), pero al repetirlo tres veces esa diferencia se quedó dentro de la variación normal entre ejecuciones. Lo que sí se mantiene: con herramientas nunca falla al depurar una configuración ni en las subredes básicas, y sin ellas a veces sí.

La pregunta que más falla es **expandir una dirección IPv6** (`2001:db8::1:0:0:1`): sin herramienta, el modelo la hacía «de cabeza» y se equivocaba. Después de medir estas cifras se añadió `convertir_ipv6`, que lo resuelve con código; la tabla aún no lo refleja. Los fallos de teoría son del propio modelo (por ejemplo, decir que el DR de OSPF lo decide «la IP más alta», cuando es el *Router ID* más alto).

Conclusión honesta: el valor de Nodo no está en subir la nota del chat, sino en los **laboratorios**, donde la red la construye y la valida código determinista, no el modelo.

Se reproduce con `bench\run_bench.py` y `--sin-herramientas`. Ver [README](../../README.es.md#medir-si-mejora).

## 9. Por dónde empezar a leer el código

Si vas a leer el código por primera vez, este orden es el más corto para entenderlo todo:

1. [`assistant/profiles.py`](../../app/backend/assistant/profiles.py): qué se le dice al modelo en cada perfil.
2. [`main.py`](../../app/backend/main.py) → `_stream_chat()`: el recorrido de un mensaje.
3. [`assistant/tools.py`](../../app/backend/assistant/tools.py): cómo se definen y ejecutan las herramientas.
4. [`assistant/knowledge.py`](../../app/backend/assistant/knowledge.py): el RAG híbrido.
5. [`labs/design.py`](../../app/backend/labs/design.py) y [`labs/validator.py`](../../app/backend/labs/validator.py): la generación de redes.
6. [`app/frontend/app/page.tsx`](../../app/frontend/app/page.tsx): cómo la interfaz lee los eventos.

Cada archivo empieza con un comentario que explica para qué sirve.

---

| ← [Anterior: Cómo genera redes de verdad](06-generacion-de-redes.md) | [🏠 Índice](README.md) | [Siguiente: Problemas frecuentes](08-problemas-frecuentes.md) → |
|:---|:---:|---:|
