🌐 **Español** · [English](../en/03-modes.md) · 📍 Paso 3 de 8 · [🏠 Índice](README.md)

# 3. Modos de uso (perfiles)

Cada perfil es el mismo modelo con **instrucciones distintas** y sus propias tarjetas de inicio. Cambiar de perfil cambia cómo te habla y qué te pide.

<p align="center"><img src="../img/perfiles.png" alt="Pantallas de bienvenida de los perfiles" width="100%"></p>

| Perfil | Te sirve para… | Ejemplo para empezar |
|---|---|---|
| ◈ **General** | Cualquier pregunta: explicaciones, código, organizar un proyecto | «Explícame un concepto técnico paso a paso» |
| ⌘ **CyberLab** | Redes, sistemas, hardening e incidentes, con tus apuntes del CCNA | «Divide 192.168.10.0/24 para 60, 28 y 12 hosts» |
| ✦ **Tutor** | Aprender un tema poco a poco: te pregunta para comprobar que lo entiendes | «Quiero aprender subnetting desde cero» |
| ⚠ **Casos reales** | Simular un incidente en el que **tú** eres el técnico | «Empieza un caso de phishing» |
| ❖ **Entrevistas** | Practicar una entrevista técnica; al final te dice qué mejorar | «Entrevista para analista SOC N1» |
| ⌕ **Analizar logs** | Aprender a leer logs y alertas como un analista SOC | «Dame un auth.log con un ataque escondido» |

> **¿Cómo funciona un perfil por dentro?** Es un texto de instrucciones (el *prompt de sistema*) que se envía al modelo antes de tu mensaje. Están en [`app/backend/assistant/profiles.py`](../../app/backend/assistant/profiles.py) y las tarjetas de la interfaz en [`app/frontend/app/profiles.ts`](../../app/frontend/app/profiles.ts).

## Ejemplos reales

### Subredes con herramientas (General / CyberLab)
El modelo **no calcula de cabeza**: llama a la herramienta `calcular_subred` y presenta lo que devuelve el código. Fíjate en las etiquetas **Subredes** y **Calculadora** encima de la respuesta.

<p align="center"><img src="../img/chat-subredes.png" alt="VLSM con la herramienta de subredes" width="100%"></p>

### Revisión de una configuración IOS (CyberLab)
Pega una configuración y el **validador IOS** (código, no IA) encuentra los fallos: aquí, una ACL que nunca bloquea porque `permit any` va primero, la contraseña en claro y Telnet en las VTY.

<p align="center"><img src="../img/validador-ios.png" alt="Validador IOS revisando una configuración" width="100%"></p>

### Tutor
No suelta la lección de golpe: primero averigua qué sabes.

<p align="center"><img src="../img/chat-tutor.png" alt="El tutor empieza con una pregunta de diagnóstico" width="100%"></p>

### Casos reales
Nodo hace de sistema, de usuario y de jefe. No te dice la causa: tienes que investigar. Escribe **«terminar»** para recibir el informe y la nota.

<p align="center"><img src="../img/chat-casos.png" alt="Caso de phishing con robo de credenciales" width="100%"></p>

### Analizar logs
Pega un `auth.log`, un evento de Windows o una alerta: te explica cada campo, monta la línea temporal y da un veredicto.

<p align="center"><img src="../img/analisis-logs.png" alt="Análisis de fuerza bruta SSH" width="100%"></p>

---

| ← [Anterior: Primer vistazo](02-primer-vistazo.md) | [🏠 Índice](README.md) | [Siguiente: Memoria, documentos y ajustes](04-memoria-documentos-y-ajustes.md) → |
|:---|:---:|---:|
