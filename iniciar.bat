@echo off
setlocal
cd /d "%~dp0"
title RoK Bot - LDPlayer

echo ============================================
echo   RoK Bot - primeiro uso / iniciar
echo ============================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

echo [1/3] Instalando dependencias (so na primeira vez)...
%PY% -m pip install --upgrade pip >nul 2>nul
%PY% -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo Falha ao instalar dependencias. Verifique o Python 3.10+.
    pause
    exit /b 1
)

echo.
echo [2/3] Diagnostico do primeiro uso (LDPlayer, ADB, jogo, templates)...
%PY% -m src.cli --doctor

echo.
echo [3/3] Abrindo a interface...
%PY% main.py
if errorlevel 1 pause
