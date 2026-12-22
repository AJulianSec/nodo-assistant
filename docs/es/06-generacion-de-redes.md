🌐 **Español** · [English](../en/06-network-generation.md) · 📍 Paso 6 de 8 · [🏠 Índice](README.md)

# 6. Cómo genera redes de verdad

Esta página demuestra, con un caso real, que Nodo **diseña arquitecturas de red completas y correctas**, no solo texto que «suena bien».

## El resultado primero

Petición, escrita tal cual:

> *«Empresa con 3 sedes y 300 empleados, OSPF, HSRP y salida a Internet con PAT»*

Resultado, en **1 minuto** con el modelo local:

<p align="center"><img src="../img/topologia-3-sedes.png" alt="Topología de 3 sedes generada por Nodo" width="100%"></p>

| | |
|---|---|
| **51** equipos | 1 ISP, 1 router de borde, 1 switch WAN, 3 routers de sede, 6 cores 3650, 15 switches de acceso 2960 y 24 PCs |
| **71** enlaces | Con su interfaz en cada extremo |
| **88** direcciones IP | Plan **VLSM** sin solapes, una subred por departamento y sede |
| **5** VLAN | Administración, Ventas, Almacén, IT y Gestión (99) |
| **2039** líneas IOS | Configuración completa de los 27 equipos de red |
| **10** tareas + **15** comprobaciones | Del temario CCNA: 1.7, 2.1, 2.2, 2.5, 3.3, 3.4, 4.1 y 4.3 |
| **0** errores | El validador lo revisó todo antes de entregarlo |

📁 **Todos los archivos de este ejemplo están en el repositorio:** [`docs/ejemplos/empresa-3-sedes/`](../ejemplos/empresa-3-sedes/): el [enunciado](../ejemplos/empresa-3-sedes/enunciado.md), el [direccionamiento](../ejemplos/empresa-3-sedes/direccionamiento.csv), el [diagrama](../ejemplos/empresa-3-sedes/topologia.svg) y la [configuración de solución](../ejemplos/empresa-3-sedes/solucion/) de cuatro equipos.

## El truco: la IA dice QUÉ, el código decide CÓMO

Un modelo de 9B **no puede** escribir 2000 líneas IOS sin equivocarse: se inventa interfaces, solapa subredes o se le olvida un `no shutdown`. Por eso Nodo divide el trabajo:

```mermaid
flowchart LR
    A["🗣️ Tu petición<br/><i>3 sedes, 300 empleados,<br/>OSPF, HSRP, PAT</i>"] --> B{"¿Red grande?<br/><code>wants_large()</code>"}
    B -- "sí" --> C["🤖 La IA rellena<br/>una <b>intención</b><br/>(~40 líneas JSON)"]
    B -- "no" --> C2["🤖 La IA escribe<br/>el laboratorio entero<br/>en JSON"]
    C --> D["⚙️ <code>design.expand()</code><br/>construye la red<br/>de forma determinista"]
    D --> E{"✅ <code>validator.validate()</code><br/>¿errores?"}
    C2 --> E
    E -- "sí (máx. 2 rondas)" --> F["🔁 Se devuelven<br/>los errores a la IA"]
    F --> C
    E -- "no" --> G["📦 Laboratorio listo<br/>+ kit + .pkt"]
```

### Paso a paso con el ejemplo real

**① ¿Es una red grande?** — [`labs/design.py`](../../app/backend/labs/design.py), función `wants_large()`
Si la petición habla de sedes, campus, más de 10 equipos o más de 20 usuarios, se usa el **diseño por intención**. Aquí: 3 sedes y 300 usuarios → sí.

**② Se sacan las cifras de la frase** — [`labs/requirements.py`](../../app/backend/labs/requirements.py)
«3 sedes», «300 empleados», «OSPF», «HSRP», «PAT»: así el código sabe qué exigir aunque la IA lo olvide.

**③ La IA rellena una intención corta** — [`labs/generator.py`](../../app/backend/labs/generator.py), función `_generate_designed()`
Solo tiene que decir **qué red quiere**, con un esquema JSON fijo. Este es el aspecto de una intención (recortada a una sede):

```json
{
  "title": "Red corporativa de 3 sede(s) y 300 usuarios",
  "sites": [
    { "name": "Central",
      "departments": [
        { "name": "Administracion", "users": 25 },
        { "name": "Ventas",         "users": 25 },
        { "name": "Almacen",        "users": 25 },
        { "name": "IT",             "users": 25 } ] },
    "… 2 sedes más"
  ],
  "base_network": "10.0.0.0/8",
  "core": "l3switch",
  "redundancy": true,
  "routing": "ospf",
  "internet": true,
  "dhcp": true,
  "ssh": true,
  "company": "norvalia"
}
```

**④ El código construye la red** — `design.expand()`
A partir de esa intención, sin IA:

