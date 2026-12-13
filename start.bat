@echo off
rem Starts LeakGuard: the website, the email worker and the browser.
cd /d "%~dp0"
start "LeakGuard website" cmd /k venv\Scripts\python.exe manage.py runserver
start "LeakGuard email worker" cmd /k venv\Scripts\python.exe manage.py send_reminders
timeout /t 5 /nobreak >nul
start http://localhost:8000
