[CmdletBinding()]
param(
    [ValidateSet('quick-tunnel', 'tailscale-funnel', 'tailscale-private', 'cloudflare-tunnel', 'local')]
    [string]$Mode = 'quick-tunnel',
    [switch]$Build,
    [switch]$Down,
    [switch]$SkipHealthCheck
)

function Write-Info {
    param([string]$Message)
    Write-Host "[deploy] $Message" -ForegroundColor Cyan
}

function Write-Success {
    param([string]$Message)
    Write-Host "[ok] $Message" -ForegroundColor Green
}

function Write-WarnLine {
    param([string]$Message)
    Write-Warning $Message
}

function Write-ErrLine {
    param([string]$Message)
    Write-Host "[error] $Message" -ForegroundColor Red
}

function New-UrlSafeSecret {
    param([int]$Length = 24)

    $byteCount = [int][Math]::Ceiling($Length * 3 / 4.0)
    $bytes = New-Object byte[] $byteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    }
    finally {
        $rng.Dispose()
    }

    $token = [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_').Replace('=', '')
    if ($token.Length -lt $Length) {
        throw "Generated secret length was shorter than expected ($Length)."
    }
    return $token.Substring(0, $Length)
}

function Read-DotEnv {
    param([string]$Path)

    $map = @{}
    if (-not (Test-Path -LiteralPath $Path)) {
        return $map
    }

    $lines = [System.IO.File]::ReadAllLines($Path, [System.Text.Encoding]::UTF8)
    foreach ($rawLine in $lines) {
        if ([string]::IsNullOrWhiteSpace($rawLine)) {
            continue
        }
        $trimmed = $rawLine.Trim()
        if ($trimmed.StartsWith('#')) {
            continue
        }

        $eqIdx = $trimmed.IndexOf('=')
        if ($eqIdx -le 0) {
            continue
        }

        $key = $trimmed.Substring(0, $eqIdx).Trim()
        $val = $trimmed.Substring($eqIdx + 1).Trim()

        if ($val.Length -ge 2) {
            $firstChar = $val[0]
            $lastChar = $val[$val.Length - 1]
            if (($firstChar -eq '"' -and $lastChar -eq '"') -or ($firstChar -eq "'" -and $lastChar -eq "'")) {
                $val = $val.Substring(1, $val.Length - 2).Trim()
            }
        }

        $map[$key] = $val
    }

    return $map
}

function Set-DotEnvValues {
    param(
        [string]$Path,
        [hashtable]$Updates
    )

    $lines = [System.IO.File]::ReadAllLines($Path, [System.Text.Encoding]::UTF8)
    $updatedKeys = @{}
    $result = New-Object System.Collections.Generic.List[string]

    foreach ($line in $lines) {
        $trimmed = $line.Trim()
        $replaced = $false
        if (-not [string]::IsNullOrWhiteSpace($trimmed) -and -not $trimmed.StartsWith('#')) {
            $eqIdx = $trimmed.IndexOf('=')
            if ($eqIdx -gt 0) {
                $key = $trimmed.Substring(0, $eqIdx).Trim()
                if ($Updates.ContainsKey($key)) {
                    $result.Add("$key=$($Updates[$key])")
                    $updatedKeys[$key] = $true
                    $replaced = $true
                }
            }
        }
        if (-not $replaced) {
            $result.Add($line)
        }
    }

    foreach ($key in $Updates.Keys) {
        if (-not $updatedKeys.ContainsKey($key)) {
            $result.Add("$key=$($Updates[$key])")
        }
    }

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllLines($Path, $result.ToArray(), $utf8NoBom)
}

function Invoke-NativeQuiet {
    param(
        [string]$FilePath,
        [string[]]$Arguments
    )

    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & $FilePath @Arguments 2>&1
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevEap
    }

    return [PSCustomObject]@{
        ExitCode = $exitCode
        Output   = ($output | ForEach-Object { $_.ToString() }) -join "`n"
    }
}

$repoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $repoRoot
try {
    $dockerCmd = Get-Command docker -ErrorAction SilentlyContinue
    if ($null -eq $dockerCmd) {
        Write-ErrLine '未检测到 docker 命令。请先安装并启动 Docker Desktop（Windows）。'
        exit 1
    }

    $composeVer = Invoke-NativeQuiet -FilePath 'docker' -Arguments @('compose', 'version')
    if ($composeVer.ExitCode -ne 0) {
        Write-ErrLine '未检测到 Docker Compose v2（docker compose version 失败）。请升级 Docker Desktop。'
        exit 1
    }

    $dockerInfo = Invoke-NativeQuiet -FilePath 'docker' -Arguments @('info')
    if ($dockerInfo.ExitCode -ne 0) {
        Write-ErrLine 'Docker 守护进程未运行。请先启动 Docker Desktop 并等待状态变为 Running。'
        exit 1
    }

    $envPath = Join-Path $repoRoot '.env'
    $envExamplePath = Join-Path $repoRoot '.env.example'

    if ($Down) {
        Write-Info '正在停止所有服务与隧道容器...'
        $envMapForDown = Read-DotEnv -Path $envPath
        $tempEnvKeys = @('POSTGRES_PASSWORD', 'TS_AUTHKEY', 'CLOUDFLARE_TUNNEL_TOKEN')
        $savedEnv = @{}
        foreach ($k in $tempEnvKeys) {
            $savedEnv[$k] = [Environment]::GetEnvironmentVariable($k, 'Process')
            $hasProcessVal = -not [string]::IsNullOrWhiteSpace($savedEnv[$k])
            $hasFileVal = $envMapForDown.ContainsKey($k) -and -not [string]::IsNullOrWhiteSpace($envMapForDown[$k])
            if (-not $hasProcessVal -and -not $hasFileVal) {
                [Environment]::SetEnvironmentVariable($k, '__down_placeholder__', 'Process')
            }
        }

        try {
            $prevEap = $ErrorActionPreference
            $ErrorActionPreference = 'Continue'
            try {
                & docker compose --profile quick-tunnel --profile tailscale-funnel --profile tailscale-private --profile cloudflare-tunnel down
                $downCode = $LASTEXITCODE
            }
            finally {
                $ErrorActionPreference = $prevEap
            }
        }
        finally {
            foreach ($k in $tempEnvKeys) {
                [Environment]::SetEnvironmentVariable($k, $savedEnv[$k], 'Process')
            }
        }

        if ($downCode -ne 0) {
            Write-ErrLine "docker compose down 执行失败（退出码：$downCode）。"
            exit $downCode
        }
        Write-Success '所有服务与隧道已停止（数据库与媒体卷数据已保留）。'
        return
    }

    if (-not (Test-Path -LiteralPath $envPath)) {
        if (-not (Test-Path -LiteralPath $envExamplePath)) {
            Write-ErrLine '未找到 .env 且仓库根目录缺少 .env.example，无法初始化配置。'
            exit 1
        }
        Copy-Item -LiteralPath $envExamplePath -Destination $envPath -Force
        $generatedPgPassword = New-UrlSafeSecret -Length 24
        $generatedJwtSecret = New-UrlSafeSecret -Length 48
        Set-DotEnvValues -Path $envPath -Updates @{
            POSTGRES_PASSWORD = $generatedPgPassword
            JWT_SECRET        = $generatedJwtSecret
        }
        Write-Success '已从 .env.example 生成 .env，并自动填充随机 POSTGRES_PASSWORD（24位）和 JWT_SECRET（48位）。'
    }

    $envMap = Read-DotEnv -Path $envPath

    $pgPassword = ''
    if ($envMap.ContainsKey('POSTGRES_PASSWORD')) {
        $pgPassword = $envMap['POSTGRES_PASSWORD']
    }
    $jwtSecret = ''
    if ($envMap.ContainsKey('JWT_SECRET')) {
        $jwtSecret = $envMap['JWT_SECRET']
    }

    if ([string]::IsNullOrWhiteSpace($pgPassword) -or $pgPassword -eq 'change-this-demo-password') {
        Write-WarnLine '.env 中的 POSTGRES_PASSWORD 仍为默认占位值或为空，请尽快修改为强随机密码。'
    }
    if ([string]::IsNullOrWhiteSpace($jwtSecret) -or $jwtSecret -eq 'development-only-replace-this-secret-before-deployment') {
        Write-WarnLine '.env 中的 JWT_SECRET 仍为默认占位值或为空，公网部署前请务必替换。'
    }

    if ($Mode -eq 'tailscale-funnel' -or $Mode -eq 'tailscale-private') {
        $tsAuthKey = ''
        if ($envMap.ContainsKey('TS_AUTHKEY')) {
            $tsAuthKey = $envMap['TS_AUTHKEY']
        }
        if ([string]::IsNullOrWhiteSpace($tsAuthKey)) {
            Write-ErrLine "模式 $Mode 需要配置 .env 中的 TS_AUTHKEY。"
            Write-Host ''
            Write-Host '请按以下 3 步获取 Tailscale Auth Key：' -ForegroundColor Yellow
            Write-Host '  1. 登录 Tailscale 控制台 https://login.tailscale.com/admin -> Settings -> Keys -> Generate auth key（建议勾选 Reusable，按需选择 Ephemeral）。'
            if ($Mode -eq 'tailscale-funnel') {
                Write-Host '  2. 在 Tailscale 控制台 DNS 页面开启 MagicDNS 与 HTTPS Certificates，并在 Access Controls (ACL) 中为当前节点启用 Funnel 权限。'
            }
            else {
                Write-Host '  2. 在 Tailscale 控制台 DNS 页面开启 MagicDNS 与 HTTPS Certificates（Private 模式仅限同一 Tailnet 内成员访问）。'
            }
            Write-Host '  3. 将生成的密钥填入根目录 .env 的 TS_AUTHKEY= 后，重新运行本脚本。'
            exit 1
        }
    }
    elseif ($Mode -eq 'cloudflare-tunnel') {
        $cfToken = ''
        if ($envMap.ContainsKey('CLOUDFLARE_TUNNEL_TOKEN')) {
            $cfToken = $envMap['CLOUDFLARE_TUNNEL_TOKEN']
        }
        if ([string]::IsNullOrWhiteSpace($cfToken)) {
            Write-ErrLine '模式 cloudflare-tunnel 需要配置 .env 中的 CLOUDFLARE_TUNNEL_TOKEN。'
            Write-Host ''
            Write-Host '请按以下步骤配置 Cloudflare Named Tunnel：' -ForegroundColor Yellow
            Write-Host '  1. 登录 Cloudflare Zero Trust 控制台 -> Networks -> Tunnels -> Create a tunnel（选择 Cloudflared）。'
            Write-Host '  2. 复制安装命令中的 Tunnel Token，填入根目录 .env 的 CLOUDFLARE_TUNNEL_TOKEN=。'
            Write-Host '  3. 在该 Tunnel 的 Public Hostname 中绑定你的域名，并将 Service 指向 http://caddy:80，然后重新运行本脚本。'
            exit 1
        }
    }

    $composeArgs = @()
    if ($Mode -ne 'local') {
        $composeArgs += '--profile'
        $composeArgs += $Mode
    }
    $composeArgs += 'up'
    $composeArgs += '-d'
    if ($Build) {
        $composeArgs += '--build'
    }

    Write-Info "正在启动 Docker Compose（模式：$Mode）..."
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        & docker compose @composeArgs
        $upCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $prevEap
    }

    if ($upCode -ne 0) {
        Write-ErrLine "docker compose up 启动失败（退出码：$upCode）。可执行 docker compose logs --tail 40 backend 排查原因。"
        exit $upCode
    }

    $appPort = '80'
    if ($envMap.ContainsKey('APP_PORT') -and -not [string]::IsNullOrWhiteSpace($envMap['APP_PORT'])) {
        $appPort = $envMap['APP_PORT']
    }

    if (-not $SkipHealthCheck) {
        $healthUrl = "http://127.0.0.1:$appPort/health"
        Write-Info "等待服务就绪（轮询 $healthUrl ，最长 60 秒）..."
        $deadline = [DateTime]::UtcNow.AddSeconds(60)
        $healthy = $false
        while ([DateTime]::UtcNow -lt $deadline) {
            try {
                $resp = Invoke-WebRequest -Uri $healthUrl -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
                if ($resp.StatusCode -eq 200) {
                    $healthObj = $resp.Content | ConvertFrom-Json
                    if ($null -ne $healthObj -and $healthObj.status -eq 'ok') {
                        $healthy = $true
                        break
                    }
                }
            }
            catch {
                # 服务启动中，继续轮询
            }
            Start-Sleep -Seconds 2
        }

        if (-not $healthy) {
            Write-ErrLine "在 60 秒内未检测到 $healthUrl 返回 status=ok。请执行 docker compose logs --tail 40 backend 查看日志。"
            exit 1
        }
        Write-Success "本地网关与后端健康检查通过（$healthUrl）。"
    }

    $liveUrl = ''
    if ($Mode -eq 'local') {
        if ($appPort -eq '80') {
            $liveUrl = 'http://localhost'
        }
        else {
            $liveUrl = "http://localhost:$appPort"
        }
        Write-Success "本地看板地址：$liveUrl"
    }
    elseif ($Mode -eq 'quick-tunnel') {
        Write-Info '正在获取 Cloudflare Quick Tunnel 公网临时地址（最长等待 30 秒）...'
        $tunnelDeadline = [DateTime]::UtcNow.AddSeconds(30)
        while ([DateTime]::UtcNow -lt $tunnelDeadline) {
            $logsRes = Invoke-NativeQuiet -FilePath 'docker' -Arguments @('compose', '--profile', 'quick-tunnel', 'logs', '--tail', '80', 'quick-tunnel')
            if ($logsRes.ExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($logsRes.Output)) {
                $match = [regex]::Match($logsRes.Output, 'https://[a-z0-9-]+\.trycloudflare\.com')
                if ($match.Success) {
                    $liveUrl = $match.Value
                    break
                }
            }
            Start-Sleep -Seconds 2
        }

        if (-not [string]::IsNullOrWhiteSpace($liveUrl)) {
            Write-Success "公网临时访问地址：$liveUrl"
            Write-Host '提示：Quick Tunnel 地址在容器重启后会变化，适合临时演示与快速验证。' -ForegroundColor Yellow
        }
        else {
            Write-WarnLine '30 秒内暂未在日志中匹配到 trycloudflare.com 地址，请运行 docker compose --profile quick-tunnel logs --tail 80 quick-tunnel 查看。'
        }
    }
    elseif ($Mode -eq 'tailscale-funnel' -or $Mode -eq 'tailscale-private') {
        Write-Info "正在获取 Tailscale 分配的 HTTPS 域名（模式：$Mode ，最长等待 30 秒）..."
        $tsDeadline = [DateTime]::UtcNow.AddSeconds(30)
        while ([DateTime]::UtcNow -lt $tsDeadline) {
            $tsRes = Invoke-NativeQuiet -FilePath 'docker' -Arguments @('compose', '--profile', $Mode, 'exec', '-T', $Mode, 'tailscale', 'status', '--json')
            if ($tsRes.ExitCode -eq 0 -and -not [string]::IsNullOrWhiteSpace($tsRes.Output)) {
                try {
                    $tsStatus = $tsRes.Output | ConvertFrom-Json
                    if ($null -ne $tsStatus -and $null -ne $tsStatus.Self -and -not [string]::IsNullOrWhiteSpace($tsStatus.Self.DNSName)) {
                        $dnsName = $tsStatus.Self.DNSName.TrimEnd('.')
                        if (-not [string]::IsNullOrWhiteSpace($dnsName)) {
                            $liveUrl = "https://$dnsName"
                            break
                        }
                    }
                }
                catch {
                    # 等待 tailscaled 完成状态初始化
                }
            }
            Start-Sleep -Seconds 2
        }

        if (-not [string]::IsNullOrWhiteSpace($liveUrl)) {
            if ($Mode -eq 'tailscale-funnel') {
                Write-Success "公网固定 HTTPS 地址：$liveUrl"
            }
            else {
                Write-Success "Tailnet 私有 HTTPS 地址：$liveUrl （仅同 Tailnet 内设备可访问）"
            }
        }
        else {
            Write-WarnLine "30 秒内暂未获取到 Tailscale DNSName，请执行 docker compose --profile $Mode logs --tail 40 $Mode 检查授权或 Funnel 状态。"
        }
    }
    elseif ($Mode -eq 'cloudflare-tunnel') {
        Write-Success 'Cloudflare Named Tunnel 已启动。请使用你在 Cloudflare Zero Trust 中配置的 Public Hostname 域名访问（源站为 http://caddy:80）。'
    }

    $teamUsersJson = ''
    if ($envMap.ContainsKey('TEAM_USERS_JSON')) {
        $teamUsersJson = $envMap['TEAM_USERS_JSON']
    }

    Write-Host ''
    if ([string]::IsNullOrWhiteSpace($teamUsersJson)) {
        Write-Host '登录账号提醒：当前未配置 TEAM_USERS_JSON，系统使用默认演示账号：' -ForegroundColor Yellow
        Write-Host '  - admin / admin123（管理员）'
        Write-Host '  - ops1 / ops123（选品运营A）'
        Write-Host '  - ops2 / ops123（内容运营B）'
        if ($Mode -ne 'local' -and $Mode -ne 'tailscale-private') {
            Write-WarnLine '公网访问前强烈建议在 .env 中配置 TEAM_USERS_JSON 以替换全部默认密码。'
        }
    }
    else {
        Write-Success '登录账号提醒：已启用 .env 中的自定义 TEAM_USERS_JSON 团队账号（默认演示账号已自动停用）。'
    }
}
finally {
    Pop-Location
}
