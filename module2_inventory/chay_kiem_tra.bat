@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   KIEM TRA TU DONG MODULE 2 (bam 1 lan la xong)
echo ============================================
echo.
echo [Luu y] Hay DONG cac cua so server 5001/5002 cu truoc khi chay file nay.
echo.
pause
if exist data rmdir /s /q data
echo Dang bat 2 ban sao (cua so moi)...
start "Server 5001" cmd /k python run.py --port 5001 --ttl 10
start "Server 5002" cmd /k python run.py --port 5002 --ttl 10
echo Cho server khoi dong 6 giay...
timeout /t 6 /nobreak >nul
echo.
python scripts\demo_check.py
echo.
echo ============================================
echo  Xong. Xem so FAIL o dong TONG KET phia tren.
echo  0 FAIL = moi chuc nang chay dung.
echo  Dong 2 cua so Server khi khong dung nua.
echo ============================================
pause
