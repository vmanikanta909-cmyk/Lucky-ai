@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe python -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
if not exist .env copy .env.example .env
echo.
echo Add your Gemini API key to .env, then press any key to start Lucky AI.
pause
uvicorn main_gemini:app --host 127.0.0.1 --port 8000
