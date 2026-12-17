# 一键启动：PostgreSQL + Agent A + Agent B + 对话编排 + 数据服务 + 前端
# 用法：双击 启动全部.bat，或 powershell -ExecutionPolicy Bypass -File .\start_all.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$runDir = Join-Path $root ".run"
$logDir = Join-Path $runDir "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$pids = New-Object System.Collections.ArrayList
$failed = $false

function Test-Port([int]$Port) {
    $line = (& netstat.exe -ano 2>$null | Select-String -Pattern (":{0}\s+.*LISTENING" -f $Port) | Select-Object -First 1)
    return [bool]$line
}

function Wait-Port([int]$Port, [int]$Seconds = 45) {
    for ($i = 0; $i -lt $Seconds; $i++) {
        if (Test-Port $Port) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

function Wait-Pg([int]$Seconds = 90) {
    # 端口监听不等于数据库可连接；必须等 pg_isready 返回 0，避免服务抢先启动
    $pgIsReady = Join-Path $root ".pgsql\bin\pg_isready.exe"
    for ($i = 0; $i -lt $Seconds; $i++) {
        & $pgIsReady -h 127.0.0.1 -p 5432 -q 2>$null
        if ($LASTEXITCODE -eq 0) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

function Start-ServiceProcess {
    param(
        [string]$Name,
        [int]$Port,
        [string]$Exe,
        [string[]]$Arguments,
        [string]$WorkDir,
        [hashtable]$Environment = @{}
    )
    if (Test-Port $Port) {
        Write-Host "[跳过] $Name 已在运行（端口 $Port）" -ForegroundColor DarkGray
        return
    }
    $saved = @{}
    foreach ($key in $Environment.Keys) {
        $saved[$key] = [Environment]::GetEnvironmentVariable($key, "Process")
        [Environment]::SetEnvironmentVariable($key, [string]$Environment[$key], "Process")
    }
    try {
        $out = Join-Path $logDir "$Name.out.log"
        $err = Join-Path $logDir "$Name.err.log"
        $proc = Start-Process -FilePath $Exe -ArgumentList $Arguments -WorkingDirectory $WorkDir `
            -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err -PassThru
        [void]$pids.Add("$Name=$($proc.Id)")
        Write-Host "[启动] $Name  PID=$($proc.Id)  端口=$Port" -ForegroundColor Cyan
    } finally {
        foreach ($key in $Environment.Keys) {
            if ($null -eq $saved[$key]) {
                Remove-Item "Env:$key" -ErrorAction SilentlyContinue
            } else {
                [Environment]::SetEnvironmentVariable($key, $saved[$key], "Process")
            }
        }
    }
}

# ---------- 0) PostgreSQL ----------
if (-not (Test-Port 5432)) {
    $pidFile = Join-Path $root ".pgdata\postmaster.pid"
    if (Test-Path $pidFile) {
        $oldPid = (Get-Content $pidFile -TotalCount 1) -as [int]
        $alive = $false
        if ($oldPid) { $alive = [bool](Get-Process -Id $oldPid -ErrorAction SilentlyContinue) }
        if (-not $alive) {
            Write-Host "[清理] 发现残留 postmaster.pid（进程已不在），删除后启动" -ForegroundColor Yellow
            Remove-Item $pidFile -Force
        }
    }
    Start-ServiceProcess -Name "postgres" -Port 5432 `
        -Exe (Join-Path $root ".pgsql\bin\postgres.exe") `
        -Arguments @("-D", (Join-Path $root ".pgdata"), "-p", "5432", "-c", "listen_addresses=127.0.0.1") `
        -WorkDir $root
    if (-not (Wait-Port 5432 30)) {
        Write-Host "PostgreSQL 启动失败，日志：" -ForegroundColor Red
        Get-Content (Join-Path $logDir "postgres.err.log") -Tail 10 -ErrorAction SilentlyContinue
        exit 1
    }
} else {
    Write-Host "[跳过] PostgreSQL 已在运行（端口 5432）" -ForegroundColor DarkGray
}
if (-not (Wait-Pg 90)) {
    Write-Host "PostgreSQL 尚未就绪，请检查 .pgdata/server.log 或 数据库/start_pg.ps1" -ForegroundColor Red
    Get-Content (Join-Path $logDir "postgres.err.log") -Tail 15 -ErrorAction SilentlyContinue
    exit 1
}
Write-Host "[就绪] PostgreSQL 可以接受连接" -ForegroundColor DarkGray

$pythonA = "C:\Users\Muyao\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
if (-not (Test-Path $pythonA)) { $pythonA = "python" }
$pyB = Join-Path $root "src\agentB\agentb\.venv\Scripts\python.exe"
$dbPy = Join-Path $root "src\数据库\.venv\Scripts\python.exe"

# ---------- 1) Agent A（风险，8787） ----------
Start-ServiceProcess -Name "agent-a" -Port 8787 -Exe $pythonA `
    -Arguments @("-m", "app.api_server", "--port", "8787") `
    -WorkDir (Join-Path $root "src\agentA") `
    -Environment @{ "JUDGE_CONCURRENCY" = "12"; "JUDGE_MODE" = "llm"; "PYTHONIOENCODING" = "utf-8" }

# ---------- 2) Agent B（结局/策略，8000） ----------
Start-ServiceProcess -Name "agent-b" -Port 8000 -Exe $pyB `
    -Arguments @("-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000") `
    -WorkDir (Join-Path $root "src\agentB\agentb") `
    -Environment @{ "PYTHONIOENCODING" = "utf-8" }

# ---------- 3) 对话编排（8788） ----------
Start-ServiceProcess -Name "chat-backend" -Port 8788 -Exe $dbPy `
    -Arguments @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8788") `
    -WorkDir (Join-Path $root "src\chat_backend") `
    -Environment @{ "PGPASSWORD" = "postgres"; "PYTHONIOENCODING" = "utf-8" }

# ---------- 4) 数据服务（8790） ----------
Start-ServiceProcess -Name "history-api" -Port 8790 -Exe $dbPy `
    -Arguments @("local_dev.py", "serve", "--port", "8790", "--agent-a-url", "http://127.0.0.1:8787", "--outcome-mode", "rule") `
    -WorkDir (Join-Path $root "src\数据库") `
    -Environment @{ "PGPASSWORD" = "postgres"; "OUTCOME_MODE" = "rule"; "SKIP_AGENT_A_RESTORE" = "1"; "PYTHONIOENCODING" = "utf-8" }

foreach ($port in 8787, 8000, 8788, 8790) {
    if (-not (Wait-Port $port 60)) {
        Write-Host "[警告] 端口 $port 仍未就绪，日志在 .run\logs" -ForegroundColor Yellow
        $failed = $true
    }
}

# ---------- 5) 主前端（5173） ----------
$npmCli = "C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js"
$nodeExe = "C:\Program Files\nodejs\node.exe"
Start-ServiceProcess -Name "frontend" -Port 5173 -Exe $nodeExe `
    -Arguments @("`"$npmCli`"", "run", "dev", "--", "--host", "127.0.0.1", "--port", "5173") `
    -WorkDir (Join-Path $root "src\前端\ai-sales-agent-feat-frontend-web\src\frontend") `
    -Environment @{ "VITE_USE_MOCK" = "false"; "VITE_USE_CHAT_BACKEND" = "true" }
if (-not (Wait-Port 5173 90)) {
    Write-Host "[警告] 前端 5173 仍未就绪，日志在 .run\logs" -ForegroundColor Yellow
    $failed = $true
}

$pids | Set-Content -LiteralPath (Join-Path $runDir "pids.txt") -Encoding UTF8

Write-Host ""
Write-Host "==== 已启动 ====" -ForegroundColor Green
Write-Host "前端   http://127.0.0.1:5173" -ForegroundColor Yellow
Write-Host "Agent A 8787 | Agent B 8000 | 对话 8788 | 数据 8790 | PG 5432"
Write-Host "关闭：双击 停止全部.bat" -ForegroundColor DarkGray
if ($failed) { exit 1 }
