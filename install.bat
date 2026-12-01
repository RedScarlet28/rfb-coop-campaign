@echo off
setlocal
rem Rush for Berlin Co-op Campaign - builds the co-op maps from your installed game.
rem Usage: install.bat            (mod folder inside the game folder)
rem        install.bat "D:\Games\Rush for Berlin Gold Edition"
cd /d "%~dp0"
title Rush for Berlin Co-op Campaign - install

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo Python 3.8 or newer is required: https://www.python.org/downloads/
  echo During setup, tick "Add python.exe to PATH". Then run install.bat again.
  pause
  exit /b 1
)

set "GAMEARG="
if not "%~1"=="" set GAMEARG=--game "%~1"

echo Building co-op maps from your game files. This takes a few minutes...
echo. > install_log.txt
for %%N in (2 3 4) do (
  echo   %%N players...
  %PY% tools\coopify.py --all --addon -n %%N --install %GAMEARG% >> install_log.txt 2>&1
  if errorlevel 1 goto failed
)
findstr /c:"Game folder not found" install_log.txt >nul && goto failed

for /f %%C in ('findstr /b /c:"== " install_log.txt ^| find /c /v ""') do set COUNT=%%C
echo.
echo Done: %COUNT% co-op maps installed into multimaps\Cooperative.
echo Host a multiplayer game, choose game type Cooperative, and pick a "(N) Coop ..." map.
echo Details: install_log.txt
pause
exit /b 0

:failed
echo.
echo Installation failed. See install_log.txt:
type install_log.txt | findstr /i "error failed not found"
pause
exit /b 1
