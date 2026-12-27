🌐 **Español** · [English](../en/README.md)

# 👋 Bienvenida a Nodo

**Nodo** es un asistente de IA que funciona **entero en tu PC**: el modelo, tus conversaciones, tus apuntes y tu memoria no salen de tu máquina. Está pensado para estudiar y practicar **redes, sistemas y ciberseguridad**, con un punto fuerte: genera, valida y corrige **laboratorios del CCNA 200-301** para Cisco Packet Tracer.

> **Lo que Nodo es y lo que no.** Nodo **no es un modelo de IA entrenado desde cero**. Usa un modelo abierto ya entrenado (**Qwen3.5 9B**, ejecutado en local con LM Studio) y añade todo lo que lo hace útil: perfiles con instrucciones, herramientas que calculan con código, búsqueda en tus documentos (RAG), memoria y un generador de redes que **comprueba con código** lo que la IA propone.

<p align="center">
  <img src="../img/inicio.png" alt="Pantalla principal de Nodo" width="90%">
</p>

<p align="center">
  <img src="../img/demo-laboratorio.gif" alt="Demo: se escribe una frase, Nodo genera el laboratorio y la red de tres sedes se abre en Packet Tracer" width="90%">
</p>
<p align="center"><i>Grabación real; solo se acorta la espera: una frase, unos 60 segundos de IA local y el laboratorio listo. Al final, el <code>.pkt</code> de esa misma red abierto en Packet Tracer (grabado aparte), con la plantilla de equipos 2911, 2960 y 3650.</i></p>

## 🧭 Por dónde empiezo

Sigue la guía en orden la primera vez. Cada página termina con un enlace a la siguiente.

| Paso | Página | Para qué | Tiempo |
|:---:|---|---|:---:|
| 1 | [**Instalación**](01-instalacion.md) | Instalar lo necesario y arrancar Nodo por primera vez | 20 min |
| 2 | [**Primer vistazo**](02-primer-vistazo.md) | Qué es cada parte de la pantalla | 3 min |
| 3 | [**Modos de uso**](03-modos-de-uso.md) | Los 6 perfiles: general, CyberLab, tutor, casos, entrevistas y logs | 5 min |
| 4 | [**Memoria, documentos y ajustes**](04-memoria-documentos-y-ajustes.md) | Que Nodo te recuerde, que busque en tus apuntes y elegir modelo | 5 min |
| 5 | [**Laboratorios CCNA**](05-laboratorios-ccna.md) | Generar un laboratorio, hacerlo en Packet Tracer y que te corrija | 10 min |
| 6 | [**Cómo genera redes de verdad**](06-generacion-de-redes.md) | La prueba: de una frase a 51 equipos y 2000 líneas IOS validadas | 8 min |
| 7 | [**Cómo funciona por dentro**](07-como-funciona-por-dentro.md) | Arquitectura, recorrido de un mensaje, RAG, herramientas y seguridad | 10 min |
| 8 | [**Problemas frecuentes**](08-problemas-frecuentes.md) | Si algo no arranca o no responde | — |

**¿Tienes prisa?**
- Solo quieres **verlo funcionar** → [Modos de uso](03-modos-de-uso.md) y [Cómo genera redes](06-generacion-de-redes.md): todo son capturas reales.
- Quieres **entender el código** → [Cómo funciona por dentro](07-como-funciona-por-dentro.md).
- Algo **falla** → [Problemas frecuentes](08-problemas-frecuentes.md).

## ✨ Qué puedes hacer con Nodo

| | |
|---|---|
| 💬 **Preguntar** con seis perfiles distintos | Un tutor que te hace preguntas, un caso de incidente en el que tú eres el técnico, una entrevista de trabajo simulada, un analista de logs… |
| 🧮 **Calcular sin errores** | Subredes IPv4/IPv6, VLSM y operaciones: las hace código, no el modelo. |
| 🔎 **Revisar configuraciones IOS** | Detecta ACL mal ordenadas, contraseñas en claro, Telnet, wildcards erróneas… |
| 📄 **Buscar en tus apuntes** | Sube PDFs o Markdown y Nodo los consulta antes de responder. |
| 🧠 **Recordar lo importante** | Te propone recuerdos y solo los guarda si pulsas «Guardar». |
| 🧪 **Laboratorios CCNA** | Genera la red, el enunciado, la solución y el `.pkt`; luego te pone nota con tus `show`. |

## 🗂️ Cómo está organizada esta documentación

```
docs/
├── README.md              ← elección de idioma
├── es/                    ← estás aquí (guía en español)
├── en/                    ← la misma guía en inglés
├── img/                   ← capturas reales de Nodo (datos de demostración)
└── ejemplos/
    └── empresa-3-sedes/   ← un laboratorio real generado por Nodo: enunciado,
                              direccionamiento, diagrama y configuraciones
```

> Todas las capturas son de Nodo funcionando de verdad, con una base de datos de demostración (apuntes, recuerdos y preguntas inventados).

---

| | [🏠 Inicio del repositorio](../../README.es.md) | [Siguiente: Instalación](01-instalacion.md) → |
|:---|:---:|---:|
