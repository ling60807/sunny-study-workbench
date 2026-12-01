#!/bin/bash
# 阳光学习能量站 · 从本机把工作台上传到云服务器
# 用法：双击本文件，按提示输入云服务器 IP / 用户名 / 端口
cd "$(dirname "$0")/.." || exit 1
APP=/opt/sunny-pk

echo "☀ 阳光学习能量站 · 上传到云服务器"
echo "============================================"
read -r -p "云服务器公网 IP： " HOST
read -r -p "SSH 用户名（直接回车=root）： " USER
USER=${USER:-root}
read -r -p "SSH 端口（直接回车=22）： " PORT
PORT=${PORT:-22}

[ -z "$HOST" ] && { echo "❌ 未输入 IP，已退出"; exit 1; }
echo "目标：$USER@$HOST:$PORT -> $APP"
echo ""

echo "⏳ 1/4 建立目录..."
ssh -p "$PORT" "$USER@$HOST" "mkdir -p '$APP'" || exit 1

echo "⏳ 2/4 上传程序文件..."
scp -P "$PORT" index.html sync.py asr_server.py globe.html state.json \
    使用说明.md "$USER@$HOST:$APP/" || exit 1
scp -P "$PORT" -r 云端部署 "$USER@$HOST:$APP/" || exit 1

echo "⏳ 3/4 上传 1.5G 视频（最慢的一步，请勿关窗口）..."
scp -P "$PORT" -r videos "$USER@$HOST:$APP/" || exit 1

echo "⏳ 4/4 上传手写笔迹 / 打卡照片（如有）..."
[ -d ink ] && scp -P "$PORT" -r ink "$USER@$HOST:$APP/" 2>/dev/null
[ -d photos ] && scp -P "$PORT" -r photos "$USER@$HOST:$APP/" 2>/dev/null

echo ""
echo "============================================"
echo "✅ 上传完成。接着在服务器上执行："
echo "   ssh -p $PORT $USER@$HOST"
echo "   bash $APP/云端部署/部署到云服务器.sh"
echo ""
echo "然后回来找我：生成新公网二维码 + 全功能验收。"
echo "============================================"
