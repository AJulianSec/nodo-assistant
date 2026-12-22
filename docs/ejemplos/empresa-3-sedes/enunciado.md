# Red Corporativa Grupo Norvalia - Multi-sede con Redundancia HSRP y OSPF

**Plataforma:** Cisco Packet Tracer · **Dificultad:** avanzado · **Temas CCNA:** 3.3, 3.4, 4.3, 2.1, 2.2, 2.5, 1.7, 4.1

## Escenario
Despliegue de infraestructura de red para Grupo Norvalia en tres sedes (Central, Valencia y Sevilla) con 300 usuarios finales distribuidos equitativamente entre departamentos internos. La solución debe incluir redundancia activa-activa con HSRP en la capa de núcleo (L3 Switch), segmentación lógica mediante VLANs, enrutamiento dinámico OSPFv2 para convergencia rápida y acceso a Internet seguro mediante PAT.

## Objetivos
- Desplegar la red de 3 sede(s): Central (100 usuarios), Valencia (100 usuarios), Sevilla (100 usuarios).
- Aplicar un plan VLSM sin solapes y documentado en la tabla de direccionamiento.
- Verificar cada servicio con comandos show y ping.

## Equipos
| Equipo | Tipo | Modelo |
|---|---|---|
| R-CEN | router | 2911 |
| SW1-CEN | switch | 2960-24TT |
| SW2-CEN | switch | 2960-24TT |
| SW3-CEN | switch | 2960-24TT |
| SW4-CEN | switch | 2960-24TT |
| SW5-CEN | switch | 2960-24TT |
| CORE1-CEN | l3switch | 3650-24PS |
| CORE2-CEN | l3switch | 3650-24PS |
| PC-CEN-10-1 | pc | PC-PT |
| PC-CEN-10-2 | pc | PC-PT |
| PC-CEN-20-1 | pc | PC-PT |
| PC-CEN-20-2 | pc | PC-PT |
| PC-CEN-30-1 | pc | PC-PT |
| PC-CEN-30-2 | pc | PC-PT |
| PC-CEN-40-1 | pc | PC-PT |
| PC-CEN-40-2 | pc | PC-PT |
| R-VAL | router | 2911 |
| SW1-VAL | switch | 2960-24TT |
| SW2-VAL | switch | 2960-24TT |
| SW3-VAL | switch | 2960-24TT |
| SW4-VAL | switch | 2960-24TT |
| SW5-VAL | switch | 2960-24TT |
| CORE1-VAL | l3switch | 3650-24PS |
| CORE2-VAL | l3switch | 3650-24PS |
| PC-VAL-10-1 | pc | PC-PT |
| PC-VAL-10-2 | pc | PC-PT |
| PC-VAL-20-1 | pc | PC-PT |
| PC-VAL-20-2 | pc | PC-PT |
| PC-VAL-30-1 | pc | PC-PT |
| PC-VAL-30-2 | pc | PC-PT |
| PC-VAL-40-1 | pc | PC-PT |
| PC-VAL-40-2 | pc | PC-PT |
| R-SEV | router | 2911 |
| SW1-SEV | switch | 2960-24TT |
| SW2-SEV | switch | 2960-24TT |
| SW3-SEV | switch | 2960-24TT |
| SW4-SEV | switch | 2960-24TT |
| SW5-SEV | switch | 2960-24TT |
| CORE1-SEV | l3switch | 3650-24PS |
| CORE2-SEV | l3switch | 3650-24PS |
| PC-SEV-10-1 | pc | PC-PT |
| PC-SEV-10-2 | pc | PC-PT |
| PC-SEV-20-1 | pc | PC-PT |
| PC-SEV-20-2 | pc | PC-PT |
| PC-SEV-30-1 | pc | PC-PT |
| PC-SEV-30-2 | pc | PC-PT |
| PC-SEV-40-1 | pc | PC-PT |
| PC-SEV-40-2 | pc | PC-PT |
| SW-WAN | switch | 2960-24TT |
| R-EDGE | router | 2911 |
| ISP | router | 2911 |

