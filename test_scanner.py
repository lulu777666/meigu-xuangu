#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Qullamaggie 选股工具全面单元测试与产物校验"""

import datetime
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import unittest

import scanner

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def make_bars(closes, spreads=None, start_day=1):
    bars = []
    for i, c in enumerate(closes):
        sp = spreads[i] if spreads is not None else 0.02
        h = round(c * (1.0 + sp / 2.0), 4)
        l = round(c * (1.0 - sp / 2.0), 4)
        day_ts = 1704067200 + (start_day + i) * 86400
        import datetime
        d = datetime.datetime.fromtimestamp(day_ts, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
        bars.append({"date": d, "o": round(c, 4), "h": h, "l": l, "c": round(c, 4), "v": 1000000})
    return bars


class TestIndicators(unittest.TestCase):
    def test_sma_accuracy(self):
        bars = make_bars([1, 2, 3, 4, 5, 6])
        sma = scanner.compute_sma_series(bars, 3)
        self.assertEqual(sma[:2], [None, None])
        self.assertAlmostEqual(sma[2], 2.0, places=4)
        self.assertAlmostEqual(sma[3], 3.0, places=4)
        self.assertAlmostEqual(sma[4], 4.0, places=4)
        self.assertAlmostEqual(sma[5], 5.0, places=4)

    def test_ema_accuracy(self):
        closes = [10.0, 11.0, 12.0, 11.0, 13.0, 14.0]
        bars = make_bars(closes)
        ema = scanner.compute_ema_series(bars, 3)
        self.assertEqual(ema[:2], [None, None])
        # 手工递推验证
        k = 2.0 / (3 + 1)
        expected = sum(closes[:3]) / 3.0
        self.assertAlmostEqual(ema[2], expected, places=4)
        for idx in range(3, len(closes)):
            expected = closes[idx] * k + expected * (1.0 - k)
            self.assertAlmostEqual(ema[idx], expected, places=4)

    def test_adr_pct_exact_and_zero_safe(self):
        bars = [
            {"date": "2026-01-01", "o": 100, "h": 105, "l": 100, "c": 102, "v": 100},  # 5%
            {"date": "2026-01-02", "o": 100, "h": 110, "l": 100, "c": 108, "v": 100},  # 10%
            {"date": "2026-01-03", "o": 0, "h": 0, "l": 0, "c": 0, "v": 0},            # 除零保护跳过
        ]
        self.assertAlmostEqual(scanner.calc_adr_pct(bars, 20), 7.5, places=2)
        self.assertEqual(scanner.calc_adr_pct([], 20), 0.0)

    def test_btc_correlation_pos_neg_align_short(self):
        # 构造 35 天股票与 BTC 收益（完全正相关 / 完全负相关）
        rets = [0.02 if i % 2 == 0 else -0.015 for i in range(35)]
        btc_pos = {}
        btc_neg = {}
        stock_closes = [100.0]
        bars = []
        import datetime
        for i, r in enumerate(rets):
            d = datetime.datetime.fromtimestamp(1704067200 + i * 86400, tz=datetime.timezone.utc).strftime("%Y-%m-%d")
            if i > 0:
                stock_closes.append(stock_closes[-1] * (1.0 + r))
                btc_pos[d] = r * 1.5
                btc_neg[d] = -r * 1.2
            bars.append({"date": d, "o": stock_closes[-1], "h": stock_closes[-1], "l": stock_closes[-1], "c": stock_closes[-1], "v": 100})

        self.assertAlmostEqual(scanner.calc_btc_correlation(bars, btc_pos, 60), 1.0, places=3)
        self.assertAlmostEqual(scanner.calc_btc_correlation(bars, btc_neg, 60), -1.0, places=3)
        # 样本不足返回 None
        self.assertIsNone(scanner.calc_btc_correlation(bars[:15], btc_pos, 60))
        # 日期完全错位返回 None
        self.assertIsNone(scanner.calc_btc_correlation(bars, {"1999-01-01": 0.01}, 60))


class TestMarketAndTags(unittest.TestCase):
    def test_market_light_branches(self):
        # 上涨趋势 -> green
        up_closes = [100 + i * 1.2 for i in range(65)]
        res_g = scanner.analyze_market_light("QQQ", "纳指100", make_bars(up_closes))
        self.assertEqual(res_g["light"], "green")

        # 下跌趋势 -> red
        dn_closes = [200 - i * 1.5 for i in range(65)]
        res_r = scanner.analyze_market_light("QQQ", "纳指100", make_bars(dn_closes))
        self.assertEqual(res_r["light"], "red")

        # 数据不足 -> yellow
        res_short = scanner.analyze_market_light("QQQ", "纳指100", make_bars([100] * 10))
        self.assertEqual(res_short["light"], "yellow")
        self.assertEqual(res_short["status"], "数据不足")

        # 震荡在 EMA10 下方但仍在 EMA20 上方 -> yellow
        chop = [100 + i * 0.5 for i in range(55)] + [128.0, 128.5, 127.8, 127.0, 126.5, 126.8, 126.2, 126.0, 125.8, 125.5]
        res_y = scanner.analyze_market_light("SPY", "标普500", make_bars(chop))
        self.assertEqual(res_y["light"], "yellow")

    def test_leverage_and_inverse_classification(self):
        for sym in ("TQQQ", "SOXL", "TSLL", "NVDL", "METU", "FNGU", "QLD", "UGL"):
            tag = scanner.detect_leverage_tag(sym, "Some ETF", "fund")
            self.assertTrue(tag, f"{sym} should be tagged")
            self.assertFalse(scanner.is_inverse_etf(tag), f"{sym} should NOT be inverse")

        for sym in ("SQQQ", "SOXS", "TSLQ", "SH", "PSQ"):
            tag = scanner.detect_leverage_tag(sym, "Some ETF", "fund")
            self.assertTrue(scanner.is_inverse_etf(tag), f"{sym} should be inverse")

        # 基金名称正则
        self.assertTrue(scanner.is_inverse_etf(scanner.detect_leverage_tag("ZZZZ", "Daily 2X Bear Inverse ETF", "fund")))
        self.assertTrue(scanner.is_inverse_etf(scanner.detect_leverage_tag("ZZZY", "UltraShort QQQ", "fund")))
        # 普通短债与 SOXX 不误判
        self.assertEqual(scanner.detect_leverage_tag("SGOV", "iShares Ultra-Short Treasury Bond ETF", "fund"), "")
        self.assertEqual(scanner.detect_leverage_tag("SOXX", "iShares Semiconductor ETF", "fund"), "")
        # MSTZ 去重后仍正确判为反向
        self.assertEqual(scanner.detect_leverage_tag("MSTZ", "T-Rex 2X Inverse MSTR", "fund"), "2倍反向做空ETF")
        self.assertTrue(scanner.is_inverse_etf(scanner.detect_leverage_tag("MSTZ", "", "fund")))


class TestSurfingAndCleaning(unittest.TestCase):
    def test_surfing_setup_hit_and_extended_miss(self):
        # 稳步上升后缩量贴近 10EMA
        base = [100 + i * 1.0 for i in range(55)] + [156, 155, 154, 153.5, 154, 154.5, 153.8, 154.2, 154.0, 154.5]
        spreads = [0.06] * 55 + [0.03] * 10
        bars = make_bars(base, spreads=spreads)
        e10 = scanner.compute_ema_series(bars, 10)
        e20 = scanner.compute_ema_series(bars, 20)
        s50 = scanner.compute_sma_series(bars, 50)
        adr = scanner.calc_adr_pct(bars, 20)
        ok, piv, lbl = scanner.evaluate_surfing_setup(bars, e10, e20, s50, adr)
        self.assertTrue(ok, "expected surfing setup hit")
        self.assertIsNotNone(piv)
        self.assertAlmostEqual(piv, max(b["h"] for b in bars[-10:]), places=4)
        self.assertTrue(len(lbl) > 0)

        # 暴涨远离均线（追高） -> 不得误判为蓄势
        ext = [100 + i * 0.5 for i in range(55)] + [135, 145, 158, 175, 195, 220, 250, 285, 320, 360]
        bars_ext = make_bars(ext)
        ok2, _, _ = scanner.evaluate_surfing_setup(
            bars_ext,
            scanner.compute_ema_series(bars_ext, 10),
            scanner.compute_ema_series(bars_ext, 20),
            scanner.compute_sma_series(bars_ext, 50),
            scanner.calc_adr_pct(bars_ext, 20),
        )
        self.assertFalse(ok2, "overextended spike should NOT be surfing setup")

    def test_clean_yahoo_chart_json_dirty_data(self):
        # ts 故意乱序 + 同日重复 + None + 负价 + low > high
        t1 = 1704153600  # 2024-01-02
        t2 = 1704240000  # 2024-01-03
        t3 = 1704326400  # 2024-01-04
        raw = {
            "chart": {
                "result": [{
                    "timestamp": [t3, t1, t2, t2, t1, t1],
                    "indicators": {
                        "quote": [{
                            "open":   [105, None, 102, 103, 100, 101],
                            "high":   [110, 105,  99,  108, -5,  104],
                            "low":    [104, 99,   105, 101, 1,   98],
                            "close":  [108, 102,  100, 106, 10,  103],
                            "volume": [500, 100,  200, 999, 100, 300],
                        }]
                    },
                }]
            }
        }
        cleaned = scanner.clean_yahoo_chart_json(raw)
        self.assertEqual(len(cleaned), 3)
        self.assertEqual([b["date"] for b in cleaned], ["2024-01-02", "2024-01-03", "2024-01-04"])
        self.assertEqual(cleaned[1]["v"], 999)
        self.assertIsNone(scanner.clean_yahoo_chart_json({}))
        self.assertIsNone(scanner.clean_yahoo_chart_json({"chart": {"result": []}}))


class TestNewHelpers(unittest.TestCase):
    def test_safe_float(self):
        self.assertEqual(scanner.safe_float(12.5), 12.5)
        self.assertEqual(scanner.safe_float("3.2"), 3.2)
        self.assertIsNone(scanner.safe_float(None))
        self.assertIsNone(scanner.safe_float(True))
        self.assertIsNone(scanner.safe_float(math.nan))
        self.assertIsNone(scanner.safe_float(math.inf))
        self.assertIsNone(scanner.safe_float(-math.inf))
        self.assertIsNone(scanner.safe_float("not-a-num"))

    def test_has_cjk(self):
        self.assertTrue(scanner.has_cjk("英伟达"))
        self.assertTrue(scanner.has_cjk("二倍做多META ETF"))
        self.assertFalse(scanner.has_cjk("Agility Robotics, Inc."))
        self.assertFalse(scanner.has_cjk(""))
        self.assertFalse(scanner.has_cjk(None))

    def test_classify_market_cap(self):
        self.assertEqual(scanner.classify_market_cap(3.4e12, False), "超大盘")
        self.assertEqual(scanner.classify_market_cap(200e9, False), "超大盘")
        self.assertEqual(scanner.classify_market_cap(47.5e9, False), "大盘")
        self.assertEqual(scanner.classify_market_cap(10e9, False), "大盘")
        self.assertEqual(scanner.classify_market_cap(4.3e9, False), "中盘")
        self.assertEqual(scanner.classify_market_cap(2e9, False), "中盘")
        self.assertEqual(scanner.classify_market_cap(1.5e9, False), "小盘")
        self.assertEqual(scanner.classify_market_cap(None, False), "")
        self.assertEqual(scanner.classify_market_cap(0, False), "")
        self.assertEqual(scanner.classify_market_cap(4e8, True), "ETF")
        self.assertEqual(scanner.classify_market_cap(None, True), "ETF")

    def test_format_earnings_info(self):
        now_bj = datetime.datetime(2026, 12, 28, 1, 30, tzinfo=scanner.BJ_TZ)
        ts_5d = datetime.datetime(2027, 1, 2, 12, 0, tzinfo=scanner.BJ_TZ).timestamp()
        d_str, soon = scanner.format_earnings_info(ts_5d, now_bj)
        self.assertEqual(d_str, "2027-01-02")
        self.assertTrue(soon)

        ts_30d = datetime.datetime(2027, 1, 27, 12, 0, tzinfo=scanner.BJ_TZ).timestamp()
        d_str2, soon2 = scanner.format_earnings_info(ts_30d, now_bj)
        self.assertEqual(d_str2, "2027-01-27")
        self.assertFalse(soon2)

        ts_past = datetime.datetime(2026, 12, 20, 12, 0, tzinfo=scanner.BJ_TZ).timestamp()
        d_str3, soon3 = scanner.format_earnings_info(ts_past, now_bj)
        self.assertEqual(d_str3, "2026-12-20")
        self.assertFalse(soon3)

        self.assertEqual(scanner.format_earnings_info(None, now_bj), ("", False))
        self.assertEqual(scanner.format_earnings_info(0, now_bj), ("", False))
        self.assertEqual(scanner.format_earnings_info(math.nan, now_bj), ("", False))

    def test_etf_cn_profile_and_picker(self):
        txt = scanner.build_etf_cn_profile("METU", "二倍做多META ETF-Direxion", "Direxion Daily META Bull 2X ETF", "2倍做多ETF", 401210679)
        self.assertIn("二倍做多META ETF-Direxion", txt)
        self.assertIn("$4.0亿", txt)
        self.assertIn("2倍做多ETF", txt)
        self.assertIn("损耗风险", txt)

        rows = [
            {"SECUCODE": "S.HK", "SECURITY_NAME_ABBR": "Wrong"},
            {"SECUCODE": "S.N", "SECURITY_NAME_ABBR": "SentinelOne Inc-A"},
        ]
        picked = scanner._pick_em_f10_row(rows, "S", "N")
        self.assertEqual(picked["SECUCODE"], "S.N")


class TestHtmlReportAndJs(unittest.TestCase):
    def test_html_build_and_js_syntax(self):
        bars = make_bars([100 + i * 0.8 for i in range(65)])
        meta = {
            "scan_time_bj": "2026-12-28 01:40",
            "latest_bar_date": "2026-12-24",
            "min_price": 5.0,
            "min_avg_vol": 500000,
            "min_dollar_vol": 20000000,
            "min_adr": 4.0,
            "effective_min_adr": 4.0,
            "relaxed_adr": False,
            "universe_count": 1500,
            "total_hits": 2,
            "markets": [scanner.analyze_market_light("QQQ", "纳指100", bars)],
        }
        item = {
            "symbol": "TEST",
            "exchange_sym": "NASDAQ:TEST",
            "name": "Test Corp",
            "type": "stock",
            "is_fund": False,
            "market_cap": 4320000000.0,
            "cap_tier": "中盘",
            "pe_ttm": 28.5,
            "rev_yoy": 35.2,
            "next_earnings": "2027-01-05",
            "earnings_soon": True,
            "sector_zh": "电子科技",
            "cn_name": "测试科技",
            "cn_org_name": "测试科技有限公司",
            "cn_industry": "半导体产品",
            "cn_profile": "测试科技是一家领先的半导体公司。",
            "found_date": "2015-03",
            "emp_num": 1200,
            "country": "United States 美国",
            "last_close": 151.2,
            "day_chg_pct": 1.5,
            "dollar_vol": 100000000,
            "adr_pct": 5.2,
            "perf_1m": 25.0,
            "perf_3m": 40.0,
            "perf_6m": 80.0,
            "in_1m": True,
            "in_3m": True,
            "in_6m": False,
            "lists_count": 2,
            "dist_ema10": 2.1,
            "bull_ma_stack": True,
            "is_surfing_setup": True,
            "surf_label": "紧绷踩10EMA",
            "pivot_high": 155.0,
            "leverage_tag": "",
            "btc_corr": 0.1,
            "btc_high_corr": False,
            "score": 88.5,
            "bars": bars,
            "ema10": scanner.compute_ema_series(bars, 10),
            "ema20": scanner.compute_ema_series(bars, 20),
            "sma50": scanner.compute_sma_series(bars, 50),
            "vol_ma20": 1000000,
        }
        etf_item = dict(
            item,
            symbol="METU",
            exchange_sym="NASDAQ:METU",
            name="Direxion Daily META Bull 2X ETF",
            type="fund",
            is_fund=True,
            market_cap=401210679.0,
            cap_tier="ETF",
            leverage_tag="2倍做多ETF",
            cn_name="二倍做多META ETF-Direxion",
            cn_org_name="二倍做多META ETF-Direxion",
            cn_industry="ETF/指数基金",
            cn_profile="ETF说明",
            score=70.0,
        )
        sample_catalog = [
            ["TEST", 0, "Test Corp", "测试科技", 151.2, 1.5, 100000, 4320, 38, "半导体产品", 25.0, 40.0, 80.0, 5.2, ""],
            ["AAPL", 0, "Apple Inc.", "苹果", 240.5, -0.4, 8500000, 3600000, 34, "消费电子", 3.1, 8.2, 12.4, 1.8, ""],
            ["SQQQ", 0, "ProShares UltraPro Short QQQ", "3倍做空纳指100ETF", 12.3, 1.1, 900000, 2100, 49, "美股ETF", -5.0, -10.0, -18.0, 4.5, "3倍反向做空ETF"],
        ]
        html = scanner.build_html_report(meta, [item, etf_item], catalog=sample_catalog)
        self.assertNotIn("\\$2,000万", html)
        self.assertIn("成交额≥$2,000万", html)
        self.assertIn("renderHeader();", html)
        # 夏令时/冬令时交易时间与全美股搜索
        self.assertIn('class="hours-bar"', html)
        self.assertIn("renderTradingHours", html)
        self.assertIn("夏令时", html)
        self.assertIn("冬令时", html)
        self.assertIn("夜盘", html)
        self.assertIn("维护停盘", html)
        self.assertIn("23/5", html)
        self.assertIn('id="catalogSearchWrap"', html)
        self.assertIn("未入选原因", html)
        # 已移除距10EMA 与英文 Yahoo 链接
        self.assertNotIn("距10EMA", html)
        self.assertNotIn("finance.yahoo.com", html)
        # 已加入市值/基金规模、中文详情弹窗、动态序号与中文外链
        self.assertIn("总市值", html)
        self.assertIn("基金规模", html)
        self.assertIn("market_cap_desc", html)
        self.assertIn("market_cap_asc", html)
        self.assertIn("rank-badge", html)
        self.assertIn("公司中文详情", html)
        self.assertIn('id="detailModal"', html)
        self.assertIn("quote.eastmoney.com/us/", html)
        self.assertNotIn("xueqiu.com/S/", html)
        self.assertNotIn("cn.tradingview.com/symbols/", html)
        self.assertIn("Cache-Control", html)
        # 已移除纳指/标普大盘状态栏
        self.assertNotIn('id="marketBar"', html)
        self.assertNotIn('class="mkt-card"', html)

        m_data = re.search(r'<script id="REPORT_DATA" type="application/json">(.*?)</script>', html, re.S)
        self.assertIsNotNone(m_data)
        parsed = json.loads(m_data.group(1).replace("<\\/", "</"))
        self.assertEqual(parsed["items"][0]["symbol"], "TEST")
        self.assertEqual(parsed["items"][0]["cn_name"], "测试科技")
        self.assertEqual(parsed["items"][1]["is_fund"], True)
        self.assertEqual(len(parsed["catalog"]), 3)
        self.assertEqual(parsed["catalog"][1][0], "AAPL")

        scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
        self.assertEqual(len(scripts), 1)
        node_bin = shutil.which("node")
        if node_bin:
            with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tf:
                tf.write(scripts[0])
                tpath = tf.name
            try:
                rc = subprocess.run([node_bin, "--check", tpath], capture_output=True, text=True)
                self.assertEqual(rc.returncode, 0, rc.stderr)
            finally:
                os.unlink(tpath)

            # 实际执行 JS 侧排序（缺失值垫底）、fmtCap、hasCjk、全美股搜索与序号重排验证
            js_test = r"""
const assert = require("assert");
const fmtCapMatch = SRC.match(/function fmtCap\(v\)\s*\{[\s\S]*?\n  \}/);
const hasCjkMatch = SRC.match(/function hasCjk\(s\)\s*\{[\s\S]*?\n  \}/);
const dispMatch = SRC.match(/function getDisplayCompName\(it\)\s*\{[\s\S]*?\n  \}/);
const sortMatch = SRC.match(/list\.sort\(function\(a, b\)\s*\{[\s\S]*?\n    \}\);/);
const catSearchMatch = SRC.match(/function searchCatalog\(qUpper, excludeSet\)\s*\{[\s\S]*?\n  \}/);
const nyClockMatch = SRC.match(/function getNyClockInfo\(nowDate\)\s*\{[\s\S]*?\n  \}/);
assert(fmtCapMatch && hasCjkMatch && dispMatch && sortMatch && catSearchMatch && nyClockMatch, "failed to extract JS helpers");
eval(fmtCapMatch[0] + "\n" + hasCjkMatch[0] + "\n" + dispMatch[0] + "\n" + nyClockMatch[0]);
// 23/5 交易时段验证（冬令时 EST = UTC-5）
assert.strictEqual(getNyClockInfo(new Date("2026-12-29T03:23:00Z")).statusText, "🌙 夜盘交易中"); // 周一 22:23 ET
assert.strictEqual(getNyClockInfo(new Date("2026-12-29T01:30:00Z")).statusText, "⏸ 每日维护停盘"); // 周一 20:30 ET
assert.strictEqual(getNyClockInfo(new Date("2026-12-29T10:00:00Z")).statusText, "🌅 盘前交易中"); // 周二 05:00 ET
assert.strictEqual(getNyClockInfo(new Date("2026-12-29T15:30:00Z")).statusText, "🟢 美股盘中交易中"); // 周二 10:30 ET
assert.strictEqual(getNyClockInfo(new Date("2026-12-29T22:00:00Z")).statusText, "🌆 盘后交易中"); // 周二 17:00 ET
assert.strictEqual(getNyClockInfo(new Date("2026-12-26T02:00:00Z")).statusText, "休市（周末）"); // 周五 21:00 ET
assert.strictEqual(getNyClockInfo(new Date("2026-12-28T02:30:00Z")).statusText, "🌙 夜盘交易中"); // 周日 21:30 ET
assert.strictEqual(getNyClockInfo(new Date("2026-12-29T03:23:00Z")).isDst, false);
assert.strictEqual(getNyClockInfo(new Date("2026-07-01T15:00:00Z")).isDst, true);
assert.strictEqual(fmtCap(null), "暂无");
assert.strictEqual(fmtCap(0), "暂无");
assert.strictEqual(fmtCap(3.4e12), "$3.40万亿");
assert.strictEqual(fmtCap(1.5e11), "$1500亿");
assert.strictEqual(fmtCap(4.32e9), "$43.2亿");
assert.strictEqual(fmtCap(5.2e7), "$5200万");
assert.strictEqual(getDisplayCompName({symbol:"NVDA", cn_name:"英伟达", name:"NVIDIA"}), "英伟达 · NVIDIA");
assert.strictEqual(getDisplayCompName({symbol:"AGLT", cn_name:"Agility Robotics Inc", name:"Agility Robotics, Inc."}), "Agility Robotics, Inc.");

const CATALOG = [
  ["AAPL", 0, "Apple Inc.", "苹果", 240, 0.5, 9000000, 3600000, 34, "消费电子", 3, 8, 12, 1.8, ""],
  ["AA", 1, "Alcoa Corp", "美国铝业", 40, 1.0, 200000, 9000, 34, "铝", 5, 10, 15, 3.5, ""],
  ["TEST", 0, "Test Corp", "测试科技", 150, 1.5, 100000, 4320, 38, "半导体", 25, 40, 80, 5.2, ""],
];
eval(catSearchMatch[0]);
const r1 = searchCatalog("AA", { TEST: true });
assert.strictEqual(r1.total, 2);
assert.strictEqual(r1.rows[0][0], "AA"); // 精确匹配优先
assert.strictEqual(r1.rows[1][0], "AAPL"); // 前缀匹配其次
const r2 = searchCatalog("苹果", {});
assert.strictEqual(r2.total, 1);
assert.strictEqual(r2.rows[0][0], "AAPL");

function runSort(arr, sortKey) {
  const list = arr.slice();
  const state = { sort: sortKey };
  eval(sortMatch[0]);
  return list.map((x, idx) => "#" + (idx + 1) + ":" + x.symbol);
}
const sample = [
  { symbol: "MISS", market_cap: null, score: 90 },
  { symbol: "BIG", market_cap: 5e11, score: 70 },
  { symbol: "ZERO", market_cap: 0, score: 85 },
  { symbol: "MID", market_cap: 5e9, score: 80 },
  { symbol: "SMALL", market_cap: 8e8, score: 75 },
];
assert.deepStrictEqual(runSort(sample, "market_cap_desc"), ["#1:BIG", "#2:MID", "#3:SMALL", "#4:MISS", "#5:ZERO"]);
assert.deepStrictEqual(runSort(sample, "market_cap_asc"), ["#1:SMALL", "#2:MID", "#3:BIG", "#4:MISS", "#5:ZERO"]);
assert.deepStrictEqual(runSort(sample, "score"), ["#1:MISS", "#2:ZERO", "#3:MID", "#4:SMALL", "#5:BIG"]);
console.log("JS_BEHAVIOR_OK");
"""
            node_run = subprocess.run(
                [node_bin, "-e", "const SRC = " + json.dumps(scripts[0]) + ";\n" + js_test],
                capture_output=True, text=True
            )
            self.assertEqual(node_run.returncode, 0, node_run.stderr)
            self.assertIn("JS_BEHAVIOR_OK", node_run.stdout)

        # NaN 必须被拒绝
        bad_item = dict(item, adr_pct=math.nan)
        with self.assertRaises(ValueError):
            scanner.build_html_report(meta, [bad_item])
        with self.assertRaises(ValueError):
            scanner.build_html_report(meta, [item], catalog=[["BAD", 0, "X", "", math.nan, 0, 0, 0, 0, "", 0, 0, 0, 0, ""]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
