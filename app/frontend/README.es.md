# Nodo · interfaz web

🌐 [English](README.md) · **Español**

Interfaz web para un asistente personal que usa modelos locales a través de
[LM Studio](https://lmstudio.ai). Las conversaciones se guardan en la base de
datos local del backend.

## Puesta en marcha en Windows

1. Instala LM Studio y descarga/carga el modelo que quieras usar. En este equipo,
   el modelo de chat disponible es `qwen3.5-9b`.
2. El script local inicia el servidor de LM Studio en `127.0.0.1:1234` y conecta
   Nodo al modelo Qwen. Para configurarlo manualmente, define:

   ```powershell
   $env:NODO_LLM_PROVIDER = "lmstudio"
   $env:LMSTUDIO_URL = "http://localhost:1234"
   $env:NODO_MODEL = "qwen3.5-9b"
   ```

3. Inicia el backend en una terminal:

   ```powershell
   cd ..\backend
   .\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
   ```

4. Inicia la interfaz en otra terminal:

   ```powershell
   npm run dev
   ```

   Abre [http://localhost:3000](http://localhost:3000).

El backend debe estar actualizado y ejecutándose en el puerto `8000`. Si está en
otra dirección, define `NEXT_PUBLIC_API_URL` antes de iniciar o compilar el
frontend. El backend también debe permitir el origen web en su configuración
CORS.

## DAX (OpenJarvis)

En Nodo, selecciona **DAX** en el menú lateral. Si OpenJarvis aún no está
instalado, copia el comando que aparece y ejecútalo en PowerShell. El instalador
oficial requiere Git y Python 3.10–3.13; también instala `uv` y las dependencias
de OpenJarvis. Para iniciar su interfaz web, también se necesita Node.js 22 o
superior. La pantalla muestra el chat web de OpenJarvis cuando está disponible,
incluidos sus controles de voz. DAX es el nombre visible del asistente dentro
de Nodo; OpenJarvis conserva el nombre oficial del motor y de la instalación.

El botón **Iniciar DAX** ejecuta su interfaz local usando los puertos
`5173` (web) y `8001` (API), separados de Nodo (`3000` y `8000`). El comando de
instalación omite el inicio automático del servicio oficial; el script local
de inicio mantiene los puertos de Nodo y DAX separados. LM Studio debe estar
iniciado para conversar con modelos locales.

La sección **Mis agentes** muestra el catálogo de agentes de OpenJarvis y permite
consultar su estado, ejecutarlos, pausarlos y reanudarlos. **Crear o configurar**
abre el constructor de OpenJarvis dentro de Nodo; desde allí puedes usar
plantillas, indicar instrucciones, elegir herramientas y configurar ejecuciones
programadas. Antes de ejecutar un agente, revisa sus herramientas: algunas
pueden acceder a archivos, ejecutar código o comunicarse con servicios externos.
Nodo conserva su chat local independiente; OpenJarvis gestiona los agentes,
sus tareas y su historial.
OpenJarvis conserva el historial de cada agente en su base de datos local y
reutiliza el contexto reciente en ejecuciones posteriores; reiniciar el servicio
no borra ese historial.

### Inicio automático en Windows

La tarea de Windows **Nodo Local Services** inicia LM Studio, Nodo y DAX al
iniciar sesión. El script comprueba primero los servicios existentes y solo
inicia los que faltan; todos se enlazan a `127.0.0.1`. Su registro está en
`%LOCALAPPDATA%\Nodo\logs\startup.log`.

> Si instalaste Nodo antes del cambio de nombre, tu tarea se llama **ADRIA AI Local Services**:
> el botón «Reintentar servicios» prueba primero el nombre nuevo y después el antiguo, así que no hace falta tocarla.

El script se encuentra en [`scripts/start-local.ps1`](../../scripts/start-local.ps1).
Para quitar el inicio automático sin borrar el script, ejecuta:

```powershell
Unregister-ScheduledTask -TaskName "Nodo Local Services" -Confirm:$false   # o "ADRIA AI Local Services" si es antigua
```

## Funciones

- Cambiar entre los espacios General y CyberLab.
- Abrir DAX (OpenJarvis) en su propio espacio y consultar su estado.
- Consultar y controlar agentes de OpenJarvis desde su catálogo integrado.
- Crear, abrir, renombrar y eliminar conversaciones.
- Elegir modelos disponibles en el servidor local de LM Studio.
- Adjuntar imágenes para análisis visual si el modelo activo admite visión.
- Ajustar la creatividad en Nodo y el contexto del modelo desde LM Studio.
- Guardar conversaciones y ajustes en el equipo.

El chat de Nodo envía el mensaje y el contenido de los adjuntos al proveedor de
modelos configurado (LM Studio local por defecto) y guarda el historial y los
adjuntos en la base de datos local. Si configuras un proveedor remoto, este
recibirá el contenido enviado. El dictado usa el reconocimiento de voz del
navegador; según el navegador y su configuración, el audio podría procesarse
mediante un servicio externo. La función de voz no garantiza por sí sola el
procesamiento local del audio.

## Validación

Desde esta carpeta:

```powershell
npm run lint
npm run build
```
