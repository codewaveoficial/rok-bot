@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m src.cli --probe) else (python -m src.cli --probe)
pause
