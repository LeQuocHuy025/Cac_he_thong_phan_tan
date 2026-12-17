@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [Luu y] Hay DONG cac cua so server 5001/5002 cu truoc khi chay file nay.
pause
if exist data rmdir /s /q data
start "Server 5001" cmd /k python run.py --port 5001 --ttl 60
start "Server 5002" cmd /k python run.py --port 5002 --ttl 60
echo Cho server khoi dong 6 giay...
timeout /t 6 /nobreak >nul
python scripts\demo_menu.py
pause
