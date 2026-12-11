# Laboratorios CCNA en ADRIA AI

ADRIA genera laboratorios del **CCNA 200-301 v2.0** con el modelo local, los **valida con código** (sin IA) y te **corrige** a partir de la salida de los comandos `show`, ya sea pegándola o conectándose a tus equipos de laboratorio.

> El CCNA v1.1 se puede examinar hasta el 2 de febrero de 2027; desde el 3 de febrero solo existe el v2.0. El temario está en `cyberlab/knowledge/ccna_200-301_v2.json`.

## Puesta en marcha

1. Instala la dependencia nueva del backend:
   ```powershell
   cd D:\ADRIA-AI\app\backend
   .\.venv\Scripts\pip install netmiko
   ```
2. En LM Studio, carga el modelo con **16k de contexto o más** (un laboratorio ocupa varios miles de tokens; con 4k se corta).
3. Reinicia ADRIA (backend y frontend) y entra en **Laboratorios CCNA** desde el menú lateral, o en `http://127.0.0.1:3000/labs`.

También puedes pedir desde el chat algo explícito, por ejemplo: «Genera un laboratorio CCNA de VLAN para Cisco Packet Tracer». ADRIA lo genera, valida, guarda y añade un enlace para abrirlo. Los laboratorios de Packet Tracer también se ponen en cola para crear un `.pkt` nativo cuando el puente local está activo.

## Creación nativa en Packet Tracer

El puente usa la API oficial de Script Modules de Packet Tracer 9.0. El módulo consulta la cola local, crea la topología y aplica las configuraciones iniciales del laboratorio; conserva las tareas y la solución oculta para que puedas practicar. Tras guardar, ADRIA verifica que el archivo `.pkt` exista antes de marcar el trabajo como completado.

1. Inicia el backend de ADRIA en `http://127.0.0.1:8000`.
2. En Packet Tracer, abre **Extensions > Scripting > Configure PT Script Modules**, crea o edita un módulo y pega en su pestaña Script Engine el contenido de `projects/packet-tracer/adria-pt-bridge.js`. Habilita Application, IPC, File Operations, Get Network Info y Change Network Info; selecciona **On Startup** (o ejecútalo con **Launch**).
3. Deja abierto el módulo **ADRIA — Generador Packet Tracer**. Su estado debe indicar que está conectado y esperando laboratorios.
4. Pide el laboratorio desde el chat. El trabajo queda en cola si Packet Tracer todavía no está conectado; el módulo lo recogerá al iniciarse.
5. El `.pkt` se guarda en `projects/packet-tracer/adria-<id>.pkt`. El módulo informa el resultado. Si la API de Packet Tracer rechaza una interfaz, un comando o el guardado, ADRIA informa del error y no marca el archivo como creado.

El puente solo acepta conexiones de loopback y los trabajos se crean únicamente para Packet Tracer. El módulo añade dispositivos al espacio lógico activo, no borra los existentes y falla explícitamente si un nombre ya está ocupado. Admite enlaces Ethernet directos; enlaces serie y otros tipos de cable deben añadirse en Packet Tracer. Para evitar sobreescribir un archivo abierto, cada trabajo usa una ruta única.

## Cómo funciona

1. Eliges hasta 4 temas, la dificultad, la plataforma y si quieres **modo troubleshooting** (la red trae averías).
2. El modelo devuelve el laboratorio en JSON con un esquema fijo.
3. El validador (`app/backend/labs/validator.py`) comprueba subredes, máscaras, wildcards, gateways, IPs duplicadas, VLAN, interfaces de cada plataforma y comandos IOS.
4. Si hay errores, se los devuelve al modelo para que los corrija (hasta 2 rondas). Los que queden se muestran en la página: no te fíes de un laboratorio con errores.
5. La solución, las averías y lo que esperan las comprobaciones quedan ocultos hasta que pulses «Mostrar solución».

## Infraestructuras grandes (diseño por intención)

Un modelo de 9B no puede escribir sin errores 50 configuraciones IOS. Por eso, cuando la petición es grande (sedes, campus, más de 10 equipos o 20 usuarios, o «Tamaño de la red: Grande»), la IA solo rellena una **intención** corta: sedes, departamentos, usuarios, tipo de core, redundancia, enrutamiento y servicios. Después `labs/design.py` construye la red de forma determinista:

- Plan VLSM sin solapes, VLAN por departamento, servidores (90) y gestión (99).
- Switches 2960 de acceso, cores 3650 con SVI o router-on-a-stick. Con redundancia: dos cores, HSRP y EtherChannel LACP, con raíz Rapid PVST+.
- DHCP en el router de sede con `ip helper-address`, OSPF de área 0 o rutas estáticas con flotantes, y router de borde con PAT hacia un ISP.
- SSH, port-security y ACL que aísla a los invitados.
- Tareas y comprobaciones automáticas y, en modo troubleshooting, averías reales (VLAN equivocada, trunk podado, helper ausente, HSRP mal configurado, área OSPF errónea, NAT incompleto…).

Si el modelo local no está arrancado, la red se diseña igualmente con reglas a partir del texto, con nombres genéricos. Límites: 8 sedes, 20 switches de acceso por sede y 240 PCs dibujados. Los equipos se colocan por capas (`labs/layout.py`): Internet, routers, cores, acceso y PCs.

## Autoentrenamiento CCNA

ADRIA no cambia los pesos del modelo: aprende de su experiencia (`labs/selftrain.py`).

