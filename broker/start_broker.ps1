# Запускає встановлений Mosquitto з конфігом цього проєкту.
$exe = "C:\Program Files\mosquitto\mosquitto.exe"
if (-not (Test-Path $exe)) {
    Write-Host "Mosquitto не знайдено. Встановіть: winget install EclipseFoundation.Mosquitto"
    Write-Host "або запустіть через Docker: docker compose up -d"
    exit 1
}
# Mosquitto не відкриває шляхи з кирилицею, тому копіюємо конфіг у ProgramData
$dir = Join-Path $env:ProgramData "pcmon"
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item "$PSScriptRoot\mosquitto.conf" "$dir\mosquitto.conf" -Force
& $exe -c "$dir\mosquitto.conf" -v
