#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阳光学习能量站 · 多设备同步后端
- 提供单页 index.html
- /api/state  (GET)  返回共享进度 state.json
- /api/state  (POST) 写入共享进度（三娃共用，同网址即同步）
启动：python3 sync.py  [端口默认 8900]
"""
import json
import os
import re
import sys
import time
import threading
import queue
import shutil
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")
ERROR_LOG = os.path.join(HERE, "errorlog.jsonl")
VIDEOS_DIR = os.path.join(HERE, "videos")
INK_DIR = os.path.join(HERE, "ink")            # 科学原题手写笔迹（运行时生成，不进部署包）
INK_NAME_RE = r"^ink_[a-z0-9_]+\.jpg$"        # ink_<娃>_<页>_<YYYYMMDD>_<第几次>.jpg
PHOTO_DIR = os.path.join(HERE, "photos")             # 数学练习拍照打卡（每天一张）
PHOTO_NAME_RE = r"^ph_(you|tu)_\d{8}_\d{6}\.jpg$"  # ph_<娃>_<YYYYMMDD>_<HHMMSS>.jpg
UPLOAD_TOKEN = "sunny-vup-2026"     # /api/vup 上传口令（家庭私用，文件名限 vNN.mp4）
VIDEO_CTYPE = ".mp4:video/mp4,.webm:video/webm,.mov:video/quicktime,.jpg:image/jpeg"
PORT = int(os.environ.get("PORT") or (sys.argv[1] if len(sys.argv) > 1 else 8900))

# SSE 推送：所有在线设备各持有一个队列，状态变更时统一广播
CLIENTS = []
CLIENTS_LOCK = threading.Lock()
# 共享状态的「读 → 合并 → 写」必须串行：ThreadingHTTPServer 是多线程的，
# 两个并发 POST 若都读到同一份旧 state，后写的会把先写的新积分覆盖掉。
STATE_LOCK = threading.Lock()


def broadcast(state):
    with CLIENTS_LOCK:
        dead = []
        for q in CLIENTS:
            try:
                q.put_nowait(state)
            except Exception:
                dead.append(q)
        for q in dead:
            try:
                CLIENTS.remove(q)
            except Exception:
                pass

SEED = {
    "kids": [
        {"id": "piao", "name": "票票", "av": "🦁", "sun": 15, "last": "", "hardLast": "", "hardStreak": 0, "done": {}},
        {"id": "you",  "name": "柚子", "av": "🦉", "sun": 15, "last": "", "hardLast": "", "hardStreak": 0, "done": {}},
        {"id": "tu",   "name": "兔小姐", "av": "🐰", "sun": 15, "last": "", "hardLast": "", "hardStreak": 0, "done": {}},
        {"id": "hu",   "name": "糖糖", "av": "🦊", "sun": 15, "last": "", "hardLast": "", "hardStreak": 0, "done": {}},
        {"id": "lu",   "name": "小鹿", "av": "🦌", "sun": 15, "last": "", "hardLast": "", "hardStreak": 0, "done": {}},
    ],
    "redeemed": {"piao": [], "you": [], "tu": [], "hu": [], "lu": []},
    "wrong": {"piao": [], "you": [], "tu": [], "hu": [], "lu": []},
}
# 云端沙箱文件系统可能只读：内存态作为兜底，确保服务仍能跑
_DISK_OK = True
_MEM = {"state": None}


def load_state():
    global _DISK_OK
    if _MEM["state"] is not None:
        return _MEM["state"]
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                _MEM["state"] = json.load(f)
                return _MEM["state"]
        except Exception as e:
            _DISK_OK = False
            print("WARN load_state failed, use memory:", e)
    _MEM["state"] = json.loads(json.dumps(SEED))
    return _MEM["state"]


# 服务端当前 index.html 的版本号（供客户端自检：平板常因缓存停在旧版）
_VER_CACHE = {"mtime": 0, "ver": ""}


def app_ver():
    fp = os.path.join(HERE, "index.html")
    try:
        mt = os.path.getmtime(fp)
        if mt != _VER_CACHE["mtime"]:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                head = f.read(300000)
            m = re.search(r"APP_VER\s*=\s*['\"]([^'\"]+)['\"]", head)
            _VER_CACHE["mtime"] = mt
            _VER_CACHE["ver"] = m.group(1) if m else ""
    except Exception:
        pass
    return _VER_CACHE["ver"]


def save_state(data):
    global _DISK_OK
    _MEM["state"] = data
    if not _DISK_OK:
        return
    try:
        tmp = STATE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STATE_FILE)
    except Exception as e:
        _DISK_OK = False
        print("WARN save_state read-only fs, memory only:", e)



def _num(v):
    """只接受真正的数字（bool 是 int 子类，要排除）"""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def merge_states(old, new):
    """服务端「合并」推送：任何设备的 POST 都只能让共享进度「增多」，绝不被抹掉。
    背景：2026-10-21 一台离线平板启动时没拉到服务端状态，却把本地基线数据整份 POST 上来，
    覆盖掉三个孩子的全部进度。此后服务端一律合并：数值取大、完成记录并集、名单补新娃。"""
    if not isinstance(old, dict) or not old.get("kids"):
        return new
    if not isinstance(new, dict) or not new.get("kids"):
        return old
    out = json.loads(json.dumps(old))
    nb = {}
    for k in (new.get("kids") or []):
        if isinstance(k, dict) and k.get("id"):
            nb[k["id"]] = k
    have = set()
    for ok in out.get("kids", []):
        if not isinstance(ok, dict):
            continue
        have.add(ok.get("id"))
        nk = nb.get(ok.get("id"))
        if not nk:
            continue
        for f in ("sun", "highSun", "streak", "hardStreak"):
            a, b = _num(ok.get(f)), _num(nk.get(f))
            if b is not None and (a is None or b > a):
                ok[f] = b
        for f in ("last", "hardLast"):
            a, b = ok.get(f) or "", nk.get(f) or ""
            if isinstance(b, str) and b > a:
                ok[f] = b
        for f in ("name", "av"):                      # 家长改过昵称/头像：以最新推送为准
            v = nk.get(f)
            if isinstance(v, str) and v:
                ok[f] = v
        od = ok.get("done")
        if not isinstance(od, dict):
            od = {}
            ok["done"] = od
        for key, val in (nk.get("done") or {}).items():
            if not val:
                continue
            cur = od.get(key)
            if not cur:
                od[key] = val
            else:
                ca, cb = _num(cur), _num(val)         # 数值（实际发放额）取大；true 保持完成
                if ca is not None and cb is not None and cb > ca:
                    od[key] = val
        for f in ("days", "hardDays"):
            ov = ok.get(f)
            if not isinstance(ov, list):
                ov = []
                ok[f] = ov
            for d in (nk.get(f) or []):
                if d not in ov:
                    ov.append(d)
        oq = ok.get("qok")
        if not isinstance(oq, dict):
            oq = {}
            ok["qok"] = oq
        for qid, rec in (nk.get("qok") or {}).items():
            if not isinstance(rec, dict):
                continue
            cur = oq.get(qid)
            if not isinstance(cur, dict):
                cur = {}
                oq[qid] = cur
            for i, v in rec.items():
                if v:
                    cur[i] = True
        oqs = ok.get("qsc")
        if not isinstance(oqs, dict):
            oqs = {}
            ok["qsc"] = oqs
        for qid, v in (nk.get("qsc") or {}).items():
            b = _num(v)
            a = _num(oqs.get(qid))
            if b is not None and (a is None or b > a):
                oqs[qid] = b
    # 新娃（如后来加入的糖糖）：补进名单，不能被丢
    for k in (new.get("kids") or []):
        if isinstance(k, dict) and k.get("id") and k["id"] not in have:
            out["kids"].append(json.loads(json.dumps(k)))
            have.add(k["id"])
    # 顶层字段：并集（记录只增不减）
    # 微课观看进度 vprog：逐娃逐讲秒数取大（只能变多，绝不被旧数据抹掉）
    ov = out.get("vprog")
    if not isinstance(ov, dict):
        ov = {}
        out["vprog"] = ov
    for kid_id, prog in (new.get("vprog") or {}).items():
        if not isinstance(prog, dict):
            continue
        cur_kid = ov.get(kid_id)
        if not isinstance(cur_kid, dict):
            cur_kid = {}
            ov[kid_id] = cur_kid
        for vid, rec in prog.items():
            if not isinstance(rec, dict):
                continue
            cur = cur_kid.get(vid)
            if not isinstance(cur, dict):
                cur = {"s": 0, "d": 0}
                cur_kid[vid] = cur
            for fld in ("s", "d"):
                b = _num(rec.get(fld))
                a = _num(cur.get(fld))
                if b is not None and (a is None or b > a):
                    cur[fld] = b
    # 2026-11-08 双段制：当天动脑台账 / 打卡分段发放 / 连续打卡成就
    # 三条都走「只增不减」：数值取大、布尔并集，避免旧设备把新记录覆盖掉
    oq = out.get("qday")
    if not isinstance(oq, dict):
        oq = {}
        out["qday"] = oq
    for key, rec in (new.get("qday") or {}).items():
        if not isinstance(rec, dict):
            continue
        cur = oq.get(key)
        if not isinstance(cur, dict):
            cur = {}
            oq[key] = cur
        for f in ("ch", "en", "ma", "sc"):
            b, a = _num(rec.get(f)), _num(cur.get(f))
            if b is not None and (a is None or b > a):
                cur[f] = b
    op = out.get("ciPay")
    if not isinstance(op, dict):
        op = {}
        out["ciPay"] = op
    for key, rec in (new.get("ciPay") or {}).items():
        if not isinstance(rec, dict):
            continue
        cur = op.get(key)
        if not isinstance(cur, dict):
            cur = {}
            op[key] = cur
        for f in ("b", "q"):
            b, a = _num(rec.get(f)), _num(cur.get(f))
            if b is not None and (a is None or b > a):
                cur[f] = b
    oa = out.get("ciAch")
    if not isinstance(oa, dict):
        oa = {}
        out["ciAch"] = oa
    for key, v in (new.get("ciAch") or {}).items():
        if v and not oa.get(key):
            oa[key] = True
    for f in ("wdone", "streakClaim", "pending", "pend", "pendw", "tmrBonus"):
        ov = out.get(f)
        if not isinstance(ov, dict):
            ov = {}
            out[f] = ov
        for k2, v in (new.get(f) or {}).items():
            if v and not ov.get(k2):
                ov[k2] = v
    if isinstance(new.get("streakAmt"), dict):
        ov = out.get("streakAmt")
        if not isinstance(ov, dict):
            ov = {}
            out["streakAmt"] = ov
        for k2, v in new["streakAmt"].items():
            ov[k2] = v
    if isinstance(new.get("fullLog"), dict):
        ov = out.get("fullLog")
        if not isinstance(ov, dict):
            ov = {}
            out["fullLog"] = ov
        for aid, arr in new["fullLog"].items():
            cur = ov.get(aid)
            if not isinstance(cur, list):
                cur = []
                ov[aid] = cur
            for d in (arr if isinstance(arr, list) else []):
                if d not in cur:
                    cur.append(d)
    for f in ("wrong", "redeemed"):                   # 错题/兑换记录：取条数更多的（保数据优先）
        ov = out.get(f)
        if not isinstance(ov, dict):
            ov = {}
            out[f] = ov
        for kid_id, arr in (new.get(f) or {}).items():
            if not isinstance(arr, list):
                continue
            cur = ov.get(kid_id)
            if not isinstance(cur, list) or len(arr) > len(cur):
                ov[kid_id] = arr
    # 科学原题5题答题状态 sbq：逐任务逐题「只增多」，笔迹取有值/较新的一份
    if isinstance(new.get("sbq"), dict):
        osb = out.get("sbq")
        if not isinstance(osb, dict):
            osb = {}
            out["sbq"] = osb
        for key, rec in new["sbq"].items():
            if not isinstance(rec, dict):
                continue
            cur = osb.get(key)
            if not isinstance(cur, dict):
                cur = {}
                osb[key] = cur
            for f in ("n", "ok", "wrong"):
                a = cur.get(f) if isinstance(cur.get(f), dict) else {}
                b = rec.get(f) if isinstance(rec.get(f), dict) else {}
                for i, v in b.items():
                    if f == "n":
                        bv, av = _num(v), _num(a.get(i))
                        if bv is not None and (av is None or bv > av):
                            a[i] = bv
                    elif v and not a.get(i):
                        a[i] = True
                cur[f] = a
            si = rec.get("ink") if isinstance(rec.get("ink"), dict) else {}
            di = cur.get("ink") if isinstance(cur.get("ink"), dict) else {}
            if si.get("file") and (not di.get("file") or (si.get("at") or "") > (di.get("at") or "")):
                di["file"] = si["file"]
                di["at"] = si.get("at") or ""
            bt, at = _num(si.get("try")), _num(di.get("try"))
            if bt is not None and (at is None or bt > at):
                di["try"] = bt
            cur["ink"] = di
    # 15 分钟限时打卡：起算按 gen 代次取新（家长重置可覆盖），同代次取更早的 at
    if isinstance(new.get("tmr"), dict):
        otm = out.get("tmr")
        if not isinstance(otm, dict):
            otm = {}
            out["tmr"] = otm
        for key, rec in new["tmr"].items():
            if not isinstance(rec, dict):
                continue
            cur = otm.get(key)
            if not isinstance(cur, dict):
                otm[key] = dict(rec)
                continue
            cg, ng = _num(cur.get("gen")) or 0, _num(rec.get("gen")) or 0
            if ng > cg:
                otm[key] = dict(rec)
                continue
            if ng == cg:
                ca, na = _num(cur.get("at")), _num(rec.get("at"))
                if na is not None and (ca is None or na < ca):
                    cur["at"] = na
    # 打卡结果：一条只记一次，先到的为准（打卡只会在一台设备发生）
    if isinstance(new.get("tmrDone"), dict):
        otd = out.get("tmrDone")
        if not isinstance(otd, dict):
            otd = {}
            out["tmrDone"] = otd
        for key, rec in new["tmrDone"].items():
            if key not in otd and isinstance(rec, dict):
                otd[key] = rec
    # 每日数学视频任务 mvq：起算时刻取早（防刷新续命）、观看进度取大、
    # 完成/超时布尔并集、gen 代次取新（家长重置时旧设备旧记录不复活）
    if isinstance(new.get("mvq"), dict):
        om = out.get("mvq")
        if not isinstance(om, dict):
            om = {}
            out["mvq"] = om
        for key, rec in new["mvq"].items():
            if not isinstance(rec, dict):
                continue
            cur = om.get(key)
            if not isinstance(cur, dict):
                om[key] = dict(rec)
                continue
            cg, ng = _num(cur.get("gen")) or 0, _num(rec.get("gen")) or 0
            if ng > cg:
                om[key] = dict(rec)
                continue
            if ng < cg:
                continue
            ca, na = _num(cur.get("at")), _num(rec.get("at"))
            if na is not None and (ca is None or na < ca):
                cur["at"] = na
            ct, nt = _num(cur.get("t")) or 0, _num(rec.get("t")) or 0
            if nt > ct:
                cur["t"] = nt
            for f in ("ok", "exp"):
                if rec.get(f) and not cur.get(f):
                    cur[f] = True
            ce, ne = _num(cur.get("end")), _num(rec.get("end"))
            if ne is not None and (ce is None or ne < ce):
                cur["end"] = ne
            if not cur.get("vid") and rec.get("vid"):
                cur["vid"] = rec["vid"]
                cur["n"] = rec.get("n")
                cur["book"] = rec.get("book")
        # 每日语文视频任务 lvq：起算时刻取早（防刷新续命）、观看进度取大、
    # 完成/超时布尔并集、gen 代次取新（家长重置时旧设备旧记录不复活）
    if isinstance(new.get("lvq"), dict):
        om = out.get("lvq")
        if not isinstance(om, dict):
            om = {}
            out["lvq"] = om
        for key, rec in new["lvq"].items():
            if not isinstance(rec, dict):
                continue
            cur = om.get(key)
            if not isinstance(cur, dict):
                om[key] = dict(rec)
                continue
            cg, ng = _num(cur.get("gen")) or 0, _num(rec.get("gen")) or 0
            if ng > cg:
                om[key] = dict(rec)
                continue
            if ng < cg:
                continue
            ca, na = _num(cur.get("at")), _num(rec.get("at"))
            if na is not None and (ca is None or na < ca):
                cur["at"] = na
            ct, nt = _num(cur.get("t")) or 0, _num(rec.get("t")) or 0
            if nt > ct:
                cur["t"] = nt
            for f in ("ok", "exp"):
                if rec.get(f) and not cur.get(f):
                    cur[f] = True
            ce, ne = _num(cur.get("end")), _num(rec.get("end"))
            if ne is not None and (ce is None or ne < ce):
                cur["end"] = ne
            if not cur.get("vid") and rec.get("vid"):
                cur["vid"] = rec["vid"]
                cur["n"] = rec.get("n")
                cur["book"] = rec.get("book")
    # 数学练习拍照打卡 photo：每天一次 +5、连续天数取大、里程碑并集
    if isinstance(new.get("photo"), dict):
        op = out.get("photo")
        if not isinstance(op, dict):
            op = {}
            out["photo"] = op
        for key, rec in new["photo"].items():
            if not isinstance(rec, dict):
                continue
            cur = op.get(key)
            if not isinstance(cur, dict):
                op[key] = dict(rec)
                continue
            for f in ("n", "days", "streak"):
                b, a = _num(rec.get(f)), _num(cur.get(f))
                if b is not None and (a is None or b > a):
                    cur[f] = b
            for f in ("ok", "m100"):
                if rec.get(f) and not cur.get(f):
                    cur[f] = True
            if rec.get("file") and not cur.get("file"):
                cur["file"] = rec["file"]
    # 七年级视频观看记录 vwatch（z4）：记录并集，看完优先，
    # end/t 取大、at 取早、n 补空；不触碰任何积分字段。
    if isinstance(new.get("vwatch"), dict):
        ov = out.get("vwatch")
        if not isinstance(ov, dict):
            ov = {}
            out["vwatch"] = ov
        for key, rec in new["vwatch"].items():
            if not isinstance(rec, dict):
                continue
            cur = ov.get(key)
            if not isinstance(cur, dict):
                ov[key] = dict(rec)
                continue
            if rec.get("ok") and not cur.get("ok"):
                cur["ok"] = True
            if not cur.get("n") and rec.get("n"):
                cur["n"] = rec["n"]
            for f in ("end", "t"):
                b, a = _num(rec.get(f)), _num(cur.get(f))
                if b is not None and (a is None or b > a):
                    cur[f] = b
            b, a = _num(rec.get("at")), _num(cur.get("at"))
            if b is not None and (a is None or b < a):
                cur["at"] = b

    # 百日练习项目分 p100（v-pk11）：逐娃按审核日期并集、当日发放分取大（记录只增不减）
    if isinstance(new.get("p100"), dict):
        ov = out.get("p100")
        if not isinstance(ov, dict):
            ov = {}
            out["p100"] = ov
        for kid_id, rec in new["p100"].items():
            if not isinstance(rec, dict) or not isinstance(rec.get("days"), dict):
                continue
            cur = ov.get(kid_id)
            if not isinstance(cur, dict):
                cur = {}
                ov[kid_id] = cur
            cd = cur.get("days")
            if not isinstance(cd, dict):
                cd = {}
                cur["days"] = cd
            for dt, val in rec["days"].items():
                b, a = _num(val), _num(cd.get(dt))
                if b is not None and (a is None or b > a):
                    cd[dt] = val

    logs, seen = [], set()                            # 操作流水：并集去重，保留最近 500 条
    for entry in (out.get("log") or []) + (new.get("log") or []):
        try:
            key = json.dumps(entry, sort_keys=True, ensure_ascii=False)
        except Exception:
            continue
        if key in seen:
            continue
        seen.add(key)
        logs.append(entry)
    out["log"] = logs[-500:]
    if isinstance(new.get("theme"), str):
        out["theme"] = new["theme"]
    if new.get("pfix"):
        out["pfix"] = new["pfix"]
    return out


class H(BaseHTTPRequestHandler):
    # HTTP/1.1：Serveo 对外协商 HTTP/2，微信端靠它桥接；后端若停留 HTTP/1.0
    # 会在点击触发多次请求时报 ERR_HTTP2_PROTOCOL_ERROR。1.1 保持长连接更稳。
    protocol_version = "HTTP/1.1"

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        # gzip：只对可压的文本/JSON 且 >1KB 生效，按客户端能力协商。
        # 首页 488KB->170KB、/api/state 205KB->几十KB，移动网络经公网隧道能明显提速。
        compressible = ctype.startswith("text/html") or "json" in ctype             or ctype.startswith("application/javascript") or ctype.startswith("text/css")
        enc = (self.headers.get("Accept-Encoding", "") or "").lower()
        use_gzip = compressible and "gzip" in enc and len(body) > 1024
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if use_gzip:
            body = gzip.compress(body, 6)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if getattr(self, "command", "GET") == "HEAD":
            return
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_OPTIONS(self):
        self._send(204, b"")

    def do_HEAD(self):
        if self.path.startswith("/videos/"):
            self.do_video(self.path, head_only=True)
            return
        if self.path.startswith("/qimg/"):
            self.do_qimg(self.path, head_only=True)
            return
        if self.path.startswith("/ink/"):
            self.do_ink_file(self.path, head_only=True)
            return
        if self.path.startswith("/photos/"):
            self.do_photo_file(self.path, head_only=True)
            return
        self.do_GET()

    def do_GET(self):
        if self.path.startswith("/api/asrhealth"):
            # 前端探测「系统自动评分」是否可用（ASR 服务 8902 是否在线）
            try:
                import http.client
                conn = http.client.HTTPConnection("127.0.0.1", 8902, timeout=5)
                conn.request("GET", "/api/health")
                resp = conn.getresponse()
                body = resp.read()
                conn.close()
                self.send_response(resp.status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self._send(503, {"ok": False, "err": str(e)})
            return
        if self.path.startswith("/api/ver"):
            self._send(200, {"ver": app_ver(), "ts": int(time.time())})
            return
        if self.path.startswith("/api/log"):
            try:
                lines = []
                if os.path.exists(ERROR_LOG):
                    with open(ERROR_LOG, "r", encoding="utf-8") as f:
                        lines = f.read().splitlines()
                # 只返回最近 50 条，避免过大
                tail = lines[-50:]
                self._send(200, {"log": tail})
            except Exception as e:
                self._send(500, {"ok": False, "err": str(e)})
            return
        if self.path.startswith("/api/state"):
            self._send(200, load_state())
            return
        if self.path.startswith("/api/stream"):
            self.do_stream()
            return
        if self.path.startswith("/videos/"):
            self.do_video(self.path)
            return
        if self.path.startswith("/qimg/"):
            self.do_qimg(self.path)
            return
        if self.path.startswith("/ink/"):
            self.do_ink_file(self.path)
            return
        if self.path.startswith("/photos/"):
            self.do_photo_file(self.path)
            return
        # 2026-11-26-pk4：交互式地球仪（所有人开放的独立演示页），静态直出，不走 SPA 回退
        if self.path.split("?")[0] == "/globe.html":
            try:
                fp = os.path.join(HERE, "globe.html")
                with open(fp, "rb") as f:
                    self._send(200, f.read(), "text/html; charset=utf-8")
            except OSError:
                self._send(404, "globe.html not found")
            return
        # 单页应用：其它路径一律返回 index.html
        fp = os.path.join(HERE, "index.html")
        if os.path.exists(fp):
            with open(fp, "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        else:
            self._send(404, "index.html not found")

    def do_POST(self):
        if self.path.startswith("/api/score"):
            # 英语晨读系统自动评分：反向代理到本地 ASR 服务(8902，faster-whisper)。
            # 前端用相对路径 /api/score，随 serveo 隧道一起出公网，安卓平板也能评。
            try:
                import http.client
                n = int(self.headers.get("Content-Length", 0) or 0)
                raw = self.rfile.read(n) if n else b"{}"
                conn = http.client.HTTPConnection("127.0.0.1", 8902, timeout=120)
                conn.request("POST", "/api/score", body=raw,
                             headers={"Content-Type": "application/json"})
                resp = conn.getresponse()
                body = resp.read()
                conn.close()
                self.send_response(resp.status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self._send(503, {"ok": False, "err": "ASR 评分服务未就绪: " + str(e)})
            return
        if self.path.startswith("/api/log"):
            try:
                n = int(self.headers.get("Content-Length", 0) or 0)
                raw = self.rfile.read(n) if n else b"{}"
                rec = json.loads(raw.decode("utf-8")) if raw else {}
                rec["_ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
                with open(ERROR_LOG, "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                self._send(200, {"ok": True})
            except Exception as e:
                self._send(500, {"ok": False, "err": str(e)})
            return
        if self.path.startswith("/api/state"):
            try:
                n = int(self.headers.get("Content-Length", 0) or 0)
                raw = self.rfile.read(n) if n else b"{}"
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict) or "kids" not in data:
                    self._send(400, {"ok": False, "err": "bad payload"})
                    return
                # 合并而非整份覆盖：任何设备（含离线平板/新设备）的推送都只能「增多」，
                # 绝不被本地基线数据抹掉其它孩子的进度（2026-10-21 故障复盘）
                # 原子化：并发 POST 串行处理，杜绝「后写的旧值覆盖先写的新值」丢分
                with STATE_LOCK:
                    merged = merge_states(load_state(), data)
                    save_state(merged)
                broadcast(merged)         # 状态变更 → 立即推送给所有在线设备
                self._send(200, {"ok": True})
            except Exception as e:
                self._send(500, {"ok": False, "err": str(e)})
            return
        if self.path.startswith("/api/photo"):
            # 数学练习拍照打卡：孩子每天上传一张练习照片，state 里只存文件名与天数。
            try:
                if self.headers.get("X-Token", "") != UPLOAD_TOKEN:
                    self._send(403, {"ok": False, "err": "bad token"})
                    return
                name = os.path.basename(self.headers.get("X-Name", "") or "")
                if not re.match(PHOTO_NAME_RE, name):
                    self._send(400, {"ok": False, "err": "bad name"})
                    return
                n = int(self.headers.get("Content-Length", 0) or 0)
                if n <= 0 or n > 3 * 1024 * 1024:
                    self._send(400, {"ok": False, "err": "bad size"})
                    return
                os.makedirs(PHOTO_DIR, exist_ok=True)
                tmp = os.path.join(PHOTO_DIR, name + ".part")
                remaining = n
                with open(tmp, "wb") as f:
                    while remaining > 0:
                        chunk = self.rfile.read(min(1 << 16, remaining))
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                if remaining > 0 or os.path.getsize(tmp) != n:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    self._send(400, {"ok": False, "err": "incomplete"})
                    return
                os.replace(tmp, os.path.join(PHOTO_DIR, name))
                self._send(200, {"ok": True, "name": name, "size": n})
            except Exception as e:
                self._send(500, {"ok": False, "err": str(e)})
            return
        if self.path.startswith("/api/ink"):
            # 科学原题手写笔迹上传：5 个手写格合成的一张 JPEG，state 里只存文件名。
            try:
                if self.headers.get("X-Token", "") != UPLOAD_TOKEN:
                    self._send(403, {"ok": False, "err": "bad token"})
                    return
                name = os.path.basename(self.headers.get("X-Name", "") or "")
                if not re.match(INK_NAME_RE, name):
                    self._send(400, {"ok": False, "err": "bad name"})
                    return
                n = int(self.headers.get("Content-Length", 0) or 0)
                if n <= 0 or n > 400 * 1024:
                    self._send(400, {"ok": False, "err": "bad size"})
                    return
                os.makedirs(INK_DIR, exist_ok=True)
                tmp = os.path.join(INK_DIR, name + ".part")
                remaining = n
                with open(tmp, "wb") as f:
                    while remaining > 0:
                        chunk = self.rfile.read(min(1 << 16, remaining))
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                if remaining > 0 or os.path.getsize(tmp) != n:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    self._send(400, {"ok": False, "err": "incomplete"})
                    return
                os.replace(tmp, os.path.join(INK_DIR, name))
                # 只清理本通道生成的、文件名带日期且超过 45 天的笔迹，绝不碰其它文件
                try:
                    import datetime
                    cut = (datetime.date.today() - datetime.timedelta(days=45)).strftime("%Y%m%d")
                    for fn in os.listdir(INK_DIR):
                        if not re.match(INK_NAME_RE, fn):
                            continue
                        m = re.search(r"_(\d{8})_(\d+)\.jpg$", fn)
                        if m and m.group(1) < cut:
                            os.remove(os.path.join(INK_DIR, fn))
                except Exception:
                    pass
                self._send(200, {"ok": True, "name": name, "size": n})
            except Exception as e:
                self._send(500, {"ok": False, "err": str(e)})
            return
        if self.path.startswith("/api/vup"):
            # 视频上传通道：本地把 mp4 直接推进线上 videos/，绕开部署包体积限制。
            # 只接受 vNN.mp4 命名（2~4 位编号，语文/七下/七上微课共用），≤300MB，需上传口令。
            try:
                if self.headers.get("X-Token", "") != UPLOAD_TOKEN:
                    self._send(403, {"ok": False, "err": "bad token"})
                    return
                name = os.path.basename(self.headers.get("X-Name", "") or "")
                if not re.match(r"^v\d{2,4}\.mp4$", name):
                    self._send(400, {"ok": False, "err": "bad name"})
                    return
                n = int(self.headers.get("Content-Length", 0) or 0)
                if n <= 0 or n > 300 * 1024 * 1024:
                    self._send(400, {"ok": False, "err": "bad size"})
                    return
                os.makedirs(VIDEOS_DIR, exist_ok=True)   # 部署包不含 videos/，上传前先确保目录存在
                tmp = os.path.join(VIDEOS_DIR, name + ".part")
                remaining = n
                with open(tmp, "wb") as f:
                    while remaining > 0:
                        chunk = self.rfile.read(min(1 << 20, remaining))
                        if not chunk:
                            break
                        f.write(chunk)
                        remaining -= len(chunk)
                if remaining > 0 or os.path.getsize(tmp) != n:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                    self._send(400, {"ok": False, "err": "incomplete"})
                    return
                os.replace(tmp, os.path.join(VIDEOS_DIR, name))
                self._send(200, {"ok": True, "name": name, "size": n})
            except Exception as e:
                self._send(500, {"ok": False, "err": str(e)})
            return
        self._send(404, {"ok": False})

    def do_photo_file(self, path, head_only=False):
        """练习照片静态服务：只允许 photos/ 内符合命名的 .jpg，防路径穿越。"""
        try:
            name = os.path.basename(path[len("/photos/"):].split("?")[0])
            if not re.match(PHOTO_NAME_RE, name):
                self._send(404, "not found")
                return
            fp = os.path.join(PHOTO_DIR, name)
            if not os.path.isfile(fp):
                self._send(404, "not found")
                return
            size = os.path.getsize(fp)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            if head_only:
                return
            with open(fp, "rb") as f:
                self.wfile.write(f.read())
        except Exception:
            try:
                self._send(404, "not found")
            except Exception:
                pass

    def do_ink_file(self, path, head_only=False):
        """手写笔迹静态服务：只允许 ink/ 目录内符合命名的 .jpg，防路径穿越。"""
        try:
            name = os.path.basename(path[len("/ink/"):].split("?")[0])
            if not re.match(INK_NAME_RE, name):
                self._send(404, "not found")
                return
            fp = os.path.join(INK_DIR, name)
            if not os.path.isfile(fp):
                self._send(404, "not found")
                return
            size = os.path.getsize(fp)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            if head_only:
                return
            with open(fp, "rb") as f:
                while True:
                    chunk = f.read(1 << 16)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self._send(500, {"ok": False, "err": str(e)})
            except Exception:
                pass

    def do_qimg(self, path, head_only=False):
        """科学原题扫描图静态服务：只允许 qimg/ 目录内的 .jpg/.png，防路径穿越。"""
        try:
            name = os.path.basename(path[len("/qimg/"):].split("?")[0])
            if not re.match(r"^[qa][0-9a-z_]+\.(jpg|png)$", name):
                self._send(404, "not found")
                return
            fp = os.path.join(HERE, "qimg", name)
            if not os.path.isfile(fp):
                self._send(404, "not found")
                return
            size = os.path.getsize(fp)
            ctype = "image/png" if name.endswith(".png") else "image/jpeg"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            if head_only:
                return
            with open(fp, "rb") as f:
                while True:
                    chunk = f.read(1 << 16)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self._send(500, {"ok": False, "err": str(e)})
            except Exception:
                pass

    def do_video(self, path, head_only=False):
        """静态视频服务：支持 Range（206）——iOS/微信内置浏览器拖动进度条强依赖。
        安全：只允许 videos/ 目录内的真实文件，防路径穿越。"""
        try:
            name = path[len("/videos/"):].split("?")[0]
            name = os.path.basename(name)                 # 防 ../ 穿越
            if not name or name in (".", ".."):
                self._send(403, {"ok": False, "err": "forbidden"})
                return
            fp = os.path.realpath(os.path.join(VIDEOS_DIR, name))
            if not fp.startswith(os.path.realpath(VIDEOS_DIR) + os.sep) or not os.path.isfile(fp):
                self._send(404, {"ok": False, "err": "not found"})
                return
            ext = os.path.splitext(fp)[1].lower()
            ctype = "video/mp4"
            for kv in VIDEO_CTYPE.split(","):
                k, v = kv.split(":")
                if k == ext:
                    ctype = v
            size = os.path.getsize(fp)
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            code = 200
            if rng:
                m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
                if m and (m.group(1) or m.group(2)):
                    if m.group(1):                       # bytes=N-M / bytes=N-
                        start = int(m.group(1))
                        if start >= size:
                            self.send_response(416)
                            self.send_header("Content-Range", "bytes */%d" % size)
                            self.send_header("Accept-Ranges", "bytes")
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                            return
                        if m.group(2):
                            end = min(int(m.group(2)), size - 1)
                    else:                                # bytes=-N（最后 N 字节）
                        start = max(0, size - int(m.group(2)))
                        end = size - 1
                    code = 206
            length = end - start + 1
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if code == 206:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            if head_only:
                return
            with open(fp, "rb") as f:
                f.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = f.read(min(65536, remaining))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
                    remaining -= len(chunk)
        except Exception as e:
            try:
                self._send(500, {"ok": False, "err": str(e)})
            except Exception:
                pass

    def log_message(self, *a):
        pass

    def do_stream(self):
        """SSE 长连接：向本设备持续推送共享状态的最新快照。"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        q = queue.Queue()
        with CLIENTS_LOCK:
            CLIENTS.append(q)
        try:
            self._sse(load_state())          # 先发一份当前快照
        except Exception:
            pass
        try:
            while True:
                try:
                    data = q.get(timeout=15)
                except queue.Empty:
                    self._sse(None, comment="ping")   # 心跳保活
                    continue
                if data is None:
                    break
                self._sse(data)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
            pass
        finally:
            with CLIENTS_LOCK:
                if q in CLIENTS:
                    CLIENTS.remove(q)

    def _sse(self, data, comment=None):
        if comment:
            self.wfile.write((": %s\n\n" % comment).encode("utf-8"))
        else:
            self.wfile.write(("data: %s\n\n" % json.dumps(data, ensure_ascii=False)).encode("utf-8"))
        try:
            self.wfile.flush()
        except Exception:
            pass


