#!/bin/bash
# 阳光学习能量站 · 五人PK版 · 一键启动（守护版）
# 双击一次即可：启动 guardian.py 常驻守护，之后不依赖任何终端窗口 / AI 对话。
# 守护会：① 服务挂了自动拉起 ② 家里 IP 变了自动重写「家里 WiFi 码」
#        ③ 公网隧道断了自动重建 ④ 公网域名变了自动重写「公网码」+ 弹通知提醒重发
cd "$(dirname "$0")" || exit 1

VENV_PY="/Users/lingmeng2008/.workbuddy/binaries/python/envs/default/bin/python"
GUARD="$(pwd)/guardian.py"
PORT=8901

echo "☀ 阳光学习能量站 · 五人PK版 · 守护启动器"
echo "============================================"

# 二维码依赖自检
if ! "$VENV_PY" -c "import qrcode, PIL" 2>/dev/null; then
  echo "⏳ 正在补装二维码依赖..."
  "${VENV_PY%/python}/pip" install -q qrcode pillow
fi

# 1) 启动常驻守护（已在跑就不重复）
if pgrep -f "[g]uardian.py" | while read p; do tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null; done | grep -q "$(pwd)/guardian.py" 2>/dev/null; then
  echo "✅ 本工作台守护已在运行"
else
  if [ -f /tmp/pk_guardian.pid ] && kill -0 "$(cat /tmp/pk_guardian.pid)" 2>/dev/null; then
    echo "✅ 守护已在运行（PID $(cat /tmp/pk_guardian.pid)）"
  else
    "$VENV_PY" - "$VENV_PY" "$GUARD" <<'PY'
import subprocess, sys
py, guard = sys.argv[1], sys.argv[2]
with open("/tmp/pk_guardian_boot.log", "ab") as log:
    p = subprocess.Popen([py, guard], stdin=subprocess.DEVNULL, stdout=log,
                         stderr=subprocess.STDOUT, start_new_session=True, close_fds=True)
    open("/tmp/pk_guardian.pid", "w").write(str(p.pid) + "\n")
PY
    echo "✅ 守护已启动（脱离本窗口；Mac 别关机 / 别长期睡眠）"
  fi
fi

# 2) 保证本地服务起来（最多 15 秒）
echo "⏳ 正在连通本地服务..."
for i in $(seq 1 15); do
  CODE=$(curl -s --noproxy '*' -o /dev/null -w "%{http_code}" -m 2 "http://127.0.0.1:$PORT/api/ver")
  [ "$CODE" = "200" ] && break
  sleep 1
done
IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)

echo "============================================"
echo "🏠 【现在就能用·最稳】家里同一 WiFi 的设备："
echo "   扫 → 扫码进入-家里WiFi二维码.png"
[ -n "$IP" ] && echo "   或直接输：http://$IP:$PORT"
echo "   （不走外网、不依赖平台，Mac 开着就一直能用；IP 变了守护会自动重写）"
echo "============================================"
[ -f 扫码进入-家里WiFi二维码.png ] && open 扫码进入-家里WiFi二维码.png

# 3) 公网通道（最多约 40 秒），成功再给出公网码
echo ""
echo "📶 正在尝试建立【给不同 WiFi / 流量 / 热点】用的公网通道（最多约 40 秒）..."
URL=""
for i in $(seq 1 20); do
  U=$(grep -oE 'https://[a-zA-Z0-9.-]+\.(trycloudflare\.com|serveousercontent\.com|serveo\.net)' 当前公网链接.txt 2>/dev/null | head -1)
  if [ -n "$U" ]; then
    BODY=$(mktemp)
    CODE=$(curl -sL --noproxy '*' -o "$BODY" -w "%{http_code}" -m 8 "$U/api/ver?serveo-skip-browser-warning=true")
    if [ "$CODE" = "200" ] && grep -q '"ver"' "$BODY" 2>/dev/null; then URL="$U"; fi
    rm -f "$BODY"
    [ -n "$URL" ] && break
  fi
  sleep 2
done
if [ -n "$URL" ]; then
  echo "✅ 公网可用：$URL"
  echo "   请把「扫码进入-公网二维码.png」发给不同 WiFi / 用流量热点的人"
  [ -f 扫码进入-公网二维码.png ] && open 扫码进入-公网二维码.png
else
  echo "⚠️ 公网通道本次没建起来（当前网络对免费隧道的限制/重置）。"
  echo "   → 家里同一 WiFi 用上面的【家里码】完全不受影响。"
  echo "   → 守护会每 20 秒自动重试；也可换个网络（如手机热点）再双击本文件一次。"
fi

echo ""
echo "📌 记住两件事就够了："
echo "   1) 家里人 / 孩子平板：扫【家里 WiFi 码】，最快最稳。"
echo "   2) 别人不同 WiFi / 流量 / 热点：等守护建好公网后，把【公网码】发给对方。"
echo "============================================"
