@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  set "PYTHON=python"
) else (
  set "PYTHON=py -3"
)
if not exist ".venv\Scripts\python.exe" (
  %PYTHON% -m venv .venv
  if errorlevel 1 (
    echo Python 3.10 oder neuer fehlt. Installiere Python passend zu Windows ARM64 oder x64.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -c "import mcp, httpx, tkinter, socksio" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Installation fehlgeschlagen. Pruefe Internetverbindung und Python-Version.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m audio_director.gui
if errorlevel 1 pause