- **Errores frecuentes:** cada error que el validador le encuentra se normaliza y se cuenta por tema. Antes de generar, se le recuerdan los más repetidos.
- **Ejemplos buenos:** lo que sale sin errores se guarda como ejemplo. Cuantas menos reparaciones necesitó, mayor es su calidad, y la nota del alumno la sube (≥ 80) o la baja (< 50). Se le enseñan los 2 mejores del tema.
- **Bucle:** el panel «Autoentrenamiento CCNA» (o `POST /api/labs/selftrain/start`) genera laboratorios en segundo plano. Empieza por los temas con más errores y menos ejemplos, e incluye redes grandes. Necesita LM Studio u Ollama encendido y se detiene solo si no hay modelo.
- **Dataset:** `GET /api/labs/selftrain/dataset` exporta los ejemplos en JSONL (formato chat) para un fine-tuning QLoRA real. Merece la pena a partir de unos 200 ejemplos.

## Corrección en directo desde Packet Tracer

Con el `.pkt` del laboratorio abierto y el módulo de ADRIA activo, la pestaña **Corregir** tiene dos opciones: **Corregir ahora** y **Corregir solo cada minuto**.

- ADRIA pone en cola las comprobaciones: las mismas que usa el corrector, solo en routers y switches.
- El módulo las recoge y ejecuta cada `show` con `enterCommand` por la línea IPC del equipo, sin tocar tu consola. Después devuelve las salidas y ADRIA pone la nota por tarea.
- Las comprobaciones automáticas solo se guardan como intento cuando el laboratorio llega al 100 %. Las manuales se guardan siempre.
- Los PCs no admiten comandos desde el módulo: lo suyo se comprueba a través de los routers y switches.
- **Tras actualizar ADRIA hay que volver a pegar `projects/packet-tracer/adria-pt-bridge.js` en el módulo de Packet Tracer**, que guarda su propia copia del script.

## Plantilla de modelos

Para crear el `.pkt` sin abrir Packet Tracer, `pktbuilder` necesita una plantilla con un equipo de cada modelo (ISR4331, 2911, 2960, 3650, PC y servidor). Si falta, ADRIA encarga al módulo que guarde `plantilla.pkt` la próxima vez que Packet Tracer esté abierto con el puente (`POST /api/labs/packet-tracer/template`). Desde entonces, los laboratorios se crean directamente. El módulo ya no aborta un laboratorio por una línea que Packet Tracer no acepte: la anota en el resultado del trabajo e intenta poner la IP de los PCs.

## Corrección

- **Comprobaciones «auto»**: las crea ADRIA a partir de la tabla de direccionamiento y las VLAN (`show ip interface brief`, `show vlan brief`). No dependen de la IA.
- **Comprobaciones «IA»**: las propone el modelo. Pueden estar mal planteadas; si una falla y crees que lo tienes bien, revísala en la pestaña Solución.
- La nota y el progreso por dominio se guardan en `database/adria_ai.db` (tablas `labs` y `lab_attempts`). Un tema cuenta como dominado con una nota de 80% o más.

## Plataformas

### Packet Tracer
El ZIP sigue disponible como alternativa para obtener la guía, el diagrama SVG, el direccionamiento y las configuraciones iniciales. Para crear el archivo nativo automáticamente, configura el puente descrito arriba. Haz el laboratorio y pega la salida de los `show` en la pestaña «Corregir»; Packet Tracer no admite conexiones SSH desde fuera, así que no hay corrección en vivo.

### Containerlab o CML (fase 2)
Necesitas Linux o **WSL2 con Docker**, Containerlab y las imágenes **Cisco IOL** (vienen con Cisco Modeling Labs, incluida la versión gratuita, y se preparan con vrnetlab).

1. Genera el laboratorio con plataforma **Containerlab / CML (IOL)**.
2. Descarga el ZIP y despliégalo: `sudo containerlab deploy -t lab.clab.yml`
3. Ejecuta `sudo containerlab inspect -t lab.clab.yml --format json` y pega la salida en la pestaña «Laboratorio en vivo» para rellenar las IPs de gestión.
4. **Desplegar configuración inicial** carga la configuración de partida (con las averías, en modo troubleshooting).
5. Haz el laboratorio y pulsa **Corregir en vivo**: ADRIA entra por SSH, ejecuta los `show` y te pone nota.

Nombres de imagen por defecto: `vrnetlab/cisco_iol:17.12.01` y `vrnetlab/cisco_iol:L2-17.12.01`. Si las tuyas se llaman distinto, define `ADRIA_IOL_IMAGE` y `ADRIA_IOL_L2_IMAGE` antes de arrancar el backend.

Con CML o GNS3 también puedes usar la corrección en vivo: escribe a mano la IP de gestión de cada equipo.

## Seguridad

- ADRIA solo se conecta a IPs privadas, de loopback o link-local. Nunca a equipos de Internet.
- Las credenciales viajan en cada petición y no se guardan.
- El despliegue de configuración exige confirmarlo explícitamente.

## Variables de entorno opcionales

| Variable | Por defecto | Para qué |
|---|---|---|
| `ADRIA_LABS_MAX_TOKENS` | 12000 | Tokens máximos de la respuesta del modelo |
| `ADRIA_LABS_TIMEOUT` | 900 | Segundos de espera al modelo |
| `ADRIA_LABS_TEMPERATURE` | 0.4 | Creatividad del modelo al generar |

## Tests

```powershell
cd D:\ADRIA-AI\app\backend
.\.venv\Scripts\python -m pytest tests
```
