@echo off
chcp 65001 >nul
title Excel Data Agent - Instalador

echo.
echo ╔══════════════════════════════════════════╗
echo ║        EXCEL DATA AGENT - SETUP          ║
echo ╚══════════════════════════════════════════╝
echo.

:: Verifica se Python está instalado
python --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Python nao encontrado!
    echo.
    echo Instale o Python em: https://www.python.org/downloads/
    echo IMPORTANTE: Marque a opcao "Add Python to PATH" durante a instalacao!
    echo.
    pause
    exit /b 1
)

echo [OK] Python encontrado:
python --version
echo.

:: Verifica se pip está disponível
pip --version >nul 2>&1
if errorlevel 1 (
    echo [ERRO] pip nao encontrado. Reinstale o Python marcando "Add to PATH".
    pause
    exit /b 1
)

echo [1/3] Instalando dependencias (pode demorar alguns minutos)...
echo.
pip install fastapi uvicorn[standard] python-multipart pandas openpyxl xlrd sqlalchemy aiosqlite numpy httpx pydantic pydantic-settings --quiet

if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao instalar dependencias.
    echo Tente rodar manualmente:
    echo   pip install fastapi uvicorn python-multipart pandas openpyxl sqlalchemy aiosqlite numpy
    pause
    exit /b 1
)

echo.
echo [OK] Dependencias instaladas com sucesso!
echo.

:: Cria pastas necessárias
echo [2/3] Criando estrutura de pastas...
if not exist "uploads" mkdir uploads
if not exist "results" mkdir results
echo [OK] Pastas criadas.
echo.

echo [3/3] Iniciando servidor...
echo.
echo ╔══════════════════════════════════════════╗
echo ║  Servidor rodando em:                    ║
echo ║  http://localhost:8000                   ║
echo ║  http://localhost:8000/chat              ║
echo ║                                          ║
echo ║  Pressione CTRL+C para parar             ║
echo ╚══════════════════════════════════════════╝
echo.

:: Detecta porta disponível e inicia
call :find_port
goto :start_server

:find_port
set PORT=8080
netstat -an | find ":%PORT% " >nul 2>&1
if not errorlevel 1 (
    set PORT=8081
    netstat -an | find ":%PORT% " >nul 2>&1
    if not errorlevel 1 (
        set PORT=3000
        netstat -an | find ":%PORT% " >nul 2>&1
        if not errorlevel 1 (
            set PORT=5000
        )
    )
)
exit /b

:start_server
echo [OK] Usando porta: %PORT%
echo.
echo ╔══════════════════════════════════════════╗
echo ║  Servidor rodando em:                    ║
echo ║  http://localhost:%PORT%                    ║
echo ║  http://localhost:%PORT%/chat               ║
echo ║                                          ║
echo ║  Pressione CTRL+C para parar             ║
echo ╚══════════════════════════════════════════╝
echo.

start /b cmd /c "timeout /t 3 >nul && start http://localhost:%PORT%"
python -m uvicorn backend.main:app --host 0.0.0.0 --port %PORT% --reload

if errorlevel 1 (
    echo.
    echo [ERRO] Falha ao iniciar. Tente rodar manualmente:
    echo   python -m uvicorn backend.main:app --port 9000
    echo.
    pause
)
