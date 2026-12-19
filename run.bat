@echo off
rem stockpick: auth server (8041), partner A2A agent (8042), API (8040), UI (8501)
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist .venv\Scripts\python.exe (
  echo [setup] creating .venv ...
  py -3.15 -m venv .venv || exit /b 1
  .venv\Scripts\python -m pip install -r requirements.txt || exit /b 1
)
if not exist eval\report.json .venv\Scripts\python -m eval.run_eval
start "stockpick AUTH" cmd /k ".venv\Scripts\python -m uvicorn app.security.aserver:app --port 8041"
start "stockpick PARTNER" cmd /k ".venv\Scripts\python -m uvicorn app.a2a.partner:app --port 8042"
timeout /t 3 >nul
start "stockpick API" cmd /k ".venv\Scripts\python -m uvicorn app.main:app --port 8040"
timeout /t 5 >nul
start "stockpick UI" cmd /k ".venv\Scripts\python -m streamlit run ui\app.py --server.port 8501"
timeout /t 4 >nul
start http://localhost:8501
