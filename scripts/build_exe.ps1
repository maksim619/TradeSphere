# Build standalone Windows executable: dist\TradeSphere.exe
# Run: powershell -ExecutionPolicy Bypass -File scripts\build_exe.ps1

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "Not found: $python. Create venv first: python -m venv .venv"
}

& $python -m PyInstaller --noconfirm --clean --onefile --windowed --name TradeSphere --icon "$root\assets\icon.ico" --add-data "$root\assets;assets" --distpath "$root\dist" --workpath "$root\build\work" --specpath "$root\build" "$root\main.py"
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

if (Test-Path -LiteralPath "$root\build") {
    Remove-Item -LiteralPath "$root\build" -Recurse -Force
}
Write-Host "Built: $root\dist\TradeSphere.exe"
