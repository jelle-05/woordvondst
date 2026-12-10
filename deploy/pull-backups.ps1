# Haalt de dagelijkse back-ups van de VPS naar deze pc (alleen bestanden die hier nog niet staan).
# Gebruik:   .\deploy\pull-backups.ps1              # nu ophalen
#            .\deploy\pull-backups.ps1 -Install     # geplande taak aanmaken: elke dag om 12:30 (of zodra de pc aan is)
param(
    [string]$Server = "root@82.165.48.35",
    [string]$Target = "D:\Backups\woordvondst",
    [int]$KeepDays = 365,
    [switch]$Install
)
$ErrorActionPreference = "Stop"

if ($Install) {
    $action = New-ScheduledTaskAction -Execute "powershell.exe" `
        -Argument "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    $trigger = New-ScheduledTaskTrigger -Daily -At "12:30"
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
        -ExecutionTimeLimit (New-TimeSpan -Minutes 15)
    Register-ScheduledTask -TaskName "Woordvondst back-ups ophalen" -Action $action -Trigger $trigger `
        -Settings $settings -Description "Kopieert de back-ups van woorden.jellebol.nl naar $Target" -Force | Out-Null
    Write-Output "Geplande taak 'Woordvondst back-ups ophalen' staat klaar (dagelijks 12:30)."
    return
}

New-Item -ItemType Directory -Force $Target | Out-Null
$log = Join-Path $Target "ophalen.log"
function Write-Log([string]$text) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm')  $text" | Add-Content -Encoding utf8 $log; Write-Output $text }

try {
    $ssh = @("-o", "BatchMode=yes", "-o", "ConnectTimeout=20")
    $remote = & ssh @ssh $Server "ls -1 /opt/woordvondst/backups/ | grep -E '^woordvondst-[0-9-]+\.sqlite\.gz$'"
    if ($LASTEXITCODE) { throw "kan de lijst met back-ups niet ophalen (ssh $LASTEXITCODE)" }
    $missing = @($remote | Where-Object { $_ -and -not (Test-Path (Join-Path $Target $_)) })
    foreach ($name in $missing) {
        $tmp = Join-Path $Target "$name.part"
        & scp @ssh -q "${Server}:/opt/woordvondst/backups/$name" $tmp
        if ($LASTEXITCODE) { Remove-Item -ErrorAction SilentlyContinue $tmp; throw "scp van $name mislukt" }
        Move-Item -Force $tmp (Join-Path $Target $name)
    }
    # Oude kopieën opruimen, maar altijd minstens de nieuwste 30 bewaren.
    Get-ChildItem $Target -Filter "woordvondst-*.sqlite.gz" | Sort-Object Name -Descending | Select-Object -Skip 30 |
        Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-$KeepDays) } | Remove-Item
    $newest = Get-ChildItem $Target -Filter "woordvondst-*.sqlite.gz" | Sort-Object Name | Select-Object -Last 1
    Write-Log "OK: $($missing.Count) nieuw opgehaald; nieuwste $($newest.Name) ($([math]::Round($newest.Length / 1KB)) KB)"
} catch {
    Write-Log "FOUT: $($_.Exception.Message)"
    exit 1
}
