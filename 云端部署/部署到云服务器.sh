#!/bin/bash
# 阳光学习能量站 · 云端一键部署
# 适用：腾讯云轻量（Ubuntu 22.04 / OpenCloudOS），任意有 root 的国内 Linux
# 用法：把项目上传到 /opt/sunny-pk 后，在服务器上执行
#       bash /opt/sunny-pk/云端部署/部署到云服务器.sh
set -u

APP=/opt/sunny-pk
echo "☀ 阳光学习能量站 · 云端部署开始"
echo "============================================"

# ── 1) 系统依赖 ──────────────────────────────
if command -v apt-get >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get install -y python3 python3-venv python3-pip ffmpeg curl >/dev/null
elif command -v dnf >/dev/null 2>&1; then
  dnf install -y python3 python3-pip ffmpeg curl >/dev/null
elif command -v yum >/dev/null 2>&1; then
  yum install -y python3 python3-pip ffmpeg curl >/dev/null
else
  echo "⚠️ 未识别包管理器，请自行安装 python3 / python3-venv / ffmpeg"
fi

# ── 2) ASR 语音评分环境（失败也不影响主服务） ──
if [ ! -x "$APP/asr-venv/bin/python" ]; then
  python3 -m venv "$APP/asr-venv" || true
fi
if [ -x "$APP/asr-venv/bin/python" ]; then
  echo "⏳ 安装语音评分依赖（约 1-2 分钟）..."
  "$APP/asr-venv/bin/pip" install -q --upgrade pip || true
  "$APP/asr-venv/bin/pip" install -q faster-whisper "av==13.1.0" \
    || echo "⚠️ ASR 依赖安装失败，将自动降级为家长人工评分"
fi

# ── 3) 开机自启 + 进程守护 ──────────────────
if command -v systemctl >/dev/null 2>&1; then
  cat > /etc/systemd/system/sunny-pk.service <<EOF
[Unit]
Description=Sunny PK Workbench (sync + video + SSE)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=$APP
Environment=PORT=8901
Environment=ASR_PY=$APP/asr-venv/bin/python
ExecStart=/usr/bin/python3 $APP/sync.py 8901
Restart=always
RestartSec=3
StandardOutput=append:$APP/sync.log
StandardError=append:$APP/sync.log

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable sunny-pk
  systemctl restart sunny-pk
  echo "✅ systemd 服务已配置（开机自启、挂了自动拉起）"
else
  echo "⚠️ 无 systemd，请手动常驻：cd $APP && PORT=8901 python3 sync.py 8901"
fi

# ── 4) 自检 ──────────────────────────────────
echo ""
echo "⏳ 等待服务启动..."
for i in $(seq 1 15); do
  CODE=$(curl -s --noproxy '*' -o /dev/null -w "%{http_code}" -m 2 "http://127.0.0.1:8901/api/ver")
  [ "$CODE" = "200" ] && break
  sleep 1
done
echo "============================================"
if [ "$CODE" = "200" ]; then
  echo "✅ 主服务正常"
else
  echo "❌ 主服务未就绪，查看日志：tail -50 $APP/sync.log"
fi
echo "   内网自检：  curl http://127.0.0.1:8901/api/ver"
echo "   外网自检：  http://$(curl -s -m 5 --noproxy '*' ifconfig.me 2>/dev/null):8901"
echo "   视频自检：  curl -I http://127.0.0.1:8901/videos/v117.mp4 | grep -i '206\|Accept-Ranges\|Content-Length'"
echo ""
echo "⚠️ 最后一步：到云控制台【防火墙 / 安全组】放行 TCP 8901，否则外网打不开。"
echo "============================================"
