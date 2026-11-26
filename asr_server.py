#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阳光学习能量站 · 英语晨读「系统自动评分」服务（2026-11-26）
- 独立端口 8902，不干扰主同步服务 sync.py(8901)
- /api/score  POST  {audio: <base64 dataURL>, text: <原文>, kid: <id>, n: <篇号>, seg: <段号>, take: <遍次>}
              → {ok, transcript, accuracy, fluency, completeness, total, stars, comment}
- 识别：faster-whisper tiny.en（本地 CPU，离线可用，不依赖 Google）
- 评分：准确度(识别词与原文对齐) 60% + 流利度(语速) 20% + 完整度(覆盖率) 20%
- 隐私：音频只在内存解码，不落盘；评分结果由前端写入 state
启动：venv/bin/python asr_server.py   （venv = ~/.workbuddy/binaries/python/envs/asr）
"""
import base64
import io
import json
import os
import re
import time
from difflib import SequenceMatcher
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from faster_whisper import WhisperModel

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("ASR_PORT") or 8902)
MODEL_NAME = os.environ.get("ASR_MODEL") or "tiny.en"

print("[asr] loading model %s ..." % MODEL_NAME, flush=True)
_MODEL = WhisperModel(MODEL_NAME, device="cpu", compute_type="int8")
print("[asr] model ready", flush=True)

_word_re = re.compile(r"[a-zA-Z']+")


def words(s):
    return [w.lower().strip("'") for w in _word_re.findall(s or "")]


def score(transcript, reference, duration):
    """返回 (accuracy, fluency, completeness, total, stars, comment) 0-100"""
    ref = words(reference)
    got = words(transcript)
    if not ref:
        return 0, 0, 0, 0, 0, "原文为空"
    # 准确度：词序列相似度（SequenceMatcher 对齐，容忍个别词错/漏/添）
    sm = SequenceMatcher(None, ref, got)
    matched = sum(b.size for b in sm.get_matching_blocks())
    accuracy = round(matched / len(ref) * 100)
    # 完整度：实际说出词数 / 原文词数（>100% 视为冗余，按 100 封顶后按超出量轻扣）
    ratio = len(got) / len(ref)
    completeness = round(max(0, min(100, ratio * 100)))
    # 流利度：以 110 词/分钟为理想语速（小学生朗读），区间 70-160 得满分，过慢过快递减
    wpm = (len(got) / duration * 60) if duration and duration > 0 else 0
    if 70 <= wpm <= 160:
        fluency = 100
    elif wpm < 70:
        fluency = max(30, round(wpm / 70 * 100))
    else:
        fluency = max(40, round(160 / wpm * 100))
    # 综合
    total = round(accuracy * 0.6 + fluency * 0.2 + completeness * 0.2)
    total = max(0, min(100, total))
    stars = 0 if total < 40 else (1 if total < 60 else (2 if total < 80 else 3))
    if total >= 85:
        comment = "发音清晰、朗读流畅，非常棒！"
    elif total >= 70:
        comment = "读得不错，个别地方再注意一下就更好。"
    elif total >= 50:
        comment = "有进步空间，建议看着原文再慢读一遍。"
    else:
        comment = "再听一遍点读示范，跟着读一遍试试。"
    return accuracy, fluency, completeness, total, stars, comment, round(wpm)


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/health"):
            self._send(200, {"ok": True, "model": MODEL_NAME})
        elif self.path.startswith("/api/ver"):
            self._send(200, {"ver": "2026.11.26-asr1"})
        else:
            self._send(404, {"ok": False})

    def do_POST(self):
        if not self.path.startswith("/api/score"):
            self._send(404, {"ok": False})
            return
        try:
            n = int(self.headers.get("Content-Length", 0) or 0)
            data = json.loads(self.rfile.read(n).decode("utf-8"))
            audio = data.get("audio", "")
            reference = data.get("text", "")
            duration = float(data.get("dur") or 0)
            if audio.startswith("data:"):
                audio = audio.split(",", 1)[1]
            raw = base64.b64decode(audio)
            # 用 PyAV 直接解码内存音频（webm/opus/mp4/m4a/wav 均支持）
            import av
            import numpy as np
            container = av.open(io.BytesIO(raw))
            stream = container.streams.audio[0]
            resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=16000)
            pcm_parts = []
            for frame in container.decode(stream):
                out = resampler.resample(frame)
                if not isinstance(out, list):
                    out = [out]
                for f in out:
                    pcm_parts.append(f.to_ndarray().reshape(-1))
            container.close()
            if not pcm_parts:
                self._send(400, {"ok": False, "err": "empty audio"})
                return
            pcm = np.concatenate(pcm_parts)
            # faster-whisper 需要 float32 归一化(-1~1)，不能传原始 int16，否则识别乱码
            pcm = pcm.astype("float32") / 32768.0
            segs, _info = _MODEL.transcribe(pcm, language="en", beam_size=1, vad_filter=False)
            transcript = " ".join(s.text.strip() for s in segs).strip()
            if not duration:
                duration = len(pcm) / 16000
            acc, flu, comp, total, stars, comment, wpm = score(transcript, reference, duration)
            self._send(200, {
                "ok": True, "transcript": transcript,
                "accuracy": acc, "fluency": flu, "completeness": comp,
                "total": total, "stars": stars, "wpm": wpm, "comment": comment,
            })
        except Exception as e:
            self._send(500, {"ok": False, "err": str(e)})


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print("[asr] serving on http://127.0.0.1:%d" % PORT, flush=True)
    srv.serve_forever()
