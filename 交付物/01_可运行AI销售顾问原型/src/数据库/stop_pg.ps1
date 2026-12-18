# 停止本机 PostgreSQL（开发用）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
& (Join-Path $root ".pgsql\bin\pg_ctl.exe") -D (Join-Path $root ".pgdata") stop -m fast
