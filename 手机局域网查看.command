#!/bin/bash
cd "$(dirname "$0")" || exit 1
PORT=8765
IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)
if [ -z "$IP" ]; then
  IP="你的电脑IP"
fi
echo "============================================================"
echo "  📱 手机局域网看盘服务已启动（同一 Wi-Fi 下可直接打开）"
echo "  请在手机浏览器地址栏输入下面这个地址："
echo ""
echo "  http://${IP}:${PORT}/美股日线箱体选股报告.html"
echo ""
echo "  提示：关闭此窗口即可停止分享。"
echo "============================================================"
python3 -m http.server "${PORT}" --bind 0.0.0.0
