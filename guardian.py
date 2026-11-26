#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阳光学习能量站 · 常驻守护（由 macOS launchd / 双击 .command 启动，不依赖任何终端窗口 / AI 会话）

职责（每 20 秒巡检一次）：
  1) 本地服务 8900 挂了 → 自动拉起 sync.py
  2) 家里 LAN IP 变了 → 自动重写「扫码进入-家里WiFi二维码.png」（最高优先，永不被公网拖累）
  3) serveo.net 公网隧道断了 → 自动重建（不依赖 Cloudflare，绕开 1015 限流）
  4) 公网域名变了 → 自动重写「扫码进入-公网二维码.png」+ 当前公网链接.txt，
     并写提醒文件 + 弹 macOS 通知，提示把新码重发给不同 WiFi 的人

设计铁律：
  · 家里链路与公网链路分开跑，公网建不起来（网络被运营商重置/限流）时，家里码照样刷新。
  · 默认认 serveousercontent.com 随机域名；注册 Console 并配置固定域名后，
    也认 xxx.serveo.net。域名一变就由 main() 自动重写公网二维码 + 写链接 txt + 弹通知。
  · 只管理自己在 PID 文件里记录的进程，绝不碰其他进程（如 8090 那个 cloudflared）。
"""
import os, sys, re, json, time, signal, subprocess, urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable                       # venv python（含 qrcode / pillow）
CF = "/Users/lingmeng2008/.local/bin/cloudflared"
PORT = 8901
LOG_TUN = "/tmp/pk_tunnel_guardian.log"
SERVEO_URL_F = "/tmp/pk_wan_url.txt"   # serveo 分配的当前公网网址
FIXED_CONF = os.path.join(BASE, "serveo_fixed.conf")
SSH_OPTS = ["ssh", "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
            "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=10"]
LOG_SRV = "/tmp/pk_server_guardian.log"
PID_SRV = "/tmp/pk_server_guardian.pid"
PID_TUN = "/tmp/pk_tunnel_guardian.pid"
STATE_F = "/tmp/pk_guardian_state.json"
RATE_COOL_F = "/tmp/pk_cf_rate_cooldown"   # 存"冷却截止"的 unix 时间戳
RATE_COOL_SEC = 600                           # 命中限流后冷却 10 分钟
LINK_TXT = os.path.join(BASE, "当前公网链接.txt")
QR_WAN = os.path.join(BASE, "扫码进入-公网二维码.png")
QR_LAN = os.path.join(BASE, "扫码进入-家里WiFi二维码.png")
NOTICE = os.path.join(BASE, "⚠️链接已更新_请重发二维码.txt")
LOCAL_VER = "http://127.0.0.1:%d/api/ver" % PORT


def log(msg):
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg
    print(line, flush=True)
    try:
        with open("/tmp/pk_guardian.log", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def http_ok(url, timeout=4):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "sunny-guardian"})
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def read_pid(p):
    try:
        return int(open(p).read().strip())
    except Exception:
        return None


def fixed_config():
    """可选：Serveo Console 注册后写入 serveo_fixed.conf，占用固定子域名。
    未配置或配置不完整时返回空，继续走原来的随机域名逻辑。"""
    try:
        d = json.load(open(FIXED_CONF, encoding="utf-8"))
        host = (d.get("host") or "").strip().lower()
        key = (d.get("key") or "").strip()
        if not host or not key:
            return "", ""
        if not re.fullmatch(r"[a-z0-9-]{3,63}", host):
            return "", ""
        if not os.path.isabs(key):
            key = os.path.join(BASE, key)
        if not os.path.exists(key):
            return "", ""
        return host, key
    except Exception:
        return "", ""


def build_wan_ssh(port=22):
    """按当前配置生成 serveo 隧道命令。
    22 不通时可用 443；Console 注册后可用固定 host + 私钥。"""
    args = list(SSH_OPTS)
    host, key = fixed_config()
    if key:
        args += ["-i", key]
    if port and int(port) != 22:
        args += ["-p", str(port)]
    remote = ("%s:80:127.0.0.1:%d" % (host, PORT)) if host else ("80:127.0.0.1:%d" % PORT)
    args += ["-R", remote, "serveo.net"]
    return args


def alive(pid):
    if not pid:
        return False
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def write_pid(p, pid):
    try:
        open(p, "w").write(str(pid))
    except Exception:
        pass


def safe_kill(pid, keyword):
    """只杀命令行含 keyword 的进程，避免 PID 复用误伤其它程序。"""
    if not alive(pid):
        return
    try:
        cmd = subprocess.check_output(["ps", "-p", str(pid), "-o", "command="],
                                      stderr=subprocess.DEVNULL, timeout=3).decode("utf-8", "ignore")
    except Exception:
        return
    if keyword in cmd:
        try:
            os.kill(pid, signal.SIGTERM)
        except Exception:
            pass


def kill_pidfile(pf, keyword):
    safe_kill(read_pid(pf), keyword)
    try:
        os.remove(pf)
    except Exception:
        pass


def lan_ip():
    for IF in ("en0", "en1", "en2", "en3"):
        try:
            v = subprocess.check_output(["ipconfig", "getifaddr", IF],
                                        stderr=subprocess.DEVNULL, timeout=3).decode().strip()
            if v:
                return v
        except Exception:
            pass
    return ""


def gen_qr(url, out, color, label):
    import qrcode
    from PIL import Image, ImageDraw, ImageFont
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    im = qr.make_image(fill_color=color, back_color="white").convert("RGB")
    w, h = im.size
    font = None
    for fp in ("/System/Library/Fonts/PingFang.ttc",
               "/System/Library/Fonts/STHeiti Light.ttc",
               "/Library/Fonts/Arial Unicode.ttf"):
        try:
            font = ImageFont.truetype(fp, 20)
            break
        except Exception:
            pass
    if font:
        canvas = Image.new("RGB", (w, h + 56), "white")
        canvas.paste(im, (0, 0))
        d = ImageDraw.Draw(canvas)
        bb = d.textbbox((0, 0), label, font=font)
        d.text(((w - (bb[2] - bb[0])) // 2, h + 14), label, fill=color, font=font)
        canvas.save(out)
    else:
        im.save(out)


def notify(title, msg):
    try:
        subprocess.Popen(["osascript", "-e",
                          'display notification "%s" with title "%s"' % (msg, title)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def write_notice(lines):
    try:
        with open(NOTICE, "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " 检测到变化：\n"
                    + "\n".join(lines)
                    + "\n\n请把最新的「扫码进入-公网二维码.png」重新发给不同 WiFi 的人。\n"
                    + "家里同一 WiFi 的设备扫「扫码进入-家里WiFi二维码.png」即可。\n")
    except Exception:
        pass


# ---- Cloudflare 限流冷却（1015 / 429 Too Many Requests）----
def in_rate_cooldown():
    try:
        return time.time() < float(open(RATE_COOL_F).read().strip())
    except Exception:
        return False


def set_rate_cooldown():
    try:
        open(RATE_COOL_F, "w").write(str(time.time() + RATE_COOL_SEC))
    except Exception:
        pass


def tunnel_log_has(s):
    try:
        return s in open(LOG_TUN, encoding="utf-8", errors="ignore").read()
    except Exception:
        return False


def rate_limited():
    return tunnel_log_has("Too Many Requests") or tunnel_log_has("error code: 1015") \
        or tunnel_log_has("429")


def ensure_server():
    if http_ok(LOCAL_VER, 3):
        return True
    kill_pidfile(PID_SRV, "sync.py")
    try:
        f = open(LOG_SRV, "ab")
        p = subprocess.Popen([PY, os.path.join(BASE, "sync.py")], cwd=BASE,
                             env=dict(os.environ, PORT=str(PORT)),
                             stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
        write_pid(PID_SRV, p.pid)
        log("本地服务已拉起 pid=%d" % p.pid)
    except Exception as e:
        log("本地服务启动失败: %r" % e)
        return False
    for _ in range(12):
        if http_ok(LOCAL_VER, 2):
            return True
        time.sleep(1)
    return False


def serveo_url_from_log():
    """从 serveo 隧道日志里抓分配的公网域名。
    serveousercontent.com 才是真正转发工作台的域名，别用文档/后台链接。"""
    try:
        t = open(LOG_TUN, encoding="utf-8", errors="ignore").read()
    except Exception:
        return ""
    hosts = re.findall(r"https://([a-z0-9-]+\.serveousercontent\.com)", t)
    if hosts:
        return "https://" + hosts[-1]
    # Console 固定域名模式：日志里可能出现 https://名字.serveo.net
    fh, _ = fixed_config()
    if fh:
        fixed_host = "%s.serveo.net" % fh
        if re.search(r"https?://%s" % re.escape(fixed_host), t):
            return "https://" + fixed_host
    return ""


def saved_wan_url():
    try:
        return open(SERVEO_URL_F, encoding="utf-8").read().strip()
    except Exception:
        return ""


def wan_entry(u):
    """给公网域名附上『跳过 serveo 免费版浏览器警告页』参数。
    首次访问 302 会 set 一个一年期 cookie(serveo-skip-browser-warning)，
    之后该设备直达工作台，家长扫码一次即进、无需点 Continue、看不到英文警告。
    仅对 serveo 域名加参数；其它通道原样返回。"""
    if u and ("serveousercontent.com" in u or ".serveo.net" in u):
        # 规范化：域名后无路径时补 "/"，避免出现 "...com?param" 这种不规范形式
        if "?" in u:
            return u + "&serveo-skip-browser-warning=true"
        u = u if u.endswith("/") else u + "/"
        return u + "?serveo-skip-browser-warning=true"
    return u


def ensure_tunnel():
    """公网通道：serveo.net 反向隧道（不依赖 Cloudflare，绕开 1015/429 限流）。
    隧道进程活着且当前网址公网可达 → 保持不变（域名不动、二维码不作废）；
    断了 → 自动重建，新网址写回文件，由 main() 按 url 变化自动重写二维码+通知。"""
    u, pid = saved_wan_url(), read_pid(PID_TUN)
    # 判活要稳：一次探测失败多半是网络瞬时抖动，重建会换域名、让已发出的码作废。
    # 只有连续 3 次(每次间隔 2s)都失败，或隧道进程确已死，才判定需要重建。
    if u and alive(pid):
        for probe in range(3):
            if http_ok(u + "/api/ver", 8):
                return u
            if probe < 2:
                time.sleep(2)
        # 进程还活着但连续判活失败：可能是隧道假死，仍重建
    log("公网隧道判活失败（url=%s pid=%s），重建 serveo" % (u or "无", pid))
    kill_pidfile(PID_TUN, "serveo.net")
    # 22 常被家用宽带/热点拦掉；Serveo 官方支持 443，单端口探测已确认本机 443 通。
    # 两条都试，22 不通自动落到 443，不改页面、不改积分。
    for attempt, port in enumerate((22, 443), 1):
        try:
            open(LOG_TUN, "w").close()
        except Exception:
            pass
        try:
            f = open(LOG_TUN, "ab")
            p = subprocess.Popen(build_wan_ssh(port), stdout=f, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
            write_pid(PID_TUN, p.pid)
        except Exception as e:
            log("serveo ssh(端口 %d) 启动失败: %r" % (port, e))
            continue
        u = ""
        for _ in range(20):
            u = serveo_url_from_log()
            if u:
                break
            time.sleep(1)
        if not u:
            kill_pidfile(PID_TUN, "serveo.net")
            continue
        for _ in range(12):
            if http_ok(u + "/api/ver", 8):
                open(SERVEO_URL_F, "w").write(u + "\n")
                log("公网隧道就绪(端口 %d): %s" % (port, u))
                return u
            time.sleep(2)
        log("  第 %d 次隧道(端口 %d)未连通，换下一条" % (attempt, port))
        kill_pidfile(PID_TUN, "serveo.net")
        time.sleep(1)
    log("serveo 本次未建起来，下轮继续尝试；家里码不受影响")
    return ""


def load_state():
    try:
        return json.load(open(STATE_F))
    except Exception:
        return {}


def save_state(d):
    try:
        json.dump(d, open(STATE_F, "w"))
    except Exception:
        pass


def main():
    log("守护启动 python=%s dir=%s" % (PY, BASE))
    while True:
        # ① 家里链路（最高优先）：服务 + 家里 WiFi 码，绝不被公网状况拖累
        try:
            ensure_server()
            ip = lan_ip()
            st = load_state()
            if ip and ip != st.get("ip"):
                url = "http://%s:%d" % (ip, PORT)
                gen_qr(url, QR_LAN, "#1a5fb4", "家里 WiFi 码 · 同一 WiFi 最稳")
                st["ip"] = ip
                save_state(st)
                log("家里码已重写 -> " + url)
        except Exception as e:
            log("家里链路巡检异常: %r" % e)

        # ② 公网链路（单独跑）：建不起来也只是没有公网码，家里照常用
        try:
            u = ensure_tunnel()
            st = load_state()
            if u and u != st.get("url"):
                # 二维码/链接一律用「直达版」：附 serveo 跳过参数，
                # 首次访问 302 设一年期 cookie 后直达工作台，家长看不到英文警告页、无需点按钮。
                entry = wan_entry(u)
                gen_qr(entry, QR_WAN, "#b4321a", "公网码 · 不同 WiFi / 外面的人扫")
                open(LINK_TXT, "w", encoding="utf-8").write(entry + "\n")
                st["url"] = u
                save_state(st)
                log("公网码已重写(直达版) -> " + entry)
                write_notice(["公网域名变为 %s（公网码已自动重写为免警告直达版）" % u])
                notify("阳光学习能量站", "公网链接已更新，请重发二维码给外面的人")
        except Exception as e:
            log("公网链路巡检异常: %r" % e)
        time.sleep(20)


if __name__ == "__main__":
    main()
