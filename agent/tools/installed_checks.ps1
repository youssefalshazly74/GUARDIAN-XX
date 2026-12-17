<#
  GuardianX installed-build checks (read-only). Run by a tester in the DEDICATED Windows account, after installing the
  installer and (for the data checks) after launching GuardianX once and pressing Start Session for a minute with
  synthetic input. It only READS: it launches nothing, changes nothing and prints no file contents.

  powershell -ExecutionPolicy Bypass -File installed_checks.ps1 -PackageManifest <PACKAGE_MANIFEST.txt> -Out result.txt

  Every line is PASS, FAIL, WARN or NA with the reason. NA means "could not be checked here" and is NOT a pass.
  Exit code 1 when any check FAILED. Send result.txt with a defect report; it holds names and counts only.
#>
param(
    [string]$InstallDir = (Join-Path $env:LOCALAPPDATA 'Programs\GuardianX'),
    [string]$DataDir = (Join-Path $env:USERPROFILE '.guardianx'),
    [string]$PackageManifest = '',
    [string]$ExpectedVersion = '0.3.0-rc.5',
    [string]$ExpectedManifestSha256 = '',   # optional: the SHA-256 of program_manifest.json printed in the build's BUILD_IDENTITY.txt; binds this result to ONE build
    [string]$Out = ''
)
$ErrorActionPreference = 'Stop'
$results = New-Object System.Collections.ArrayList
function Add-Result([string]$Id, [string]$Status, [string]$Text) {
    [void]$results.Add([pscustomobject]@{ Id = $Id; Status = $Status; Text = $Text })
}
# Written by Setup after the build; never part of the signed manifest (program_integrity.INSTALLER_WRITTEN).
$installerWritten = @('install_id.txt', 'unins000.exe', 'unins000.dat', 'unins000.msg')