| Qué genera | Cómo |
|---|---|
| **Plan VLSM** | Ordena las subredes de mayor a menor y las asigna sin solapes desde `10.0.0.0/8` |
| **Capa de acceso** | Switches 2960, troncales 802.1Q **sin DTP** (`switchport nonegotiate`) y puertos de acceso por VLAN |
| **Core redundante** | Dos 3650 por sede con **SVI**, **HSRP** (CORE1 activo, prioridad 110 y *preempt*) y **EtherChannel LACP** entre ellos |
| **STP** | **Rapid PVST+** con CORE1 como raíz y CORE2 como secundario; PortFast y BPDU Guard hacia los PCs |
| **DHCP** | En el router de sede, con `ip helper-address` en las SVI |
| **Enrutamiento** | **OSPFv2 de área 0** con `passive-interface default` |
| **Internet** | Router de borde con **PAT** (`overload`) y ruta por defecto propagada por OSPF |
| **Seguridad** | SSH v2, usuario local, claves RSA de 2048 bits y solo SSH en las VTY |
| **Tareas y comprobaciones** | Una tarea por servicio, cada una con sus `show` esperados |

Fragmentos reales de la solución generada:

<table>
<tr><th>CORE1-CEN · HSRP en una SVI</th><th>R-EDGE · PAT hacia Internet</th></tr>
<tr><td>

```
interface Vlan10
 description ADMINISTRACION
 ip address 10.0.0.2 255.255.255.192
 standby 10 ip 10.0.0.1
 standby 10 priority 110
 standby 10 preempt
 ip helper-address 10.0.6.33
 no shutdown
```

</td><td>

```
access-list 1 permit 10.0.0.0 0.255.255.255
ip nat inside source list 1 interface GigabitEthernet0/0 overload
ip route 0.0.0.0 0.0.0.0 203.0.113.1
router ospf 1
 router-id 1.1.0.1
 network 10.0.6.0 0.0.0.31 area 0
 default-information originate
```

</td></tr>
<tr><th>CORE1-CEN · EtherChannel LACP entre cores</th><th>CORE1-CEN · OSPF</th></tr>
<tr><td>

```
interface range GigabitEthernet1/0/22 - 23
 switchport trunk encapsulation dot1q
 switchport mode trunk
 channel-group 1 mode active
interface Port-channel1
 description EtherChannel entre cores
```

</td><td>

```
router ospf 1
 router-id 1.1.1.2
 network 10.0.0.0 0.0.1.255 area 0
 network 10.0.6.32 0.0.0.3 area 0
 passive-interface default
 no passive-interface GigabitEthernet1/0/24
```

</td></tr>
</table>

**⑤ El validador lo revisa todo** — [`labs/validator.py`](../../app/backend/labs/validator.py)
Comprueba con código, sin IA: subredes y máscaras, *wildcards*, puertas de enlace dentro de su subred, IP duplicadas, VLAN existentes, que cada interfaz tenga un nombre válido, encaje con la plataforma y el tipo de equipo y **no se use en dos enlaces a la vez**, comandos IOS conocidos y nombres válidos. Si encuentra errores, se los devuelve a la IA para que corrija la intención (hasta 2 rondas). Si aun así falla, se construye con la intención deducida por reglas: **nunca se entrega una red rota sin avisar**.

**⑥ Se dibuja y se empaqueta** — [`labs/layout.py`](../../app/backend/labs/layout.py) y [`labs/export.py`](../../app/backend/labs/export.py)
La topología se coloca **por capas**, como un diagrama de red de verdad: Internet y borde arriba, después routers de sede, cores, acceso y PCs. La misma colocación se usa para el diagrama SVG y para el `.pkt`.

## Una red pequeña, con sus interfaces

Para redes pequeñas, el diagrama también rotula las interfaces de cada enlace (abreviadas como en IOS):

<p align="center"><img src="../img/topologia-oficina.png" alt="Topología de oficina con router-on-a-stick" width="70%"></p>

## Compruébalo tú mismo (sin IA)

El diseñador funciona **incluso con el modelo apagado**. Desde `app\backend`:

```powershell
.\.venv\Scripts\python -c "from labs import design, requirements; t='Empresa con 3 sedes y 300 empleados, OSPF, HSRP y salida a Internet con PAT'; i=design.heuristic_intent(t, requirements.extract(t)['counts']); lab=design.expand(i); print(len(lab.devices), 'equipos,', len(lab.links), 'enlaces,', sum(len(c.config.splitlines()) for c in lab.solution_configs), 'lineas IOS')"
```

Salida:

```
51 equipos, 71 enlaces, 2039 lineas IOS
```

Es **determinista**: la misma intención produce siempre la misma red. Por eso se puede probar con tests automáticos.

## Un fallo real que el validador ahora detecta

Al preparar esta documentación, un laboratorio salió con `ip domain-name Nóvalia.local`, con tilde. IOS no acepta caracteres que no sean ASCII en nombres de dominio ni en `hostname`, pero el validador no lo comprobaba. Se arregló en dos capas:

1. **En el diseñador**: el nombre de la empresa se convierte siempre en una etiqueta DNS válida (`Nóvalia S.L.` → `novalia-s-l`).
2. **En el validador**: cualquier `hostname` o `domain-name` con caracteres no válidos ahora es un **error**.

Los dos casos tienen su test (`test_detects_non_ascii_hostname_and_domain` y `test_design_turns_company_into_a_dns_label`). Así se trabaja con IA: **no te fías, compruebas**.

---

| ← [Anterior: Laboratorios CCNA](05-laboratorios-ccna.md) | [🏠 Índice](README.md) | [Siguiente: Cómo funciona por dentro](07-como-funciona-por-dentro.md) → |
|:---|:---:|---:|
