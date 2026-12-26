$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPython = Join-Path $repoRoot ".venv\Scripts\python.exe"
$venvPyInstaller = Join-Path $repoRoot ".venv\Scripts\pyinstaller.exe"
$scriptPath = Join-Path $repoRoot "md2bwpdf.py"
$cssPath = Join-Path $repoRoot "print_style.css"
$releaseInstaller = Join-Path $repoRoot "release_assets\install.ps1"

if (-not (Test-Path $venvPython)) {
    throw "Virtual environment Python not found at $venvPython. Create .venv and install requirements-dev.txt first."
}

if (-not (Test-Path $venvPyInstaller)) {
    Write-Host "Installing PyInstaller..."
    & $venvPython -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) { throw "Failed to install PyInstaller." }
}

$buildDir = Join-Path $env:TEMP "md2bwpdf_build"
if (Test-Path $buildDir) {
    Remove-Item $buildDir -Recurse -Force
}

try {
    Write-Host "Building standalone md2bwpdf.exe..."
    & $venvPyInstaller `
        --onefile `
        --noconsole `
        --clean `
        --noconfirm `
        --name md2bwpdf `
        --collect-all markdown `
        --hidden-import=tkinter `
        --hidden-import=tkinter.ttk `
        --hidden-import=tkinter.messagebox `
        --add-data "$cssPath;." `
        --workpath "$buildDir\build" `
        --specpath "$buildDir" `
        --distpath "$buildDir\dist" `
        $scriptPath
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

    Copy-Item $cssPath "$buildDir\dist\print_style.css" -Force
    Copy-Item $releaseInstaller "$buildDir\dist\install.ps1" -Force
    & "$buildDir\dist\install.ps1"
} finally {
    if (Test-Path $buildDir) {
        Remove-Item $buildDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
