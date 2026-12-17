<#
  GuardianX N6 probe: a tiny window with one PLAIN text box and one real Win32 PASSWORD box, for the manual test
  KEYBOARD_PROTECTED_FIELD_TEST.md on a DEDICATED Windows account (policy P17). It exists so a tester has a protected
  field whose nature is certain, without using a real sign-in.

    powershell -ExecutionPolicy Bypass -File protected_field_probe.ps1            (opens the window)
    powershell -ExecutionPolicy Bypass -File protected_field_probe.ps1 -SelfTest  (no window; checks the two boxes)

  What it does and does not do:
  - Type ONLY synthetic text into it (for example GX-SYNTH-0123456789). Never a real password.
  - It shows how many characters each box holds and how long the focus has been in the current box. It never saves,
    logs, copies or sends what is typed, writes no file, reads no clipboard and uses no network.
  - The password box is a standard Windows edit control with the ES_PASSWORD style (WinForms
    UseSystemPasswordChar) - the kind of field GuardianX's protected-context rule is written for.
  Close the window when you are done; nothing remains on disk.
#>
param([switch]$SelfTest)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace GX -Name Native -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
public static extern int GetClassName(System.IntPtr h, System.Text.StringBuilder s, int n);
[System.Runtime.InteropServices.DllImport("user32.dll", EntryPoint="GetWindowLongW")]
public static extern int GetWindowLong(System.IntPtr h, int i);
'@

$form = New-Object System.Windows.Forms.Form
$form.Text = 'GuardianX N6 probe - synthetic text only'
$form.ClientSize = New-Object System.Drawing.Size(500, 260)
$form.StartPosition = 'CenterScreen'
$form.MaximizeBox = $false

function New-Label($text, $x, $y, $w = 460, $h = 20) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text; $l.Location = New-Object System.Drawing.Point($x, $y); $l.Size = New-Object System.Drawing.Size($w, $h)
    $form.Controls.Add($l); return $l
}
function New-Box($x, $y, $password) {
    $t = New-Object System.Windows.Forms.TextBox
    $t.Location = New-Object System.Drawing.Point($x, $y); $t.Size = New-Object System.Drawing.Size(300, 24)
    $t.UseSystemPasswordChar = $password
    $form.Controls.Add($t); return $t
}

$null = New-Label 'Type ONLY synthetic text, for example GX-SYNTH-0123456789. Never a real password.' 20 12 460 20
$null = New-Label '1. PLAIN box (an ordinary Windows edit control)' 20 48
$plain = New-Box 20 70 $false
$plainCount = New-Label 'characters: 0' 340 74 140 20
$null = New-Label '2. PASSWORD box (a real Windows password edit control)' 20 112
$pw = New-Box 20 134 $true
$pwCount = New-Label 'characters: 0' 340 138 140 20
$status = New-Label 'focus: -' 20 182 460 20
$null = New-Label 'This window saves nothing. Close it when finished.' 20 214 460 20

$plain.Add_TextChanged({ $plainCount.Text = 'characters: ' + $plain.TextLength })
$pw.Add_TextChanged({ $pwCount.Text = 'characters: ' + $pw.TextLength })

$script:since = Get-Date
$script:current = ''
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 500
$timer.Add_Tick({
    $name = if ($form.ActiveControl -eq $pw) { 'PASSWORD box' } elseif ($form.ActiveControl -eq $plain) { 'PLAIN box' } else { '-' }
    if ($name -ne $script:current) { $script:current = $name; $script:since = Get-Date }
    $status.Text = 'focus: ' + $name + '   (' + [int]((Get-Date) - $script:since).TotalSeconds + ' s in this box)'
})

function Get-ControlFacts($box) {
    $sb = New-Object System.Text.StringBuilder 256
    [void][GX.Native]::GetClassName($box.Handle, $sb, 256)
    $style = [GX.Native]::GetWindowLong($box.Handle, -16)
    return [pscustomobject]@{ Class = $sb.ToString(); EsPassword = (($style -band 0x20) -ne 0) }
}

if ($SelfTest) {
    $null = $form.Handle; $null = $plain.Handle; $null = $pw.Handle        # creates the controls; shows nothing
    $p = Get-ControlFacts $pw; $q = Get-ControlFacts $plain
    $ok = ($p.Class -like 'WindowsForms10.EDIT*') -and $p.EsPassword -and ($q.Class -like 'WindowsForms10.EDIT*') -and (-not $q.EsPassword)
    $form.Dispose()
    if ($ok) { Write-Host 'SELFTEST PASS: the password box is a Win32 EDIT control with ES_PASSWORD; the plain box is the same class without it'; exit 0 }
    Write-Host 'SELFTEST FAIL: the boxes are not what the test assumes'; exit 1
}

$form.Add_Shown({ $timer.Start(); $plain.Focus() })
$form.Add_FormClosed({ $timer.Stop() })
[void]$form.ShowDialog()
$form.Dispose()
