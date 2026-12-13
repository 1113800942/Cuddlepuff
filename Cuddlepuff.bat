@echo off
cd /d "%~dp0"
rem Set up / update the environment with uv (slow only the first time), then start the pet with pythonw (no console window).
rem Released zips carry bin\uv.exe (see vendor\uv), so users install nothing; otherwise a uv on PATH is used.
set "UV=uv"
if exist "%~dp0bin\uv.exe" set "UV=%~dp0bin\uv.exe"
"%UV%" sync --no-dev --inexact --quiet || (echo Environment setup failed, see the messages above. & pause & exit /b 1)
rem First run only: portable Node + the Claude / Codex connectors (cuddlepuff\firstrun). Skipped in a second once done; never blocks the pet.
".venv\Scripts\python.exe" -m cuddlepuff.firstrun
start "" ".venv\Scripts\pythonw.exe" -m cuddlepuff
