$ErrorActionPreference = "Stop"

$regKeys = @(
    "HKCU\Software\Classes\Applications\md2bwpdf.exe",
    "HKCU\Software\Classes\.md\OpenWithList\md2bwpdf.exe",
    "HKCU\Software\Classes\.markdown\OpenWithList\md2bwpdf.exe"
)

foreach ($key in $regKeys) {
    reg query $key *> $null
    if ($LASTEXITCODE -eq 0) {
        reg delete $key /f | Out-Null
        Write-Host "Removed registry key: $key"
    }
}

$installDir = Join-Path $env:LOCALAPPDATA "Programs\md2bwpdf"
if (Test-Path $installDir) {
    try {
        Remove-Item $installDir -Recurse -Force
        Write-Host "Removed folder: $installDir"
    } catch {
        throw "Could not remove $installDir. Close any open md2bwpdf dialog/window and try again."
    }
}

Write-Host "md2bwpdf uninstalled."
