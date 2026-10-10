@echo off
setlocal
REM MediaStack 部署脚本 (Windows)

echo =========================================
echo MediaStack 部署脚本
echo =========================================

REM 检查是否有正在进行的录制（录制中重启容器会导致文件缺少索引）
echo [1/6] 检查是否有正在进行的录制...
set "SERVER_RUNNING="
for /f "delims=" %%i in ('docker compose ps --status running -q mediastack-server 2^>nul') do set "SERVER_RUNNING=%%i"
if defined SERVER_RUNNING (
  docker compose exec -T mediastack-server python scripts/active_recordings.py
  if errorlevel 1 (
    echo.
    echo [中止] 存在正在进行的录制。请先优雅停止录制，再重新部署：
    echo   docker compose exec -T mediastack-server python scripts/active_recordings.py --stop
    exit /b 1
  )
) else (
  echo 服务未运行，跳过检查
)

REM 停止容器
echo [2/6] 停止现有容器...
docker compose down

REM 拉取最新代码
echo [3/6] 拉取最新代码...
git pull

REM 构建镜像
echo [4/6] 构建镜像...
docker compose build

REM 启动容器
echo [5/6] 启动容器...
docker compose up -d

REM 显示日志
echo [6/6] 显示日志 (Ctrl+C 退出日志查看，容器继续运行)...
echo =========================================
docker compose logs -f
