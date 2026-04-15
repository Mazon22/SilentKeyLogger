param(
    [string]$Version = "1.0.0"
)

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

$python = Join-Path $projectRoot "venv\\Scripts\\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

function Test-PythonModule {
    param([string]$ModuleName)

    & $python -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('$ModuleName') else 1)"
    return ($LASTEXITCODE -eq 0)
}

if (-not (Test-PythonModule -ModuleName "PyInstaller")) {
    Write-Host "PyInstaller not found. Installing it..."
    & $python -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install PyInstaller."
    }
}

Write-Host "Cleaning previous build artifacts..."
Remove-Item "$projectRoot\\build" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "$projectRoot\\dist" -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item "$projectRoot\\installer-dist" -Recurse -Force -ErrorAction SilentlyContinue
New-Item "$projectRoot\\build" -ItemType Directory -Force | Out-Null

Write-Host "Building application payload..."
& $python -m PyInstaller "$projectRoot\\installer\\KeyTrackerApp.spec" --noconfirm --clean
if ($LASTEXITCODE -ne 0) {
    throw "Application payload build failed."
}

$payloadSource = Join-Path $projectRoot "dist\\KeyTracker"
$payloadZip = Join-Path $projectRoot "build\\payload.zip"

if (-not (Test-Path $payloadSource)) {
    throw "Payload folder not found: $payloadSource"
}

Write-Host "Packing payload into zip..."
if (Test-Path $payloadZip) {
    Remove-Item $payloadZip -Force
}

@"
from pathlib import Path
import zipfile

src = Path(r"$payloadSource")
dst = Path(r"$payloadZip")

with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zf:
    for path in src.rglob("*"):
        if path.is_file():
            zf.write(path, path.relative_to(src))
"@ | & $python -
if ($LASTEXITCODE -ne 0) {
    throw "Payload zip creation failed."
}

Write-Host "Building custom installer exe..."
& $python -m PyInstaller "$projectRoot\\installer\\CustomInstaller.spec" --noconfirm --clean --distpath "$projectRoot\\installer-dist" --workpath "$projectRoot\\build\\installer-work"
if ($LASTEXITCODE -ne 0) {
    throw "Custom installer build failed."
}

$installerExe = Join-Path $projectRoot "installer-dist\\KeyTrackerInstaller.exe"
if (-not (Test-Path $installerExe)) {
    throw "Installer exe not found after build: $installerExe"
}

$versionedInstaller = Join-Path $projectRoot "installer-dist\\KeyTrackerInstaller-$Version.exe"
Copy-Item $installerExe $versionedInstaller -Force

Write-Host "Done."
Write-Host "Installer exe: $installerExe"
Write-Host "Versioned copy: $versionedInstaller"
