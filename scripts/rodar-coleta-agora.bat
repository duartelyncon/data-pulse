@echo off
rem Roda a rotina diaria agora (backup semanal, coleta de 7 dias, alertas e retencao).
cd /d "%~dp0.."
title Dashboard de clientes - rotina diaria
".venv\Scripts\python.exe" src\run_daily.py
pause
