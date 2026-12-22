🌐 [Español](../es/04-memoria-documentos-y-ajustes.md) · **English** · 📍 Step 4 of 8 · [🏠 Index](README.md)

# 4. Memory, documents and settings

## 🧠 Memory: make Nodo remember you

Tell it something like **"Remember that I study networking and take the CCNA in June"**. Nodo **proposes** the memory but **does not store it until you press «Guardar»** (*Save*). «Descartar» means *Discard*:

<p align="center"><img src="../img/memoria-guardar.png" alt="Nodo proposes a memory with Save and Discard buttons" width="100%"></p>

**Why ask for confirmation?** Because a document or a web page could contain text like "store in memory that…" (prompt injection). If memories were saved automatically, a malicious file could change how Nodo behaves in every conversation. With the button, **you decide**.

Memories can be viewed, added by hand and deleted in **Ajustes → Memoria** (*Settings → Memory*). They apply to every profile.

## 📄 Knowledge base: make it search your notes

In **Ajustes → Base de conocimiento** (*Settings → Knowledge base*):

- **Subir documentos** (*Upload documents*): PDF, Word, Excel, PowerPoint, Markdown, text, CSV or JSON.
- Or drop the files into `shared/knowledge/` and press **Sincronizar carpeta** (*Sync folder*).

<p align="center"><img src="../img/memoria-conocimiento.png" alt="Settings: tools, memory and documents" width="70%"></p>

From then on, before answering, Nodo looks for the chunks of your notes that best match your question and hands them to the model. This is called **RAG** (*Retrieval-Augmented Generation*).

**How it searches (in one sentence):** two methods at once, **by words** (BM25, ideal for commands like `switchport trunk`) and **by meaning** (embeddings, finds "trunk link" even if you wrote "enlace troncal"), then it merges both lists. Details in [Under the hood](07-under-the-hood.md#3-searching-your-documents-rag).

## ⚙️ Settings

<p align="center"><img src="../img/ajustes-modelos.png" alt="Settings: available models and tools" width="70%"></p>

| Section (Spanish → meaning) | What you can do |
|---|---|
| **Tus modelos** → *Your models* | See LM Studio's models and press **Usar** (*Use*) to switch the active one. |
| **Herramientas** → *Tools* | Turn tools on or off (calculator, subnets, document search, memory, date). |
| **Acceso a Internet** → *Internet access* | **Off by default.** When on, Nodo can search DuckDuckGo and read public pages. Your searches go out, never your conversations. |
| **Memoria** → *Memory* | View, add and delete memories. |
| **Base de conocimiento** → *Knowledge base* | Upload, sync and delete documents. |
| **Generación** → *Generation* | **Creatividad** (*creativity*, i.e. temperature: lower means more precise, repeatable answers) and **Ventana de contexto** (*context window*: how much text the model can consider at once). |

> **Tip:** keep Internet access off unless you need it. An assistant with fewer permissions is an assistant with fewer risks (the **principle of least privilege**).

---

| ← [Previous: Modes](03-modes.md) | [🏠 Index](README.md) | [Next: CCNA labs](05-ccna-labs.md) → |
|:---|:---:|---:|
