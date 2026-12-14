# Збирає агент в один файл dist\pcmon-agent.exe (разом із веб-застосунком).
# Запуск з папки agent:  .\build_exe.ps1
Set-Location $PSScriptRoot
$py = ".\.venv\Scripts\python.exe"

if (-not (Test-Path .venv)) { py -m venv .venv }
# коди виходу перевіряємо самі: pip пише попередження в stderr, і це не помилка
cmd /c "$py -m pip install -q --disable-pip-version-check -r requirements.txt pyinstaller 2>&1"
if ($LASTEXITCODE -ne 0) { Write-Host "Помилка встановлення залежностей"; exit 1 }

cmd /c "$py -m PyInstaller --noconfirm --log-level WARN --onefile --name pcmon-agent --add-data ..\web;web agent.py 2>&1"
if ($LASTEXITCODE -ne 0) { Write-Host "Помилка збирання"; exit 1 }

Copy-Item config.json dist\config.json -Force -ErrorAction SilentlyContinue
Write-Host "Готово: $PSScriptRoot\dist\pcmon-agent.exe"