def ensure_asr():
    """英语晨读系统评分：随 sync.py 启动拉起本地 ASR 服务(8902)。
    ASR 跑在独立 venv（含 faster-whisper），只在本机回访失败时才拉起，
    用 start_new_session 脱离本进程组，避免随终端/守护进程退出被杀。"""
    import subprocess
    import urllib.request as _ur
    try:
        op = _ur.build_opener(_ur.ProxyHandler({}))
        with op.open("http://127.0.0.1:8902/api/health", timeout=3) as r:
            if r.status == 200:
                print("[asr] 已在运行")
                return
    except Exception:
        pass
    # 云端部署：用 ASR_PY 环境变量指向服务器上的 venv；本机不设则沿用原路径。
    asr_py = os.environ.get("ASR_PY") or os.path.expanduser(
        "~/.workbuddy/binaries/python/envs/asr/bin/python")
    asr_script = os.path.join(HERE, "asr_server.py")
    if not os.path.exists(asr_py) or not os.path.exists(asr_script):
        print("[asr] 缺少运行环境，跳过（系统将降级为离线听评）")
        return
    try:
        f = open(os.path.join(HERE, "asr_server.log"), "ab")
        p = subprocess.Popen([asr_py, asr_script], cwd=HERE, stdout=f,
                             stderr=subprocess.STDOUT, start_new_session=True)
        print("[asr] 已拉起 pid=%d（模型加载约 10-30 秒）" % p.pid)
    except Exception as e:
        print("[asr] 拉起失败:", e)


if __name__ == "__main__":
    ensure_asr()
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), H)
    print("阳光学习能量站已启动 → http://0.0.0.0:%d" % PORT)
    print("同 Wi-Fi 设备访问：http://<本机IP>:%d/" % PORT)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
