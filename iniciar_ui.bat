@echo off
title App Artigos Cientificos
cd /d "d:\App_Artigos_Cientificos"
if not exist ".venv\Scripts\python.exe" (
  echo Ambiente virtual .venv nao encontrado em d:\App_Artigos_Cientificos
  pause
  exit /b 1
)
start "" cmd /c "timeout /t 2 /nobreak >nul & start "" http://127.0.0.1:8000"
".venv\Scripts\python.exe" -m uvicorn src.web:app --host 127.0.0.1 --port 8000
pause
