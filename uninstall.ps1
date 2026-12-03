# Removes the Tarkov flea price website, its background launcher and shortcuts.
# Your "Items I need" list in %APPDATA%\TarkovOverlay is kept.
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*TarkovOverlay*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$startup = [Environment]::GetFolderPath('Startup')
$desktop = [Environment]::GetFolderPath('Desktop')
foreach ($f in @((Join-Path $startup 'Tarkov Flea Prices (background).lnk'), (Join-Path $startup 'Tarkov Overlay (auto-start).lnk'),
                 (Join-Path $desktop 'Tarkov Flea Prices.url'), (Join-Path $desktop 'Update Tarkov Prices.lnk'),
                 (Join-Path $desktop 'Tarkov Overlay.lnk'), (Join-Path $desktop 'Update Tarkov Overlay.lnk'))) {
    Remove-Item $f -ErrorAction SilentlyContinue
}
Remove-Item (Join-Path $env:LOCALAPPDATA 'TarkovOverlay') -Recurse -Force -ErrorAction SilentlyContinue
Write-Host 'Tarkov flea price website removed.'
