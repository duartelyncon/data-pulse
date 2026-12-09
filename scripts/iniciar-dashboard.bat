@echo off
rem Abre o dashboard de clientes (interface nova) no navegador: http://localhost:8600
rem Deixe esta janela aberta enquanto usa o dashboard; feche-a (ou aperte Ctrl+C) para encerrar.
cd /d "%~dp0.."
title Dashboard de clientes
if not exist ".venv\Scripts\python.exe" (
  echo Ambiente virtual nao encontrado em .venv. Veja a secao "Instalacao" do README.md.
  pause
  exit /b 1
)
if not exist "web\static\app.css" (
  echo A interface ainda nao foi compilada. Rode uma vez:  cd web  ^&^&  npm install  ^&^&  npm run build
  pause
  exit /b 1
)

rem Se o dashboard ja estiver aberto, so abre o navegador nele
netstat -ano | findstr /R /C:"127.0.0.1:8600 .*LISTENING" >nul
if %errorlevel%==0 (
  echo O dashboard ja esta rodando. Abrindo http://localhost:8600 ...
  start "" "http://localhost:8600"
  timeout /t 3 >nul
  exit /b 0
)

echo Abrindo o dashboard em http://localhost:8600 ...
echo (feche esta janela para encerrar o dashboard)
start "" /b cmd /c "timeout /t 3 >nul & start "" http://localhost:8600"
".venv\Scripts\python.exe" src\api.py
pause
