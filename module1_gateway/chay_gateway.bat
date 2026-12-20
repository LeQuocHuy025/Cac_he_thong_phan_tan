@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  MODULE 1 - SERVICE REGISTRY (UDDI-Lite) ^& API GATEWAY
echo  Phu trach: Vo Gia Huy  ^|  Cong mac dinh: http://127.0.0.1:8000
echo ============================================================
python run.py --port 8000
pause
