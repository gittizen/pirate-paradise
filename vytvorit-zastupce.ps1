# Creates Desktop + Start Menu shortcuts with the skull icon (same as in-app).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$ico = Join-Path $root "icon.ico"
$bat = Join-Path $root "spustit.bat"
$pyw = Join-Path $root ".venv\Scripts\pythonw.exe"
$app = Join-Path $root "app.py"

if (-not (Test-Path $ico)) {
  & (Join-Path $root ".venv\Scripts\python.exe") -c "from pathlib import Path; import branding; branding.write_icon(Path(r'$ico'), Path(r'$root\icon.png'))"
}

$target = $bat
$args = ""
$work = $root
if (Test-Path $pyw) {
  $target = $pyw
  $args = "`"$app`""
}

$shell = New-Object -ComObject WScript.Shell
$desktop = [Environment]::GetFolderPath("Desktop")
$programs = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"

foreach ($dir in @($desktop, $programs, $root)) {
  if (-not (Test-Path $dir)) { New-Item -ItemType Directory -Path $dir | Out-Null }
  $lnkPath = Join-Path $dir "Pirate Paradise.lnk"
  $sc = $shell.CreateShortcut($lnkPath)
  $sc.TargetPath = $target
  if ($args) { $sc.Arguments = $args }
  $sc.WorkingDirectory = $work
  $sc.IconLocation = "$ico,0"
  $sc.Description = "Pirate Paradise"
  $sc.Save()
  Write-Host "OK $lnkPath"
}
