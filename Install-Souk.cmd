<# :
@echo off
title Souk by Moovma - installer
powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-Expression (Get-Content -LiteralPath '%~f0' -Raw)"
echo.
pause
exit /b
#>
# Souk by Moovma installer for Windows: downloads the latest plugin and copies it into KiCad.
$ErrorActionPreference = 'Stop'
$url = 'https://github.com/moovma/souk/releases/latest/download/souk.zip'

try {
    $documents = if ($env:SOUK_DOCS) { $env:SOUK_DOCS } else { [Environment]::GetFolderPath('MyDocuments') }
    $versions = @()
    foreach ($root in @((Join-Path $documents 'KiCad'), "$env:ProgramFiles\KiCad", "$env:LOCALAPPDATA\Programs\KiCad")) {
        if (Test-Path $root) {
            $versions += Get-ChildItem $root -Directory | Where-Object { $_.Name -match '^\d+\.\d+$' -and [double]$_.Name -ge 9 } | ForEach-Object Name
        }
    }
    $versions = @($versions | Sort-Object -Unique)
    if (-not $versions) { throw 'KiCad 9 or newer was not found. Install KiCad from kicad.org first.' }

    $work = Join-Path $env:TEMP ('souk-' + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $work | Out-Null
    $zip = Join-Path $work 'plugin.zip'
    Write-Host 'Downloading Souk...'
    if ($env:SOUK_ZIP) {
        Copy-Item $env:SOUK_ZIP $zip
    } else {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $ProgressPreference = 'SilentlyContinue'
        Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
    }
    Expand-Archive -Path $zip -DestinationPath $work

    foreach ($version in $versions) {
        $target = Join-Path $documents "KiCad\$version\scripting\plugins\moovma_souk"
        if (Test-Path $target) { Remove-Item $target -Recurse -Force }
        New-Item -ItemType Directory -Path $target -Force | Out-Null
        Copy-Item (Join-Path $work 'plugins\*') $target -Recurse
        Write-Host "Installed for KiCad $version"
    }
    Remove-Item $work -Recurse -Force
    Write-Host ''
    Write-Host 'Done. Close the KiCad PCB editor, open it again and click the Souk button.' -ForegroundColor Green
} catch {
    Write-Host "Installation failed: $_" -ForegroundColor Red
}
