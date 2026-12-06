@echo off
rem Free data collection (Task Scheduler: 07:00 Mon-Sat, 10:30 and 18:00 Mon-Fri).
rem No AI/API calls, no order features. Slot is picked from the current time.
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if not exist data\logs mkdir data\logs
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set D=%%i
echo ===== %date% %time% ===== >> "data\logs\collect_%D%.log"
".venv\Scripts\python.exe" collect.py >> "data\logs\collect_%D%.log" 2>&1
