# ADRIA AI

Asistente personal que funciona **entero en tu PC**: el modelo, las conversaciones, la memoria y los documentos no salen de tu máquina. Está especializado en redes y en el **CCNA 200-301**.

## Qué hace hoy

| Capacidad | Cómo funciona |
|---|---|
| **Chat** | Streaming, historial, dos perfiles (General y CyberLab), adjuntos PDF/DOCX/XLSX/PPTX/ZIP e imágenes. |
| **Herramientas** | El modelo decide cuándo usarlas: calculadora exacta, calculadora de subredes IPv4/IPv6 (con división en subredes), búsqueda en tus documentos, memoria y fecha. Opcional: búsqueda web y lectura de páginas (desactivado por defecto). |
| **Memoria** | ADRIA guarda datos duraderos cuando le dices «recuerda que…» y los usa en todas las conversaciones. Se ven y se borran en Ajustes. |
| **Base de conocimiento (RAG)** | Sube apuntes y PDFs desde Ajustes o déjalos en `shared/knowledge/`. Búsqueda híbrida: BM25 (SQLite FTS5) + embeddings locales (`nomic-embed` en LM Studio), combinadas con Reciprocal Rank Fusion. Los fragmentos relevantes se añaden solos a la respuesta. |
| **Laboratorios CCNA** | Genera laboratorios, los valida con código (subredes, VLAN, IOS), los repara, te corrige con las salidas `show` y crea `.pkt` nativos en Packet Tracer. Ver [docs/LABORATORIOS.md](docs/LABORATORIOS.md). |
| **Autoentrenamiento** | Cada laboratorio deja ejemplos y errores frecuentes que mejoran los siguientes. No cambia los pesos del modelo; exporta un dataset JSONL para un fine-tuning QLoRA cuando haya ≥ 200 ejemplos. |
| **Agentes** | Integración con OpenJarvis (agentes, voz). |

## Arquitectura

```
app/backend/     FastAPI (Python 3.13)
  main.py          chat, conversaciones, modelos, ajustes, OpenJarvis
  assistant/       memoria, base de conocimiento y herramientas del chat
  labs/            generador, validador y corrector de laboratorios CCNA
  tests/           pytest (100 tests)
app/frontend/    Next.js 16 + React 19
bench/           banco de pruebas con nota automática
scripts/         arranque y autoentrenamiento
shared/knowledge carpeta de documentos para la base de conocimiento
database/        SQLite (conversaciones, memoria, conocimiento, labs)
```

Modelo por defecto: **Qwen3.5 9B** en LM Studio (16k de contexto) y `text-embedding-nomic-embed-text-v1.5` para los embeddings.

## Puesta en marcha

1. En LM Studio, descarga `qwen3.5-9b` y `text-embedding-nomic-embed-text-v1.5`.
2. Arranca todo: `powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1`
3. Abre http://127.0.0.1:3000

Tras cambiar el frontend: `cd app\frontend; npx next build`.

## Medir si mejora

```powershell
app\backend\.venv\Scripts\python bench\run_bench.py                    # sistema completo
app\backend\.venv\Scripts\python bench\run_bench.py --sin-herramientas # para comparar
```

31 preguntas en 9 categorías (subredes, teoría CCNA, cálculo, razonamiento, cultura general, honestidad, documentos, memoria), corregidas automáticamente. Usa una base de datos temporal y guarda cada resultado en `bench/resultados/`. Pásalo antes y después de cada cambio importante.

## Autoentrenamiento

```powershell
powershell -ExecutionPolicy Bypass -File scripts\autoentrenar.ps1 -Rondas 60
```

Con el backend encendido, genera laboratorios de todo el temario en segundo plano. Déjalo una noche.

## Tests

```powershell
cd app\backend; .\.venv\Scripts\python -m pytest -q
```

## Límites conocidos

- Un modelo de 9B razona bastante peor que un modelo frontera: las herramientas compensan los cálculos, no el razonamiento largo.
- 16k tokens de contexto: las conversaciones largas pierden los mensajes antiguos (se envían los 30 últimos).
- Sin autenticación: pensado solo para `localhost`. No expongas los puertos 8000 ni 3000 a la red.
- La búsqueda semántica recorre los vectores en Python puro: va bien hasta unas decenas de miles de fragmentos.

## Próximos pasos

- Fine-tuning QLoRA con el dataset del autoentrenamiento cuando haya ≥ 200 ejemplos buenos.
- Resumen automático de conversaciones largas para no perder contexto.
- Ejecución de código Python en un sandbox real.
- Partir `main.py` en routers.
