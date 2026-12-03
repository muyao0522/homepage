# 一键启动整套系统（开发用）
# 依赖：PostgreSQL 已装在 .pgsql/.pgdata；前端与两个 Agent 的 venv/node_modules 已就绪
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$runDir = Join-Path $root ".run"
New-Item -ItemType Directory -Force -Path $runDir | Out-Null
$pids = @{}

function Start-Window {
    param([string]$Name, [string]$Command)
    $proc = Start-Process -FilePath "powershell.exe" `
        -ArgumentList "-NoExit", "-NoProfile", "-Command", $Command `
        -WorkingDirectory $root -PassThru
    $script:pids[$Name] = $proc.Id
}

function Wait-Port {
    param([int]$Port, [int]$Seconds = 30)
    for ($i = 0; $i -lt $Seconds; $i++) {
        if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

# 0) PostgreSQL
if (-not (Get-NetTCPConnection -LocalPort 5432 -State Listen -ErrorAction SilentlyContinue)) {
    Write-Host "启动 PostgreSQL ..." -ForegroundColor Cyan
    & (Join-Path $root ".pgsql\bin\pg_ctl.exe") -D (Join-Path $root ".pgdata") `
        -l (Join-Path $root ".pgdata\server.log") `
        -o "-p 5432 -c listen_addresses=127.0.0.1" start | Out-Null
    Start-Sleep -Seconds 2
}
if (-not (Wait-Port 5432 20)) { throw "PostgreSQL 未能在 5432 启动，请先运行 数据库\start_pg.ps1 排查" }

# 1) Agent A（风险诊断，8787）：JUDGE_MODE=llm 走「分类 + 逐帧 LLM 判定」
Start-Window "agent-a" "& { `$env:JUDGE_MODE='llm'; Set-Location -LiteralPath '$root\agentA'; python -m app.api_server --port 8787 }"
# 2) Agent B（结局/策略，8000）
Start-Window "agent-b" "& { Set-Location -LiteralPath '$root\agentB\agentb'; & '.\.venv\Scripts\python.exe' -m uvicorn api.main:app --host 127.0.0.1 --port 8000 }"
# 3) 对话编排后端（8788）
Start-Window "chat-backend" "& { Set-Location -LiteralPath '$root\前端\商机顾问系统_20261201\backend'; & '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --host 127.0.0.1 --port 8788 }"
# 4) 数据库历史接口（8790）
$historyCmd = "& { `$env:PGPASSWORD='postgres'; Set-Location -LiteralPath '$root\数据库'; & '.\.venv\Scripts\python.exe' local_dev.py serve --port 8790 --agent-a-url http://127.0.0.1:8787 }"
Start-Window "history-api" $historyCmd

# 等待后端
foreach ($port in 8787, 8000, 8788, 8790) {
    if (-not (Wait-Port $port 40)) { Write-Warning "端口 $port 仍在启动中，稍后重试" }
}

# 5) 主前端（对话 + 分析，5173）—— 真实接口模式
$mainFe = "& { Set-Location -LiteralPath '$root\前端\商机顾问系统_20261201\frontend'; " +
    "`$env:VITE_USE_MOCK='false'; `$env:VITE_USE_CONTRACT_MOCK='false'; `$env:VITE_USE_CHAT_BACKEND='true'; " +
    "`$env:VITE_RISK_API_TARGET='http://127.0.0.1:8787'; `$env:VITE_AGENT_B_API_TARGET='http://127.0.0.1:8000'; " +
    "`$env:VITE_CHAT_BACKEND_TARGET='http://127.0.0.1:8788'; " +
    "& 'C:\Program Files\nodejs\npm.cmd' run dev -- --host 127.0.0.1 --port 5173 }"
Start-Window "frontend-main" $mainFe

# 6) 数据库版前端（已保存案例，5178）
$dbFe = "& { Set-Location -LiteralPath '$root\数据库\ai-sales-agent-codex-team-delivery\src\frontend'; " +
    "`$env:VITE_USE_MOCK='true'; `$env:VITE_RISK_API_TARGET='http://127.0.0.1:8787'; " +
    "`$env:VITE_AGENT_B_API_TARGET='http://127.0.0.1:8000'; `$env:VITE_HISTORY_API_TARGET='http://127.0.0.1:8790'; " +
    "`$env:VITE_SAVED_CASES_ENABLED='true'; " +
    "& 'C:\Program Files\nodejs\npm.cmd' run dev -- --host 127.0.0.1 --port 5178 --strictPort }"
Start-Window "frontend-db" $dbFe

$pids.GetEnumerator() | ForEach-Object { "{0}={1}" -f $_.Key, $_.Value } |
    Set-Content -LiteralPath (Join-Path $runDir "pids.txt") -Encoding utf8

Wait-Port 5173 40 | Out-Null
Wait-Port 5178 40 | Out-Null

Write-Host ""
Write-Host "==== 已启动 ====" -ForegroundColor Green
Write-Host "主前端（对话/分析）  http://127.0.0.1:5173" -ForegroundColor Yellow
Write-Host "数据库前端（已存案例） http://127.0.0.1:5178" -ForegroundColor Yellow
Write-Host ""
Write-Host "Agent A   8787   Agent B   8000"
Write-Host "对话后端  8788   历史接口  8790"
Write-Host "PostgreSQL 5432 (postgres/postgres, sales_agent_dev)"
Write-Host ""
Write-Host "关闭：运行 停止全部.ps1，或直接关闭这 6 个窗口。" -ForegroundColor DarkGray
