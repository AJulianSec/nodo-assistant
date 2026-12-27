# Nodo · web interface

🌐 **English** · [Español](README.es.md)

Web interface for a personal assistant that uses local models through
[LM Studio](https://lmstudio.ai). Conversations are stored in the backend's
local database. The interface itself is in Spanish.

## Getting started on Windows

1. Install LM Studio and download/load the model you want to use. On this machine,
   the available chat model is `qwen3.5-9b`.
2. The local script starts the LM Studio server on `127.0.0.1:1234` and connects
   Nodo to the Qwen model. To configure it manually, set:

   ```powershell
   $env:NODO_LLM_PROVIDER = "lmstudio"
   $env:LMSTUDIO_URL = "http://localhost:1234"
   $env:NODO_MODEL = "qwen3.5-9b"
   ```

3. Start the backend in one terminal:

   ```powershell
   cd ..\backend
   .\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
   ```

4. Start the interface in another terminal:

   ```powershell
   npm run dev
   ```

   Open [http://localhost:3000](http://localhost:3000).

The backend must be up to date and running on port `8000`. If it is at another
address, set `NEXT_PUBLIC_API_URL` before starting or building the frontend. The
backend must also allow the web origin in its CORS configuration.

## DAX (OpenJarvis)

In Nodo, select **DAX** in the side menu. If OpenJarvis is not installed yet,
copy the command shown and run it in PowerShell. The official installer requires
Git and Python 3.10–3.13; it also installs `uv` and the OpenJarvis dependencies.
Its web interface also needs Node.js 22 or later. The screen shows the OpenJarvis
web chat when it is available, including its voice controls. DAX is the visible
name of the assistant inside Nodo; OpenJarvis remains the official name of the
engine and the installation.

The **Iniciar DAX** (Start DAX) button runs its local interface on ports `5173`
(web) and `8001` (API), separate from Nodo's (`3000` and `8000`). The installation
command skips the automatic start of the official service; the local startup
script keeps the Nodo and DAX ports separate. LM Studio must be running to chat
with local models.

The **Mis agentes** (My agents) section shows the OpenJarvis agent catalogue and
lets you check their status, run, pause and resume them. **Crear o configurar**
(Create or configure) opens the OpenJarvis builder inside Nodo, where you can use
templates, write instructions, choose tools and configure scheduled runs. Before
running an agent, review its tools: some can access files, run code or communicate
with external services. Nodo keeps its own independent local chat; OpenJarvis
manages the agents, their tasks and their history.
OpenJarvis keeps each agent's history in its local database and reuses the recent
context in later runs; restarting the service does not delete that history.

### Automatic start on Windows

The **Nodo Local Services** Windows task starts LM Studio, Nodo and DAX at logon.
The script first checks the existing services and only starts the missing ones;
all of them bind to `127.0.0.1`. Its log is at
`%LOCALAPPDATA%\Nodo\logs\startup.log`.

> If you installed Nodo before it was renamed, your task is called **ADRIA AI Local Services**:
> the "Reintentar servicios" (Retry services) button tries the new name first and then the old one, so there is no need to touch it.

The script is at [`scripts/start-local.ps1`](../../scripts/start-local.ps1).
To remove the automatic start without deleting the script, run:

```powershell
Unregister-ScheduledTask -TaskName "Nodo Local Services" -Confirm:$false   # or "ADRIA AI Local Services" on old installations
```

## Features

- Switch between the General and CyberLab spaces.
- Open DAX (OpenJarvis) in its own space and check its status.
- View and control OpenJarvis agents from their built-in catalogue.
- Create, open, rename and delete conversations.
- Choose models available on the local LM Studio server.
- Attach images for visual analysis if the active model supports vision.
- Adjust creativity in Nodo and the model's context in LM Studio.
- Store conversations and settings on the machine.

Nodo's chat sends the message and the content of the attachments to the configured
model provider (local LM Studio by default) and stores the history and attachments
in the local database. If you configure a remote provider, it will receive the
content sent. Dictation uses the browser's speech recognition; depending on the
browser and its configuration, audio could be processed by an external service.
The voice feature does not by itself guarantee local audio processing.

## Validation

From this folder:

```powershell
npm run lint
npm run build
```
