@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  CHAY KIEM THU TU DONG MODULE 1 (DOC LAP + TICH HOP)
echo ============================================================
echo.
echo [1/2] Kiem thu doc lap Module 1 (Registry, Round-Robin, Failover, Health Check, Concurrency)...
python scripts\test_gateway.py
if errorlevel 1 goto :fail

echo.
echo [2/2] Kiem thu tich hop Gateway THAT + Module 2 THAT (va Module 3 neu da merge)...
python scripts\test_integration.py
if errorlevel 1 goto :fail

echo.
echo ============================================================
echo  TAT CA BAI KIEM THU DEU PASS!
echo ============================================================
pause
exit /b 0

:fail
echo.
echo [LOI] Co bai kiem thu bi FAIL. Xem chi tiet o tren.
pause
exit /b 1
