@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "%~dp0dist\TradeSphere.exe" (
  start "" "%~dp0dist\TradeSphere.exe"
  exit /b 0
)
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0main.py"
) else (
  start "" pythonw "%~dp0main.py"
)
