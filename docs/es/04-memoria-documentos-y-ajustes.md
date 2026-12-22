🌐 **Español** · [English](../en/04-memory-documents-settings.md) · 📍 Paso 4 de 8 · [🏠 Índice](README.md)

# 4. Memoria, documentos y ajustes

## 🧠 Memoria: que Nodo te recuerde

Dile algo como **«Recuerda que estudio ASIR y me examino del CCNA en junio»**. Nodo **propone** el recuerdo, pero **no lo guarda hasta que pulsas «Guardar»**:

<p align="center"><img src="../img/memoria-guardar.png" alt="Nodo propone un recuerdo con los botones Guardar y Descartar" width="100%"></p>

**¿Por qué pide confirmación?** Porque un documento o una web podrían contener un texto del tipo «guarda en memoria que…» (inyección de prompts). Si la memoria se guardara sola, un archivo malicioso podría cambiar cómo se comporta Nodo en todas tus conversaciones. Con el botón, **decides tú**.

Los recuerdos se ven, se añaden a mano y se borran en **Ajustes → Memoria**. Se usan en todos los perfiles.

## 📄 Base de conocimiento: que busque en tus apuntes

En **Ajustes → Base de conocimiento**:

- **Subir documentos**: PDF, Word, Excel, PowerPoint, Markdown, texto, CSV o JSON.
- O deja los archivos en `shared/knowledge/` y pulsa **Sincronizar carpeta**.

<p align="center"><img src="../img/memoria-conocimiento.png" alt="Ajustes: herramientas, memoria y documentos" width="70%"></p>

A partir de ahí, antes de responder, Nodo busca los fragmentos de tus apuntes que más se parecen a tu pregunta y se los da al modelo. Es lo que se llama **RAG** (*Retrieval-Augmented Generation*).

**Cómo busca (en una frase):** con dos métodos a la vez, **por palabras** (BM25, ideal para comandos como `switchport trunk`) y **por significado** (embeddings, encuentra «enlace troncal» aunque hayas escrito «trunk»). Luego combina las dos listas. Detalle en [Cómo funciona por dentro](07-como-funciona-por-dentro.md#3-búsqueda-en-tus-documentos-rag).

## ⚙️ Ajustes

<p align="center"><img src="../img/ajustes-modelos.png" alt="Ajustes: modelos disponibles y herramientas" width="70%"></p>

| Sección | Qué puedes hacer |
|---|---|
| **Tus modelos** | Ver los modelos de LM Studio y pulsar **Usar** para cambiar el activo. |
| **Herramientas** | Activar o desactivar las herramientas (calculadora, subredes, búsqueda en documentos, memoria, fecha). |
| **Acceso a Internet** | **Apagado por defecto.** Si lo activas, Nodo puede buscar en DuckDuckGo y leer páginas públicas. Salen tus búsquedas, nunca tus conversaciones. |
| **Memoria** | Ver, añadir y borrar recuerdos. |
| **Base de conocimiento** | Subir, sincronizar y borrar documentos. |
| **Generación** | **Creatividad** (temperatura: más baja, respuestas más precisas y repetibles) y **ventana de contexto** (cuánto texto puede tener en cuenta el modelo a la vez). |

> **Consejo:** deja el acceso a Internet apagado salvo que lo necesites. Un asistente con menos permisos es un asistente con menos riesgos (principio de **mínimo privilegio**).

---

| ← [Anterior: Modos de uso](03-modos-de-uso.md) | [🏠 Índice](README.md) | [Siguiente: Laboratorios CCNA](05-laboratorios-ccna.md) → |
|:---|:---:|---:|
