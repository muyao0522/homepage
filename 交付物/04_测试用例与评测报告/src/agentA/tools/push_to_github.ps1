# 一键推送到 GitHub 的 agent-a 分支
# 用法：在本仓库根目录右键「在终端中打开」，或直接运行本脚本
#   powershell -ExecutionPolicy Bypass -File .\tools\push_to_github.ps1

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$git = ".\.gitportable\git\cmd\git.exe"
if (-not (Test-Path $git)) {
    Write-Host "找不到便携 Git：$git" -ForegroundColor Red
    exit 1
}

# 走系统代理（GitHub 直连会被重置）
$proxy = (Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" -ErrorAction SilentlyContinue).ProxyServer
if ($proxy) {
    & $git config http.proxy $proxy
    Write-Host "使用代理：$proxy"
}

Write-Host "`n[1/4] 拉取远端分支 agent-a ..." -ForegroundColor Cyan
& $git fetch origin agent-a
if ($LASTEXITCODE -ne 0) {
    Write-Host "拉取失败：通常是还没登录 GitHub。请在弹出的窗口完成登录后重跑。" -ForegroundColor Yellow
    exit 1
}

& $git rev-parse --verify --quiet refs/remotes/origin/agent-a > $null
if ($LASTEXITCODE -eq 0) {
    Write-Host "[2/4] 远端已有提交，合并（同名文件保留本地版本）..." -ForegroundColor Cyan
    & $git merge --allow-unrelated-histories --no-edit -X ours origin/agent-a
} else {
    Write-Host "[2/4] 远端分支为空，跳过合并" -ForegroundColor Cyan
}

Write-Host "`n[3/4] 推送 agent-a ..." -ForegroundColor Cyan
& $git push -u origin agent-a
if ($LASTEXITCODE -ne 0) {
    Write-Host "`n推送被拒绝。若确认远端分支可以覆盖，执行：" -ForegroundColor Yellow
    Write-Host "  .\.gitportable\git\cmd\git.exe push -u --force-with-lease origin agent-a"
    exit 1
}

Write-Host "`n[4/4] 完成" -ForegroundColor Green
& $git log --oneline -3
Write-Host "`n远端：https://github.com/wtyjsj/ai-sales-agent/tree/agent-a"
