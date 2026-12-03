# Removes the Tarkov overlay, its auto-start and shortcuts. Settings in %APPDATA%\TarkovOverlay are kept.
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*TarkovOverlay*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Remove-Item (Join-Path ([Environment]::GetFolderPath('Startup')) 'Tarkov Overlay (auto-start).lnk') -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Tarkov Overlay.lnk') -ErrorAction SilentlyContinue
Remove-Item (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Tarkov Flea Prices.url') -ErrorAction SilentlyContinue
Remove-Item (Join-Path $env:LOCALAPPDATA 'TarkovOverlay') -Recurse -Force -ErrorAction SilentlyContinue
Write-Host 'Tarkov overlay removed.'
