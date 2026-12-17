<#
Shows the GuardianX database (the sealed buffer epochs.gxdb) at once: every table and every readable view.

Double-click "Show_GuardianX_Data.cmd" next to this file. ONE window opens on "Minutes (easy)". The drop-down at the top
holds, first, the two EASY tables (worked out for reading, not stored: session and minute numbers, local dates and
times, lengths like "3 min 49 s", plain column names, quality checks in words), then every REAL table and view exactly
as stored ("[raw]"). The first columns stay in place while you scroll right. Click a column header to sort; select cells
and press Ctrl+C to copy them with their headers. Refresh re-reads the database (new minutes while a session runs).

It runs agent/tools/read_sealed_tables.py, which is read-only (it never writes to the buffer). Nothing is written to disk:
the data stays in memory. From PowerShell:
    powershell -ExecutionPolicy Bypass -File agent\tools\read_sealed_epochs.ps1                   # the window
    powershell -ExecutionPolicy Bypass -File agent\tools\read_sealed_epochs.ps1 -Table epochs     # the window, on one table
    powershell -ExecutionPolicy Bypass -File agent\tools\read_sealed_epochs.ps1 -Console          # print every table here

Run it as the SAME Windows account that ran GuardianX: only that account can unseal the buffer. While a session is running
it shows every minute saved so far (a new row each minute; press Refresh). The rules behind the easy tables are in the
docstring of read_sealed_tables.py.
#>
param(
    [string]$Table = "",
    [switch]$Console,
    [switch]$SelfTest,
    [string]$DataDir = (Join-Path $env:USERPROFILE ".guardianx")
)

$ErrorActionPreference = "Stop"

$Descriptions = @{
    "Minutes (easy)"            = "one row per recorded minute, in plain words (start here)"
    "Sessions (easy)"           = "one row per session: when, how long, how it ended"
    "epochs"                    = "the stored minutes, exactly as saved"
    "rejected_epochs"           = "minutes that broke a bound, kept with the reason (never clamped)"
    "local_sessions"            = "the stored sessions, exactly as saved"
    "client_state"              = "the program's own settings and flags"
    "measurement_settings"      = "the measurement settings each minute was recorded with"
    "epochs_readable"           = "built-in view: minutes with UTC dates"
    "rejected_epochs_readable"  = "built-in view: rejected minutes with UTC dates"
    "local_sessions_readable"   = "built-in view: sessions with UTC dates"
    "epochs_integrity_readable" = "built-in view: quality facts and training_eligible"
}

# How many columns stay in place while scrolling right, per easy table.
$FrozenColumns = @{ "Minutes (easy)" = 5; "Sessions (easy)" = 3 }

function Wait-BeforeClose {
    if (-not $Console) { Read-Host "Press Enter to close" | Out-Null }
}

# Turns one table/view from the JSON into PowerShell rows (values exactly as the reader gave them).
function ConvertTo-Rows($object) {
    $columns = @($object["columns"])
    $result = New-Object System.Collections.Generic.List[object]
    foreach ($values in $object["rows"]) {
        $values = @($values)
        $row = [ordered]@{}
        for ($i = 0; $i -lt $columns.Count; $i++) { $row[$columns[$i]] = $values[$i] }
        $result.Add([pscustomobject]$row)
    }
    return ,$result
}

$reader = Join-Path $PSScriptRoot "read_sealed_tables.py"
$python = Get-Command python -ErrorAction SilentlyContinue
if ($null -eq $python) { $python = Get-Command py -ErrorAction SilentlyContinue }
if ($null -eq $python) {
    Write-Host "Python was not found. Install Python 3.14 (python.org) and tick 'Add python.exe to PATH'." -ForegroundColor Red
    Wait-BeforeClose
    exit 2
}

$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$output = & $python.Source -B -X utf8 $reader --data-dir $DataDir
$code = $LASTEXITCODE
$text = $output -join "`n"

if ($code -ne 0) {
    Write-Host $text -ForegroundColor Red
    Write-Host "No data could be read from $DataDir (exit code $code)." -ForegroundColor Red
    Wait-BeforeClose
    exit $code
}

# ConvertFrom-Json in Windows PowerShell 5.1 refuses input over about 2 MB, so use the serializer with no length limit.
Add-Type -AssemblyName System.Web.Extensions
$serializer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
$serializer.MaxJsonLength = [int]::MaxValue
$serializer.RecursionLimit = 1000
$objects = @($serializer.DeserializeObject($text)["objects"])

