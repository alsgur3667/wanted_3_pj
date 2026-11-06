# Decide what start_app.bat must do. Prints one action per line: setup, build, open, stop.
param(
    [Parameter(Mandatory = $true)][string]$Root,
    [ValidateSet('auto', 'yes', 'no')][string]$Flutter = 'auto'
)
$ErrorActionPreference = 'Stop'

function Newest([string[]]$Paths) {
    $latest = [datetime]::MinValue
    foreach ($path in $Paths) {
        if (-not (Test-Path -LiteralPath $path)) { continue }
        $item = Get-Item -LiteralPath $path
        if ($item.PSIsContainer) {
            foreach ($file in Get-ChildItem -LiteralPath $path -Recurse -File -ErrorAction SilentlyContinue) {
                if ($file.LastWriteTime -gt $latest) { $latest = $file.LastWriteTime }
            }
        } elseif ($item.LastWriteTime -gt $latest) {
            $latest = $item.LastWriteTime
        }
    }
    return $latest
}

$hasFlutter = if ($Flutter -eq 'auto') { [bool](Get-Command flutter -ErrorAction SilentlyContinue) } else { $Flutter -eq 'yes' }
$python = Join-Path $Root 'host\.venv\Scripts\python.exe'
$mark = Join-Path $Root 'host\.venv\.requirements-installed'
$requirements = Join-Path $Root 'host\requirements.txt'
$exe = Join-Path $Root 'app\build\windows\x64\runner\Release\agent_desktop.exe'
$sources = 'lib', 'assets', 'windows', 'pubspec.yaml', 'pubspec.lock' | ForEach-Object { Join-Path (Join-Path $Root 'app') $_ }

$setup = -not (Test-Path -LiteralPath $python) -or -not (Test-Path -LiteralPath $mark)
if (-not $setup -and (Test-Path -LiteralPath $requirements)) {
    $setup = (Get-Item -LiteralPath $requirements).LastWriteTime -gt (Get-Item -LiteralPath $mark).LastWriteTime
}
if ($setup) { Write-Output 'setup' }

if (-not (Test-Path -LiteralPath $exe)) {
    # Nothing to open without a build
    if ($hasFlutter) { Write-Output 'build' } else { Write-Output 'stop' }
} elseif ($hasFlutter -and (Newest $sources) -gt (Get-Item -LiteralPath $exe).LastWriteTime) {
    Write-Output 'build'
} else {
    Write-Output 'open'
}
