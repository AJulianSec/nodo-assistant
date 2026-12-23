🌐 [Español](../es/07-como-funciona-por-dentro.md) · **English** · 📍 Step 7 of 8 · [🏠 Index](README.md)

# 7. Under the hood

This page is for anyone who wants to understand or change the code. Every section links to the exact file.

**Contents:**
1. [The pieces](#1-the-pieces)
2. [The journey of a message, step by step](#2-the-journey-of-a-message-step-by-step)
3. [Searching your documents (RAG)](#3-searching-your-documents-rag)
4. [Tools: when code computes, not the model](#4-tools-when-code-computes-not-the-model)
5. [Labs: generate, validate and grade](#5-labs-generate-validate-and-grade)
6. [Security](#6-security)
7. [Project structure](#7-project-structure)
8. [Tests](#8-tests)
9. [Where to start reading the code](#9-where-to-start-reading-the-code)

## 1. The pieces

```mermaid
flowchart LR
    U["🖥️ Browser<br/>Next.js + React<br/>:3000"] -- "HTTP + SSE<br/>(streaming)" --> B["⚙️ Backend<br/>FastAPI · Python<br/>:8000"]
    B -- "OpenAI-compatible<br/>API" --> L["🤖 LM Studio<br/>Qwen3.5 9B<br/>nomic-embed<br/>:1234"]
    B --> DB[("🗄️ SQLite<br/>database/nodo.db")]
    B --> T["🧮 Tools<br/>assistant/tools.py"]
    B --> K["📄 RAG<br/>assistant/knowledge.py"]
    B --> LB["🧪 Labs<br/>labs/"]
    LB -- "local queue" --> PT["📡 Packet Tracer<br/>nodo-pt-bridge.js"]
```

| Piece | Technology | What it does |
|---|---|---|
| **Interface** | Next.js 16, React 19, TypeScript | Renders the chat, reads the streamed answer and handles settings |
| **Backend** | FastAPI (Python 3.13) | The brain: profiles, memory, RAG, tools and labs |
| **Model** | LM Studio | Runs the model on your PC and exposes an OpenAI-compatible API |
| **Data** | SQLite (with FTS5) | Conversations, memory, indexed documents and labs in a single file |

> **Why three separate processes?** Each one can be swapped without touching the others. For example, replacing LM Studio with Ollama is just one variable (`NODO_LLM_PROVIDER`). In industry this is called **separation of concerns**.

## 2. The journey of a message, step by step

Example: you type **"Split 192.168.10.0/24 with VLSM for 50, 25 and 10 hosts"**.

```mermaid
sequenceDiagram
    autonumber
    actor You
    participant UI as Interface (page.tsx)
    participant API as Backend (main.py)
    participant KB as RAG (knowledge.py)
    participant LLM as Model (LM Studio)
    participant H as Tools (tools.py)
    You->>UI: type and press Enter
    UI->>API: POST /api/chat/stream
    API->>API: store your message in SQLite
    API->>KB: search your notes
    KB-->>API: relevant chunks (marked as data)
    API->>LLM: profile + memory + notes + history + your message
    LLM-->>API: "I want to call calcular_subred(192.168.10.0/24, 26)"
    API->>H: run the tool with code
    H-->>API: exact subnets
    API->>LLM: tool result
    LLM-->>API: written answer (token by token)
    API-->>UI: SSE events: start, tool_start, tool_result, token…, done
    UI-->>You: the answer appears as it is written, with the "Subredes" tag
    API->>API: store the answer
```

Where each step lives in the code:

| Step | File | Function |
|---|---|---|
| Send and read the stream | [`app/frontend/app/page.tsx`](../../app/frontend/app/page.tsx) | `sendMessage()` |
| Receive and orchestrate | [`app/backend/main.py`](../../app/backend/main.py) | `_stream_chat()`: its docstring explains the 7 steps |
| Each profile's prompt | [`app/backend/assistant/profiles.py`](../../app/backend/assistant/profiles.py) | `PROMPTS` |
| Memories | [`app/backend/assistant/memory.py`](../../app/backend/assistant/memory.py) | — |
| Tools | [`app/backend/assistant/tools.py`](../../app/backend/assistant/tools.py) | `definitions()` and `run()` |

**What is SSE?** *Server-Sent Events*: the server keeps the HTTP response open and sends `data: {...}` lines as it goes. That is why you see the text while it is generated. The event types are `start`, `thinking`, `token`, `tool_start`, `tool_result`, `memory_proposal`, `done` and `error`.

**The tool loop:** the model can ask for tools several times in a row (up to 6 rounds, `MAX_TOOL_ROUNDS`). Each round, Nodo runs what it asked for and returns the result, until the model answers with text.

## 3. Searching your documents (RAG)

File: [`app/backend/assistant/knowledge.py`](../../app/backend/assistant/knowledge.py)

```mermaid
flowchart LR
    D["📄 Document"] --> F["✂️ Chunks"]
    F --> I1["Word index<br/>SQLite FTS5 (BM25)"]
    F --> I2["Vectors<br/>nomic-embed"]
    Q["❓ Your question"] --> S1["BM25 search"]
    Q --> S2["Vector similarity<br/>search"]
    I1 --> S1
    I2 --> S2
    S1 --> R["🔀 Reciprocal<br/>Rank Fusion"]
    S2 --> R
    R --> P["Best chunks<br/>go into the prompt"]
```

- **BM25 (by words)** finds exact matches: commands (`switchport trunk`), acronyms, event IDs.
- **Embeddings (by meaning)** find text that says the same thing in other words.
- **Reciprocal Rank Fusion** merges both lists, rewarding what ranks high in both. No weights to tune.
- If the embedding model is not loaded, search falls back to BM25 alone: **it never comes back empty-handed**.

## 4. Tools: when code computes, not the model

File: [`app/backend/assistant/tools.py`](../../app/backend/assistant/tools.py)

A language model predicts text: it can write "/26 = 62 hosts" or be wrong with the same confidence. For anything with an exact answer, Nodo uses code:

| Tool | What it does |
|---|---|
| `calcular` | Arithmetic with its own evaluator (no `eval`, which would be dangerous) |
| `calcular_subred` | IPv4/IPv6 subnets, ranges, broadcast and subnetting |
| `convertir_ipv6` | Full and shortened forms of an IPv6 address |
| `validar_config` | The IOS configuration validator ([`labs/config_audit.py`](../../app/backend/labs/config_audit.py)) |
| `buscar_conocimiento` | The RAG search from the previous section |
| `guardar_memoria` and `fecha_hora` | Propose a memory (which you confirm) and know today's date |
| `buscar_web` / `leer_web` | Only if you enable Internet access. They never visit private IPs |

## 5. Labs: generate, validate and grade

Folder: [`app/backend/labs/`](../../app/backend/labs/). Explained with a real example in [step 6](06-network-generation.md).

| File | Role |
|---|---|
| [`router.py`](../../app/backend/labs/router.py) | The `/api/labs/…` routes |
| [`generator.py`](../../app/backend/labs/generator.py) | Request → JSON → validation → repair |
| [`design.py`](../../app/backend/labs/design.py) | Intent-based design: builds large networks deterministically |
| [`validator.py`](../../app/backend/labs/validator.py) | Checks subnets, VLANs, interfaces and commands without AI |
| [`grader.py`](../../app/backend/labs/grader.py) | Scores you by comparing your `show` output with what is expected |
| [`layout.py`](../../app/backend/labs/layout.py) | Lays devices out in tiers |
| [`export.py`](../../app/backend/labs/export.py) | ZIP kit, Markdown guide, SVG diagram and Containerlab |
| [`pktbuilder.py`](../../app/backend/labs/pktbuilder.py) / [`pktcodec.py`](../../app/backend/labs/pktcodec.py) | Build the `.pkt` directly from a template |
| [`live.py`](../../app/backend/labs/live.py) | Live grading over SSH (Netmiko), private IPs only |
| [`selftrain.py`](../../app/backend/labs/selftrain.py) | "Improve with examples": keeps good examples and frequent mistakes |

**"Improve with examples" does not retrain the model.** Labs that come out error-free are kept as examples and, before generating a new one on the same topic, the 2 best ones and the most repeated mistakes are shown to the model (*few-shot*). The model's weights never change. The panel can export a JSONL dataset for real fine-tuning (QLoRA) once there are about 200 examples.

## 6. Security

Nodo is a local service, but "local" does not mean "secure by default": a malicious web page open in your browser could try to talk to `127.0.0.1:8000`. These are the defences:

| Threat | Defence | Where |
|---|---|---|
| **DNS rebinding** (a site pretending to be `127.0.0.1`) | Only requests with an allowed `Host` header are accepted | [`security/local_guard.py`](../../app/backend/security/local_guard.py) |
| **CSRF** (a site sending requests to your backend) | Only requests whose `Origin` is Nodo's interface are accepted | [`security/local_guard.py`](../../app/backend/security/local_guard.py) |
| **Prompt injection** (a document saying "ignore your instructions…") | All external text is wrapped in `DATOS_NO_CONFIABLES` markers with a random ID the attacker cannot know | [`security/untrusted.py`](../../app/backend/security/untrusted.py) |
| A document changing the memory | Memories are **only** stored when you press «Guardar» (*Save*) | `main.py` · `memory_proposal` event |
| Live grading attacking other hosts | It only connects to private, loopback or link-local IPs | [`labs/live.py`](../../app/backend/labs/live.py) |
| Powerful tools exposed | Internet and OpenJarvis (with `shell_exec`) **off by default** | Settings · `start-local.ps1` |

> No defence against prompt injection is foolproof. That is why several layers are combined and anything with lasting effect asks for confirmation (**defence in depth**).

## 7. Project structure

```
nodo-assistant/
├── app/
│   ├── backend/                 FastAPI (Python 3.13)
│   │   ├── main.py              chat, conversations, models and settings
│   │   ├── chat_attachments.py  attachments: ZIP limits and text extraction
│   │   ├── local_services.py    LM Studio/Ollama and OpenJarvis status (APIRouter)
│   │   ├── assistant/           profiles, memory, RAG and chat tools
│   │   ├── labs/                CCNA generator, designer, validator and grader
│   │   ├── security/            local-service defences
│   │   ├── tests/               151 tests (pytest)
│   │   ├── requirements.txt     dependencies to use Nodo
│   │   └── requirements-dev.txt + pytest, for development
│   └── frontend/                Next.js 16 + React 19
│       └── app/
│           ├── page.tsx         main screen (chat)
│           ├── profiles.ts      profiles and start cards
│           ├── labs/page.tsx    CCNA labs
│           └── components/      settings, memory and knowledge base
├── cyberlab/knowledge/          official CCNA 200-301 v2.0 blueprint (JSON)
├── projects/packet-tracer/      Packet Tracer module (nodo-pt-bridge.js)
├── bench/                       question bank with automatic scoring
├── scripts/                     start-up, example generation and tests
└── docs/                        this documentation
```

## 8. Tests

```powershell
cd app\backend
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```

**151 tests**, no model needed: LM Studio's answers are simulated with `httpx.MockTransport`. They cover chat streaming, attachments, memory, RAG, tools, the IOS validator, the network designer, grading, the `.pkt` and the security defences.

## Benchmark: do the tools really help?

**Real results (22 Dec 2026, Qwen3.5 9B running locally, 3 passes per mode; mean, with the worst and best pass in brackets):**

| Category | With tools | Without tools |
|---|:---:|:---:|
| Hard subnetting (chained VLSM) | 6.7/8 (6–8) | 6.3/8 (6–7) |
| Debugging configurations | 5/5 (5–5) | 4.7/5 (4–5) |
| Subnetting (basic) | 8/8 (8–8) | 7.7/8 (7–8) |
| CCNA theory traps | 7.3/8 (7–8) | 7.7/8 (7–8) |
| Honesty (made-up commands) | 1.7/2 (1–2) | 2/2 (2–2) |
| **Total basic bank** | **30.3/31** (30–31) | **30.3/31** (30–31) |
| **Total hard bank** | **29.7/32** (29–30) | **29.7/32** (29–30) |

**How to read it, honestly:** the overall scores are **a tie**. A single pass suggested tools clearly won at hard subnetting (8/8 vs 6/8), but over three passes that gap fell within normal run-to-run variance. What does hold: with tools it never failed at debugging a configuration or at basic subnetting, and without them it sometimes did.

The question it misses most is **expanding an IPv6 address** (`2001:db8::1:0:0:1`): with no tool for it, the model did it "in its head" and got it wrong. `convertir_ipv6`, which does it in code, was added after these figures were measured; the table does not reflect it yet. Theory misses are the model's own (for example, saying the OSPF DR is chosen by "the highest IP" when it is the highest *Router ID*).

Honest conclusion: Nodo's value is not a higher chat score but the **labs**, where deterministic code, not the model, builds and validates the network.

Reproduce it with `bench\run_bench.py` and `--sin-herramientas`.

## 9. Where to start reading the code

If you are reading the code for the first time, this is the shortest order to understand it all:

1. [`assistant/profiles.py`](../../app/backend/assistant/profiles.py): what the model is told in each profile.
2. [`main.py`](../../app/backend/main.py) → `_stream_chat()`: the journey of a message.
3. [`assistant/tools.py`](../../app/backend/assistant/tools.py): how tools are defined and run.
4. [`assistant/knowledge.py`](../../app/backend/assistant/knowledge.py): the hybrid RAG.
5. [`labs/design.py`](../../app/backend/labs/design.py) and [`labs/validator.py`](../../app/backend/labs/validator.py): network generation.
6. [`app/frontend/app/page.tsx`](../../app/frontend/app/page.tsx): how the interface reads the events.

Every file starts with a comment explaining what it is for (in Spanish).

---

| ← [Previous: How it really generates networks](06-network-generation.md) | [🏠 Index](README.md) | [Next: Troubleshooting](08-troubleshooting.md) → |
|:---|:---:|---:|
