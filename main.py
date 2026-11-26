#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云平台默认入口：直接启动阳光学习能量站的 HTTP 服务。
sync.py 里 PORT 读 os.environ['PORT']，云平台会自动注入，无需改动。"""
import os
import sys

# 确保工作目录是本文件所在目录（state.json / index.html 都在这里）
os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# 复用 sync.py 中定义好的全部路由与合并逻辑
import sync

if __name__ == "__main__":
    from http.server import ThreadingHTTPServer
    port = int(os.environ.get("PORT") or 3000)
    srv = ThreadingHTTPServer(("0.0.0.0", port), sync.H)
    print("阳光学习能量站(云端PK)已启动 → 0.0.0.0:%d" % port, flush=True)
    srv.serve_forever()
