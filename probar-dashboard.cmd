@echo off
setlocal
pushd "%~dp0" || exit /b 1

rem Uso: probar-dashboard.cmd          -> Wokwi (ordenes a demo-sala-francesco)
rem      probar-dashboard.cmd placa    -> placa real (ordenes a casa-01)
if not "%~2"=="" goto uso
if "%~1"=="" goto wokwi
if /i "%~1"=="placa" goto placa
goto uso

:wokwi
set "DISPOSITIVO=demo-sala-francesco"
set "MODO=Wokwi - simulacion"
goto iniciar

:placa
set "DISPOSITIVO=casa-01"
set "MODO=placa real"
goto iniciar

:uso
echo Uso: probar-dashboard.cmd [placa]
echo   sin argumento : Wokwi, ordenes a demo-sala-francesco
echo   placa         : placa real, ordenes a casa-01
popd
exit /b 1

:iniciar
python -c "import paho.mqtt.client" 2>nul
if errorlevel 1 (
    echo Instala las dependencias con: python -m pip install -r backend/requirements.txt
    popd
    exit /b 1
)

set "URL=http://127.0.0.1:8018/"
echo Modo: %MODO% - dispositivo de comandos: %DISPOSITIVO%
echo Dashboard: %URL%
start "" /min python -c "import time, webbrowser; time.sleep(2); webbrowser.open('%URL%')"
python -u -m backend.main --broker broker.emqx.io --prefijo utp/ds8/1gs133/sls-smart-lighting --puerto 8018 --dispositivo-comandos %DISPOSITIVO%
set "RESULTADO=%ERRORLEVEL%"
popd
exit /b %RESULTADO%
