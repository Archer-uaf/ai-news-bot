@echo off
cd /d "%~dp0"

docker compose up -d postgres rabbitmq redis

start "api" /D "%~dp0" powershell -NoExit -Command ".\.venv\Scripts\python.exe -m uvicorn app.main:app --reload"
start "worker" /D "%~dp0" powershell -NoExit -Command ".\.venv\Scripts\celery.exe -A celery_worker.celery_app worker --loglevel=info --pool=solo"
start "beat" /D "%~dp0" powershell -NoExit -Command ".\.venv\Scripts\celery.exe -A celery_worker.celery_app beat --loglevel=info"

echo Swagger: http://127.0.0.1:8000/docs
pause
