@echo off
setlocal
cd /d "%~dp0"
if "%NASRALGO_TEACHER_PIN%"=="" (
  set /p NASRALGO_TEACHER_PIN=Definissez le code PIN professeur pour cette session : 
)
if "%NASRALGO_TEACHER_PIN%"=="" (
  echo Un code PIN professeur est requis.
  pause
  exit /b 1
)
where python >nul 2>nul || (echo Python 3.11+ est requis.& pause & exit /b 1)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
pip install -r backend\requirements.txt
start "NasrAlgo API" cmd /k "cd /d %~dp0backend && uvicorn main:app --host 127.0.0.1 --port 8000"
cd frontend
if not exist node_modules call npm install
npm run dev -- --host 127.0.0.1
