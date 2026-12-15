# fetch_ghidra.ps1 — установка Ghidra 12.2 + JDK 25 в целевой каталог (по умолчанию toolchain\reverse внутри репозитория)
# (локальная альтернатива серверному run.sh; зеркала msys2 отдают 403, GitHub доступен)
# Запуск: powershell -ExecutionPolicy Bypass -File scripts\fetch_ghidra.ps1 [-dest <каталог>]
param([string]$dest = (Join-Path (Split-Path -Parent $PSScriptRoot) "..\toolchain\reverse"))
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $dest | Out-Null

# JDK 25 Temurin (win x64, zip)
$jdkZip = "$dest\jdk25.zip"
if (-not (Test-Path "$dest\jdk")) {
    Write-Host "downloading JDK 25..."
    # GitHub-релизы Adoptium (api.adoptium.net редиректит на последний Temurin 25 JRE/JDK)
    $jdkUrl = "https://api.adoptium.net/v3/binary/latest/25/ga/windows/x64/jdk/hotspot/normal/eclipse"
    Invoke-WebRequest -Uri $jdkUrl -OutFile $jdkZip -MaximumRedirection 10
    Expand-Archive -Path $jdkZip -DestinationPath "$dest\jdktmp" -Force
    $jdkDir = Get-ChildItem "$dest\jdktmp" -Directory | Select-Object -First 1
    Move-Item $jdkDir.FullName "$dest\jdk"
    Remove-Item -Recurse -Force "$dest\jdktmp", $jdkZip
}
Write-Host "JDK: $dest\jdk"

# Ghidra 12.2 PUBLIC (GitHub releases)
$ghidraZip = "$dest\ghidra.zip"
if (-not (Test-Path "$dest\ghidra")) {
    Write-Host "downloading Ghidra 12.2..."
    $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/NationalSecurityAgency/ghidra/releases/tags/Ghidra_12.2_build"
    $asset = $rel.assets | Where-Object { $_.name -like "*PUBLIC_*.zip" -and $_.name -notlike "*src*" } | Select-Object -First 1
    if (-not $asset) { throw "ghidra zip asset not found in release $($rel.tag_name)" }
    Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $ghidraZip -MaximumRedirection 10
    Expand-Archive -Path $ghidraZip -DestinationPath "$dest\ghidratmp" -Force
    $gdir = Get-ChildItem "$dest\ghidratmp" -Directory | Select-Object -First 1
    Move-Item $gdir.FullName "$dest\ghidra"
    Remove-Item -Recurse -Force "$dest\ghidratmp", $ghidraZip
}
Write-Host "Ghidra: $dest\ghidra"
Write-Host "OK: use scripts/reexport_typed.py"
