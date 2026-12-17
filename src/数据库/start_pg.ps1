# 启动本机 PostgreSQL（开发用）
# 二进制在 <仓库>\.pgsql，数据在 <仓库>\.pgdata，端口 127.0.0.1:5432
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$pg = Join-Path $root ".pgsql\bin\pg_ctl.exe"
$data = Join-Path $root ".pgdata"
& $pg -D $data -l (Join-Path $data "server.log") -o "-p 5432 -c listen_addresses=127.0.0.1" start
& (Join-Path $root ".pgsql\bin\pg_isready.exe") -h 127.0.0.1 -p 5432
