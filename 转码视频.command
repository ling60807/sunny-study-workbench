#!/bin/bash
# ═══════════════════════════════════════════════════
#  视频批量转码 · 手机流量友好版
#  用法：
#   1) 把你准备好的视频源文件放进「视频源文件-待转码」文件夹
#      （文件名请按工作台清单命名，如 v124.mp4、v01.mp4；
#        若是中文名，见下方「中文名→编号」说明）
#   2) 双击本脚本，自动转码到 videos/ 目录
#   3) 转完刷新工作台即可播放
# ═══════════════════════════════════════════════════
cd "$(dirname "$0")" || exit 1
SRC="视频源文件-待转码"
OUT="videos"
FF="/Users/lingmeng2008/.local/bin/ffmpeg"

echo "════════════════════════════════════════"
echo "   🎬 视频转码（360p · 手机流量友好）"
echo "════════════════════════════════════════"
echo ""

if [ ! -x "$FF" ]; then
  echo "❌ 找不到 ffmpeg：$FF"; read -r -p "按回车关闭..."; exit 1
fi
mkdir -p "$OUT"
shopt -s nullglob
files=("$SRC"/*.mp4 "$SRC"/*.mov "$SRC"/*.m4v "$SRC"/*.MP4)
if [ ${#files[@]} -eq 0 ]; then
  echo "📂 「$SRC」里还没有视频文件。"
  echo "   请先把视频放进去（按 v01.mp4 / v124.mp4 这类编号命名），再运行本脚本。"
  read -r -p "按回车关闭..."; exit 0
fi

echo "找到 ${#files[@]} 个视频："
for f in "${files[@]}"; do echo "   - $(basename "$f")"; done
echo ""
echo "转码参数：H.264 640px宽 / 25fps / AAC音频 / CRF28（约压到原体积 1/10）"
read -r -p "开始转码？输入 y 回车：" C
if [ "$C" != "y" ] && [ "$C" != "Y" ]; then echo "已取消。"; exit 0; fi

ok=0; fail=0
for f in "${files[@]}"; do
  base=$(basename "$f")
  name="${base%.*}"
  dst="$OUT/${name}.mp4"
  echo ""
  echo "▶ $base → $dst"
  "$FF" -y -loglevel error -i "$f" \
    -vf "scale='min(640,iw)':-2" -c:v libx264 -preset veryfast -crf 28 \
    -r 25 -c:a aac -b:a 64k -movflags +faststart "$dst"
  if [ $? -eq 0 ]; then
    sz=$(du -h "$dst" | cut -f1); echo "   ✅ 完成 ($sz)"; ok=$((ok+1))
  else
    echo "   ❌ 失败"; fail=$((fail+1))
  fi
done
echo ""
echo "════════════════════════════════════════"
echo "🎬 转码完成：成功 $ok 个，失败 $fail 个"
echo "   视频已放进 videos/，刷新工作台即可播放"
echo "════════════════════════════════════════"
read -r -p "按回车关闭..."
