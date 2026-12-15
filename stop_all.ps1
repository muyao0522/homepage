# 一键停止：由 start_all.ps1 启动的全部服务（含 PostgreSQL）
$ErrorActionPreference = "SilentlyContinue"
$root = $PSScriptRoot
$runDir = Join-Path $root ".run"
$pidFile = Join-Path $runDir "pids.txt"

function Test-Port([int]$Port) {
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

if (Test-Path -LiteralPath $pidFile) {
    Get-Content -LiteralPath $pidFile -Encoding UTF8 | ForEach-Object {
        $name, $id = $_ -split "=", 2
        if ($id -match "^\d+$") {
            & taskkill /PID $id /T /F 2>&1 | Out-Null
            Write-Host "已停止 $name (PID $id)"
        }
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
} else {
    Write-Host "没有找到 .run\pids.txt，将按端口清理。"
}

foreach ($port in 5173, 8787, 8788, 8790, 8000) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if ($conn) {
        $owner = $conn[0].OwningProcess
        & taskkill /PID $owner /T /F 2>&1 | Out-Null
        Write-Host "已结束端口 $port 的进程 (PID $owner)"
    }
}

# PostgreSQL：优先优雅停止
if (Test-Port 5432) {
    $pgCtl = Join-Path $root ".pgsql\bin\pg_ctl.exe"
    & $pgCtl -D (Join-Path $root ".pgdata") stop -m fast 2>&1 | Out-Null
    Start-Sleep -Seconds 3
    if (Test-Port 5432) {
        $conn = Get-NetTCPConnection -LocalPort 5432 -State Listen -ErrorAction SilentlyContinue
        if ($conn) {
            & taskkill /PID $conn[0].OwningProcess /T /F 2>&1 | Out-Null
            Write-Host "已强制结束 PostgreSQL (PID $($conn[0].OwningProcess))"
        }
    } else {
        Write-Host "PostgreSQL 已停止"
    }
}

Write-Host ""
Write-Host "全部服务已停止。" -ForegroundColor Green
