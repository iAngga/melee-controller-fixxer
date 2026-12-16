# Membuat shortcut "Melee Tuner" di Desktop dan Start Menu (tanpa jendela terminal).
# Builds bin\MeleeTuner.exe first, so Task Manager lists the app as "Melee Tuner", not "Python".
$root = Split-Path -Parent $PSScriptRoot
$py = (Get-Command python.exe -ErrorAction Stop).Source
& $py (Join-Path $root 'tools\build_exe.py')
$exe = Join-Path $root 'bin\MeleeTuner.exe'
if (-not (Test-Path $exe)) { $exe = (Get-Command pythonw.exe -ErrorAction Stop).Source }
$ws = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
    $lnk = $ws.CreateShortcut((Join-Path $dir 'Melee Tuner.lnk'))
    $lnk.TargetPath = $exe
    $lnk.Arguments = '"' + (Join-Path $root 'Melee Tuner.pyw') + '"'
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = "$exe,0"
    $lnk.Description = 'Melee Controller Tuner'
    $lnk.Save()
    Write-Output "Shortcut: $($lnk.FullName)"
}
