param(
    [string]$TaskName = "SisApartmaniAutopilot",
    [string]$DailyTime = "19:00",
    [string]$Privacy = "public"
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$PythonExe = (Get-Command python).Source
$ScriptPath = Join-Path $ProjectRoot "src\autopilot.py"
$Arguments = "`"$ScriptPath`" run-cycle --publish --privacy $Privacy"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument $Arguments -WorkingDirectory $ProjectRoot
$Trigger = New-ScheduledTaskTrigger -Daily -At $DailyTime
$Settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "SİS APARTMANI günlük otomatik YouTube Shorts üretim ve yayın görevi" -Force

Write-Host "[OK] Zamanlanmış görev kuruldu: $TaskName ($DailyTime | privacy=$Privacy)"
Write-Host "Kaldırmak için: Unregister-ScheduledTask -TaskName $TaskName -Confirm:`$false"
