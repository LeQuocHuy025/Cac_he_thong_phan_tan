@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  THU GHEP CA NHOM (dung Gateway va Module 3 GIA LAP)
echo  Co code that cua ban nao thi tat cua so gia lap tuong ung
echo  va bat code that cung port (Gateway: 8000).
echo  Hay DONG cac cua so server cu truoc khi chay.
echo ============================================================
pause
if exist data rmdir /s /q data
start "Gateway gia lap 8000" cmd /k python scripts\mock_gateway.py
timeout /t 3 /nobreak >nul
start "Inventory 5001" cmd /k python run.py --port 5001 --ttl 60
start "Inventory 5002" cmd /k python run.py --port 5002 --ttl 60
start "Module 3 gia lap 6001" cmd /k python scripts\mock_order_service.py
echo.
echo Da bat 4 cua so. Trong Postman chay folder "10. Chay chung ca nhom".
pause
