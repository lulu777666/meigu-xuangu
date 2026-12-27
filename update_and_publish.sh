#!/bin/bash
set -u

export PATH="/Users/lulu/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"
cd "$(dirname "$0")" || exit 1

LOG_FILE="publish.log"
TS=$(TZ=Asia/Shanghai date "+%Y-%m-%d %H:%M:%S")

echo "============================================================" | tee -a "$LOG_FILE"
echo "[$TS] 开始更新 Qullamaggie 原版美股选股报告..." | tee -a "$LOG_FILE"

if ! python3 scanner.py --refresh >> "$LOG_FILE" 2>&1; then
  echo "[$TS] ❌ 扫描失败，已保留原有报告，详见 publish.log" | tee -a "$LOG_FILE"
  exit 1
fi

if [ -d ".git" ]; then
  git add index.html
  if git diff --cached --quiet; then
    echo "[$TS] ℹ️ 网页内容无变化，无需推送。" | tee -a "$LOG_FILE"
  else
    MSG="自动更新美股选股报告 ($(TZ=Asia/Shanghai date "+%Y-%m-%d %H:%M"))"
    if git commit -m "$MSG" >> "$LOG_FILE" 2>&1 && git push origin main >> "$LOG_FILE" 2>&1; then
      echo "[$TS] ✅ 已成功推送到 GitHub Pages：https://lulu777666.github.io/meigu-xuangu/" | tee -a "$LOG_FILE"
    else
      echo "[$TS] ⚠️ 报告已更新到本地，但推送 GitHub 失败，请检查网络或登录状态。" | tee -a "$LOG_FILE"
      exit 1
    fi
  fi
else
  echo "[$TS] ℹ️ 尚未初始化 Git 仓库，仅完成本地更新。" | tee -a "$LOG_FILE"
fi
