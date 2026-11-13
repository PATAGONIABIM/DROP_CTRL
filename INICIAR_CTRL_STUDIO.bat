@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "CTRL_HOST=127.0.0.1"
set "CTRL_PORT=18432"
set "CTRL_TOKEN="

if exist ".env" (
  for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
    set "K=%%A"
    set "V=%%B"
    if "!K!"=="CTRL_STUDIO_HOST" if not "!V!"=="" set "CTRL_HOST=!V!"
    if "!K!"=="CTRL_STUDIO_PORT" if not "!V!"=="" set "CTRL_PORT=!V!"
    if "!K!"=="LOCAL_NOTIFY_TOKEN" if not "!V!"=="" set "CTRL_TOKEN=!V!"
  )
)

set "OPEN_BROWSER=1"
set "USE_TRAY=1"
set "CONSOLE_MODE=0"
set "STOP_MODE=0"

:parse_args
if "%~1"=="" goto args_done
if /I "%~1"=="--no-browser" set "OPEN_BROWSER=0"
if /I "%~1"=="--no-tray" set "USE_TRAY=0"
if /I "%~1"=="--console" set "CONSOLE_MODE=1"
if /I "%~1"=="--stop" set "STOP_MODE=1"
shift
goto parse_args
:args_done

set "BRIDGE_URL=http://%CTRL_HOST%:%CTRL_PORT%/"
set "HEALTH_URL=http://%CTRL_HOST%:%CTRL_PORT%/api/health"
set "SHUTDOWN_URL=http://%CTRL_HOST%:%CTRL_PORT%/api/shutdown"

if "%STOP_MODE%"=="1" (
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$h=@{}; if($env:CTRL_TOKEN){$h['X-Ctrl-Token']=$env:CTRL_TOKEN}; " ^
    "try { Invoke-RestMethod -Uri '%SHUTDOWN_URL%' -Method Post -Headers $h -ContentType 'application/json' -Body '{}' -TimeoutSec 3 | Out-Null; Write-Host '[CTRL-STUDIO] Servidor detenido.' } " ^
    "catch { Write-Host '[CTRL-STUDIO] No se detecto servidor activo en %BRIDGE_URL%' }"
  exit /b 0
)

set "PYTHON_EXE="
set "PYTHONW_EXE="

if exist ".venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if exist ".venv\Scripts\pythonw.exe" set "PYTHONW_EXE=%~dp0.venv\Scripts\pythonw.exe"

if not defined PYTHON_EXE (
  for /f "delims=" %%P in ('where python.exe 2^>nul') do (
    if not defined PYTHON_EXE set "PYTHON_EXE=%%P"
  )
)
if not defined PYTHONW_EXE (
  for /f "delims=" %%P in ('where pythonw.exe 2^>nul') do (
    if not defined PYTHONW_EXE set "PYTHONW_EXE=%%P"
  )
)
if not defined PYTHON_EXE (
  py -3 -c "import sys; print(sys.executable)" >nul 2>&1
  if not errorlevel 1 (
    for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)"') do set "PYTHON_EXE=%%P"
  )
)
if not defined PYTHONW_EXE if defined PYTHON_EXE (
  for %%D in ("%PYTHON_EXE%") do (
    if exist "%%~dpDpythonw.exe" set "PYTHONW_EXE=%%~dpDpythonw.exe"
  )
)

if not defined PYTHON_EXE (
  echo [ERROR] No se encontro Python 3 en PATH ni .venv. Instale Python 3.10+.
  pause
  exit /b 1
)

set "TRAY_FLAG="
if "%USE_TRAY%"=="1" set "TRAY_FLAG=--tray"

if "%CONSOLE_MODE%"=="1" (
  echo [CTRL-STUDIO] Iniciando puente en modo consola: %BRIDGE_URL%
  set "BROWSER_FLAG="
  if "%OPEN_BROWSER%"=="1" set "BROWSER_FLAG=--open-browser"
  "%PYTHON_EXE%" -m src.bridge_server --host "%CTRL_HOST%" --port "%CTRL_PORT%" %TRAY_FLAG% %BROWSER_FLAG%
  exit /b %ERRORLEVEL%
)

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "try { $r = Invoke-WebRequest -Uri '%HEALTH_URL%' -UseBasicParsing -TimeoutSec 1; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
if not errorlevel 1 (
  echo [CTRL-STUDIO] Instancia ya activa en %BRIDGE_URL%
  if "%OPEN_BROWSER%"=="1" start "" "%BRIDGE_URL%"
  exit /b 0
)

if not exist "logs" mkdir "logs" >nul 2>&1
set "LAUNCH_BIN=%PYTHONW_EXE%"
if not defined LAUNCH_BIN set "LAUNCH_BIN=%PYTHON_EXE%"

echo [CTRL-STUDIO] Iniciando demonio local en %BRIDGE_URL% ...
start "CTRL-Studio" /B "%LAUNCH_BIN%" -m src.bridge_server --host "%CTRL_HOST%" --port "%CTRL_PORT%" %TRAY_FLAG% --quiet --log-file "%~dp0logs\ctrl_studio.log"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ok=$false; for($i=0; $i -lt 40; $i++) { try { $r=Invoke-WebRequest -Uri '%HEALTH_URL%' -UseBasicParsing -TimeoutSec 1; if($r.StatusCode -eq 200){ $ok=$true; break } } catch {}; Start-Sleep -Milliseconds 250 }; if(-not $ok){ exit 1 }"
if errorlevel 1 (
  echo [ERROR] El puente no respondio en %BRIDGE_URL%. Revise logs\ctrl_studio.log
  exit /b 1
)

echo [CTRL-STUDIO] Puente listo en %BRIDGE_URL%
if "%OPEN_BROWSER%"=="1" start "" "%BRIDGE_URL%"
exit /b 0

