# Legt auf dem Desktop eine Verknuepfung "Anonymizer" an, die das Startfenster ohne Konsole oeffnet.
# Aufruf aus dem Projektordner:  powershell -ExecutionPolicy Bypass -File scripts\desktop-verknuepfung.ps1
$projekt = Split-Path -Parent $PSScriptRoot
$pythonw = Join-Path $projekt ".venv\Scripts\pythonw.exe"
$symbol  = Join-Path $projekt "src\anonyminizer\web\anonymizer.ico"
if (-not (Test-Path $pythonw)) { throw "Python-Umgebung fehlt: $pythonw (siehe README, Abschnitt Einrichten)" }

$desktop = [Environment]::GetFolderPath("Desktop")
$ziel = Join-Path $desktop "Anonymizer.lnk"
$shell = New-Object -ComObject WScript.Shell
$lnk = $shell.CreateShortcut($ziel)
$lnk.TargetPath = $pythonw
$lnk.Arguments = "-m anonyminizer.starter"
$lnk.WorkingDirectory = $projekt
$lnk.IconLocation = "$symbol,0"
$lnk.Description = "Gemeinderatsprotokolle lokal anonymisieren"
$lnk.Save()
Write-Output "Verknuepfung erstellt: $ziel"
