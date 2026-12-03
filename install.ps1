# Tarkov Flea Prices - one-time installer.
# Installs Python (if needed) + dependencies, runs the flea price website
# (http://localhost:8787) in the background from Windows login, and keeps it auto-updated.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Root = Join-Path $env:LOCALAPPDATA 'TarkovOverlay'
$App  = Join-Path $Root 'app'
$Here = $PSScriptRoot   # empty when run via the one-line "irm ... | iex" install
$Repo = 'zSkylar-Hz/Tarkov-Overlay'

function Say($m) { Write-Host "==> $m" -ForegroundColor Cyan }

function Test-Py($cmd, $extra) {
    try {
        $v = & $cmd @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($v -match '^3\.(1[0-9])$') { return $true }
    } catch {}
    return $false
}

function Find-Python {
    $cands = @(
        @{ cmd = 'py'; extra = @('-3.12') },
        @{ cmd = 'py'; extra = @('-3') },
        @{ cmd = 'python'; extra = @() },
        @{ cmd = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"; extra = @() }
    )
    foreach ($c in $cands) { if (Test-Py $c.cmd $c.extra) { return $c } }
    return $null
}

# ---------------------------------------------------------------- Python
$py = Find-Python
if (-not $py) {
    Say 'Python not found - installing Python 3.12 (just for your user, no admin needed)...'
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($winget) {
        winget install -e --id Python.Python.3.12 --scope user --silent `
            --accept-package-agreements --accept-source-agreements | Out-Null
    }
    $py = Find-Python
    if (-not $py) {
        $exe = Join-Path $env:TEMP 'python-3.12.10-amd64.exe'
        Invoke-WebRequest 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $exe
        Start-Process $exe -Wait -ArgumentList '/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1'
        $py = Find-Python
    }
    if (-not $py) { throw 'Could not install Python. Install Python 3.12 from python.org and run this again.' }
}
Say "Using Python: $($py.cmd) $($py.extra -join ' ')"

# ---------------------------------------------------------------- stop old copies
Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*TarkovOverlay*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# ---------------------------------------------------------------- app files
Say "Installing to $App"
New-Item -ItemType Directory -Force -Path $App | Out-Null
if ($Here -and (Test-Path (Join-Path $Here 'website.py'))) {
    # installing from an unzipped copy
    robocopy $Here $App /E /XD .venv __pycache__ /XF installed_version.json *.zip *.png /NFL /NDL /NJH /NJS /NP | Out-Null
} else {
    # one-line install: download the latest version straight from GitHub
    $zip = Join-Path $env:TEMP 'tarkov-prices.zip'
    $tmp = Join-Path $env:TEMP 'tarkov-overlay-src'
    Invoke-WebRequest "https://codeload.github.com/$Repo/zip/refs/heads/main" -OutFile $zip
    Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive $zip -DestinationPath $tmp -Force
    $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
    robocopy $src.FullName $App /E /XD .venv /NFL /NDL /NJH /NJS /NP | Out-Null
}

# ---------------------------------------------------------------- venv + deps
$venvPy = Join-Path $App '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
    Say 'Creating virtual environment...'
    & $py.cmd @($py.extra) -m venv (Join-Path $App '.venv')
}
Say 'Installing dependencies (first time takes a minute)...'
& $venvPy -m pip install --upgrade pip -q --disable-pip-version-check
& $venvPy -m pip install -r (Join-Path $App 'requirements.txt') -q --disable-pip-version-check
if ($LASTEXITCODE -ne 0) { throw 'pip install failed - see the messages above.' }

# ---------------------------------------------------------------- shortcuts
$pyw = Join-Path $App '.venv\Scripts\pythonw.exe'
$sh = New-Object -ComObject WScript.Shell

Say 'Setting the price website to run in the background from Windows login...'
$startup = [Environment]::GetFolderPath('Startup')
$desktop = [Environment]::GetFolderPath('Desktop')
# old overlay shortcuts
foreach ($old in @((Join-Path $startup 'Tarkov Overlay (auto-start).lnk'), (Join-Path $desktop 'Tarkov Overlay.lnk'),
                   (Join-Path $desktop 'Update Tarkov Overlay.lnk'))) {
    Remove-Item $old -ErrorAction SilentlyContinue
}
$lnk = $sh.CreateShortcut((Join-Path $startup 'Tarkov Flea Prices (background).lnk'))
$lnk.TargetPath = $pyw
$lnk.Arguments = "`"$(Join-Path $App 'launcher.py')`""
$lnk.WorkingDirectory = $App
$lnk.Description = 'Runs the flea price website in the background'
$lnk.Save()

Set-Content -Path (Join-Path $desktop 'Tarkov Flea Prices.url') -Value "[InternetShortcut]`r`nURL=http://localhost:8787/" -Encoding ASCII

$lnk = $sh.CreateShortcut((Join-Path $desktop 'Update Tarkov Prices.lnk'))
$lnk.TargetPath = $pyw
$lnk.Arguments = "`"$(Join-Path $App 'update_now.py')`""
$lnk.WorkingDirectory = $App
$lnk.Description = 'Install the latest version of the flea price website now'
$lnk.Save()

# ---------------------------------------------------------------- start
Start-Process $pyw -ArgumentList "`"$(Join-Path $App 'launcher.py')`"" -WorkingDirectory $App
Say 'Done! Open "Tarkov Flea Prices" on your desktop (or http://localhost:8787).'
Say 'It runs in the background from Windows login and updates itself while you are not playing.'
