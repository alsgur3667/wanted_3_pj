# 공유용 배포본의 시작 스크립트(11/16 설계 «공유용 배포본»). 시작.bat 이 부른다.
# 처음이면 Python 을 골라 호스트 실행 환경(host\.venv)을 만들고 패키지를 설치한 뒤, 앱을 연다. 두 번째부터는 바로 연다.
# -DryRun 은 무엇을 할지만 출력한다(시험용).
param(
    [Parameter(Mandatory = $true)][string]$Root,
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }

$Root = (Resolve-Path -LiteralPath $Root).Path
$hostDir = Join-Path $Root 'host'
$venv = Join-Path $hostDir '.venv'
$venvPython = Join-Path $venv 'Scripts\python.exe'
$mark = Join-Path $venv '.requirements-installed'
$requirements = Join-Path $hostDir 'requirements.txt'
$exe = Join-Path $Root 'app\agent_desktop.exe'
$log = Join-Path $Root '설치기록.txt'

function Get-PythonVersion([string]$Command, [string[]]$Arguments) {
    try {
        $out = & $Command @Arguments -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $out) { return ([string]($out | Select-Object -Last 1)).Trim() }
    } catch { }
    return $null
}

# uv → py -3.12 → py -3.11 → python(3.11 · 3.12). paddlepaddle 등은 Windows 용 미리 만든 판이 있는 이 판에서만 설치된다
function Find-Python {
    if (Get-Command uv -ErrorAction SilentlyContinue) { return @{ Kind = 'uv'; Command = 'uv'; Arguments = @() } }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in '3.12', '3.11') {
            if ((Get-PythonVersion 'py' @("-$v")) -eq $v) { return @{ Kind = 'py'; Command = 'py'; Arguments = @("-$v") } }
        }
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        $v = Get-PythonVersion 'python' @()
        if ($v -in '3.11', '3.12') { return @{ Kind = 'python'; Command = 'python'; Arguments = @() } }
    }
    return $null
}

# 설치 기록은 UTF-8 한 가지로 쓴다. PS 5.1 의 Tee-Object 는 UTF-16 으로 써서 앞줄과 섞였다(최종 검토 2)
function Write-Log([string]$Line) {
    Add-Content -LiteralPath $log -Value $Line -Encoding UTF8
}

# 명령을 돌리며 출력 줄을 화면과 설치 기록에 함께 남기고, 그 명령의 끝 코드를 돌려준다.
# 도구가 진행 글을 stderr 로 내보내도 멈추지 않게 이 안에서만 Continue 로 둔다
function Invoke-Logged([string]$Command, [string[]]$Arguments) {
    $ErrorActionPreference = 'Continue'
    $global:LASTEXITCODE = 0
    & $Command @Arguments 2>&1 | ForEach-Object {
        $text = "$_"
        Write-Host $text
        Write-Log $text
    }
    return [int]$LASTEXITCODE
}

function Stop-With([int]$Code, [string[]]$Lines) {
    foreach ($line in $Lines) { Write-Output $line }
    exit $Code
}

$installed = (Test-Path -LiteralPath $venvPython) -and (Test-Path -LiteralPath $mark)
if ($installed) {
    if ($DryRun) { Write-Output 'installed'; exit 0 }
} else {
    $python = Find-Python
    if ($null -eq $python) {
        Stop-With 2 @(
            'Python 3.11 또는 3.12, 또는 uv 가 필요해요.',
            '  · uv(권장): https://docs.astral.sh/uv/getting-started/installation/',
            '  · Python 3.12: https://www.python.org/downloads/windows/ (설치할 때 «Add python.exe to PATH» 를 켜 주세요)',
            '설치한 뒤 시작.bat 을 다시 열어 주세요.')
    }
    if ($DryRun) { Write-Output ("python: " + (@($python.Kind) + $python.Arguments -join ' ')); exit 0 }

    Write-Output '처음 실행이라 필요한 것을 설치합니다. 약 1GB 이고 몇 분 걸려요. 글이 한동안 멈춰 있어도 창을 닫지 마세요.'
    Write-Output "설치 기록: $log"
    Write-Log "== $(Get-Date -Format s) 설치 시작 ($($python.Kind))"
    # 앞 설치가 중간에 끊겼다(실행 환경은 있는데 설치 표시가 없다). 반쯤 만든 실행 환경을 지우고 처음부터 만든다(최종 검토 1)
    if (Test-Path -LiteralPath $venv) {
        Write-Log '앞 설치가 끝나지 않아 실행 환경을 지우고 다시 만듭니다'
        Remove-Item -LiteralPath $venv -Recurse -Force
    }
    if ($python.Kind -eq 'uv') {
        $code = Invoke-Logged 'uv' @('venv', $venv, '--python', '3.11')
        if ($code -eq 0) { $code = Invoke-Logged 'uv' @('pip', 'install', '--python', $venvPython, '-r', $requirements) }
    } else {
        $code = Invoke-Logged $python.Command (@($python.Arguments) + @('-m', 'venv', $venv))
        if ($code -eq 0) { $code = Invoke-Logged $venvPython @('-m', 'pip', 'install', '-r', $requirements) }
    }
    if ($code -ne 0) {
        Write-Log "== 설치 실패(끝 코드 $code)"
        Stop-With 3 @('', '설치하지 못했어요. 배포본 폴더의 «설치기록.txt» 를 보내 주시면 원인을 찾겠습니다.')
    }
    Write-Log '== 설치 끝'
    New-Item -ItemType File -Path $mark -Force | Out-Null
    $example = Join-Path $hostDir '.env.example'
    $envFile = Join-Path $hostDir '.env'
    if ((Test-Path -LiteralPath $example) -and -not (Test-Path -LiteralPath $envFile)) { Copy-Item -LiteralPath $example -Destination $envFile }
    Write-Output '설치를 마쳤어요. 앱을 엽니다.'
}

if (-not (Test-Path -LiteralPath $exe)) {
    Stop-With 4 @("앱 파일을 찾지 못했어요: $exe", 'zip 을 다시 풀어 주세요.')
}
Start-Process -FilePath $exe -WorkingDirectory (Split-Path $exe)
exit 0
