@echo off
chcp 65001 >nul
title Excel Data Agent

echo.
echo Iniciando Excel Data Agent...
echo Acesse: http://localhost:8000
echo Pressione CTRL+C para parar.
echo.

:: Detecta porta disponível
set PORT=8080
netstat -an | find ":8080 " >nul 2>&1
if not errorlevel 1 set PORT=8081
netstat -an | find ":8081 " >nul 2>&1
if not errorlevel 1 set PORT=3000
netstat -an | find ":3000 " >nul 2>&1
if not errorlevel 1 set PORT=5000

echo Porta selecionada: %PORT%
echo Acesse: http://localhost:%PORT%
echo.

start /b cmd /c "timeout /t 2 >nul && start http://localhost:%PORT%"
python -m uvicorn backend.main:app --host 0.0.0.0 --port %PORT% --reload

if errorlevel 1 (
    echo.
    echo ERRO ao iniciar. Dependencias instaladas?
    echo Execute: instalar_e_rodar.bat
    echo.
    pause
)
