#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
阳光学习能量站 · 今日战绩图生成器
读取 state.json，按阳光值排名，生成一张适合发微信的竖版 PNG。
用法：python3 生成战绩图.py   （或双击「一键生成战绩图.command」）
"""
import json, os, datetime
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
OUT = os.path.join(HERE, "今日战绩图.png")

FONT = "/System/Library/Fonts/STHeiti Medium.ttc"
FONT_L = "/System/Library/Fonts/STHeiti Light.ttc"
def f(sz, bold=True):
    try:
        return ImageFont.truetype(FONT if bold else FONT_L, sz)
    except Exception:
        return ImageFont.truetype(FONT, sz)

# 配色（柔和鲜艳）
BG_TOP = (255, 246, 224)
BG_BOT = (255, 236, 210)
CARD = (255, 255, 255)
INK = (60, 52, 44)
INK3 = (140, 128, 112)
SUN = (246, 166, 35)
GREEN = (91, 165, 120)
PINK = (232, 138, 140)
BLUE = (110, 160, 205)
PURPLE = (165, 135, 200)
ROW_COLORS = [(255, 214, 120), (216, 224, 232), (232, 196, 160), (240, 240, 240), (240, 240, 240)]
MEDALS = ["1", "2", "3", "4", "5"]
AV_COLORS = [(246, 166, 35), (110, 160, 205), (232, 138, 140), (165, 135, 200), (91, 165, 120)]

def load():
    with open(STATE, "r", encoding="utf-8") as fp:
        return json.load(fp)

def main():
    s = load()
    kids = sorted(s.get("kids", []), key=lambda k: k.get("sun", 0), reverse=True)
    today = datetime.date.today().strftime("%Y年%m月%d日")

    W = 720
    PAD = 36
    ROW_H = 132
    HEAD_H = 240
    FOOT_H = 120
    H = HEAD_H + len(kids) * ROW_H + FOOT_H

    im = Image.new("RGB", (W, H), BG_TOP)
    d = ImageDraw.Draw(im)
    # 渐变背景
    for y in range(H):
        t = y / max(1, H - 1)
        c = tuple(int(BG_TOP[i] * (1 - t) + BG_BOT[i] * t) for i in range(3))
        d.line([(0, y), (W, y)], fill=c)

    # 顶部标题
    d.rounded_rectangle([PAD, 34, W - PAD, 88], radius=20, fill=SUN)
    # 手绘小太阳（不依赖 emoji 字体）
    sx, sy = PAD + 52, 61
    d.ellipse([sx - 12, sy - 12, sx + 12, sy + 12], fill=(255, 255, 255))
    for ang in range(0, 360, 45):
        import math
        r1, r2 = 15, 22
        rad = math.radians(ang)
        d.line([(sx + r1 * math.cos(rad), sy + r1 * math.sin(rad)),
                (sx + r2 * math.cos(rad), sy + r2 * math.sin(rad))],
               fill=(255, 255, 255), width=3)
    d.text((W // 2 + 18, 61), "阳光学习能量站 · PK 榜", font=f(30), fill=(255, 255, 255), anchor="mm")
    d.text((W // 2, 122), today + "  战报", font=f(24, False), fill=INK, anchor="mm")
    lead = kids[0] if kids else None
    if lead:
        sub = "当前阳光王：%s  %d" % (lead.get("name", ""), lead.get("sun", 0))
        d.text((W // 2, 168), sub, font=f(22), fill=(190, 120, 20), anchor="mm")
    d.text((W // 2, 205), "每天进步一点点 · 坚持就是超能力", font=f(18, False), fill=INK3, anchor="mm")

    # 每个孩子一行
    for i, k in enumerate(kids):
        y0 = HEAD_H + i * ROW_H
        card = [PAD, y0 + 8, W - PAD, y0 + ROW_H - 8]
        d.rounded_rectangle(card, radius=22, fill=CARD, outline=(240, 228, 206), width=2)
        if i == 0:
            d.rounded_rectangle(card, radius=22, outline=SUN, width=4)

        # 名次圆牌
        cx, cy = PAD + 46, y0 + ROW_H // 2
        medal = ROW_COLORS[i] if i < len(ROW_COLORS) else (240, 240, 240)
        d.ellipse([cx - 28, cy - 28, cx + 28, cy + 28], fill=medal)
        d.text((cx, cy), MEDALS[i] if i < len(MEDALS) else str(i + 1),
               font=f(26), fill=(120, 80, 20), anchor="mm")

        # 头像圆（首字）
        ax = PAD + 118
        av = AV_COLORS[i % len(AV_COLORS)]
        d.ellipse([ax - 26, cy - 26, ax + 26, cy + 26], fill=av)
        name = k.get("name", "?")
        d.text((ax, cy), name[0], font=f(24), fill=(255, 255, 255), anchor="mm")

        # 名字 + 连续天数
        tx = ax + 42
        d.text((tx, cy - 20), name, font=f(24), fill=INK, anchor="lm")
        streak = k.get("streak", 0) or 0
        d.text((tx, cy + 16), "连续 %d 天" % streak, font=f(16, False), fill=INK3, anchor="lm")

        # 阳光值（数字 + 右侧小太阳 + 标签）
        sun = k.get("sun", 0)
        d.text((W - PAD - 28, cy - 10), "%d" % sun, font=f(38), fill=SUN, anchor="rm")
        sx2, sy2 = W - PAD - 128, cy + 30
        d.ellipse([sx2 - 8, sy2 - 8, sx2 + 8, sy2 + 8], fill=SUN)
        d.text((sx2 - 16, cy + 30), "阳光值", font=f(15, False), fill=INK3, anchor="rm")

    # 底部
    fy = HEAD_H + len(kids) * ROW_H + 30
    d.text((W // 2, fy + 20), "——— 阳光少年 · 加油冲榜 ———", font=f(20, False), fill=(190, 130, 40), anchor="mm")
    d.text((W // 2, fy + 58), "由阳光学习能量站自动生成", font=f(15, False), fill=INK3, anchor="mm")

    im.save(OUT, "PNG")
    print("OK:", OUT)
    print("排名：", "  ".join("%s.%s %d☀️" % (i + 1, k.get("name"), k.get("sun", 0)) for i, k in enumerate(kids)))

if __name__ == "__main__":
    main()
