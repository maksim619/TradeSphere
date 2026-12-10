@echo off
chcp 65001 >nul
title TradeSphere
echo ============================================
echo   TradeSphere - AI Trading Terminal
echo ============================================
echo.
echo   Сайт:     http://localhost:8000
echo   Терминал: http://localhost:8000/app
echo.
echo   Остановка: Ctrl+C
echo.

"%~dp0.venv\Scripts\python.exe" "%~dp0web_app.py"
pause
