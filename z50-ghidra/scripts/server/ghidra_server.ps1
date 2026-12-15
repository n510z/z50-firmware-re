# Control the whole-EG Ghidra run on a rented server.
#   powershell -File scripts/server/ghidra_server.ps1 upload   # entries.tsv + scripts + EG -> /opt/z50/in
#   powershell -File scripts/server/ghidra_server.ps1 start    # status server + run.sh in background (nohup)
#   powershell -File scripts/server/ghidra_server.ps1 status   # phase, progress, last log lines
#   powershell -File scripts/server/ghidra_server.ps1 watch    # status every 60 s until complete/failed
#   powershell -File scripts/server/ghidra_server.ps1 fetch    # download + unpack to reports/ghidra-full
# Browser: http://<vast-host>:<status-port>/ (server port 1111; 8080 Jupyter, 9119 vast service), JSON at /status.json.
param(
    [Parameter(Mandatory=$true)][ValidateSet('upload','start','status','watch','fetch')][string]$Action,
    [string]$ServerHost = '<vast-host>',
    [int]$Port = 22,
    [string]$Key = "$env:USERPROFILE\.ssh\z50_vast_key",
    [string]$Firmware = 'firmware/extracted/z50-eg-stock.bin',
    [string]$Atlas = $(if ($env:Z50_ATLAS_DB) { $env:Z50_ATLAS_DB } else { 'reports/eg-atlas/57e834fac8f9.sqlite' })
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$svr = Join-Path $root 'scripts\server'
Set-Location $root
$sshArgs = @('-i', $Key, '-p', "$Port", '-o', 'BatchMode=yes', '-o', 'ServerAliveInterval=30')
function Remote([string]$cmd) { & ssh @sshArgs "root@$ServerHost" $cmd }

switch ($Action) {
  'upload' {
    $py = $env:Z50_PYTHON
    if (-not $py) { $py = 'python' }
    $tsv = Join-Path $root 'build\ghidra-entries.tsv'
    New-Item -ItemType Directory -Force (Split-Path -Parent $tsv) | Out-Null
    & $py -X utf8 "$svr/make_entries.py" $Atlas $tsv
    Remote 'mkdir -p /opt/z50/in'
    $files = @("$svr/run.sh","$svr/status_server.py","$svr/ghidra_url.py",
               "$svr/make_entries.py","$svr/Z50FullSeed.java","$svr/Z50FullExport.java",$tsv,$Firmware)
    & scp -i $Key -P $Port -o BatchMode=yes @files "root@${ServerHost}:/opt/z50/in/"
    Remote "cd /opt/z50/in && mv -f ghidra-entries.tsv entries.tsv && sha256sum $(Split-Path -Leaf $Firmware) && ls -la"
  }
  'start' {
    $eg = Split-Path -Leaf $Firmware
    Remote "cd /opt/z50 && (ss -ltn | grep -q ':1111 ' || setsid nohup python3 /opt/z50/in/status_server.py >/opt/z50/status_server.log 2>&1 </dev/null &) ; nohup bash in/run.sh /opt/z50/in/$eg > /opt/z50/run.log 2>&1 & sleep 2; cat /opt/z50/work/phase.txt 2>/dev/null; echo started"
  }
  'status' {
    Remote "cat /opt/z50/work/phase.txt 2>/dev/null; cat /opt/z50/work/status.json 2>/dev/null; uptime; tail -n 8 /opt/z50/work/headless.log 2>/dev/null; tail -n 3 /opt/z50/run.log 2>/dev/null; ls -la /opt/z50/z50-ghidra-export.tar.gz 2>/dev/null"
  }
  'watch' {
    while ($true) {
      $p = (Remote 'head -1 /opt/z50/work/phase.txt 2>/dev/null; cat /opt/z50/work/status.json 2>/dev/null') -join ' '
      Write-Host ("{0:HH:mm:ss} {1}" -f (Get-Date), $p)
      if ($p -match '^(packed|failed)') { break }
      Start-Sleep 60
    }
  }
  'fetch' {
    $dst = Join-Path $root 'reports\ghidra-full'
    New-Item -ItemType Directory -Force $dst | Out-Null
    & scp -i $Key -P $Port -o BatchMode=yes "root@${ServerHost}:/opt/z50/z50-ghidra-export.tar.gz" $dst
    tar -xzf (Join-Path $dst 'z50-ghidra-export.tar.gz') -C $dst
    Get-ChildItem $dst | Select-Object Name, Length
  }
}
