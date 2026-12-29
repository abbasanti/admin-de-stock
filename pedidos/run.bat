@echo off
cd /d "%~dp0"
if not exist .env copy .env.example .env
for /f "usebackq tokens=1,* delims==" %%a in (".env") do set "%%a=%%b"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
pause
