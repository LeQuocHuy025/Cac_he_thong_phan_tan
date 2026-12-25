@echo off
cd /d "%~dp0"
echo Bat Gateway gia lap (8000), Kho (5001, 5002), Module 3 (6001, 6002).
echo Co Gateway that cua Vo Gia Huy thi dong cua so "Gateway gia lap" va bat code that cung cong 8000.
echo Hay DONG cac cua so server cu truoc khi chay.
pause
start "Gateway gia lap 8000" cmd /k python ..\module2_inventory\scripts\mock_gateway.py
start "Inventory 5001" cmd /k python ..\module2_inventory\run.py --port 5001 --ttl 30
start "Inventory 5002" cmd /k python ..\module2_inventory\run.py --port 5002 --ttl 30
start "Order 6001" cmd /k python run.py --port 6001
start "Order 6002" cmd /k python run.py --port 6002
echo Da bat 5 cua so. Mo Postman, import postman_collection.json va chay theo thu tu.
pause
