🌐 **Español** · [English](../en/08-troubleshooting.md) · 📍 Paso 8 de 8 · [🏠 Índice](README.md)

# 8. Problemas frecuentes

Lo primero, siempre: despliega **«Diagnóstico de servicios»** (abajo a la izquierda). Dice qué pieza falla y, en **Registros locales**, enseña los últimos mensajes de cada una.

<p align="center"><img src="../img/diagnostico.png" alt="Panel de diagnóstico" width="280"></p>

## LM Studio sin conexión

**Síntoma:** abajo a la izquierda no pone «LM Studio conectado», o el diagnóstico dice que LM Studio no responde.

1. Abre LM Studio y comprueba que los modelos `qwen3.5-9b` y `text-embedding-nomic-embed-text-v1.5` están descargados.
2. Comprueba que el servidor local responde:
   ```powershell
   Invoke-RestMethod http://127.0.0.1:1234/v1/models | Select-Object -ExpandProperty data | Select-Object id
   ```
3. Si no responde, arráncalo a mano con la herramienta de LM Studio:
   ```powershell
   & "$env:USERPROFILE\.lmstudio\bin\lms.exe" server start --port 1234
   ```
4. Pulsa **Reintentar servicios** en el diagnóstico.

## El backend no arranca

**Síntoma:** «Nodo API» no está en línea.

- Mira el registro de arranque: `%LOCALAPPDATA%\Nodo\logs\startup.log` (`ADRIA-AI\logs` en instalaciones antiguas).
- Si dice que no encuentra `python.exe`, falta el entorno virtual: repite el [paso 3 de la instalación](01-instalacion.md#paso-3--prepara-el-backend-python).
- **Puerto ocupado:** comprueba qué proceso usa el 8000 (o el 3000 de la interfaz):
  ```powershell
  Get-NetTCPConnection -LocalPort 8000 -State Listen | ForEach-Object { Get-Process -Id $_.OwningProcess }
  ```

## `py` no se reconoce como comando

Algunas instalaciones de Python (por ejemplo, la de Microsoft Store) no traen el lanzador `py`. Usa `python -m venv .venv`.

## Windows no deja ejecutar el script

**Síntoma:** «la ejecución de scripts está deshabilitada en este sistema».
Lanza el script como dice la guía, con `powershell -ExecutionPolicy Bypass -File scripts\start-local.ps1`. Solo afecta a ese proceso: no cambia la política de seguridad del equipo.

## Las respuestas tardan mucho

- En LM Studio, comprueba que el modelo usa la **GPU** (*GPU offload* al máximo que permita tu tarjeta).
- Cierra otros programas que usen la GPU (juegos, editores de vídeo).
- Con un PC sin GPU, Nodo funciona, pero las respuestas largas pueden tardar minutos.

## El laboratorio sale cortado o «JSON inválido»

El modelo necesita **16K de contexto o más**: un laboratorio ocupa varios miles de *tokens*. El script de arranque ya lo carga así; si cargas el modelo a mano en LM Studio, sube el *Context Length* a 16384.

## La búsqueda en documentos no encuentra cosas que «dicen lo mismo»

Falta el modelo de embeddings (`text-embedding-nomic-embed-text-v1.5`). Sin él, Nodo solo busca por palabras exactas. Descárgalo en LM Studio y pulsa **Sincronizar carpeta** en Ajustes.

## El `.pkt` se queda «en cola»

El archivo lo crea el módulo de Packet Tracer. Abre Packet Tracer con el módulo activo ([cómo configurarlo](05-laboratorios-ccna.md#crear-el-pkt-automáticamente)). Mientras tanto, puedes usar el **kit ZIP**.

## «DAX · API: Sin conexión»

**Es normal.** Son los agentes opcionales (OpenJarvis), que no se arrancan salvo con `start-local.ps1 -ConOpenJarvis`.

## Cambié el código de la interfaz y no veo los cambios

La interfaz se sirve compilada. Recompílala:

```powershell
cd app\frontend
npx next build
```

y vuelve a arrancar Nodo.

---

¿No está tu problema? Abre un *issue* en el repositorio con lo que pone el panel de diagnóstico y las últimas líneas de `startup.log`.

| ← [Anterior: Cómo funciona por dentro](07-como-funciona-por-dentro.md) | [🏠 Índice](README.md) | [🏠 Volver al inicio](README.md) |
|:---|:---:|---:|