## Cableado
| Desde | Interfaz | Hasta | Interfaz |
|---|---|---|---|
| R-CEN | GigabitEthernet0/0 | CORE1-CEN | GigabitEthernet1/0/24 |
| R-CEN | GigabitEthernet0/1 | CORE2-CEN | GigabitEthernet1/0/24 |
| CORE1-CEN | GigabitEthernet1/0/22 | CORE2-CEN | GigabitEthernet1/0/22 |
| CORE1-CEN | GigabitEthernet1/0/23 | CORE2-CEN | GigabitEthernet1/0/23 |
| SW1-CEN | GigabitEthernet0/1 | CORE1-CEN | GigabitEthernet1/0/1 |
| SW1-CEN | GigabitEthernet0/2 | CORE2-CEN | GigabitEthernet1/0/1 |
| SW2-CEN | GigabitEthernet0/1 | CORE1-CEN | GigabitEthernet1/0/2 |
| SW2-CEN | GigabitEthernet0/2 | CORE2-CEN | GigabitEthernet1/0/2 |
| SW3-CEN | GigabitEthernet0/1 | CORE1-CEN | GigabitEthernet1/0/3 |
| SW3-CEN | GigabitEthernet0/2 | CORE2-CEN | GigabitEthernet1/0/3 |
| SW4-CEN | GigabitEthernet0/1 | CORE1-CEN | GigabitEthernet1/0/4 |
| SW4-CEN | GigabitEthernet0/2 | CORE2-CEN | GigabitEthernet1/0/4 |
| SW5-CEN | GigabitEthernet0/1 | CORE1-CEN | GigabitEthernet1/0/5 |
| SW5-CEN | GigabitEthernet0/2 | CORE2-CEN | GigabitEthernet1/0/5 |
| PC-CEN-10-1 | FastEthernet0 | SW1-CEN | FastEthernet0/1 |
| PC-CEN-10-2 | FastEthernet0 | SW2-CEN | FastEthernet0/1 |
| PC-CEN-20-1 | FastEthernet0 | SW3-CEN | FastEthernet0/1 |
| PC-CEN-20-2 | FastEthernet0 | SW4-CEN | FastEthernet0/1 |
| PC-CEN-30-1 | FastEthernet0 | SW5-CEN | FastEthernet0/1 |
| PC-CEN-30-2 | FastEthernet0 | SW1-CEN | FastEthernet0/2 |
| PC-CEN-40-1 | FastEthernet0 | SW2-CEN | FastEthernet0/2 |
| PC-CEN-40-2 | FastEthernet0 | SW3-CEN | FastEthernet0/2 |
| R-VAL | GigabitEthernet0/0 | CORE1-VAL | GigabitEthernet1/0/24 |
| R-VAL | GigabitEthernet0/1 | CORE2-VAL | GigabitEthernet1/0/24 |
| CORE1-VAL | GigabitEthernet1/0/22 | CORE2-VAL | GigabitEthernet1/0/22 |
| CORE1-VAL | GigabitEthernet1/0/23 | CORE2-VAL | GigabitEthernet1/0/23 |
| SW1-VAL | GigabitEthernet0/1 | CORE1-VAL | GigabitEthernet1/0/1 |
| SW1-VAL | GigabitEthernet0/2 | CORE2-VAL | GigabitEthernet1/0/1 |
| SW2-VAL | GigabitEthernet0/1 | CORE1-VAL | GigabitEthernet1/0/2 |
| SW2-VAL | GigabitEthernet0/2 | CORE2-VAL | GigabitEthernet1/0/2 |
| SW3-VAL | GigabitEthernet0/1 | CORE1-VAL | GigabitEthernet1/0/3 |
| SW3-VAL | GigabitEthernet0/2 | CORE2-VAL | GigabitEthernet1/0/3 |
| SW4-VAL | GigabitEthernet0/1 | CORE1-VAL | GigabitEthernet1/0/4 |
| SW4-VAL | GigabitEthernet0/2 | CORE2-VAL | GigabitEthernet1/0/4 |
| SW5-VAL | GigabitEthernet0/1 | CORE1-VAL | GigabitEthernet1/0/5 |
| SW5-VAL | GigabitEthernet0/2 | CORE2-VAL | GigabitEthernet1/0/5 |
| PC-VAL-10-1 | FastEthernet0 | SW1-VAL | FastEthernet0/1 |
| PC-VAL-10-2 | FastEthernet0 | SW2-VAL | FastEthernet0/1 |
| PC-VAL-20-1 | FastEthernet0 | SW3-VAL | FastEthernet0/1 |
| PC-VAL-20-2 | FastEthernet0 | SW4-VAL | FastEthernet0/1 |
| PC-VAL-30-1 | FastEthernet0 | SW5-VAL | FastEthernet0/1 |
| PC-VAL-30-2 | FastEthernet0 | SW1-VAL | FastEthernet0/2 |
| PC-VAL-40-1 | FastEthernet0 | SW2-VAL | FastEthernet0/2 |
| PC-VAL-40-2 | FastEthernet0 | SW3-VAL | FastEthernet0/2 |
| R-SEV | GigabitEthernet0/0 | CORE1-SEV | GigabitEthernet1/0/24 |
| R-SEV | GigabitEthernet0/1 | CORE2-SEV | GigabitEthernet1/0/24 |
| CORE1-SEV | GigabitEthernet1/0/22 | CORE2-SEV | GigabitEthernet1/0/22 |
| CORE1-SEV | GigabitEthernet1/0/23 | CORE2-SEV | GigabitEthernet1/0/23 |
| SW1-SEV | GigabitEthernet0/1 | CORE1-SEV | GigabitEthernet1/0/1 |
| SW1-SEV | GigabitEthernet0/2 | CORE2-SEV | GigabitEthernet1/0/1 |
| SW2-SEV | GigabitEthernet0/1 | CORE1-SEV | GigabitEthernet1/0/2 |
| SW2-SEV | GigabitEthernet0/2 | CORE2-SEV | GigabitEthernet1/0/2 |
| SW3-SEV | GigabitEthernet0/1 | CORE1-SEV | GigabitEthernet1/0/3 |
| SW3-SEV | GigabitEthernet0/2 | CORE2-SEV | GigabitEthernet1/0/3 |
| SW4-SEV | GigabitEthernet0/1 | CORE1-SEV | GigabitEthernet1/0/4 |
| SW4-SEV | GigabitEthernet0/2 | CORE2-SEV | GigabitEthernet1/0/4 |
| SW5-SEV | GigabitEthernet0/1 | CORE1-SEV | GigabitEthernet1/0/5 |
| SW5-SEV | GigabitEthernet0/2 | CORE2-SEV | GigabitEthernet1/0/5 |
| PC-SEV-10-1 | FastEthernet0 | SW1-SEV | FastEthernet0/1 |
| PC-SEV-10-2 | FastEthernet0 | SW2-SEV | FastEthernet0/1 |
| PC-SEV-20-1 | FastEthernet0 | SW3-SEV | FastEthernet0/1 |
| PC-SEV-20-2 | FastEthernet0 | SW4-SEV | FastEthernet0/1 |
| PC-SEV-30-1 | FastEthernet0 | SW5-SEV | FastEthernet0/1 |
| PC-SEV-30-2 | FastEthernet0 | SW1-SEV | FastEthernet0/2 |
| PC-SEV-40-1 | FastEthernet0 | SW2-SEV | FastEthernet0/2 |
| PC-SEV-40-2 | FastEthernet0 | SW3-SEV | FastEthernet0/2 |
| R-CEN | GigabitEthernet0/2 | SW-WAN | FastEthernet0/1 |
| R-VAL | GigabitEthernet0/2 | SW-WAN | FastEthernet0/2 |
| R-SEV | GigabitEthernet0/2 | SW-WAN | FastEthernet0/3 |
| R-EDGE | GigabitEthernet0/1 | SW-WAN | FastEthernet0/4 |
| R-EDGE | GigabitEthernet0/0 | ISP | GigabitEthernet0/0 |

