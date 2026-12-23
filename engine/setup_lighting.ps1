# ASTRO AI lighting setup. Asks Windows for admin rights once, then:
#   1. downloads the official OpenRGB and PawnIO releases (fixed versions, checked by SHA-256)
#   2. puts OpenRGB under Program Files, where ordinary programs cannot replace it
#   3. installs PawnIO, the signed driver OpenRGB needs for RAM and motherboard lights
#   4. starts OpenRGB at logon through a task, reachable from this PC only
# -Remove undoes 2 and 4 (PawnIO has its own entry in Windows' installed apps).
# -TestFolder <dir> only downloads, checks and unpacks there: no admin, nothing installed.
param([string]$TestFolder = "", [string]$UserSid = "", [switch]$Remove)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$OrgbUrl = "https://codeberg.org/OpenRGB/OpenRGB/releases/download/release_1.1/OpenRGB_1.1_Windows_64_8e16de2.zip"
$OrgbSha = "63291726C6FC84EB479EF2EE752E97E1187F6CE9C49FD27EEE40DED588A8172A"
$PawnUrl = "https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe"
$PawnSha = "1F519A22E47187F70A1379A48CA604981C4FCF694F4E65B734AAA74A9FBA3032"
$Target = Join-Path $env:ProgramFiles "ASTRO AI Lighting"
$TaskPath = "\ASTRO AI\"

function Get-Checked($url, $sha, $out) {
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
    if ((Get-FileHash $out -Algorithm SHA256).Hash -ne $sha) { Remove-Item $out -Force; throw "hash mismatch: $url" }
}

try {
    if ($Remove) {
        Unregister-ScheduledTask -TaskPath $TaskPath -TaskName "OpenRGB" -Confirm:$false -ErrorAction SilentlyContinue
        Get-Process OpenRGB -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Target\*" } | Stop-Process -Force
        Start-Sleep 1
        if (Test-Path $Target) { Remove-Item $Target -Recurse -Force }
        exit 0
    }
    if ($TestFolder) { $Target = $TestFolder }
    New-Item -ItemType Directory -Force $Target | Out-Null
    $zip = Join-Path $Target "openrgb.zip"; $pawn = Join-Path $Target "PawnIO_setup.exe"
    Get-Checked $OrgbUrl $OrgbSha $zip
    Get-Checked $PawnUrl $PawnSha $pawn
    if (-not $TestFolder) {
        Get-Process OpenRGB -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$Target\*" } | Stop-Process -Force
    }
    Expand-Archive $zip $Target -Force
    Remove-Item $zip -Force
    $exe = Join-Path $Target "OpenRGB Windows 64-bit\OpenRGB.exe"
    if (-not (Test-Path $exe)) { throw "OpenRGB.exe is missing" }
    if ($TestFolder) { "ok"; exit 0 }

    $p = Start-Process $pawn -ArgumentList "-install", "-silent" -Wait -PassThru
    if ($p.ExitCode -notin 0, 3010) { throw "PawnIO setup returned $($p.ExitCode)" }
    Remove-Item $pawn -Force

    # the person who asked, even when another admin account typed the password
    if (-not $UserSid) { $UserSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value }
    if ($UserSid -notmatch '^S-1-[0-9-]+$') { throw "bad user" }
    $user = (New-Object Security.Principal.SecurityIdentifier $UserSid).Translate([Security.Principal.NTAccount]).Value
    $cfg = Join-Path $Target "config"
    New-Item -ItemType Directory -Force $cfg | Out-Null
    $a = New-ScheduledTaskAction -Execute $exe -WorkingDirectory (Split-Path $exe) -Argument (
        "--config `"$cfg`" --server --server-host 127.0.0.1 --server-port 6742 --startminimized")
    $t = New-ScheduledTaskTrigger -AtLogOn -User $user
    $pr = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Highest
    $s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -Priority 5
    Register-ScheduledTask -TaskPath $TaskPath -TaskName "OpenRGB" -Action $a -Trigger $t -Principal $pr -Settings $s `
        -Description "Lighting engine for ASTRO AI" -Force | Out-Null
    # let ASTRO (normal rights) start this one task without another prompt
    $svc = New-Object -ComObject Schedule.Service; $svc.Connect()
    $svc.GetFolder("\ASTRO AI").GetTask("OpenRGB").SetSecurityDescriptor("D:(A;;FA;;;BA)(A;;FA;;;SY)(A;;GRGX;;;$UserSid)", 0)
    Start-ScheduledTask -TaskPath $TaskPath -TaskName "OpenRGB"
    exit 0
} catch {
    Write-Output "failed: $_"
    exit 1
}
