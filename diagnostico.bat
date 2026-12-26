@echo off
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m src.cli --doctor) else (python -m src.cli --doctor)
pause
