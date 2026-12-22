🌐 [Español](../es/08-problemas-frecuentes.md) · **English** · 📍 Step 8 of 8 · [🏠 Index](README.md)

# 8. Troubleshooting

First, always: expand **«Diagnóstico de servicios»** (*Service diagnostics*, bottom left). It tells you which piece is failing and, under **Registros locales** (*Local logs*), shows each one's latest messages.

<p align="center"><img src="../img/diagnostico.png" alt="Diagnostics panel" width="280"></p>

## LM Studio not connected

**Symptom:** bottom left does not read «LM Studio conectado» (*connected*), or diagnostics says LM Studio does not respond.

1. Open LM Studio and check that `qwen3.5-9b` and `text-embedding-nomic-embed-text-v1.5` are downloaded.
2. Check the local server answers:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:1234/v1/models | Select-Object -ExpandProperty data | Select-Object id
   ```
3. If it does not, start it by hand with LM Studio's tool:
   ```powershell
   & "$env:USERPROFILE\.lmstudio\bin\lms.exe" server start --port 1234
   ```
4. Press **Reintentar servicios** (*Retry services*) in the diagnostics panel.

## The backend does not start

**Symptom:** «Nodo API» is not online.

- Check the start-up log: `%LOCALAPPDATA%\Nodo\logs\startup.log` (`ADRIA-AI\logs` on older installs).
- If it cannot find `python.exe`, the virtual environment is missing: repeat [installation step 3](01-installation.md#step-3--set-up-the-backend-python).
- **Port in use:** check which process holds port 8000 (or 3000 for the interface):
  ```powershell
  Get-NetTCPConnection -LocalPort 8000 -State Listen | ForEach-Object { Get-Process -Id $_.OwningProcess }
  ```

## `py` is not recognised

Some Python installs (for example, the Microsoft Store one) do not include the `py` launcher. Use `python -m venv .venv`.

## Windows will not run the script

**Symptom:** "running scripts is disabled on this system".
Run the script as the guide says, with `powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1`. It only affects that process: the machine's security policy is unchanged.

## Answers are very slow

- In LM Studio, check the model uses the **GPU** (*GPU offload* as high as your card allows).
- Close other programs using the GPU (games, video editors).
- Without a GPU Nodo works, but long answers can take minutes.

## The lab comes out truncated or "invalid JSON"

The model needs **16K of context or more**: a lab takes several thousand tokens. The start-up script already loads it that way; if you load the model by hand in LM Studio, raise *Context Length* to 16384.

## Document search misses things that "mean the same"

The embedding model (`text-embedding-nomic-embed-text-v1.5`) is missing. Without it Nodo only searches by exact words. Download it in LM Studio and press **Sincronizar carpeta** (*Sync folder*) in Settings.

## The `.pkt` stays "en cola" (*queued*)

The file is created by the Packet Tracer module. Open Packet Tracer with the module running ([how to set it up](05-ccna-labs.md#create-the-pkt-automatically)). In the meantime you can use the **ZIP kit**.

## "DAX · API: Sin conexión" (*not connected*)

**That is normal.** These are the optional agents (OpenJarvis), which only start with `start-local.ps1 -ConOpenJarvis`.

## I changed the interface code and see no changes

The interface is served pre-built. Rebuild it:

```powershell
cd app\frontend
npx next build
```

and start Nodo again.

---

Your problem is not here? Open an *issue* in the repository with what the diagnostics panel shows and the last lines of `startup.log`.

| ← [Previous: Under the hood](07-under-the-hood.md) | [🏠 Index](README.md) | [🏠 Back to start](README.md) |
|:---|:---:|---:|
