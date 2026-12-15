@echo off
rem Starts LeakGuard: the website, the reminder worker and the browser.
cd /d "%~dp0"
rem The website serves styles from staticfiles, so copy the newest ones there first.
venv\Scripts\python.exe manage.py collectstatic --noinput
rem After an update the database may need new columns.
venv\Scripts\python.exe manage.py migrate --noinput
start "LeakGuard website" cmd /k venv\Scripts\python.exe manage.py runserver
start "LeakGuard email worker" cmd /k venv\Scripts\python.exe manage.py send_reminders
timeout /t 5 /nobreak >nul
start http://localhost:8000
