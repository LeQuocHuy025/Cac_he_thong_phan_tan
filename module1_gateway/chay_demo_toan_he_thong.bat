@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  DEMO TOAN HE THONG VOI GATEWAY THAT (MODULE 1 - VO GIA HUY)
echo  - Gateway THAT (Module 1): port 8000
echo  - Inventory THAT (Module 2): port 5001, 5002
echo  - Order/Payment (Module 3): port 6001, 6002 (hoac mock neu chua merge)
echo  Hay DONG cac cua so server cu truoc khi chay.
echo ============================================================
pause

start "Module 1 - Gateway THAT (8000)" cmd /k python run.py --port 8000 --health-interval 5
timeout /t 2 /nobreak >nul

if exist "..\module2_inventory\run.py" (
    start "Module 2 - Inventory 5001" cmd /k "cd /d ..\module2_inventory && python run.py --port 5001 --ttl 60"
    start "Module 2 - Inventory 5002" cmd /k "cd /d ..\module2_inventory && python run.py --port 5002 --ttl 60"
)

if exist "..\module3_order\run.py" (
    start "Module 3 - Order 6001" cmd /k "cd /d ..\module3_order && python run.py --port 6001"
    start "Module 3 - Order 6002" cmd /k "cd /d ..\module3_order && python run.py --port 6002"
) else if exist "..\module2_inventory\scripts\mock_order_service.py" (
    start "Module 3 gia lap 6001" cmd /k "cd /d ..\module2_inventory && python scripts\mock_order_service.py"
)

echo.
echo Da mo cac cua so Terminal. Hay mo Postman, import file postman_collection.json de test!
pause
