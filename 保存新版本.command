#!/bin/bash
# 阳光学习能量站 · 一键存新版
# 双击运行：自动把当前改动提交到 GitHub，并打上递增版本号 v1 → v2 → v3 ...
cd "$(dirname "$0")" || exit 1

echo "════════════════════════════════════"
echo "   ☀ 阳光学习能量站 · 保存新版本"
echo "════════════════════════════════════"
echo ""

# 检查是否已是 git 仓库
if [ ! -d .git ]; then
  echo "❌ 这里还不是 Git 仓库，请先完成首次配置。"
  read -r -p "按回车键关闭..."
  exit 1
fi

# 取当前最大版本号
LAST=$(git tag -l 'v[0-9]*' | sed 's/^v//' | sort -n | tail -1)
if [ -z "$LAST" ]; then LAST=0; fi
NEXT=$((LAST + 1))

# 看看有没有改动
if [ -z "$(git status --porcelain)" ]; then
  echo "✅ 当前没有新改动，已经是 v${LAST} 了。"
  echo "   （如果刚改完文件，请确认改动的是本目录里的文件）"
  read -r -p "按回车键关闭..."
  exit 0
fi

echo "📦 即将保存为：v${NEXT}"
echo ""
echo "改动的文件："
git status --short
echo ""

read -r -p "确认保存？输入 y 回车（直接回车取消）：" CONFIRM
if [ "$CONFIRM" != "y" ] && [ "$CONFIRM" != "Y" ]; then
  echo "已取消。"
  read -r -p "按回车键关闭..."
  exit 0
fi

# 提交 + 打标签
git add -A
git commit -m "v${NEXT} 更新（$(date '+%Y-%m-%d %H:%M')）"
git tag -a "v${NEXT}" -m "第${NEXT}版 · $(date '+%Y-%m-%d %H:%M')"

# 推送到 GitHub（如果配了远程仓库）
if git remote | grep -q origin; then
  echo ""
  echo "⬆️  正在上传到 GitHub..."
  git push origin main --tags
  if [ $? -eq 0 ]; then
    echo "✅ 已保存为 v${NEXT} 并上传到 GitHub！"
  else
    echo "⚠️ 本地已存为 v${NEXT}，但上传失败（可能网络问题）。"
    echo "   下次联网后双击本脚本会重试上传。"
  fi
else
  echo "✅ 本地已保存为 v${NEXT}（尚未配置 GitHub 远程仓库）。"
fi

echo ""
read -r -p "按回车键关闭..."