$tables = [ordered]@{}
foreach ($o in $objects) { $tables[$o["name"]] = $o }

$summary = foreach ($o in $objects) {
    $desc = $Descriptions[$o["name"]]
    if (-not $desc) { $desc = "" }
    [pscustomobject][ordered]@{ "name" = $o["name"]; "kind" = $o["type"]; "rows" = @($o["rows"]).Count; "what it holds" = $desc }
}

if ($Console) {
    $summary | Format-Table -AutoSize | Out-String -Width 4096 | Write-Host
    foreach ($o in $objects) {
        if ($Table -and $o["name"] -ne $Table) { continue }
        Write-Host "==== $($o["name"]) ($($o["type"]), $(@($o["rows"]).Count) rows) ====" -ForegroundColor Green
        $rows = ConvertTo-Rows $o
        if ($rows.Count -gt 0) { $rows | Format-Table -Property * -AutoSize | Out-String -Width 8192 | Write-Host }
    }
    exit 0
}

# ---- one window: pick any table or view from the drop-down; Refresh re-reads the database -------------------------
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

# Builds a DataTable for one table/view. A column whose every non-empty value is a number is typed as a number, so
# clicking its header sorts 9 before 10; anything else is text.
function ConvertTo-DataTable($object) {
    $rows = ConvertTo-Rows $object
    $dt = New-Object System.Data.DataTable
    $names = @()
    if ($rows.Count -gt 0) { $names = @($rows[0].PSObject.Properties | ForEach-Object { $_.Name }) }
    else { $names = @($object["columns"]) }
    foreach ($n in $names) {
        $numeric = $rows.Count -gt 0
        foreach ($r in $rows) {
            $v = $r.$n
            if ($null -ne $v -and "$v" -ne "" -and -not ($v -is [int] -or $v -is [long] -or $v -is [double] -or $v -is [decimal])) { $numeric = $false; break }
        }
        if ($numeric) { [void]$dt.Columns.Add($n, [double]) } else { [void]$dt.Columns.Add($n, [string]) }
    }
    foreach ($r in $rows) {
        $dr = $dt.NewRow()
        foreach ($n in $names) {
            $v = $r.$n
            if ($null -eq $v -or "$v" -eq "") { $dr[$n] = [DBNull]::Value }
            elseif ($dt.Columns[$n].DataType -eq [double]) { $dr[$n] = [double]$v }
            else { $dr[$n] = "$v" }
        }
        $dt.Rows.Add($dr)
    }
    return ,$dt
}

function Get-Label($o) {
    $desc = $Descriptions[$o["name"]]
    $prefix = ""
    if ($o["type"] -eq "table") { $prefix = "[raw] " }
    elseif ($o["type"] -eq "view") { $prefix = "[raw view] " }
    $label = "$prefix$($o["name"])  ($(@($o["rows"]).Count) rows)"
    if ($desc) { $label += "  -  $desc" }
    return $label
}

$form = New-Object System.Windows.Forms.Form
$form.Text = "GuardianX database (read-only)"
$form.Size = New-Object System.Drawing.Size(1300, 720)
$form.StartPosition = "CenterScreen"

$top = New-Object System.Windows.Forms.Panel
$top.Dock = "Top"
$top.Height = 44

$pickLabel = New-Object System.Windows.Forms.Label
$pickLabel.Text = "Table:"
$pickLabel.AutoSize = $true
$pickLabel.Location = New-Object System.Drawing.Point(10, 14)

$combo = New-Object System.Windows.Forms.ComboBox
$combo.DropDownStyle = "DropDownList"
$combo.Location = New-Object System.Drawing.Point(60, 10)
$combo.Width = 820
$combo.Font = New-Object System.Drawing.Font("Segoe UI", 10)

$refresh = New-Object System.Windows.Forms.Button
$refresh.Text = "Refresh"
$refresh.Location = New-Object System.Drawing.Point(895, 9)
$refresh.Width = 90

$status = New-Object System.Windows.Forms.Label
$status.AutoSize = $true
$status.Location = New-Object System.Drawing.Point(1000, 14)

$top.Controls.AddRange(@($pickLabel, $combo, $refresh, $status))

$grid = New-Object System.Windows.Forms.DataGridView
$grid.Dock = "Fill"
$grid.ReadOnly = $true
$grid.AllowUserToAddRows = $false
$grid.AllowUserToDeleteRows = $false
$grid.AutoSizeColumnsMode = "DisplayedCells"
$grid.SelectionMode = "CellSelect"
$grid.ClipboardCopyMode = "EnableAlwaysIncludeHeaderText"

