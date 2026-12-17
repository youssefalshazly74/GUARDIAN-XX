# TASK A, steps 3/5/7 — run INSIDE the clean VM, three times.
#
#   .\vm_install_checks.ps1 -Stage before      (on the pristine snapshot)
#   .\vm_install_checks.ps1 -Stage after       (after Setup finishes)
#   .\vm_install_checks.ps1 -Stage uninstalled (after uninstall)
#
# Writes one text file per stage next to itself. Those three files are the
# machine-readable half of the install evidence; the screenshots are the other
# half. This proves the two installer.iss fixes that have never been observed:
# the shortcut's icon path, and the Run value being removed by uninstall.

param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("before", "after", "uninstalled")]
    [string]$Stage
)

$out = Join-Path $PSScriptRoot "vm_checks_$Stage.txt"
$lines = @()
function Add-Line($t) { $script:lines += $t; Write-Host $t }

Add-Line "GuardianX clean-VM check - stage: $Stage"
Add-Line "timestamp : $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')"
Add-Line "machine   : $env:COMPUTERNAME   user: $env:USERNAME"
Add-Line ("windows   : " + (Get-CimInstance Win32_OperatingSystem).Caption + " " + [Environment]::OSVersion.Version)
Add-Line ("scaling   : " + (Get-ItemProperty 'HKCU:\Control Panel\Desktop' -Name LogPixels -ErrorAction SilentlyContinue).LogPixels + " LogPixels (96=100%, 120=125%, 144=150%)")
Add-Line ""

# --- 1. install directory -------------------------------------------------
$app = Join-Path $env:LOCALAPPDATA "Programs\GuardianX"
Add-Line "[install dir] $app"
if (Test-Path $app) {
    $files = Get-ChildItem $app -Recurse -File
    Add-Line "  PRESENT - $($files.Count) files, $([math]::Round(($files | Measure-Object Length -Sum).Sum / 1MB, 2)) MB"
    $exe = Join-Path $app "GuardianX.exe"
    if (Test-Path $exe) { Add-Line "  GuardianX.exe SHA-256 : $((Get-FileHash $exe -Algorithm SHA256).Hash)" }
    else { Add-Line "  *** GuardianX.exe MISSING ***" }
    $bad = $files | Where-Object { $_.Name -in @(".env", ".env.example") }
    Add-Line ("  .env leak check       : " + $(if ($bad) { "*** LEAKED: " + ($bad.Name -join ',') + " ***" } else { "clean" }))
    $yaml = Join-Path $app "_internal\shared\feature_spec.yaml"
    Add-Line ("  feature_spec.yaml     : " + $(if (Test-Path $yaml) { "present" } else { "*** MISSING ***" }))
} else { Add-Line "  absent" }
Add-Line ""

# --- 2. shortcuts, and what their icon actually resolves to ---------------
# The whole point of MATERIAL BLOCKER 4: IconLocation must name the exe, and
# that path must exist. A shortcut whose icon path is missing shows a generic
# icon and looks unfinished.
$sh = New-Object -ComObject WScript.Shell
foreach ($lnk in @(
    (Join-Path $env:APPDATA   "Microsoft\Windows\Start Menu\Programs\GuardianX.lnk"),
    (Join-Path $env:PUBLIC    "Desktop\GuardianX.lnk"),
    (Join-Path $env:USERPROFILE "Desktop\GuardianX.lnk")
)) {
    Add-Line "[shortcut] $lnk"
    if (Test-Path $lnk) {
        $s = $sh.CreateShortcut($lnk)
        Add-Line "  TargetPath   : $($s.TargetPath)"
        Add-Line "  IconLocation : $($s.IconLocation)"
        $iconPath = ($s.IconLocation -split ',')[0]
        if ([string]::IsNullOrWhiteSpace($iconPath)) { $iconPath = $s.TargetPath }
        Add-Line ("  icon resolves: " + $(if (Test-Path $iconPath) { "EXISTS - $iconPath" } else { "*** BROKEN PATH - $iconPath ***" }))
    } else { Add-Line "  absent" }
}
Add-Line ""

# --- 3. the HKCU Run value ------------------------------------------------
# Expected: absent before, absent after install (dontcreatekey), present only
# after the participant ticks Start with Windows, absent again after uninstall.
$runKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"
$run = Get-ItemProperty -Path $runKey -Name "GuardianX" -ErrorAction SilentlyContinue
Add-Line "[HKCU Run] $runKey"
Add-Line ("  GuardianX value : " + $(if ($run) { "PRESENT -> $($run.GuardianX)" } else { "absent" }))
Add-Line ""

# --- 4. uninstall entry ---------------------------------------------------
$unin = Get-ChildItem "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall" -ErrorAction SilentlyContinue |
        ForEach-Object { Get-ItemProperty $_.PSPath } |
        Where-Object { $_.DisplayName -like "*GuardianX*" }
Add-Line "[uninstall entry]"
if ($unin) {
    Add-Line "  DisplayName     : $($unin.DisplayName)"
    Add-Line "  DisplayVersion  : $($unin.DisplayVersion)"
    Add-Line "  Publisher       : $($unin.Publisher)"
    Add-Line "  DisplayIcon     : $($unin.DisplayIcon)"
    Add-Line "  UninstallString : $($unin.UninstallString)"
} else { Add-Line "  absent" }
Add-Line ""

# --- 5. participant data directory ---------------------------------------
$gx = Join-Path $env:USERPROFILE ".guardianx"
Add-Line "[~/.guardianx] $gx"
if (Test-Path $gx) { Get-ChildItem $gx -Force | ForEach-Object { Add-Line ("  " + $_.Name + "  " + $(if ($_.PSIsContainer) { "<dir>" } else { "$($_.Length) bytes" })) } }
else { Add-Line "  absent" }

$lines | Set-Content -Path $out -Encoding utf8
Write-Host ""
Write-Host "written: $out" -ForegroundColor Green
