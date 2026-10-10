#!/bin/bash
# MediaStack 部署脚本

set -e

echo "========================================="
echo "MediaStack 部署脚本"
echo "========================================="

# 检查是否有正在进行的录制（录制中重启容器会导致文件缺少索引）
echo "[1/6] 检查是否有正在进行的录制..."
if [ -n "$(docker compose ps --status running -q mediastack-server 2>/dev/null)" ]; then
  if ! docker compose exec -T mediastack-server python scripts/active_recordings.py; then
    echo ""
    echo "[中止] 存在正在进行的录制。请先优雅停止录制，再重新部署："
    echo "  docker compose exec -T mediastack-server python scripts/active_recordings.py --stop"
    exit 1
  fi
else
  echo "服务未运行，跳过检查"
fi

# 停止容器
echo "[2/6] 停止现有容器..."
docker compose down

# 拉取最新代码
echo "[3/6] 拉取最新代码..."
git pull

# 编译前端代码
echo "[4/6] 编译前端代码..."
cd frontend && npm run build && cd ..

# 构建镜像
# echo "[5/6] 构建镜像..."
# docker compose build

# 启动容器
echo "[5/6] 启动容器..."
docker compose up -d

# 显示日志
echo "[6/6] 显示日志 (Ctrl+C 退出日志查看，容器继续运行)..."
echo "========================================="
docker compose logs -f
