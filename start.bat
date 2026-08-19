@echo off
chcp 65001 >nul
echo ============================================
echo   TradeSphere - Запуск программы
echo ============================================
echo.

REM Проверяем туннель
echo [*] Проверка туннеля Cloudflare...
set TUNNEL_OK=0

REM Пытаемся запустить cloudflared для теста
start /b "" "%~dp0.venv\Lib\site-packages\pycloudflared\cloudflared-windows-amd64.exe" tunnel --url http://127.0.0.1:8000 --no-autoupdate >"%TEMP%\ts_tunnel_test.txt" 2>&1
timeout /t 12 /nobreak >nul
findstr /i "trycloudflare.com" "%TEMP%\ts_tunnel_test.txt" >nul 2>&1
if %errorlevel%==0 (
    set TUNNEL_OK=1
    echo [OK] Туннель работает!
)
taskkill /f /im cloudflared-windows-amd64.exe >nul 2>&1

if %TUNNEL_OK%==0 (
    echo.
    echo [!] Туннель не запустился.
    echo.
    echo Причина: TumanVPN блокирует подключение cloudflared к Cloudflare.
    echo.
    echo Решения:
    echo   1. Временно отключите TumanVPN и запустите этот скрипт снова
    echo   2. Добавьте cloudflared в исключения TumanVPN
    echo.
    echo Программа будет работать через веб-браузер:
    echo   http://localhost:8000
    echo.
)

echo.
echo [*] Запуск веб-сервера...
"%~dp0.venv\Scripts\python.exe" "%~dp0web_app.py"
pause
