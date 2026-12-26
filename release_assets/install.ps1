$ErrorActionPreference = "Stop"

$sourceExe = Join-Path $PSScriptRoot "md2bwpdf.exe"
$sourceCss = Join-Path $PSScriptRoot "print_style.css"

if (-not (Test-Path $sourceExe)) {
    throw "md2bwpdf.exe not found next to this script ($sourceExe)."
}

$installDir = Join-Path $env:LOCALAPPDATA "Programs\md2bwpdf"
$exePath = Join-Path $installDir "md2bwpdf.exe"
New-Item -ItemType Directory -Force -Path $installDir | Out-Null

try {
    Copy-Item $sourceExe $exePath -Force
    Unblock-File $exePath -ErrorAction SilentlyContinue
} catch {
    throw "Could not overwrite $exePath. Close any open md2bwpdf dialog/window and try again."
}

if (Test-Path $sourceCss) {
    $destCss = Join-Path $installDir "print_style.css"
    if (-not (Test-Path $destCss)) {
        Copy-Item $sourceCss $destCss -Force
    }
}

$exeReg = $exePath.Replace('\', '\\')
$regInstall = @"
Windows Registry Editor Version 5.00

[HKEY_CURRENT_USER\Software\Classes\Applications\md2bwpdf.exe]
"FriendlyAppName"="MD to B&W PDF"

[HKEY_CURRENT_USER\Software\Classes\Applications\md2bwpdf.exe\SupportedTypes]
".md"=""
".markdown"=""

[HKEY_CURRENT_USER\Software\Classes\Applications\md2bwpdf.exe\shell\open]
"FriendlyAppName"="Convert to B&W PDF..."

[HKEY_CURRENT_USER\Software\Classes\Applications\md2bwpdf.exe\shell\open\command]
@="\"$exeReg\" --gui --open \"%1\""

[HKEY_CURRENT_USER\Software\Classes\.md\OpenWithList\md2bwpdf.exe]

[HKEY_CURRENT_USER\Software\Classes\.markdown\OpenWithList\md2bwpdf.exe]
"@
$regUninstall = @"
Windows Registry Editor Version 5.00

[-HKEY_CURRENT_USER\Software\Classes\Applications\md2bwpdf.exe]

[-HKEY_CURRENT_USER\Software\Classes\.md\OpenWithList\md2bwpdf.exe]

[-HKEY_CURRENT_USER\Software\Classes\.markdown\OpenWithList\md2bwpdf.exe]
"@

$regInstallPath = Join-Path $installDir "register_open_with.reg"
$regUninstallPath = Join-Path $installDir "unregister_open_with.reg"
Set-Content -Path $regInstallPath -Value $regInstall -Encoding Unicode
Set-Content -Path $regUninstallPath -Value $regUninstall -Encoding Unicode

Write-Host "Registering File Explorer 'Open with' entry (per-user, default app unchanged)..."
reg import $regInstallPath
if ($LASTEXITCODE -ne 0) { throw "Failed to import registry file." }

Write-Host "Installed: $exePath"
Write-Host "Right-click any .md file -> Open with -> MD to B&W PDF"