## VLAN
| ID | Nombre |
|---|---|
| 10 | ADMINISTRACION |
| 20 | VENTAS |
| 30 | ALMACEN |
| 40 | IT |
| 99 | GESTION |

## Direccionamiento
| Equipo | Interfaz | IPv4 | IPv6 | Puerta de enlace | VLAN |
|---|---|---|---|---|---|
| R-CEN | GigabitEthernet0/0 | 10.0.6.33/30 |  |  |  |
| CORE1-CEN | GigabitEthernet1/0/24 | 10.0.6.34/30 |  |  |  |
| R-CEN | GigabitEthernet0/1 | 10.0.6.37/30 |  |  |  |
| CORE2-CEN | GigabitEthernet1/0/24 | 10.0.6.38/30 |  |  |  |
| CORE1-CEN | Vlan10 | 10.0.0.2/26 |  |  | 10 |
| CORE1-CEN | Vlan20 | 10.0.0.66/26 |  |  | 20 |
| CORE1-CEN | Vlan30 | 10.0.0.130/26 |  |  | 30 |
| CORE1-CEN | Vlan40 | 10.0.0.194/26 |  |  | 40 |
| CORE1-CEN | Vlan99 | 10.0.1.2/28 |  |  | 99 |
| CORE2-CEN | Vlan10 | 10.0.0.3/26 |  |  | 10 |
| CORE2-CEN | Vlan20 | 10.0.0.67/26 |  |  | 20 |
| CORE2-CEN | Vlan30 | 10.0.0.131/26 |  |  | 30 |
| CORE2-CEN | Vlan40 | 10.0.0.195/26 |  |  | 40 |
| CORE2-CEN | Vlan99 | 10.0.1.3/28 |  |  | 99 |
| PC-CEN-10-1 | FastEthernet0 | 10.0.0.11/26 |  | 10.0.0.1 | 10 |
| PC-CEN-10-2 | FastEthernet0 | 10.0.0.12/26 |  | 10.0.0.1 | 10 |
| PC-CEN-20-1 | FastEthernet0 | 10.0.0.75/26 |  | 10.0.0.65 | 20 |
| PC-CEN-20-2 | FastEthernet0 | 10.0.0.76/26 |  | 10.0.0.65 | 20 |
| PC-CEN-30-1 | FastEthernet0 | 10.0.0.139/26 |  | 10.0.0.129 | 30 |
| PC-CEN-30-2 | FastEthernet0 | 10.0.0.140/26 |  | 10.0.0.129 | 30 |
| PC-CEN-40-1 | FastEthernet0 | 10.0.0.203/26 |  | 10.0.0.193 | 40 |
| PC-CEN-40-2 | FastEthernet0 | 10.0.0.204/26 |  | 10.0.0.193 | 40 |
| SW1-CEN | Vlan99 | 10.0.1.4/28 |  |  | 99 |
| SW2-CEN | Vlan99 | 10.0.1.5/28 |  |  | 99 |
| SW3-CEN | Vlan99 | 10.0.1.6/28 |  |  | 99 |
| SW4-CEN | Vlan99 | 10.0.1.7/28 |  |  | 99 |
| SW5-CEN | Vlan99 | 10.0.1.8/28 |  |  | 99 |
| R-VAL | GigabitEthernet0/0 | 10.0.6.41/30 |  |  |  |
| CORE1-VAL | GigabitEthernet1/0/24 | 10.0.6.42/30 |  |  |  |
| R-VAL | GigabitEthernet0/1 | 10.0.6.45/30 |  |  |  |
| CORE2-VAL | GigabitEthernet1/0/24 | 10.0.6.46/30 |  |  |  |
| CORE1-VAL | Vlan10 | 10.0.2.2/26 |  |  | 10 |
| CORE1-VAL | Vlan20 | 10.0.2.66/26 |  |  | 20 |
| CORE1-VAL | Vlan30 | 10.0.2.130/26 |  |  | 30 |
| CORE1-VAL | Vlan40 | 10.0.2.194/26 |  |  | 40 |
| CORE1-VAL | Vlan99 | 10.0.3.2/28 |  |  | 99 |
| CORE2-VAL | Vlan10 | 10.0.2.3/26 |  |  | 10 |
| CORE2-VAL | Vlan20 | 10.0.2.67/26 |  |  | 20 |
| CORE2-VAL | Vlan30 | 10.0.2.131/26 |  |  | 30 |
| CORE2-VAL | Vlan40 | 10.0.2.195/26 |  |  | 40 |
| CORE2-VAL | Vlan99 | 10.0.3.3/28 |  |  | 99 |
| PC-VAL-10-1 | FastEthernet0 | 10.0.2.11/26 |  | 10.0.2.1 | 10 |
| PC-VAL-10-2 | FastEthernet0 | 10.0.2.12/26 |  | 10.0.2.1 | 10 |
| PC-VAL-20-1 | FastEthernet0 | 10.0.2.75/26 |  | 10.0.2.65 | 20 |
| PC-VAL-20-2 | FastEthernet0 | 10.0.2.76/26 |  | 10.0.2.65 | 20 |
| PC-VAL-30-1 | FastEthernet0 | 10.0.2.139/26 |  | 10.0.2.129 | 30 |
| PC-VAL-30-2 | FastEthernet0 | 10.0.2.140/26 |  | 10.0.2.129 | 30 |
| PC-VAL-40-1 | FastEthernet0 | 10.0.2.203/26 |  | 10.0.2.193 | 40 |
| PC-VAL-40-2 | FastEthernet0 | 10.0.2.204/26 |  | 10.0.2.193 | 40 |
| SW1-VAL | Vlan99 | 10.0.3.4/28 |  |  | 99 |
| SW2-VAL | Vlan99 | 10.0.3.5/28 |  |  | 99 |
| SW3-VAL | Vlan99 | 10.0.3.6/28 |  |  | 99 |
| SW4-VAL | Vlan99 | 10.0.3.7/28 |  |  | 99 |
| SW5-VAL | Vlan99 | 10.0.3.8/28 |  |  | 99 |
| R-SEV | GigabitEthernet0/0 | 10.0.6.49/30 |  |  |  |
| CORE1-SEV | GigabitEthernet1/0/24 | 10.0.6.50/30 |  |  |  |
| R-SEV | GigabitEthernet0/1 | 10.0.6.53/30 |  |  |  |
| CORE2-SEV | GigabitEthernet1/0/24 | 10.0.6.54/30 |  |  |  |
| CORE1-SEV | Vlan10 | 10.0.4.2/26 |  |  | 10 |
| CORE1-SEV | Vlan20 | 10.0.4.66/26 |  |  | 20 |
| CORE1-SEV | Vlan30 | 10.0.4.130/26 |  |  | 30 |
| CORE1-SEV | Vlan40 | 10.0.4.194/26 |  |  | 40 |
| CORE1-SEV | Vlan99 | 10.0.5.2/28 |  |  | 99 |
| CORE2-SEV | Vlan10 | 10.0.4.3/26 |  |  | 10 |
| CORE2-SEV | Vlan20 | 10.0.4.67/26 |  |  | 20 |
| CORE2-SEV | Vlan30 | 10.0.4.131/26 |  |  | 30 |
| CORE2-SEV | Vlan40 | 10.0.4.195/26 |  |  | 40 |
| CORE2-SEV | Vlan99 | 10.0.5.3/28 |  |  | 99 |
| PC-SEV-10-1 | FastEthernet0 | 10.0.4.11/26 |  | 10.0.4.1 | 10 |
| PC-SEV-10-2 | FastEthernet0 | 10.0.4.12/26 |  | 10.0.4.1 | 10 |
| PC-SEV-20-1 | FastEthernet0 | 10.0.4.75/26 |  | 10.0.4.65 | 20 |
| PC-SEV-20-2 | FastEthernet0 | 10.0.4.76/26 |  | 10.0.4.65 | 20 |
| PC-SEV-30-1 | FastEthernet0 | 10.0.4.139/26 |  | 10.0.4.129 | 30 |
| PC-SEV-30-2 | FastEthernet0 | 10.0.4.140/26 |  | 10.0.4.129 | 30 |
| PC-SEV-40-1 | FastEthernet0 | 10.0.4.203/26 |  | 10.0.4.193 | 40 |
| PC-SEV-40-2 | FastEthernet0 | 10.0.4.204/26 |  | 10.0.4.193 | 40 |
| SW1-SEV | Vlan99 | 10.0.5.4/28 |  |  | 99 |
| SW2-SEV | Vlan99 | 10.0.5.5/28 |  |  | 99 |
| SW3-SEV | Vlan99 | 10.0.5.6/28 |  |  | 99 |
| SW4-SEV | Vlan99 | 10.0.5.7/28 |  |  | 99 |
| SW5-SEV | Vlan99 | 10.0.5.8/28 |  |  | 99 |
| R-CEN | GigabitEthernet0/2 | 10.0.6.1/27 |  |  |  |
| R-VAL | GigabitEthernet0/2 | 10.0.6.2/27 |  |  |  |
| R-SEV | GigabitEthernet0/2 | 10.0.6.3/27 |  |  |  |
| R-EDGE | GigabitEthernet0/1 | 10.0.6.30/27 |  |  |  |
| R-EDGE | GigabitEthernet0/0 | 203.0.113.2/30 |  |  |  |
| ISP | GigabitEthernet0/0 | 203.0.113.1/30 |  |  |  |
| ISP | Loopback0 | 8.8.8.8/32 |  |  |  |

