#!/bin/bash
set -u

export PATH="/Users/lulu/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"
cd "$(dirname "$0")" || exit 1

LOG_FILE="publish.log"
TS=$(TZ=Asia/Shanghai date "+%Y-%m-%d %H:%M:%S")

echo "============================================================" | tee -a "$LOG_FILE"
echo "[$TS] 开始更新 Qullamaggie 原版美股选股报告（本地）..." | tee -a "$LOG_FILE"

if ! python3 scanner.py --refresh >> "$LOG_FILE" 2>&1; then
  echo "[$TS] ❌ 扫描失败，已保留原有报告，详见 publish.log" | tee -a "$LOG_FILE"
  exit 1
fi

echo "[$TS] ✅ 本地最新报告已生成：index.html / 美股日线箱体选股报告.html" | tee -a "$LOG_FILE"
echo "[$TS] ℹ️ 线上已启用无 Git 历史堆积的云端直发模式，不再往 main 提交 index.html。" | tee -a "$LOG_FILE"

if command -v gh >/dev/null 2>&1; then
  if gh workflow run daily_scan.yml --repo lulu777666/meigu-xuangu >> "$LOG_FILE" 2>&1; then
    echo "[$TS] 🚀 已触发云端刷新，稍后打开：https://lulu777666.github.io/meigu-xuangu/" | tee -a "$LOG_FILE"
  else
    echo "[$TS] ⚠️ 触发云端刷新失败，请检查 gh 登录状态或在 GitHub Actions 手动运行。" | tee -a "$LOG_FILE"
  fi
fi
