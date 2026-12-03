# 停止 启动全部.ps1 打开的服务（含子进程）
$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$pidFile = Join-Path $root ".run\pids.txt"

if (Test-Path -LiteralPath $pidFile) {
    Get-Content -LiteralPath $pidFile | ForEach-Object {
        $name, $id = $_ -split "=", 2
        if ($id -match '^\d+$') {
            & taskkill /PID $id /T /F 2>&1 | Out-Null
            Write-Host "已停止 $name (PID $id)"
        }
    }
    Remove-Item -LiteralPath $pidFile -Force
} else {
    Write-Host "没有找到 .run\pids.txt，可能不是用 启动全部.ps1 启动的。"
}

# 关掉仍占用端口的残留进程
foreach ($port in 5173, 5174, 5178, 8787, 8788, 8790, 8000) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $owner = $conn[0].OwningProcess
        & taskkill /PID $owner /T /F 2>&1 | Out-Null
        Write-Host "已结束端口 $port 的进程 (PID $owner)"
    }
}

Write-Host ""
Write-Host "PostgreSQL 仍在运行。需要停止请执行： .\数据库\stop_pg.ps1" -ForegroundColor DarkGray