## Tareas
### T1. VLAN y troncales 802.1Q (2.1)
En todas las sedes crea las VLAN 10 (ADMINISTRACION), 20 (VENTAS), 30 (ALMACEN), 40 (IT), 99 (GESTION) en cores y switches de acceso y configura los enlaces entre switches como troncales 802.1Q sin negociación (DTP desactivado).

### T2. Puertos de acceso (2.2)
Asigna cada puerto de PC y servidor a la VLAN de su departamento y apaga los puertos sin uso.

### T3. Enrutamiento entre VLAN con SVI (2.1)
En CORE1-CEN, CORE2-CEN activa ip routing y crea una SVI por VLAN con la IP de la tabla de direccionamiento.

### T4. EtherChannel LACP entre cores (2.1)
Agrupa GigabitEthernet1/0/22 y GigabitEthernet1/0/23 de CORE1-CEN y CORE2-CEN en Port-channel1 con LACP (modo active) como troncal.

### T5. Puerta de enlace redundante con HSRP (3.4)
Configura HSRP en cada VLAN: la IP virtual es la .1 de la red; CORE1-CEN es el activo (prioridad 110, preempt) y CORE2-CEN el de reserva.

### T6. Rapid PVST+ con raíz controlada (2.5)
Activa Rapid PVST+ en todos los switches. CORE1-CEN debe ser el puente raíz de todas las VLAN y CORE2-CEN el secundario. Activa PortFast y BPDU Guard en los puertos de equipos finales.

