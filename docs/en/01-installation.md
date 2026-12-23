🌐 [Español](../es/01-instalacion.md) · **English** · 📍 Step 1 of 8 · [🏠 Index](README.md)

# 1. Installation

By the end of this page Nodo will be open in your browser and answering with the local model.

> ✅ **Tested from scratch**: these steps were followed on a clean clone of the repository (new environment, fresh dependencies): all 151 tests pass and the interface builds.

## What you need

| Requirement | Version | What for |
|---|---|---|
| **Windows 10 / 11** | — | The start-up scripts are PowerShell |
| **Git** | any recent | Download the project |
| **Python** | 3.13 | The backend (FastAPI) |
| **Node.js** | 20.9 or later, official installer | The interface (Next.js). The script looks for it in `C:\Program Files\nodejs` |
| **LM Studio** | recent | Runs the AI model on your PC |

**Rough hardware guide:** the 9B model takes about 6 GB. An 8 GB graphics card runs it smoothly; CPU-only works, just slower.

## Step by step

### Step 1 · Download the models in LM Studio

1. Open LM Studio and search **Discover** for these two models:
   - `qwen3.5-9b` → the one that chats.
   - `text-embedding-nomic-embed-text-v1.5` → the one that understands the meaning of your notes (semantic search).
2. Download them. You do not need to load them by hand: the start-up script does it.

> **Why two models?** The first generates text. The second turns each chunk of your notes into a vector of numbers to find the ones that "say the same thing in other words". Without it, Nodo still searches by exact words.

### Step 2 · Download the project

```powershell
git clone https://github.com/AJulianSec/nodo-assistant.git
cd nodo-assistant
```

### Step 3 · Set up the backend (Python)

```powershell
cd app\backend
python -m venv .venv                                    # an isolated environment just for Nodo
.\.venv\Scripts\python -m pip install -r requirements.txt
```

> If you have the `py` launcher, `py -3.13 -m venv .venv` works too. If Windows says `py` does not exist, use `python` as above.

**Why a virtual environment (`.venv`)?** Nodo's libraries are installed inside its own folder and do not clash with other Python projects on your PC. Every company does it this way.

### Step 4 · Set up the interface (Node.js)

```powershell
cd ..\frontend
npm ci              # installs the exact versions from package-lock.json
npx next build      # builds the interface (1-2 minutes)
```

### Step 5 · Start Nodo

From the project root:

```powershell
cd ..\..
powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1
```

The script, in order:

1. Starts the LM Studio server on port **1234**.
2. Loads `qwen3.5-9b` with a **16K context** (labs need room).
3. Starts the backend on **http://127.0.0.1:8000**.
4. Starts the interface on **http://127.0.0.1:3000**.

> `-ExecutionPolicy Bypass` only affects this process: it lets the script run without changing Windows' security settings.
> Agents and voice (OpenJarvis) are **off** by default. Add `-ConOpenJarvis` only if you will use them: they expose powerful tools and are best kept off the rest of the time.

### Step 6 · Check that it works

Open **http://127.0.0.1:3000**. Bottom left should read **«LM Studio conectado»** (*LM Studio connected*). Expand **«Diagnóstico de servicios»** (*Service diagnostics*) to see each component:

<p align="center"><img src="../img/diagnostico.png" alt="Service diagnostics panel" width="300"></p>

| Line | Should say | If not |
|---|---|---|
| Nodo API | En línea (*online*) | The backend did not start → [Troubleshooting](08-troubleshooting.md#the-backend-does-not-start) |
| LM Studio | 2 modelos (*2 models*) | LM Studio closed or no models → [Troubleshooting](08-troubleshooting.md#lm-studio-not-connected) |
| DAX · API / interfaz | Sin conexión (*not connected*) | **That is normal**: these are the optional agents (OpenJarvis) |

Type "hola" in the message box. If it answers, **you are done**. 🎉

### Step 7 (optional) · Run the tests

```powershell
cd app\backend
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest -q
```

It should finish with `151 passed`. The tests do not need the model: its answers are simulated.

## Where Nodo keeps your data

| What | Where |
|---|---|
| Conversations, memory, documents and labs | `database/nodo.db` (SQLite) |
| Files for the knowledge base | `shared/knowledge/` |
| Generated `.pkt` files | `projects/packet-tracer/` |
| Start-up logs | `%LOCALAPPDATA%\Nodo\logs\` |

None of these folders is pushed to GitHub (they are in `.gitignore`).

> **Upgrading from an older version?** The project used to be called ADRIA. Nodo keeps using your `database/adria_ai.db` if it is the only one there, accepts the old `ADRIA_*` variables (the new `NODO_*` ones take priority) and reads conversations saved in the old format. There is nothing to migrate.

---

| ← [Previous: Welcome](README.md) | [🏠 Index](README.md) | [Next: First look](02-first-look.md) → |
|:---|:---:|---:|
