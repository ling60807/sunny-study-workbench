#!/bin/bash
# 一键生成今日 PK 战绩图（发微信群给小伙伴看）
cd "$(dirname "$0")" || exit 1
PY="/Users/lingmeng2008/.workbuddy/binaries/python/envs/default/bin/python"
echo "☀ 正在生成今日战绩图…"
"$PY" "生成战绩图.py"
echo ""
echo "✅ 已生成「今日战绩图.png」，稍后会自动打开。"
echo "   直接把这张图发到群里即可，小伙伴看排名，不用访问系统。"
[ -f "今日战绩图.png" ] && open "今日战绩图.png"