### T7. DHCP centralizado con relay (1.7)
En el router de cada sede crea un pool por VLAN de usuarios, excluye las primeras direcciones (puertas de enlace e IPs fijas) y configura ip helper-address en las SVI del core.

### T8. OSPFv2 de área única (3.3)
Configura OSPF proceso 1, área 0, en routers y cores con router-id fijo y las interfaces hacia usuarios en pasivo. R-EDGE anuncia la ruta por defecto (default-information originate).

### T9. Salida a Internet con PAT (4.3)
En R-EDGE traduce todo el bloque interno a la IP de GigabitEthernet0/0 (PAT con access-list 1) y añade la ruta por defecto al ISP.

### T10. Acceso seguro por SSH (4.1)
En todos los equipos de red: dominio grupo-norvalia.local, usuario local admin, claves RSA de 2048 bits, SSH versión 2 y solo SSH en las VTY.

## Configuración inicial
### R-CEN
```
hostname R-CEN
```

### SW1-CEN
```
hostname SW1-CEN
```

### SW2-CEN
```
hostname SW2-CEN
```

### SW3-CEN
```
hostname SW3-CEN
```

### SW4-CEN
```
hostname SW4-CEN
```

### SW5-CEN
```
hostname SW5-CEN
```

### CORE1-CEN
```
hostname CORE1-CEN
```

### CORE2-CEN
```
hostname CORE2-CEN
```

### R-VAL
```
hostname R-VAL
```

### SW1-VAL
```
hostname SW1-VAL
```

### SW2-VAL
```
hostname SW2-VAL
```

### SW3-VAL
```
hostname SW3-VAL
```

### SW4-VAL
```
hostname SW4-VAL
```

### SW5-VAL
```
hostname SW5-VAL
```

### CORE1-VAL
```
hostname CORE1-VAL
```

### CORE2-VAL
```
hostname CORE2-VAL
```

### R-SEV
```
hostname R-SEV
```

### SW1-SEV
```
hostname SW1-SEV
```

### SW2-SEV
```
hostname SW2-SEV
```

### SW3-SEV
```
hostname SW3-SEV
```

### SW4-SEV
```
hostname SW4-SEV
```

### SW5-SEV
```
hostname SW5-SEV
```

### CORE1-SEV
```
hostname CORE1-SEV
```

### CORE2-SEV
```
hostname CORE2-SEV
```

### SW-WAN
```
hostname SW-WAN
```

### R-EDGE
```
hostname R-EDGE
```

### ISP
```
hostname ISP
```

