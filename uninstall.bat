@echo off
setlocal
rem Removes the co-op maps created by install.bat (only files named "(N) Coop *").
cd /d "%~dp0"
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY set "PY=python"
set "GAMEARG="
if not "%~1"=="" set GAMEARG=--game "%~1"
%PY% tools\coopify.py --uninstall %GAMEARG%
echo The game's own co-op maps were not touched.
pause
