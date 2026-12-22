🌐 **Español** · [English](../en/05-ccna-labs.md) · 📍 Paso 5 de 8 · [🏠 Índice](README.md)

# 5. Laboratorios CCNA

Nodo genera laboratorios del **CCNA 200-301 v2.0**, los **valida con código**, te los da listos para Packet Tracer y te **pone nota** a partir de la salida de tus comandos `show`.

Entra desde el menú lateral: **Herramientas → Laboratorios CCNA** (o `http://127.0.0.1:3000/labs`).

## La guía de 4 pasos

La propia página te guía. Cada paso se marca solo cuando está hecho:

<p align="center"><img src="../img/labs-guia.png" alt="Guía de 4 pasos de la página de laboratorios" width="100%"></p>

| Paso | Qué haces |
|:---:|---|
| **1** | Comprobar que el modelo local está listo. |
| **2** | Generar un laboratorio: pulsa un ejemplo o describe el tuyo en **Nuevo laboratorio**. |
| **3** | Hacerlo en Packet Tracer y pegar la salida de los `show` para que te corrija. |
| **4** | *(Opcional)* **Mejora con ejemplos**: Nodo genera laboratorios en segundo plano y guarda los que salen bien para hacerlo mejor la próxima vez. |

> **«Funciona sin IA»** en una tarjeta significa que esa red la construye el diseñador por reglas aunque el modelo esté apagado. Cómo lo hace: [paso 6](06-generacion-de-redes.md).

## Paso a paso: tu primer laboratorio

### 1 · Genera
Pulsa **«Oficina con router-on-a-stick»** o escribe tu petición, por ejemplo: *«Oficina de 40 usuarios con router-on-a-stick, DHCP, SSH y red de invitados aislada»*. Tarda de segundos a un par de minutos.

También puedes pedirlo **desde el chat** (perfil General o CyberLab): *«Genera un laboratorio CCNA de VLAN para Packet Tracer»*. Nodo lo crea y te deja el enlace.

### 2 · Lee el enunciado
La pestaña **Enunciado** tiene el escenario, los objetivos, los temas del CCNA que toca (las etiquetas de arriba: 2.1, 4.1…), los equipos, el cableado, el direccionamiento y las tareas.

<p align="center"><img src="../img/laboratorio.png" alt="Enunciado de un laboratorio generado" width="100%"></p>

Botones útiles:
- **Descargar guía (.md)**: el enunciado en Markdown.
- **Descargar kit Packet Tracer (.zip)**: guía, **diagrama de la topología (`topologia.svg`)**, tabla de direccionamiento (CSV) y configuraciones iniciales de cada equipo.

