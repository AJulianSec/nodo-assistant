@echo off
chcp 65001 >nul
title ADRIA - Encender modelo local
rem Uso: doble clic (muestra el resultado) o "encender-modelo.bat /auto" (arranque de Windows, sin ventana ni pausa).
set LMS=%USERPROFILE%\.lmstudio\bin\lms.exe
set AUTO=0
if /i "%~1"=="/auto" set AUTO=1
set LOG=%~dp0logs\encender-modelo.log
if not exist "%~dp0logs" mkdir "%~dp0logs"

if %AUTO%==1 (
  rem Al iniciar sesion Windows aun esta arrancando cosas: se espera un poco.
  ping -n 46 127.0.0.1 >nul
  call :run >> "%LOG%" 2>&1
  exit /b
)
call :run
echo.
echo Para apagarlo y liberar la grafica: "%LMS%" unload --all  y  "%LMS%" server stop
pause
exit /b

:run
echo ===== %date% %time%
if not exist "%LMS%" (
  echo No encuentro LM Studio. Abrelo una vez para que instale su herramienta lms.
  exit /b 1
)
set TRIES=0
:server
"%LMS%" server start --port 1234
if errorlevel 1 (
  set /a TRIES+=1
  if %TRIES% lss 5 (
    echo El servidor aun no arranca, reintento en 20 s...
    ping -n 21 127.0.0.1 >nul
    goto server
  )
  echo No se pudo encender el servidor de LM Studio.
  exit /b 1
)
"%LMS%" ps | findstr /i "qwen3.5-9b" >nul
if errorlevel 1 (
  echo Cargando qwen3.5-9b en la tarjeta grafica, 16k de contexto...
  "%LMS%" load qwen3.5-9b --context-length 16384 --gpu max -y
) else (
  echo qwen3.5-9b ya estaba cargado.
)
"%LMS%" ps
echo Listo: ADRIA ya puede usar la IA local.
exit /b 0
