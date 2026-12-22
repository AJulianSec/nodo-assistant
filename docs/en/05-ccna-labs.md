🌐 [Español](../es/05-laboratorios-ccna.md) · **English** · 📍 Step 5 of 8 · [🏠 Index](README.md)

# 5. CCNA labs

Nodo generates **CCNA 200-301 v2.0** labs, **validates them with code**, hands them to you ready for Packet Tracer and **grades you** from the output of your `show` commands.

Open it from the side menu: **Herramientas → Laboratorios CCNA** (*Tools → CCNA labs*), or `http://127.0.0.1:3000/labs`.

## The 4-step guide

The page guides you itself. Each step ticks itself off when done:

<p align="center"><img src="../img/labs-guia.png" alt="4-step guide on the labs page" width="100%"></p>

| Step | What you do |
|:---:|---|
| **1** | Check that the local model is ready. |
| **2** | Generate a lab: click an example or describe your own under **Nuevo laboratorio** (*New lab*). |
| **3** | Build it in Packet Tracer and paste your `show` output to get graded. |
| **4** | *(Optional)* **Mejora con ejemplos** (*Improve with examples*): Nodo generates labs in the background and keeps the good ones to do better next time. |

> **«Funciona sin IA»** (*works without AI*) on a card means the rule-based designer builds that network even with the model off. How: [step 6](06-network-generation.md).

## Step by step: your first lab

### 1 · Generate
Click **«Oficina con router-on-a-stick»** (*Office with router-on-a-stick*) or type your request, e.g. *"Office with 40 users, router-on-a-stick, DHCP, SSH and an isolated guest network"*. It takes from seconds to a couple of minutes.

You can also ask **from the chat** (General or CyberLab profile): *"Generate a CCNA VLAN lab for Packet Tracer"*. Nodo creates it and leaves you the link.

### 2 · Read the brief
The **Enunciado** (*Brief*) tab has the scenario, objectives, the CCNA topics covered (the tags at the top: 2.1, 4.1…), devices, cabling, addressing and tasks.

<p align="center"><img src="../img/laboratorio.png" alt="Brief of a generated lab" width="100%"></p>

Useful buttons:
- **Descargar guía (.md)** (*Download guide*): the brief in Markdown.
- **Descargar kit Packet Tracer (.zip)** (*Download Packet Tracer kit*): guide, **topology diagram (`topologia.svg`)**, addressing table (CSV) and each device's initial configuration.

### 3 · Build it in Packet Tracer
- **With the Packet Tracer module** (recommended): Nodo creates the `.pkt` for you, with devices laid out in tiers and cabled. Setup in [Create the `.pkt` automatically](#create-the-pkt-automatically).
- **By hand**: follow `topologia.svg` and the cabling table in the kit.

### 4 · Get graded
In the **Corregir (pegar salidas)** (*Grade, paste output*) tab Nodo tells you which command to run on each device. Paste the output and grade: you get a score per task.

<p align="center"><img src="../img/lab-corregir.png" alt="Grade tab with the show commands for each device" width="100%"></p>

With the Packet Tracer module open, **Corregir ahora** (*Grade now*) does it on its own: it runs the `show` commands on your routers and switches without you copying anything.

**How does it grade?** Two kinds of checks:
- **auto**: Nodo builds them with code from the addressing table and VLANs (`show ip interface brief`, `show vlan brief`). They do not depend on the AI.
- **IA** (*AI*): proposed by the model. If one fails and you think you got it right, check it in **Solución** (*Solution*).

A topic counts as mastered at **80% or more**; see the **Progreso** (*Progress*) panel on the left.

### 5 · See the solution (whenever you want)
The **Solución** tab stays hidden until you press **Mostrar solución** (*Show solution*). It has every device's full configuration:

<p align="center"><img src="../img/lab-solucion.png" alt="Solution configuration of a router" width="100%"></p>

## Troubleshooting mode
Under **Ajustes opcionales** (*Optional settings*) you can ask for the network to **come with faults**: a wrong VLAN, a pruned trunk, a missing `ip helper-address`, misconfigured HSRP, a wrong OSPF area, incomplete NAT… Your job is to find and fix them, as in a real job.

## Create the `.pkt` automatically

Nodo uses Packet Tracer 9.0's official **Script Modules** API:

1. With Nodo running, open Packet Tracer → **Extensions → Scripting → Configure PT Script Modules**.
2. Create a module and paste the contents of [`projects/packet-tracer/nodo-pt-bridge.js`](../../projects/packet-tracer/nodo-pt-bridge.js) into **Script Engine**.
3. Enable the **Application, IPC, File Operations, Get Network Info** and **Change Network Info** permissions and tick **On Startup** (or press **Launch**).
4. Keep the **«Nodo — Generador Packet Tracer»** module open (if you pasted it before the rename it is called «ADRIA — Generador Packet Tracer» and still works). It should say it is connected and waiting.
5. Generate a lab: the module picks it up, builds the topology, applies the initial configurations and saves `projects/packet-tracer/nodo-<id>.pkt`. Nodo checks the file exists before marking it done.

> The bridge only accepts connections from your own PC (*loopback*). It never deletes devices you already have open, and every lab uses a new file so nothing is overwritten.
> After updating Nodo, **paste** `nodo-pt-bridge.js` into the module **again**: Packet Tracer keeps its own copy.

## Containerlab or CML (real IOS devices)

If you have Linux or **WSL2 with Docker**, Containerlab and the **Cisco IOL** images (shipped with Cisco Modeling Labs, including the free tier):

1. Generate the lab with the **Containerlab / CML (IOL)** platform.
2. Download the ZIP and deploy it: `sudo containerlab deploy -t lab.clab.yml`.
3. Paste the output of `sudo containerlab inspect -t lab.clab.yml --format json` into **Laboratorio en vivo** (*Live lab*) to fill in the management IPs.
4. **Desplegar configuración inicial** (*Deploy initial configuration*) loads the starting config (with faults, if you asked for them).
5. **Corregir en vivo** (*Grade live*): Nodo connects over SSH, runs the `show` commands and scores you.

> **Security:** Nodo only connects to private, loopback or link-local IPs, never to Internet hosts. Credentials travel with each request and are not stored.

## Advanced options

| Environment variable | Default | What for |
|---|---|---|
| `NODO_LABS_MAX_TOKENS` | 12000 | Maximum tokens in the model's answer |
| `NODO_LABS_TIMEOUT` | 900 | Seconds to wait for the model |
| `NODO_LABS_TEMPERATURE` | 0.4 | Model creativity when generating |
| `NODO_IOL_IMAGE` / `NODO_IOL_L2_IMAGE` | `vrnetlab/cisco_iol:17.12.01` / `…:L2-17.12.01` | Containerlab images |
| `NODO_LAB_PASSWORD` | practice password | The one generated labs use (`enable secret`, `admin` user). Practice only |

The old variables with the `ADRIA_` prefix (from before the rename) still work; if both are set, the `NODO_` one wins.

---

| ← [Previous: Memory, documents and settings](04-memory-documents-settings.md) | [🏠 Index](README.md) | [Next: How it really generates networks](06-network-generation.md) → |
|:---|:---:|---:|
