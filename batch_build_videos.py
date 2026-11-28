#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批量构建工作台视频：语文26讲(U盘现成) + 数学90讲(公众号下载) → 360p 手机友好版 → videos/
用法：python3 batch_build_videos.py [--phase ls|math|all]
进度写 videos/_build_progress.json，已完成的自动跳过（断点续跑）。"""
import os, sys, json, subprocess, time, glob

HERE = os.path.dirname(os.path.abspath(__file__))
VIDEOS = os.path.join(HERE, 'videos')
RAW = os.path.join(HERE, '视频源文件-待转码')
PROGRESS = os.path.join(VIDEOS, '_build_progress.json')
MAP = '/tmp/video_map.json'
FF = '/Users/lingmeng2008/.local/bin/ffmpeg'
NODE = '/Users/lingmeng2008/.workbuddy/binaries/node/versions/22.22.2-2/bin'
AB = os.path.join(NODE, 'agent-browser')
UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_0 like Mac OS X) AppleWebKit/605.1.15 MicroMessenger/8.0.40'

os.makedirs(VIDEOS, exist_ok=True)
os.makedirs(RAW, exist_ok=True)
prog = json.load(open(PROGRESS, encoding='utf-8')) if os.path.exists(PROGRESS) else {}
mp = json.load(open(MAP, encoding='utf-8'))


def save_prog():
    json.dump(prog, open(PROGRESS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def log(*a):
    print('[%s]' % time.strftime('%H:%M:%S'), *a, flush=True)


def transcode(src, dst):
    """转成 360p 手机流量友好版，直接输出到 videos/"""
    tmp = dst + '.tmp.mp4'
    cmd = [FF, '-y', '-loglevel', 'error', '-i', src,
           '-vf', "scale='min(640,iw)':-2", '-c:v', 'libx264', '-preset', 'veryfast',
           '-crf', '28', '-r', '25', '-c:a', 'aac', '-b:a', '64k',
           '-movflags', '+faststart', tmp]
    try:
        subprocess.run(cmd, check=True, timeout=600)
        if os.path.getsize(tmp) < 50000:
            raise RuntimeError('转码结果过小')
        os.replace(tmp, dst)
        return True
    except Exception as e:
        log('  转码失败:', str(e)[:120])
        if os.path.exists(tmp):
            os.remove(tmp)
        return False


def get_video_url(url, attempt=1):
    """打开公众号子文章，取 video 元素的真实 src（带签名）。超时/异常自动重试最多3次，避免单篇卡死整批。"""
    env = dict(os.environ)
    env['PATH'] = NODE + ':' + env.get('PATH', '')
    try:
        subprocess.run([AB, 'open', url], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        subprocess.run([AB, 'wait', '--load', 'load'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40)
        time.sleep(1.5)
        r = subprocess.run([AB, 'eval', "var v=document.querySelector('video.video_fill')||document.querySelector('video'); v?v.src:'NONE'"],
                           env=env, capture_output=True, text=True, timeout=40)
    except subprocess.TimeoutExpired as e:
        log('  取直链超时(第%d次):' % attempt, str(e)[:80])
        # 超时后重启浏览器守护，避免卡在坏状态
        try:
            subprocess.run([AB, 'close'], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
        except Exception:
            pass
        if attempt < 3:
            time.sleep(3)
            return get_video_url(url, attempt + 1)
        return None
    except Exception as e:
        log('  取直链异常(第%d次):' % attempt, str(e)[:80])
        if attempt < 3:
            time.sleep(3)
            return get_video_url(url, attempt + 1)
        return None
    out = (r.stdout or '').strip()
    try:
        s = json.loads(out)
        if isinstance(s, str):
            return s if s.startswith('http') else None
    except Exception:
        pass
    return None


def download(url, vurl, dst):
    """用精确 Referer 下载视频"""
    tmp = dst + '.tmp.mp4'
    ref = url.split('#')[0]
    cmd = ['curl', '-sL', '-A', UA, '-e', ref, '--max-time', '180', vurl, '-o', tmp]
    try:
        subprocess.run(cmd, check=True, timeout=200)
        if os.path.getsize(tmp) < 50000:
            raise RuntimeError('下载过小')
        return tmp
    except Exception as e:
        log('  下载失败:', str(e)[:120])
        if os.path.exists(tmp):
            os.remove(tmp)
        return None


def do_ls():
    """语文26讲：从 U 盘直接转码"""
    log('=== 语文七上 26 讲（U盘 → 转码）===')
    for x in mp['ls']:
        dst = os.path.join(VIDEOS, x['f'])
        if x['f'] in prog or os.path.exists(dst):
            log('跳过', x['f'], '(已完成)')
            continue
        if not os.path.exists(x['src']):
            log('跳过', x['f'], '(源文件不存在)', x['src'])
            continue
        log('转码', x['f'], x['n'])
        if transcode(x['src'], dst):
            prog[x['f']] = {'n': x['n'], 'src': 'ls_usb', 'sz': os.path.getsize(dst)}
            save_prog()
            log('  ✅', round(os.path.getsize(dst) / 1048576, 1), 'MB')
        else:
            log('  ❌ 失败')


def do_math():
    """数学90讲：公众号下载 → 转码"""
    log('=== 数学七上/七下 90 讲（公众号 → 下载 → 转码）===')
    items = mp['ma7a'] + mp['ma7b']
    for idx, x in enumerate(items, 1):
        dst = os.path.join(VIDEOS, x['f'])
        if x['f'] in prog or os.path.exists(dst):
            log('跳过', x['f'], '(已完成)')
            continue
        if not x.get('url'):
            log('跳过', x['f'], '(无链接)')
            continue
        log('[%d/%d]' % (idx, len(items)), x['f'], x['n'])
        raw = os.path.join(RAW, x['f'])
        if os.path.exists(raw) and os.path.getsize(raw) > 50000:
            log('  用已下载源文件')
        else:
            vurl = get_video_url(x['url'])
            if not vurl:
                log('  ❌ 取直链失败')
                continue
            raw = download(x['url'], vurl, raw)
            if not raw:
                log('  ❌ 下载失败')
                continue
            log('  下载完成', round(os.path.getsize(raw) / 1048576, 1), 'MB')
        if transcode(raw, dst):
            prog[x['f']] = {'n': x['n'], 'src': 'weixin', 'sz': os.path.getsize(dst)}
            save_prog()
            log('  ✅ 转码完成', round(os.path.getsize(dst) / 1048576, 1), 'MB')
        else:
            log('  ❌ 转码失败')
        time.sleep(1.5)


if __name__ == '__main__':
    phase = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if phase in ('ls', 'all'):
        do_ls()
    if phase in ('math', 'all'):
        do_math()
    try:
        subprocess.run([AB, 'close'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except Exception:
        pass
    log('=== 完成。已处理', len(prog), '个视频 ===')
