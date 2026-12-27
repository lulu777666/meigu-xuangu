#!/bin/bash
cd "$(dirname "$0")" || exit 1
echo "============================================================"
echo "  正在刷新 Qullamaggie 美股动量选股报告并同步手机网址..."
echo "============================================================"
bash ./update_and_publish.sh
RC=$?
if [ $RC -eq 0 ]; then
  open "美股日线箱体选股报告.html"
  echo ""
  echo "✅ 完成！本地报告已打开，手机网址已同步更新："
  echo "   https://lulu777666.github.io/meigu-xuangu/"
else
  echo ""
  echo "⚠️ 更新过程中有警告或错误，请查看 publish.log。"
fi
