<p align="center"><img src="docs/img/nodo-banner.png" alt="Nodo: diseña y valida laboratorios CCNA para Packet Tracer, con IA en local" width="100%"></p>

# Nodo

🌐 [English](README.md) · **Español**

[![CI](https://github.com/AJulianSec/nodo-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/AJulianSec/nodo-assistant/actions/workflows/ci.yml) [![CodeQL](https://github.com/AJulianSec/nodo-assistant/actions/workflows/codeql.yml/badge.svg)](https://github.com/AJulianSec/nodo-assistant/actions/workflows/codeql.yml) ![Tests](https://img.shields.io/badge/tests-151-brightgreen) ![Licencia PolyForm Strict](https://img.shields.io/badge/licencia-PolyForm%20Strict-blue)

> Asistente de IA local para redes, sistemas y ciberseguridad. Todo funciona en tu PC: el modelo, las conversaciones, la memoria y los documentos no salen de tu máquina.

Nodo **no es un modelo de IA entrenado desde cero**. Es el sistema que hay alrededor de un modelo abierto (Qwen3.5 9B, ejecutado en local con LM Studio): instrucciones por perfil, herramientas que el modelo puede llamar, búsqueda en tus documentos (RAG), memoria a largo plazo y comprobaciones con código de lo que genera. Su punto fuerte son las redes y el **CCNA 200-301**: genera, valida y corrige laboratorios de Packet Tracer.

> 📚 **Documentación paso a paso** (instalación, uso, laboratorios y cómo funciona por dentro, con capturas): **[Español](docs/es/README.md)** · **[English](docs/en/README.md)**

<p align="center"><img src="docs/img/topologia-3-sedes.png" alt="Red de 3 sedes generada y validada por Nodo" width="100%"></p>
<p align="center"><i>Red de 3 sedes generada por Nodo a partir de una frase: 51 equipos, 2039 líneas IOS y 0 errores de validación. <a href="docs/es/06-generacion-de-redes.md">Cómo lo hace</a>.</i></p>

<p align="center"><img src="docs/img/demo-laboratorio.gif" alt="Demo: se escribe una frase, Nodo genera el laboratorio y la red de tres sedes se abre en Packet Tracer" width="100%"></p>
<p align="center"><i>Grabación real con la espera acortada: la frase, unos 60 segundos de IA local y el laboratorio listo. Al final, el <code>.pkt</code> de esa misma red abierto en Packet Tracer (grabado aparte), con la plantilla de equipos 2911, 2960 y 3650.</i></p>

## Cómo funciona

| Capa | Qué hace | Origen |
|---|---|---|
| Modelo | Entiende y redacta el texto | Qwen3.5 9B, modelo abierto ya entrenado |
| Perfiles | Le dicen cómo comportarse: general, tutor, SOC, CyberLab... | Este proyecto |
| Herramientas | Calculan y validan con código: subredes, configuraciones IOS, fechas... | Este proyecto |
| RAG | Busca en tus apuntes antes de responder (BM25 + embeddings) | Este proyecto |
| Memoria | Guarda lo que confirmas con «Guardar» | Este proyecto |
| Laboratorios | Genera el lab, lo valida, lo repara y crea el `.pkt` | Este proyecto |

El modelo se equivoca en cálculos y detalles; por eso todo lo comprobable (subredes, VLAN, configuraciones) lo verifica código, no el modelo.

## En imágenes

Capturas reales de Nodo funcionando en local con Qwen3.5 9B. Los apuntes, recuerdos y preguntas son de demostración.

**Subredes con herramientas.** El modelo no calcula de cabeza: llama a la calculadora de subredes y presenta el resultado del código.

![Chat dividiendo 192.168.10.0/24 con VLSM usando la herramienta de subredes](docs/img/chat-subredes.png)

**Revisión de configuraciones IOS (perfil CyberLab).** El validador detecta la ACL mal ordenada, la contraseña en claro y Telnet; el modelo lo explica.

![CyberLab revisando una configuración de router con el validador IOS](docs/img/validador-ios.png)

**Análisis de logs (perfil SOC).** Lee un `auth.log` con fuerza bruta SSH y monta la línea temporal y el veredicto.

![Análisis de un log de SSH con intentos fallidos y un acceso aceptado](docs/img/analisis-logs.png)

**Memoria y base de conocimiento.** Lo que Nodo recuerda de ti y los apuntes en los que busca antes de responder, todo visible y borrable.

![Ajustes con herramientas, memoria y documentos indexados](docs/img/memoria-conocimiento.png)

**Laboratorios CCNA.** Un laboratorio generado y validado: objetivos, cableado, direccionamiento, corrección con salidas `show` y el `.pkt` para Packet Tracer.

![Laboratorio de router-on-a-stick generado por Nodo](docs/img/laboratorio.png)

## Qué hace hoy

| Capacidad | Cómo funciona |
|---|---|
| **Chat** | Streaming, historial, dos perfiles (General y CyberLab), adjuntos PDF/DOCX/XLSX/PPTX/ZIP e imágenes. |
| **Herramientas** | El modelo decide cuándo usarlas: calculadora exacta, calculadora de subredes IPv4/IPv6 (con división en subredes), **validador de configuraciones IOS** (ACL mal ordenadas, NAT, SSH, wildcards, subredes solapadas y consejos de bastionado; `labs/config_audit.py`), búsqueda en tus documentos, memoria y fecha. Opcional: búsqueda web y lectura de páginas (desactivado por defecto). |
| **Memoria** | Cuando le dices «recuerda que…», Nodo te propone el recuerdo y se guarda al pulsar «Guardar»; luego lo usa en todas las conversaciones. Se ven y se borran en Ajustes. |
| **Base de conocimiento (RAG)** | Sube apuntes y PDFs desde Ajustes o déjalos en `shared/knowledge/`. Búsqueda híbrida: BM25 (SQLite FTS5) + embeddings locales (`nomic-embed` en LM Studio), combinadas con Reciprocal Rank Fusion. Los fragmentos relevantes se añaden solos a la respuesta. |
| **Laboratorios CCNA** | Genera laboratorios, los valida con código (subredes, VLAN, IOS), los repara, te corrige con las salidas `show` y crea `.pkt` nativos en Packet Tracer. Ver la [guía de laboratorios](docs/es/05-laboratorios-ccna.md). |
| **Mejora con ejemplos** | Cada laboratorio deja ejemplos y errores frecuentes que se usan como ejemplos en los siguientes (*few-shot*). No cambia los pesos del modelo; exporta un dataset JSONL para un fine-tuning QLoRA cuando haya ≥ 200 ejemplos. |
| **Agentes** | Integración con OpenJarvis (agentes, voz). |

## Arquitectura

```
app/backend/     FastAPI (Python 3.13)
  main.py          chat, conversaciones, modelos y ajustes
  chat_attachments.py  adjuntos del chat: límites de ZIP y extracción de texto
  local_services.py    estado de LM Studio/Ollama y OpenJarvis (APIRouter)
  assistant/       memoria, base de conocimiento y herramientas del chat
  labs/            generador, validador y corrector de laboratorios CCNA
  tests/           pytest (151 tests)
app/frontend/    Next.js 16 + React 19
bench/           banco de pruebas con nota automática
scripts/         arranque y autoentrenamiento
shared/knowledge carpeta de documentos para la base de conocimiento
database/        SQLite (conversaciones, memoria, conocimiento, labs)
```

Modelo por defecto: **Qwen3.5 9B** en LM Studio (16k de contexto) y `text-embedding-nomic-embed-text-v1.5` para los embeddings.

## Puesta en marcha

Guía completa, probada desde un clon limpio: [docs/es/01-instalacion.md](docs/es/01-instalacion.md). En resumen:

1. En LM Studio, descarga `qwen3.5-9b` y `text-embedding-nomic-embed-text-v1.5`.
2. Prepara el backend y la interfaz: `cd app\backend; python -m venv .venv; .\.venv\Scripts\python -m pip install -r requirements.txt` y `cd ..\frontend; npm ci; npx next build`.
3. Arranca todo: `powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1` (añade `-ConOpenJarvis` solo si vas a usar los agentes y la voz)
4. Abre http://127.0.0.1:3000

Tras cambiar el frontend: `cd app\frontend; npx next build`.

## Medir si mejora

```powershell
app\backend\.venv\Scripts\python bench\run_bench.py                    # sistema completo
app\backend\.venv\Scripts\python bench\run_bench.py --sin-herramientas # para comparar
```

Banco básico: 31 preguntas en 9 categorías (subredes, teoría CCNA, cálculo, razonamiento, cultura general, honestidad, documentos, memoria), corregidas automáticamente. Banco difícil (`--banco dificil`, 32 preguntas): VLSM encadenado, depurar configuraciones, trampas de examen, SOC, honestidad y prompt injection. Usa una base de datos temporal y guarda cada resultado en `bench/resultados/`. Pásalo antes y después de cada cambio importante.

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

## Generar ejemplos en bloque

```powershell
powershell -ExecutionPolicy Bypass -File scripts\autoentrenar.ps1 -Rondas 60
```

Con el backend encendido, genera laboratorios de todo el temario en segundo plano. Déjalo una noche.

## Tests

```powershell
cd app\backend
.\.venv\Scripts\python -m pip install -r requirements-dev.txt   # añade pytest
.\.venv\Scripts\python -m pytest -q                              # 151 passed
```

## Límites conocidos

- Un modelo de 9B razona bastante peor que un modelo frontera: las herramientas compensan los cálculos, no el razonamiento largo.
- 16k tokens de contexto: las conversaciones largas pierden los mensajes antiguos (se envían los 30 últimos).
- Sin autenticación: pensado solo para `localhost`. No expongas los puertos 8000 ni 3000 a la red.
- El backend rechaza cabeceras `Host` ajenas (anti DNS rebinding) y peticiones POST/PUT/DELETE con un `Origin` que no sea la propia interfaz (anti CSRF). Ver `app/backend/security/local_guard.py`; se amplía con `ADRIA_ALLOWED_HOSTS` y `ADRIA_ALLOWED_ORIGINS`.
- OpenJarvis (:8001) no tiene estas defensas y expone herramientas como `shell_exec`: arráncalo solo cuando lo uses (`start-local.ps1 -ConOpenJarvis`).
- Contra prompt injection: Nodo solo *propone* recuerdos y tú los confirmas con «Guardar»; el texto de documentos y webs entra en el prompt entre marcas `DATOS_NO_CONFIABLES` con un id aleatorio (`app/backend/security/untrusted.py`). Reduce el riesgo, no lo elimina.
- Dependencias: `app/backend/requirements.lock` fija las versiones exactas probadas. Audítalas con `powershell -ExecutionPolicy Bypass -File scripts\auditar-dependencias.ps1`.
- La búsqueda semántica recorre los vectores en Python puro: va bien hasta unas decenas de miles de fragmentos.

## Próximos pasos

- Fine-tuning QLoRA con el dataset de «Mejora con ejemplos» cuando haya ≥ 200 ejemplos buenos.
- Resumen automático de conversaciones largas para no perder contexto.
- Ejecución de código Python en un sandbox real.
- Seguir partiendo `main.py`: conversaciones y conocimiento en sus propios routers.

## Seguridad

Si encuentras una vulnerabilidad, no abras un issue público: sigue [SECURITY.md](SECURITY.md).

## Uso responsable

Nodo es para aprender y para laboratorios. Conéctalo solo a equipos y redes tuyos o que tengas permiso por escrito para administrar, y revisa cada configuración antes de aplicarla.

No es aceptable usar este proyecto para actividades ilegales o dañinas. El permiso para usar el código no es permiso para acceder a sistemas ajenos. Eres responsable del uso que hagas.

## Licencia

[PolyForm Strict 1.0.0](LICENSE) ([página oficial](https://polyformproject.org/licenses/strict/1.0.0)). Gratis para uso no comercial. No puedes venderlo, redistribuirlo, modificarlo ni crear obras nuevas a partir de él. El código es público para leerlo y aprender, pero esta no es una licencia de código abierto.

Las versiones publicadas antes del 28 de diciembre de 2026 salieron con la licencia MIT y la conservan. Las dependencias de terceros mantienen sus propias licencias.

> El proyecto empezó llamándose ADRIA. Las instalaciones antiguas siguen funcionando sin cambios: Nodo acepta las variables `ADRIA_*`, su base de datos `adria_ai.db` y su tarea programada ([detalles](docs/es/01-instalacion.md)).
