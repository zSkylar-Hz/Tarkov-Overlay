# Removes the old Tarkov overlay / local price website from this PC, completely:
# background processes, auto-start, desktop shortcuts, the app folder and its data.
# The flea price website now runs online, so nothing needs to stay installed.
$ErrorActionPreference = 'SilentlyContinue'
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*TarkovOverlay*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
$startup = [Environment]::GetFolderPath('Startup')
$desktop = [Environment]::GetFolderPath('Desktop')
$links = @(
    (Join-Path $startup 'Tarkov Overlay (auto-start).lnk'),
    (Join-Path $startup 'Tarkov Flea Prices (background).lnk'),
    (Join-Path $desktop 'Tarkov Overlay.lnk'),
    (Join-Path $desktop 'Update Tarkov Overlay.lnk'),
    (Join-Path $desktop 'Update Tarkov Prices.lnk'),
    (Join-Path $desktop 'Tarkov Flea Prices.url')
)
foreach ($f in $links) { Remove-Item $f -Force }
Start-Sleep -Seconds 1
Remove-Item (Join-Path $env:LOCALAPPDATA 'TarkovOverlay') -Recurse -Force   # app + its Python libraries
Remove-Item (Join-Path $env:APPDATA 'TarkovOverlay') -Recurse -Force        # settings, cache, logs
Write-Host 'Tarkov overlay and the local price website are completely removed.' -ForegroundColor Green
