@echo off
setlocal
cd /d "%~dp0"
title RoK Bot - build do executavel

echo ============================================
echo   RoK Bot - gerar RoKBot.exe (PyInstaller)
echo ============================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    set "PY=py -3"
) else (
    set "PY=python"
)

echo [1/3] Instalando dependencias + PyInstaller...
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo Falha ao instalar dependencias.
    pause
    exit /b 1
)

echo.
echo [2/3] Limpando builds antigos...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo.
echo [3/3] Gerando dist\RoKBot\RoKBot.exe ...
%PY% -m PyInstaller --noconfirm --clean rokbot.spec
if errorlevel 1 (
    echo.
    echo Falha no build. Veja a mensagem acima.
    pause
    exit /b 1
)

echo.
echo Build concluido: dist\RoKBot\RoKBot.exe
echo Copie a pasta dist\RoKBot inteira (ela e o app portatil).
pause
