# Зберігає бібліотеку mqtt.js локально, щоб застосунок працював у мережі без інтернету.
# Запуск:  .\get-mqtt.ps1
Invoke-WebRequest "https://unpkg.com/mqtt@5/dist/mqtt.min.js" -OutFile "$PSScriptRoot\mqtt.min.js"
Write-Host "Збережено: $PSScriptRoot\mqtt.min.js"
