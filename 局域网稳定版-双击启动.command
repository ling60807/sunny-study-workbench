#!/bin/bash
# ============================================================
# 阳光学习能量站 · 局域网稳定版（一键启动器）
# 双击本文件即可。它做三件事：
#   ① 让 Mac 插电时不睡眠（睡眠=断网=平板连不上，这是卡住的真凶）
#   ② 把开机自启装好并立刻拉起服务（以后开机自动，不用再双击）
#   ③ 显示「家里 WiFi 二维码」+ 局域网地址
# 全程只在本机，不碰公网/隧道，最稳最快。
# ============================================================
cd "$(dirname "$0")" || exit 1

VENV_PY="/Users/lingmeng2008/.workbuddy/binaries/python/envs/default/bin/python"
PORT=8901
HERE="$(pwd)"

echo "☀ 阳光学习能量站 · 局域网稳定版"
echo "============================================"

# ---------- ① 防睡眠：需要一次管理员密码 ----------
echo "【1/3】防止 Mac 睡眠（这是局域网稳定的关键）"
echo "      稍后会弹一次系统密码框，请输入你的开机密码后按回车。"
NEED_SLEEP=$(pmset -g custom 2>/dev/null | awk '/sleep/{print $2}' | sort -u | tr '\n' ' ')
if echo "$NEED_SLEEP" | grep -qv '^0$'; then
  sudo pmset -a sleep 0 disksleep 0
  sudo pmset -b sleep 0 disksleep 0
  sudo pmset -c sleep 0 disksleep 0
  echo "      已设置：插电/用电池都不睡眠。"
else
  echo "      已是「不睡眠」，跳过。"
fi

# ---------- ② 装开机自启 + 立刻拉起 ----------
echo ""
echo "【2/3】安装开机自启并启动服务"
for lbl in com.sunny.energy.guardian com.sunny.asr; do
  if [ -f "$HOME/Library/LaunchAgents/$lbl.plist" ]; then
    # 先尝试新方式，失败退回老方式（不同 macOS 版本兼容）
    launchctl bootout gui/$(id -u) "$HOME/Library/LaunchAgents/$lbl.plist" 2>/dev/null
    launchctl bootstrap gui/$(id -u) "$HOME/Library/LaunchAgents/$lbl.plist" 2>/dev/null \
      || launchctl load -w "$HOME/Library/LaunchAgents/$lbl.plist" 2>/dev/null
  fi
done

# 兜底：若 launchd 仍没起来，直接后台拉起 guardian（它会自动带起 sync/asr）
if ! curl -s --noproxy '*' -o /dev/null -w "%{http_code}" -m 2 "http://127.0.0.1:$PORT/api/ver" | grep -q 200; then
  echo "      launchd 未生效，改用直接守护进程兜底…"
  nohup "$VENV_PY" "$HERE/guardian.py" >>/tmp/pk_guardian_boot.log 2>&1 &
  echo "      守护进程已启动（PID $!）"
fi

# 等服务起来
for i in $(seq 1 15); do
  CODE=$(curl -s --noproxy '*' -o /dev/null -w "%{http_code}" -m 2 "http://127.0.0.1:$PORT/api/ver")
  [ "$CODE" = "200" ] && break
  sleep 1
done

# ---------- ③ 刷新二维码 + 显示 ----------
echo ""
echo "【3/3】刷新并显示家里 WiFi 二维码"
"$VENV_PY" - "$HERE" <<'PY'
import sys, os, qrcode
base = sys.argv[1]
import subprocess
ip = None
for nic in ("en0", "en1"):
    try:
        out = subprocess.check_output(["ipconfig", "getifaddr", nic], stderr=subprocess.DEVNULL).decode().strip()
        if out:
            ip = out; break
    except Exception:
        pass
if not ip:
    print("⚠️ 没拿到局域网 IP，请确认已连 WiFi"); sys.exit()
url = "http://%s:%d" % (ip, 8901)
img = qrcode.make(url)
path = os.path.join(base, "扫码进入-家里WiFi二维码.png")
img.save(path)
open(os.path.join(base, "当前局域网地址.txt"), "w", encoding="utf-8").write(
    "局域网打卡地址（同一 WiFi 下用）：\n%s\n\nMac 开机、不睡眠即可，一直可用。\n" % url)
print("      局域网地址：%s" % url)
PY

echo ""
echo "============================================"
echo "✅ 完成！以后这台 Mac 开机就会自动跑，不用再双击。"
echo ""
echo "📌 孩子在同一 WiFi 下，扫「扫码进入-家里WiFi二维码.png」即可打卡。"
echo "   （二维码已自动更新，别再用旧的那张）"
echo ""
echo "⚠️ 唯一要求：Mac 保持开机、别合盖睡眠。插着电最好。"
echo "============================================"
[ -f 扫码进入-家里WiFi二维码.png ] && open 扫码进入-家里WiFi二维码.png