# --- the installation --------------------------------------------------------------------------------------------
$exe = Join-Path $InstallDir 'GuardianX.exe'
if (Test-Path -LiteralPath $exe) {
    Add-Result 'I1' 'PASS' 'GuardianX.exe is installed'
} else {
    Add-Result 'I1' 'FAIL' 'GuardianX.exe is not in the install folder'
}
if (Test-Path -LiteralPath $exe) {
    $ver = (Get-Item -LiteralPath $exe).VersionInfo.ProductVersion
    if ($ver -eq $ExpectedVersion) { Add-Result 'I2' 'PASS' "executable version is $ver" }
    else { Add-Result 'I2' 'FAIL' "executable version is '$ver', expected $ExpectedVersion" }

    if ((Test-Path -LiteralPath (Join-Path $InstallDir 'program_manifest.json')) -and (Test-Path -LiteralPath (Join-Path $InstallDir 'program_manifest.sig'))) {
        Add-Result 'I3' 'PASS' 'signed program manifest and signature are present'
        # The exe's version text is the same for every build of one version; the signed manifest is not. Its hash names the build.
        $manifestSha = (Get-FileHash -LiteralPath (Join-Path $InstallDir 'program_manifest.json') -Algorithm SHA256).Hash.ToLower()
        if ($ExpectedManifestSha256) {
            if ($manifestSha -eq $ExpectedManifestSha256.ToLower()) { Add-Result 'I6' 'PASS' 'the signed manifest is the one of the expected build' }
            else { Add-Result 'I6' 'FAIL' 'the signed manifest is NOT the one of the expected build (a different build is installed)' }
        }
    } else { Add-Result 'I3' 'FAIL' 'program_manifest.json or .sig is missing' }

    if ($PackageManifest -and (Test-Path -LiteralPath $PackageManifest)) {
        $rows = Get-Content -LiteralPath $PackageManifest | Where-Object { $_ -match '^[0-9a-f]{64} \*\./' }
        $bad = 0; $missing = 0; $listed = @{}
        foreach ($r in $rows) {
            $hash = $r.Substring(0, 64); $rel = $r.Substring(68)      # "<64 hex> *./relative/path"
            $listed[$rel.Replace('\', '/')] = $true
            $p = Join-Path $InstallDir ($rel.Replace('/', '\'))
            if (-not (Test-Path -LiteralPath $p)) { $missing++ }
            elseif ((Get-FileHash -LiteralPath $p -Algorithm SHA256).Hash.ToLower() -ne $hash) { $bad++ }
        }
        $extra = 0
        Get-ChildItem -LiteralPath $InstallDir -Recurse -File | ForEach-Object {
            $rel = $_.FullName.Substring($InstallDir.TrimEnd('\').Length + 1).Replace('\', '/')
            if ($rel -in @('program_manifest.json', 'program_manifest.sig')) { return }
            if ($rel -in $installerWritten) { return }
            if (-not $listed.ContainsKey($rel) -and $_.Extension.ToLower() -in @('.exe', '.dll', '.pyd')) { $extra++ }
        }
        if ($rows.Count -eq 0) { Add-Result 'I4' 'NA' 'the package manifest has no file rows' }
        elseif (($bad + $missing + $extra) -eq 0) { Add-Result 'I4' 'PASS' "$($rows.Count) installed files match the package manifest; no unlisted program file" }
        else { Add-Result 'I4' 'FAIL' "$bad changed, $missing missing, $extra unlisted program files" }
    } else {
        Add-Result 'I4' 'NA' 'no -PackageManifest given; the program still verifies its own files at every start'
    }
}
$uk = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\{B5B8E6A2-15A8-4F16-8975-4089A083D9E2}_is1'
if (Test-Path -LiteralPath $uk) {
    $dv = (Get-ItemProperty -LiteralPath $uk).DisplayVersion
    if ($dv -eq $ExpectedVersion) { Add-Result 'I5' 'PASS' "uninstall entry present, version $dv" }
    else { Add-Result 'I5' 'FAIL' "uninstall entry version is '$dv'" }
} else { Add-Result 'I5' 'FAIL' 'no per-user uninstall entry found' }

# --- start with Windows (only if the participant chose it) ---------------------------------------------------------
$run = Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'GuardianX' -ErrorAction SilentlyContinue
if ($null -eq $run) { Add-Result 'S1' 'NA' 'no start-with-Windows value (not chosen)' }
elseif ($run.GuardianX -eq ('"' + $exe + '"')) { Add-Result 'S1' 'PASS' 'startup value is the bare quoted GuardianX.exe (the window opens at sign-in; no session starts by itself)' }
else { Add-Result 'S1' 'FAIL' 'startup value is not the bare quoted executable path' }

# --- the data folder ------------------------------------------------------------------------------------------
if (-not (Test-Path -LiteralPath $DataDir)) {
    foreach ($id in 'D1', 'D2', 'D3', 'D4', 'D5') { Add-Result $id 'NA' 'no data folder yet: launch GuardianX once and run a short session first' }
} else {
    $gx = Join-Path $DataDir 'epochs.gxdb'
    $legacy = Join-Path $DataDir 'epochs.sqlite'
    if (Test-Path -LiteralPath $gx) {
        $b = [System.IO.File]::ReadAllBytes($gx)
        $head = [System.Text.Encoding]::ASCII.GetString($b, 0, [Math]::Min(16, $b.Length))
        if ($head.StartsWith('SQLite format 3')) { Add-Result 'D1' 'FAIL' 'epochs.gxdb is a plain SQLite file' }
        elseif ($head.StartsWith('GXSB')) { Add-Result 'D1' 'PASS' 'epochs.gxdb is a sealed buffer (GXSB header, not SQLite)' }
        else { Add-Result 'D1' 'FAIL' 'epochs.gxdb has an unexpected header' }
    } else { Add-Result 'D1' 'FAIL' 'epochs.gxdb does not exist (no sealed buffer was created)' }
    if (Test-Path -LiteralPath $legacy) { Add-Result 'D2' 'FAIL' 'a plaintext epochs.sqlite exists next to the sealed buffer' }
    else { Add-Result 'D2' 'PASS' 'no plaintext epochs.sqlite' }
    $old = @(Get-ChildItem -LiteralPath $DataDir -File -Filter '*.sqlite*' -ErrorAction SilentlyContinue)
    if ($old.Count -gt 0) { Add-Result 'D3' 'WARN' "$($old.Count) plaintext *.sqlite* file(s) from an earlier build remain (kept on purpose; the uninstall/withdraw deletion removes them)" }
    else { Add-Result 'D3' 'PASS' 'no plaintext database or backup files' }
    $keyFiles = @(Get-ChildItem -LiteralPath (Join-Path $DataDir 'keys') -File -Filter 'data_key.v*.json' -ErrorAction SilentlyContinue)
    if ($keyFiles.Count -ge 1) {
        $okKey = $true
        foreach ($k in $keyFiles) { if ((Get-Content -LiteralPath $k.FullName -Raw) -notmatch 'dpapi_blob_b64') { $okKey = $false } }
        if ($okKey) { Add-Result 'D4' 'PASS' "$($keyFiles.Count) data key file(s), DPAPI-wrapped" } else { Add-Result 'D4' 'FAIL' 'a key file has no DPAPI blob' }
    } else { Add-Result 'D4' 'FAIL' 'no data key file' }

    # permissions: protected (no inherited rules) and nobody but this account (and SYSTEM / Administrators)
    $acl = Get-Acl -LiteralPath $DataDir
    $ids = @($acl.Access | ForEach-Object { $_.IdentityReference.Value })
    $broad = @($ids | Where-Object { $_ -match '(^|\\)(Everyone|Users|Authenticated Users)$' })
    if ($acl.AreAccessRulesProtected -and $broad.Count -eq 0) { Add-Result 'D5' 'PASS' ("folder access is protected and limited to: " + (($ids | Sort-Object -Unique) -join ', ')) }
    else { Add-Result 'D5' 'FAIL' ("folder access is not user-only (protected=" + $acl.AreAccessRulesProtected + "; broad=" + ($broad -join ', ') + ")") }

    # logs: no user name, no drive path, every line chained
    $logs = @(Get-ChildItem -LiteralPath $DataDir -File -Filter 'agent.log*' -ErrorAction SilentlyContinue)
    if ($logs.Count -eq 0) { Add-Result 'L1' 'NA' 'no agent.log yet' }
    else {
        $name = [regex]::Escape($env:USERNAME); $badName = 0; $badPath = 0; $unchained = 0; $lines = 0
        foreach ($l in $logs) {
            foreach ($line in (Get-Content -LiteralPath $l.FullName)) {
                if ([string]::IsNullOrWhiteSpace($line)) { continue }
                $lines++
                if ($line -match $name) { $badName++ }
                if ($line -match '[A-Za-z]:\\') { $badPath++ }
                if ($line -notmatch '#h=[0-9a-f]{64}\s*$') { $unchained++ }
            }
        }
        if (($badName + $badPath + $unchained) -eq 0) { Add-Result 'L1' 'PASS' "$lines log line(s): no user name, no drive path, all hash-chained" }
        else { Add-Result 'L1' 'FAIL' "$lines log line(s): $badName with the user name, $badPath with a drive path, $unchained unchained" }
    }
}
$disp = Join-Path $env:LOCALAPPDATA 'GuardianX\disposal-log.txt'
if (Test-Path -LiteralPath $disp) {
    $dl = Get-Content -LiteralPath $disp
    if (@($dl | Where-Object { $_ -match '[A-Za-z]:\\' -or $_ -match [regex]::Escape($env:USERNAME) }).Count -eq 0) { Add-Result 'L2' 'PASS' "disposal log: $($dl.Count) line(s), no path or user name" }
    else { Add-Result 'L2' 'FAIL' 'the disposal log contains a path or the user name' }
}

$results | Format-Table -AutoSize | Out-String -Width 220 | Write-Host
if ($manifestSha) { Write-Host ("program manifest SHA-256 (names the build): " + $manifestSha) }
$summary = 'PASS={0} FAIL={1} WARN={2} NA={3}' -f @($results | Where-Object Status -eq 'PASS').Count, @($results | Where-Object Status -eq 'FAIL').Count, @($results | Where-Object Status -eq 'WARN').Count, @($results | Where-Object Status -eq 'NA').Count
Write-Host $summary
if ($Out) {
    (@(("GuardianX installed checks " + (Get-Date -Format 'yyyy-MM-dd HH:mm') + " version " + $ExpectedVersion), ("program manifest SHA-256 (names the build): " + $manifestSha)) + ($results | ForEach-Object { '{0,-3} {1,-5} {2}' -f $_.Id, $_.Status, $_.Text }) + $summary) | Set-Content -LiteralPath $Out -Encoding UTF8
}
if (@($results | Where-Object Status -eq 'FAIL').Count -gt 0) { exit 1 } else { exit 0 }
