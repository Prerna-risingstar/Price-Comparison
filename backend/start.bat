@echo off
echo Starting PricePulse Python Flask Backend...
cd /d "%~dp0"
if exist "venv\Scripts\python.exe" (
    venv\Scripts\python.exe -c "import flask, pandas, requests" 2>nul
    if %errorlevel%==0 (
        venv\Scripts\python.exe app.py
        goto :eof
    )
)
python app.py
