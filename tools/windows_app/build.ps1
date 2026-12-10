# Сборка Windows-приложения TradeSphere (ярлык + установщик).
# Запуск: powershell -ExecutionPolicy Bypass -File tools\windows_app\build.ps1

$ErrorActionPreference = "Stop"

$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$source = $PSScriptRoot
$out = Join-Path $root "assets\windows"
$csc = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if (-not (Test-Path -LiteralPath $csc)) {
    throw "Не найден компилятор .NET Framework: $csc"
}
if (-not (Test-Path -LiteralPath $out)) {
    New-Item -ItemType Directory -Path $out | Out-Null
}

$ico = Join-Path $out "TradeSphere.ico"
$png = Join-Path $root "web_static\icons\icon-512.png"
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $ico)) {
    if (-not (Test-Path -LiteralPath $python)) {
        throw "Нет $ico и нет .venv для генерации иконки"
    }
    $iconScript = @"
from PIL import Image
img = Image.open(r'$png').convert('RGBA')
img.save(r'$ico', format='ICO', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])
"@
    $temp = Join-Path $env:TEMP "ts_make_ico.py"
    Set-Content -LiteralPath $temp -Value $iconScript -Encoding UTF8
    & $python $temp
}

& $csc /nologo /target:winexe /optimize+ `
    "/win32icon:$ico" "/out:$(Join-Path $out 'TradeSphere.exe')" `
    (Join-Path $source "Launcher.cs") /reference:System.Windows.Forms.dll

& $csc /nologo /target:winexe /optimize+ `
    "/win32icon:$ico" "/out:$(Join-Path $out 'Setup.exe')" `
    (Join-Path $source "Setup.cs") `
    /reference:System.Windows.Forms.dll,System.Drawing.dll

& $csc /nologo /target:winexe /optimize+ `
    "/win32icon:$ico" "/out:$(Join-Path $out 'Uninstall.exe')" `
    (Join-Path $source "Uninstall.cs") /reference:System.Windows.Forms.dll

Get-ChildItem -LiteralPath $out | Select-Object Name, Length | Format-Table -AutoSize