$form.Controls.Add($grid)
$form.Controls.Add($top)

# Keeps the first columns of an easy table in place while scrolling right.
function Set-FrozenColumns {
    if ($combo.SelectedIndex -lt 0) { return }
    $count = $FrozenColumns[$script:names[$combo.SelectedIndex]]
    if (-not $count) { $count = 0 }
    for ($i = 0; $i -lt $grid.Columns.Count; $i++) { $grid.Columns[$i].Frozen = ($i -lt $count) }
}
$grid.Add_DataBindingComplete({ Set-FrozenColumns })

# Colours the quality and training cells: green for OK / Yes, red for a failed check, grey for not measured / No.
$okColour = [System.Drawing.Color]::FromArgb(226, 242, 230)
$badColour = [System.Drawing.Color]::FromArgb(250, 222, 222)
$greyColour = [System.Drawing.Color]::FromArgb(236, 236, 236)
$grid.Add_CellFormatting({
    param($sender, $e)
    $column = $grid.Columns[$e.ColumnIndex].Name
    if ($column -ne "Quality check" -and $column -ne "Usable for training") { return }
    $text = "$($e.Value)"
    if ($text -eq "OK" -or $text -eq "Yes") { $e.CellStyle.BackColor = $okColour }
    elseif ($text.StartsWith("CHECK")) { $e.CellStyle.BackColor = $badColour }
    elseif ($text.StartsWith("No")) { $e.CellStyle.BackColor = $greyColour }
})

$script:names = @()
function Show-Selected {
    if ($combo.SelectedIndex -lt 0) { return }
    $name = $script:names[$combo.SelectedIndex]
    $grid.DataSource = ConvertTo-DataTable $tables[$name]
    Set-FrozenColumns
    $status.Text = "$($grid.Rows.Count) rows, $($grid.Columns.Count) columns"
}

function Import-Database {
    param([string]$keep)
    $out = & $python.Source -B -X utf8 $reader --data-dir $DataDir
    if ($LASTEXITCODE -ne 0) {
        [System.Windows.Forms.MessageBox]::Show(($out -join "`n"), "GuardianX - could not read the database") | Out-Null
        return
    }
    $script:objects = @($serializer.DeserializeObject(($out -join "`n"))["objects"])
    $script:tables = [ordered]@{}
    foreach ($o in $script:objects) { $script:tables[$o["name"]] = $o }
    $script:names = @($script:objects | ForEach-Object { $_["name"] })
    $combo.Items.Clear()
    foreach ($o in $script:objects) { [void]$combo.Items.Add((Get-Label $o)) }
    $index = [array]::IndexOf($script:names, $keep)
    if ($index -lt 0) { $index = [array]::IndexOf($script:names, "Minutes (easy)") }
    if ($index -lt 0) { $index = 0 }
    $combo.SelectedIndex = $index
}

$combo.Add_SelectedIndexChanged({ Show-Selected })
$refresh.Add_Click({
    $current = $null
    if ($combo.SelectedIndex -ge 0) { $current = $script:names[$combo.SelectedIndex] }
    Import-Database -keep $current
})

$script:names = @($objects | ForEach-Object { $_["name"] })
foreach ($o in $objects) { [void]$combo.Items.Add((Get-Label $o)) }
$start = "Minutes (easy)"
if ($Table) {
    if (-not $tables.Contains($Table)) {
        Write-Host "No table or view named '$Table'. Names: $(@($tables.Keys) -join ', ')" -ForegroundColor Red
        Wait-BeforeClose
        exit 2
    }
    $start = $Table
}
$first = [array]::IndexOf($script:names, $start)
if ($first -lt 0) { $first = 0 }
$combo.SelectedIndex = $first

if ($SelfTest) {
    # Builds the window and switches through every table without showing it; prints what each would display.
    foreach ($i in 0..($combo.Items.Count - 1)) {
        $combo.SelectedIndex = $i
        $dt = $grid.DataSource
        $frozen = @($grid.Columns | Where-Object { $_.Frozen }).Count
        Write-Host "$($combo.Items[$i]): $($dt.Rows.Count) rows, $($dt.Columns.Count) columns, $frozen frozen"
    }
    Import-Database -keep "local_sessions"
    Write-Host "after refresh: $($script:names[$combo.SelectedIndex]), $($grid.DataSource.Rows.Count) rows"
    $form.Dispose()
    exit 0
}

[void]$form.ShowDialog()
exit 0