### 3 · Móntalo en Packet Tracer
- **Con el módulo de Packet Tracer** (recomendado): Nodo crea el `.pkt` por ti, con los equipos colocados por capas y cableados. Configuración en [Crear el `.pkt` automáticamente](#crear-el-pkt-automáticamente).
- **A mano**: monta la red siguiendo `topologia.svg` y la tabla de cableado del kit.

### 4 · Que te corrija
En la pestaña **Corregir (pegar salidas)**, Nodo te dice qué comando ejecutar en cada equipo. Pega la salida y pulsa corregir: te da nota por tarea.

<p align="center"><img src="../img/lab-corregir.png" alt="Pestaña Corregir con los comandos show de cada equipo" width="100%"></p>

Con el módulo de Packet Tracer abierto, **Corregir ahora** lo hace solo: ejecuta los `show` en tus routers y switches sin que copies nada.

**¿Cómo corrige?** Hay dos tipos de comprobaciones:
- **auto**: las crea Nodo con código a partir de la tabla de direccionamiento y las VLAN (`show ip interface brief`, `show vlan brief`). No dependen de la IA.
- **IA**: las propone el modelo. Si una falla y crees que lo tienes bien, revísala en **Solución**.

Un tema cuenta como dominado con **80 % o más**; lo ves en el panel **Progreso**, a la izquierda.

### 5 · Mira la solución (cuando quieras)
La pestaña **Solución** está oculta hasta que pulsas **Mostrar solución**. Tiene la configuración completa de cada equipo:

<p align="center"><img src="../img/lab-solucion.png" alt="Configuración de solución de un router" width="100%"></p>

## Modo troubleshooting
En **Ajustes opcionales** puedes pedir que la red **venga con averías**: una VLAN equivocada, un trunk podado, un `ip helper-address` que falta, HSRP mal configurado, un área OSPF errónea, un NAT incompleto… Tu trabajo es encontrarlas y arreglarlas, como en un trabajo real.

## Crear el `.pkt` automáticamente

Nodo usa la API oficial de **Script Modules** de Packet Tracer 9.0:

1. Con Nodo arrancado, abre Packet Tracer → **Extensions → Scripting → Configure PT Script Modules**.
2. Crea un módulo y pega en **Script Engine** el contenido de [`projects/packet-tracer/nodo-pt-bridge.js`](../../projects/packet-tracer/nodo-pt-bridge.js).
3. Activa los permisos **Application, IPC, File Operations, Get Network Info** y **Change Network Info**, y marca **On Startup** (o pulsa **Launch**).
4. Deja abierto el módulo **«Nodo — Generador Packet Tracer»** (si lo pegaste antes del cambio de nombre se llamará «ADRIA — Generador Packet Tracer» y sigue funcionando). Debe decir que está conectado y esperando.
5. Genera un laboratorio: el módulo lo recoge, crea la topología, aplica las configuraciones iniciales y guarda `projects/packet-tracer/nodo-<id>.pkt`. Nodo comprueba que el archivo existe antes de darlo por hecho.

> El puente solo acepta conexiones desde tu propio PC (*loopback*). No borra equipos que ya tengas abiertos, y cada laboratorio usa un archivo nuevo para no sobrescribir nada.
> Si actualizas Nodo, **vuelve a pegar** `nodo-pt-bridge.js` en el módulo: Packet Tracer guarda su propia copia.

## Containerlab o CML (equipos IOS reales)

Si tienes Linux o **WSL2 con Docker**, Containerlab y las imágenes **Cisco IOL** (vienen con Cisco Modeling Labs, también en la versión gratuita):

1. Genera el laboratorio con la plataforma **Containerlab / CML (IOL)**.
2. Descarga el ZIP y despliégalo: `sudo containerlab deploy -t lab.clab.yml`.
3. Pega la salida de `sudo containerlab inspect -t lab.clab.yml --format json` en **Laboratorio en vivo** para rellenar las IP de gestión.
4. **Desplegar configuración inicial** carga la configuración de partida (con las averías, si las pediste).
5. **Corregir en vivo**: Nodo entra por SSH, ejecuta los `show` y te pone nota.

> **Seguridad:** Nodo solo se conecta a IP privadas, de *loopback* o *link-local*, nunca a equipos de Internet. Las credenciales viajan en cada petición y no se guardan.

## Opciones avanzadas

| Variable de entorno | Por defecto | Para qué |
|---|---|---|
| `NODO_LABS_MAX_TOKENS` | 12000 | Tokens máximos de la respuesta del modelo |
| `NODO_LABS_TIMEOUT` | 900 | Segundos de espera al modelo |
| `NODO_LABS_TEMPERATURE` | 0.4 | Creatividad del modelo al generar |
| `NODO_IOL_IMAGE` / `NODO_IOL_L2_IMAGE` | `vrnetlab/cisco_iol:17.12.01` / `…:L2-17.12.01` | Imágenes de Containerlab |
| `NODO_LAB_PASSWORD` | contraseña de práctica | La que llevan los laboratorios generados (`enable secret`, usuario `admin`). Es solo para prácticas |

Las variables antiguas con prefijo `ADRIA_` (de antes del cambio de nombre) siguen funcionando; si están las dos, manda la `NODO_`.

---

| ← [Anterior: Memoria, documentos y ajustes](04-memoria-documentos-y-ajustes.md) | [🏠 Índice](README.md) | [Siguiente: Cómo genera redes de verdad](06-generacion-de-redes.md) → |
|:---|:---:|---:|
