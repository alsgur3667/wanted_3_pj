# 내 PC(윈도우)에서 서버를 늘 지켜보는 두 가지를 켜 둔다. 작업 스케줄러가 로그인 때 실행한다(docs/server.md "지금 보기").
#   1. 운영 대시보드 터널: localhost:8240 -> 서버 127.0.0.1:8240. 끊기면 10초 뒤 다시 붙는다
#   2. GPU 지금 페이지: localhost:8241 (server/gpu_now.py). 이미 떠 있으면 건너뛴다
# 서버에는 아무것도 바꾸지 않는다. 접속 이름은 OCT3_SSH_HOST(기본 wanted-server).
$sshHost = if ($env:OCT3_SSH_HOST) { $env:OCT3_SSH_HOST } else { "wanted-server" }
$log = Join-Path $PSScriptRoot "pc-watch.log"

if (-not (Get-NetTCPConnection -LocalPort 8241 -State Listen -ErrorAction SilentlyContinue)) {
    $pyw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
    if ($pyw) {
        Start-Process $pyw -ArgumentList "`"$PSScriptRoot\gpu_now.py`"" -WindowStyle Hidden
    } else {
        Add-Content -Path $log -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') pythonw.exe 를 찾지 못해 GPU 지금 페이지를 켜지 않음" -Encoding utf8
    }
}

while ($true) {
    Add-Content -Path $log -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 대시보드 터널 연결" -Encoding utf8
    & "$env:WINDIR\System32\OpenSSH\ssh.exe" -N -o BatchMode=yes -o ExitOnForwardFailure=yes `
        -o ServerAliveInterval=30 -o ServerAliveCountMax=3 `
        -L 127.0.0.1:8240:127.0.0.1:8240 $sshHost
    Add-Content -Path $log -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') 끊김(코드 $LASTEXITCODE), 10초 뒤 다시" -Encoding utf8
    Start-Sleep -Seconds 10
}
