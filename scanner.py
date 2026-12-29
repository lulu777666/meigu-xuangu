#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Qullamaggie（Kristjan Kullamägi）原版纯做多动量选股工具（适配币安真实美股）
（兼容 Python 3.9 标准库，零第三方依赖）

核心规则：
1. 全美股高流动性池（NASDAQ/NYSE/AMEX，股价≥$5，30日均量≥50万股，日成交额≥$2000万）
2. 分别计算 1M / 3M / 6M 涨幅排行榜，取各周期前 3%（约 50~90+ 只最强领头羊）
3. 精确计算 20 日 ADR%（平均每日振幅，TC2000 原版公式），要求 ADR% ≥ 4.0%（不足50只自动放宽至3.5%）
4. 趋势过滤：收盘价必须站稳 50 日均线（SMA50）之上，纯做多，自动过滤反向做空 ETF
5. 保留并醒目标红做多杠杆 ETF（如 TQQQ/SOXL/TSLL/NVDL/QLD 等）
6. 顶部提供 QQQ / SPY 大盘红绿灯（EMA10 / EMA20 / SMA50 趋势），标出「踩 10/20 EMA 蓄势」
7. 支持全屏连续翻图（←/→/空格）、⭐ 自选收藏（localStorage 持久化）与一键跳转 TradingView K 线
"""

import argparse
import datetime
import json
import math
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional, Set, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(SCRIPT_DIR, "data_cache")
OUTPUT_HTML = os.path.join(SCRIPT_DIR, "美股日线箱体选股报告.html")
INDEX_HTML = os.path.join(SCRIPT_DIR, "index.html")
BJ_TZ = datetime.timezone(datetime.timedelta(hours=8))

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
)

# 常见杠杆 / 反向 ETF 精准字典（做多杠杆标红保留，反向做空在纯做多版中过滤）
LEVERAGED_ETF_MAP: Dict[str, str] = {
    "TQQQ": "3倍做多ETF",
    "SQQQ": "3倍反向做空ETF",
    "SOXL": "3倍做多ETF",
    "SOXS": "3倍反向做空ETF",
    "SPXL": "3倍做多ETF",
    "SPXS": "3倍反向做空ETF",
    "UPRO": "3倍做多ETF",
    "SPXU": "3倍反向做空ETF",
    "SDS": "2倍反向做空ETF",
    "QID": "2倍反向做空ETF",
    "QLD": "2倍做多ETF",
    "SSO": "2倍做多ETF",
    "TSLL": "2倍做多ETF",
    "TSLQ": "2倍反向做空ETF",
    "TSLS": "1倍反向做空ETF",
    "TSLT": "2倍做多ETF",
    "TSLZ": "2倍反向做空ETF",
    "NVDL": "2倍做多ETF",
    "NVDX": "2倍做多ETF",
    "NVDS": "1.5倍反向做空ETF",
    "NVD": "2倍反向做空ETF",
    "NVDQ": "2倍反向做空ETF",
    "CONL": "2倍做多ETF",
    "CONI": "2倍反向做空ETF",
    "MSTU": "2倍做多ETF",
    "MSTX": "2倍做多ETF",
    "MSTZ": "2倍反向做空ETF",
    "LABU": "3倍做多ETF",
    "LABD": "3倍反向做空ETF",
    "TNA": "3倍做多ETF",
    "TZA": "3倍反向做空ETF",
    "UVXY": "1.5倍做多波动率",
    "UVIX": "2倍做多波动率",
    "SVXY": "0.5倍反向波动率",
    "BOIL": "2倍做多ETF",
    "KOLD": "2倍反向做空ETF",
    "YINN": "3倍做多ETF",
    "YANG": "3倍反向做空ETF",
    "KORU": "3倍做多ETF",
    "CWEB": "2倍做多ETF",
    "TMF": "3倍做多ETF",
    "TMV": "3倍反向做空ETF",
    "FNGU": "3倍做多ETF",
    "FNGD": "3倍反向做空ETF",
    "TECL": "3倍做多ETF",
    "TECS": "3倍反向做空ETF",
    "FAS": "3倍做多ETF",
    "FAZ": "3倍反向做空ETF",
    "GUSH": "2倍做多ETF",
    "DRIP": "2倍反向做空ETF",
    "UCO": "2倍做多ETF",
    "SCO": "2倍反向做空ETF",
    "MUU": "2倍做多ETF",
    "PLTU": "2倍做多ETF",
    "AMDL": "2倍做多ETF",
    "AMZU": "2倍做多ETF",
    "MSFU": "2倍做多ETF",
    "METU": "2倍做多ETF",
    "GGLL": "2倍做多ETF",
    "AAPU": "2倍做多ETF",
    "NUGT": "2倍做多ETF",
    "DUST": "2倍反向做空ETF",
    "JNUG": "2倍做多ETF",
    "JDST": "2倍反向做空ETF",
    "AGQ": "2倍做多ETF",
    "ZSL": "2倍反向做空ETF",
    "BITU": "2倍做多ETF",
    "SBIT": "2倍反向做空ETF",
    "SH": "1倍反向做空ETF",
    "PSQ": "1倍反向做空ETF",
    "DOG": "1倍反向做空ETF",
    "RWM": "1倍反向做空ETF",
    "SPDN": "1倍反向做空ETF",
    "USD": "2倍做多ETF",
    "ROM": "2倍做多ETF",
    "UYG": "2倍做多ETF",
    "ERX": "2倍做多ETF",
    "ERY": "2倍反向做空ETF",
    "DPST": "3倍做多ETF",
    "RETL": "3倍做多ETF",
    "NAIL": "3倍做多ETF",
    "CURE": "3倍做多ETF",
    "WEBL": "3倍做多ETF",
    "WEBS": "3倍反向做空ETF",
    "SOXX": "",
    "SNXX": "2倍做多ETF",
    "TSLG": "2倍做多ETF",
    "NVDG": "2倍做多ETF",
    "MSFL": "2倍做多ETF",
    "PLTZ": "2倍反向做空ETF",
    "IRE": "2倍做多ETF",
    "BITX": "2倍做多ETF",
    "ETHU": "2倍做多ETF",
    "ETHD": "2倍反向做空ETF",
    "MSTB": "2倍反向做空ETF",
    "CRDL": "2倍做多ETF",
    "UGL": "2倍做多ETF",
    "IONX": "2倍做多ETF",
    "RGTU": "2倍做多ETF",
    "QBTX": "2倍做多ETF",
    "SMCX": "2倍做多ETF",
    "SMST": "2倍反向做空ETF",
    "AVGU": "2倍做多ETF",
    "CRWU": "2倍做多ETF",
}

CRYPTO_PROXY_STOCKS = {
    "MSTR", "COIN", "MARA", "RIOT", "CLSK", "HUT", "BITF", "IREN",
    "HOOD", "CRCL", "IBIT", "FBTC", "BITO", "CONL", "MSTU", "MSTX",
    "MSTZ", "BMNR", "WULF", "CIFR", "BTBT", "BKKT", "CORZ", "BITU",
    "SBIT", "BITX", "ETHU", "ETHD", "CONI",
}

SECTOR_ZH_MAP: Dict[str, str] = {
    "Electronic Technology": "电子科技",
    "Technology Services": "科技服务",
    "Finance": "金融",
    "Health Technology": "医疗科技",
    "Health Services": "医疗服务",
    "Energy Minerals": "能源矿产",
    "Consumer Non-Durables": "必需消费",
    "Consumer Durables": "耐用品消费",
    "Consumer Services": "消费服务",
    "Retail Trade": "零售贸易",
    "Industrial Services": "工业服务",
    "Producer Manufacturing": "高端制造",
    "Process Industries": "加工工业",
    "Non-Energy Minerals": "有色金属/矿业",
    "Transportation": "交通运输",
    "Utilities": "公用事业",
    "Communications": "通信",
    "Commercial Services": "商业服务",
    "Distribution Services": "分销物流",
    "Miscellaneous": "综合/ETF",
}

POPULAR_ETF_CN_MAP: Dict[str, str] = {
    "SPY": "标普500ETF-SPDR",
    "QQQ": "纳指100ETF-Invesco",
    "IWM": "罗素2000ETF-iShares",
    "DIA": "道指ETF-SPDR",
    "VOO": "标普500ETF-Vanguard",
    "VTI": "全美股市ETF-Vanguard",
    "IVV": "标普500ETF-iShares",
    "QQQM": "纳指100迷你ETF",
    "TQQQ": "3倍做多纳指100ETF",
    "SQQQ": "3倍做空纳指100ETF",
    "QLD": "2倍做多纳指100ETF",
    "QID": "2倍做空纳指100ETF",
    "SSO": "2倍做多标普500ETF",
    "SDS": "2倍做空标普500ETF",
    "SPXL": "3倍做多标普500ETF",
    "SPXS": "3倍做空标普500ETF",
    "UPRO": "3倍做多标普500",
    "SPXU": "3倍做空标普500",
    "SOXL": "3倍做多半导体ETF",
    "SOXS": "3倍做空半导体ETF",
    "SOXX": "半导体ETF-iShares",
    "SMH": "芯片半导体ETF-VanEck",
    "USD": "2倍做多半导体ETF",
    "TSLL": "2倍做多特斯拉ETF",
    "TSLQ": "2倍做空特斯拉ETF",
    "TSLT": "2倍做多特斯拉",
    "TSLS": "1倍做空特斯拉",
    "TSLZ": "2倍做空特斯拉",
    "NVDL": "2倍做多英伟达ETF",
    "NVDX": "2倍做多英伟达",
    "NVDS": "1.5倍做空英伟达",
    "NVDQ": "2倍做空英伟达",
    "CONL": "2倍做多CoinbaseETF",
    "CONI": "2倍做空Coinbase",
    "MSTU": "2倍做多MSTR",
    "MSTX": "2倍做多MSTR",
    "MSTZ": "2倍做空MSTR",
    "PLTU": "2倍做多Palantir",
    "PLTZ": "2倍做空Palantir",
    "AMDL": "2倍做多AMD",
    "METU": "2倍做多Meta",
    "GGLL": "2倍做多谷歌",
    "AMZU": "2倍做多亚马逊",
    "MSFU": "2倍做多微软",
    "AAPU": "2倍做多苹果",
    "AVGU": "2倍做多博通",
    "GLD": "黄金ETF-SPDR",
    "IAU": "黄金ETF-iShares",
    "UGL": "2倍做多黄金ETF",
    "SLV": "白银ETF-iShares",
    "AGQ": "2倍做多白银ETF",
    "ZSL": "2倍做空白银ETF",
    "GDX": "金矿ETF-VanEck",
    "GDXJ": "小型金矿ETF",
    "NUGT": "2倍做多金矿ETF",
    "DUST": "2倍做空金矿ETF",
    "USO": "原油ETF-USCF",
    "UCO": "2倍做多原油ETF",
    "SCO": "2倍做空原油ETF",
    "BOIL": "2倍做多天然气ETF",
    "KOLD": "2倍做空天然气ETF",
    "TLT": "20年以上美债ETF",
    "TMF": "3倍做多20年美债",
    "TMV": "3倍做空20年美债",
    "HYG": "高收益债ETF",
    "SHV": "超短期美债ETF",
    "SGOV": "0-3月美债ETF",
    "IBIT": "贝莱德比特币现货ETF",
    "FBTC": "富达比特币现货ETF",
    "BITO": "比特币期货ETF",
    "BITU": "2倍做多比特币ETF",
    "SBIT": "2倍做空比特币ETF",
    "BITX": "2倍做多比特币期货",
    "ETHA": "贝莱德以太坊现货ETF",
    "ETHU": "2倍做多以太坊ETF",
    "ETHD": "2倍做空以太坊ETF",
    "ARKK": "方舟创新ETF",
    "KWEB": "中概互联ETF",
    "FXI": "中国大盘股ETF",
    "ASHR": "沪深300ETF-Xtrackers",
    "YINN": "3倍做多富时中国",
    "YANG": "3倍做空富时中国",
    "CWEB": "2倍做多中概互联",
    "EEM": "新兴市场ETF-iShares",
    "EFA": "发达市场ETF-iShares",
    "EWJ": "日本ETF-iShares",
    "EWY": "韩国ETF-iShares",
    "KORU": "3倍做多韩国ETF",
    "XLF": "金融行业ETF",
    "XLE": "能源行业ETF",
    "XLK": "科技行业ETF",
    "XLV": "医疗行业ETF",
    "XLI": "工业行业ETF",
    "XLP": "必需消费ETF",
    "XLY": "可选消费ETF",
    "XLU": "公用事业ETF",
    "XLB": "原材料行业ETF",
    "XLC": "通信服务ETF",
    "XLRE": "房地产行业ETF",
    "XBI": "生物科技ETF-SPDR",
    "LABU": "3倍做多生物科技",
    "LABD": "3倍做空生物科技",
    "TNA": "3倍做多罗素2000",
    "TZA": "3倍做空罗素2000",
    "FNGU": "3倍做多FANG+",
    "FNGD": "3倍做空FANG+",
    "TECL": "3倍做多科技ETF",
    "TECS": "3倍做空科技ETF",
    "FAS": "3倍做多金融ETF",
    "FAZ": "3倍做空金融ETF",
    "UVXY": "1.5倍做多恐慌指数",
    "UVIX": "2倍做多恐慌指数",
    "SVXY": "0.5倍做空恐慌指数",
    "SCHD": "高股息美股ETF",
    "JEPI": "摩根大通备兑收益ETF",
    "JEPQ": "纳指备兑收益ETF",
    "IGV": "软件科技ETF-iShares",
    "SMCX": "2倍做多超微电脑",
    "MUU": "2倍做多美光科技",
    "IONX": "2倍做多IonQ",
    "RGTU": "2倍做多Rigetti",
    "QBTX": "2倍做多QBTS",
    "SH": "1倍做空标普500",
    "PSQ": "1倍做空纳指100",
    "RWM": "1倍做空罗素2000",
    "DOG": "1倍做空道指",
}


def safe_float(val: Any) -> Optional[float]:
    """安全将值转为有限浮点数，None/NaN/Inf/异常统一返回 None"""
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
    except (ValueError, TypeError):
        return None
    if math.isnan(f) or math.isinf(f):
        return None
    return f


def has_cjk(text: str) -> bool:
    """判断文本是否包含中文汉字"""
    return bool(re.search(r"[\u4e00-\u9fff]", str(text or "")))


def classify_market_cap(cap: Optional[float], is_fund: bool) -> str:
    """按美股常见口径划分市值/规模档位"""
    if is_fund:
        return "ETF"
    c = safe_float(cap)
    if c is None or c <= 0:
        return ""
    if c >= 200_000_000_000.0:
        return "超大盘"
    if c >= 10_000_000_000.0:
        return "大盘"
    if c >= 2_000_000_000.0:
        return "中盘"
    return "小盘"


def format_earnings_info(ts: Optional[float], now_bj: datetime.datetime) -> Tuple[str, bool]:
    """将下次财报 Unix 时间戳转为北京时间日期，并判断是否处于 14 天内"""
    t = safe_float(ts)
    if t is None or t <= 946684800 or t > 4102444800:
        return "", False
    try:
        dt = datetime.datetime.fromtimestamp(t, tz=BJ_TZ)
    except (OSError, OverflowError, ValueError):
        return "", False
    days = (dt.date() - now_bj.date()).days
    return dt.strftime("%Y-%m-%d"), (0 <= days <= 14)


def fmt_cap_zh(cap: Optional[float]) -> str:
    """Python 侧格式化美元市值/基金规模，用于 ETF 自动中文说明"""
    v = safe_float(cap)
    if v is None or v <= 0:
        return ""
    if v >= 1e12:
        return f"${v / 1e12:.2f}万亿"
    if v >= 1e11:
        return f"${v / 1e8:.0f}亿"
    if v >= 1e8:
        return f"${v / 1e8:.1f}亿"
    if v >= 1e4:
        return f"${v / 1e4:.0f}万"
    return f"${round(v)}"


def build_etf_cn_profile(
    symbol: str,
    cn_name: str,
    en_name: str,
    leverage_tag: str,
    market_cap: Optional[float],
) -> str:
    """为缺乏 F10 简介的美股 ETF / ETN 生成清晰中文说明"""
    display = cn_name if (cn_name and has_cjk(cn_name)) else (en_name or symbol)
    size_txt = fmt_cap_zh(market_cap)
    parts = [f"「{display}」（代码：{symbol}）是一只在美国交易所挂牌交易的基金/票据（ETF/ETN）。"]
    if size_txt:
        parts.append(f"当前基金规模约 {size_txt}。")
    if leverage_tag:
        parts.append(
            f"该标的属于【{leverage_tag}】，通常按日追踪标的资产涨跌幅的相应倍数，"
            "波动幅度显著高于正股，且震荡行情中存在复利/波动损耗风险，更适合短线波段快进快出，不宜长期死拿。"
        )
    else:
        parts.append("该基金追踪一篮子股票或特定指数，可像普通股票一样在交易时段直接买入做多，分散单一公司风险。")
    parts.append("如需查看实时持仓、费率或更多行情，可点击下方「东方财富中文行情」或「雪球中文讨论」。")
    return "".join(parts)


def http_post_json(url: str, payload: Dict[str, Any], timeout: int = 25) -> Any:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_us_universe(
    min_price: float = 5.0,
    min_avg_vol: float = 500000.0,
    min_dollar_vol: float = 20000000.0,
) -> List[Dict[str, Any]]:
    """从 TradingView Scanner 获取全美股活跃股票与 ETF"""
    payload = {
        "filter": [
            {"left": "type", "operation": "in_range", "right": ["stock", "dr", "fund"]},
            {"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]},
            {"left": "close", "operation": "egreater", "right": min_price},
            {"left": "average_volume_30d_calc", "operation": "egreater", "right": min_avg_vol},
            {"left": "Value.Traded", "operation": "egreater", "right": min_dollar_vol},
        ],
        "options": {"lang": "en"},
        "markets": ["america"],
        "symbols": {"query": {"types": []}, "tickers": []},
        "columns": [
            "name", "description", "close", "change", "volume",
            "average_volume_30d_calc", "Value.Traded", "market_cap_basic",
            "type", "subtype", "sector",
            "Perf.1M", "Perf.3M", "Perf.6M",
            "SMA50", "EMA10", "EMA20", "ATR",
            "aum", "industry", "price_earnings_ttm",
            "earnings_release_next_date", "total_revenue_yoy_growth_ttm",
        ],
        "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
        "range": [0, 3500],
    }
    resp = http_post_json("https://scanner.tradingview.com/america/scan", payload, timeout=25)
    total = resp.get("totalCount", 0)
    rows: List[Dict[str, Any]] = []
    for item in resp.get("data", []):
        d = item.get("d", [])
        if len(d) < 23:
            continue
        sym = str(d[0] or "").upper()
        if not sym:
            continue
        rows.append({
            "symbol": sym,
            "exchange_sym": str(item.get("s") or sym),
            "name": str(d[1] or sym),
            "close": safe_float(d[2]),
            "change": safe_float(d[3]),
            "volume": safe_float(d[4]),
            "avg_vol_30d": safe_float(d[5]),
            "dollar_vol": float(safe_float(d[6]) or 0.0),
            "market_cap": safe_float(d[7]),
            "type": str(d[8] or ""),
            "subtype": str(d[9] or ""),
            "sector": str(d[10] or ""),
            "perf_1m": safe_float(d[11]),
            "perf_3m": safe_float(d[12]),
            "perf_6m": safe_float(d[13]),
            "sma50_tv": safe_float(d[14]),
            "ema10_tv": safe_float(d[15]),
            "ema20_tv": safe_float(d[16]),
            "atr_tv": safe_float(d[17]),
            "aum": safe_float(d[18]),
            "industry": str(d[19] or ""),
            "pe_ttm": safe_float(d[20]),
            "next_earnings_ts": safe_float(d[21]),
            "rev_yoy": safe_float(d[22]),
        })
    print(
        f"[1/3] 全美股活跃池获取成功：共匹配 {total} 只（拉取 {len(rows)} 只，"
        f"门槛：股价≥${min_price:g} / 日成交额≥${min_dollar_vol/1e6:g}M / 30日均量≥{min_avg_vol/1e3:g}k股）"
    )
    return rows


def detect_leverage_tag(symbol: str, name: str, asset_type: str) -> str:
    """识别杠杆 / 反向 ETF（做多杠杆标红保留，反向做空在纯做多版中过滤）"""
    sym = symbol.upper()
    if sym in LEVERAGED_ETF_MAP:
        return LEVERAGED_ETF_MAP[sym]

    if asset_type != "fund":
        return ""

    low = (name or "").lower()
    is_inverse = bool(re.search(r"\b(bear|inverse|short|ultrashort)\b", low))

    mult = ""
    if re.search(r"\b3x\b|ultrapro|triple", low):
        mult = "3倍"
    elif re.search(r"\b2x\b|\bultra\b|ultrashort|double|2x\s+long|2x\s+daily", low):
        mult = "2倍"
    elif re.search(r"1\.5x|1\.75x", low):
        mult = "1.5倍"

    if "ultra-short" in low or "ultra short" in low or "ultrashort" in low:
        if any(w in low for w in ("bond", "treasury", "income", "duration", "cash", "money", "bill")):
            if not re.search(r"\b(2x|3x|1\.5x|bear|inverse)\b", low):
                return ""
    if "short-term" in low or "short term" in low or "short duration" in low:
        if not re.search(r"\b(2x|3x|1\.5x|bear|inverse)\b", low):
            return ""
    if "treasury" in low and "short" in low and not re.search(r"\b(2x|3x|bear|inverse)\b", low):
        return ""

    if mult and is_inverse:
        return f"{mult}反向做空ETF"
    if mult:
        return f"{mult}做多ETF"
    if is_inverse:
        return "反向做空ETF"
    return ""


def is_inverse_etf(leverage_tag: str) -> bool:
    return ("反向" in leverage_tag) or ("做空" in leverage_tag)


def build_qullamaggie_candidates(rows: List[Dict[str, Any]], top_pct: float = 0.03) -> Tuple[List[Dict[str, Any]], int]:
    """按 1M / 3M / 6M 涨幅百分位排名海选各周期 Top 3%（最少各 40 只）"""
    def compute_ranks(field: str) -> Tuple[Dict[str, float], Set[str]]:
        valid = [r for r in rows if r.get(field) is not None and not math.isnan(float(r[field]))]
        valid.sort(key=lambda x: float(x[field]), reverse=True)
        n = len(valid)
        rank_pct_map: Dict[str, float] = {}
        top_k = max(40, int(n * top_pct)) if n > 0 else 0
        top_set: Set[str] = set()
        for idx, r in enumerate(valid):
            sym = r["symbol"]
            pct = (1.0 - idx / max(1, n)) * 100.0
            rank_pct_map[sym] = round(pct, 1)
            if idx < top_k:
                top_set.add(sym)
        return rank_pct_map, top_set

    r1_map, t1_set = compute_ranks("perf_1m")
    r3_map, t3_set = compute_ranks("perf_3m")
    r6_map, t6_set = compute_ranks("perf_6m")

    union_syms = t1_set | t3_set | t6_set
    candidates: List[Dict[str, Any]] = []
    excluded_inverse = 0

    for r in rows:
        sym = r["symbol"]
        if sym not in union_syms:
            continue

        lev_tag = detect_leverage_tag(sym, r["name"], r["type"])
        if is_inverse_etf(lev_tag):
            excluded_inverse += 1
            continue

        c = r.get("close")
        s50 = r.get("sma50_tv")
        atr = r.get("atr_tv")
        if not c or c <= 0:
            continue

        # 预筛剔除明显在 50 日均线下方或极低波动的死鱼股
        if s50 is not None and c < s50 * 0.99:
            continue
        atr_pct = (atr / c * 100.0) if (atr and c > 0) else 0.0
        if atr is not None and atr_pct < 2.5:
            continue

        rc = dict(r)
        rc["leverage_tag"] = lev_tag
        rc["in_1m"] = sym in t1_set
        rc["in_3m"] = sym in t3_set
        rc["in_6m"] = sym in t6_set
        rc["rank_1m_pct"] = r1_map.get(sym)
        rc["rank_3m_pct"] = r3_map.get(sym)
        rc["rank_6m_pct"] = r6_map.get(sym)
        rc["lists_count"] = int(rc["in_1m"]) + int(rc["in_3m"]) + int(rc["in_6m"])
        candidates.append(rc)

    print(
        f"[2/3] 三周期涨幅前 {top_pct*100:.0f}% 海选完成："
        f"合并去重 {len(union_syms)} 只 → 剔除反向做空ETF({excluded_inverse}只)与弱势股后剩 {len(candidates)} 只待精算"
    )
    return candidates, excluded_inverse


def clean_yahoo_chart_json(data: Any) -> Optional[List[Dict[str, Any]]]:
    """清洗 Yahoo Finance chart JSON，过滤脏数据并按日期升序去重"""
    if not isinstance(data, dict):
        return None
    results = data.get("chart", {}).get("result")
    if not results:
        return None
    res = results[0]
    ts_list = res.get("timestamp") or []
    quotes = (res.get("indicators", {}).get("quote") or [{}])[0]
    opens = quotes.get("open") or []
    highs = quotes.get("high") or []
    lows = quotes.get("low") or []
    closes = quotes.get("close") or []
    vols = quotes.get("volume") or []

    bars_by_date: Dict[str, Dict[str, Any]] = {}
    for i in range(len(ts_list)):
        if i >= len(opens) or i >= len(highs) or i >= len(lows) or i >= len(closes) or i >= len(vols):
            continue
        o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
        if o is None or h is None or l is None or c is None or v is None:
            continue
        try:
            of, hf, lf, cf, vi = float(o), float(h), float(l), float(c), int(v)
        except (ValueError, TypeError):
            continue
        if any(math.isnan(x) or math.isinf(x) for x in (of, hf, lf, cf)):
            continue
        if of <= 0 or cf <= 0 or hf <= 0 or lf <= 0 or lf > hf or vi < 0:
            continue
        dt = datetime.datetime.fromtimestamp(ts_list[i], tz=datetime.timezone.utc)
        date_str = dt.strftime("%Y-%m-%d")
        bars_by_date[date_str] = {
            "date": date_str,
            "o": round(of, 4),
            "h": round(hf, 4),
            "l": round(lf, 4),
            "c": round(cf, 4),
            "v": vi,
        }
    if not bars_by_date:
        return None
    return [bars_by_date[k] for k in sorted(bars_by_date.keys())]


def fetch_yahoo_klines(symbol: str, retries: int = 3) -> Optional[List[Dict[str, Any]]]:
    """拉取 Yahoo Finance 6 个月真实日线 K 线并清洗（短 UA + query1/query2 兜底 + 指数退避）"""
    yf_sym = symbol.replace(".", "-")
    hosts = ("query1.finance.yahoo.com", "query2.finance.yahoo.com")
    last_err: Optional[Exception] = None
    for attempt in range(retries + 1):
        host = hosts[(hash(yf_sym) + attempt) % 2]
        url = f"https://{host}/v8/finance/chart/{yf_sym}?interval=1d&range=6mo"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return clean_yahoo_chart_json(data)
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(2 ** attempt)
    if last_err is not None:
        print(f"        [失败] {symbol}: {last_err}")
    return None


def load_or_fetch_klines(
    symbols: List[str],
    force_refresh: bool = False,
) -> Dict[str, List[Dict[str, Any]]]:
    """带北京时间当日缓存的并发日线拉取"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    today_str = datetime.datetime.now(BJ_TZ).strftime("%Y-%m-%d")
    cache_path = os.path.join(CACHE_DIR, f"klines_{today_str}.json")

    cached_data: Dict[str, List[Dict[str, Any]]] = {}
    if not force_refresh and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached_data = json.load(f)
            print(f"      检测到今日缓存：{os.path.basename(cache_path)}（已有 {len(cached_data)} 只数据）")
        except Exception:
            cached_data = {}

    full_list = ["QQQ", "SPY", "BTC-USD"] + symbols
    need_fetch = [s for s in full_list if s not in cached_data]
    if need_fetch:
        t0 = time.time()
        print(f"      正在并发拉取 {len(need_fetch)} 只真实日线 K 线（含 QQQ / SPY / BTC-USD）...")
        ok_count = 0
        fail_count = 0
        with ThreadPoolExecutor(max_workers=8) as ex:
            future_map = {ex.submit(fetch_yahoo_klines, sym, 3): sym for sym in need_fetch}
            done = 0
            for fut in as_completed(future_map):
                sym = future_map[fut]
                done += 1
                try:
                    bars = fut.result()
                except Exception:
                    bars = None
                if bars:
                    cached_data[sym] = bars
                    ok_count += 1
                else:
                    fail_count += 1
                if done % 50 == 0 or done == len(need_fetch):
                    print(f"      进度：{done}/{len(need_fetch)}（成功 {ok_count}，失败 {fail_count}）")

        print(f"      日线拉取完成，耗时 {time.time() - t0:.1f} 秒")
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(cached_data, f, ensure_ascii=False)
        except Exception as exc:
            print(f"[警告] 写入缓存失败：{exc}")

    return cached_data


def _pick_em_f10_row(rows: List[Dict[str, Any]], sym: str, ex_suffix: str) -> Optional[Dict[str, Any]]:
    """从东方财富 F10 批量返回中按交易所后缀优先精确匹配"""
    if not rows:
        return None
    target_code = f"{sym}.{ex_suffix}" if ex_suffix else ""
    if target_code:
        for r in rows:
            if str(r.get("SECUCODE") or "").upper() == target_code:
                return r
    for r in rows:
        sc = str(r.get("SECUCODE") or "").upper()
        if sc.endswith((".O", ".N", ".A")):
            return r
    return rows[0]


def _fetch_em_etf_cn_name(sym: str, ex_name: str) -> str:
    """使用东方财富 push2 接口为 ETF / 未命中个股获取中文名称"""
    ex_to_mkt = {"NASDAQ": "105", "NYSE": "106", "AMEX": "107"}
    pref = ex_to_mkt.get(ex_name.upper(), "105")
    order = [pref] + [m for m in ("105", "106", "107") if m != pref]
    for mkt in order:
        url = (
            f"https://push2.eastmoney.com/api/qt/stock/get?"
            f"secid={mkt}.{urllib.parse.quote(sym)}&fields=f57,f58,f116,f127"
        )
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8-sig", errors="ignore"))
            row = data.get("data") or {}
            name = str(row.get("f58") or "").strip()
            if name and name != "-" and str(row.get("f57") or "").upper() == sym.upper():
                return name
        except Exception:
            continue
    return ""


def fetch_cn_profiles(
    items_meta: List[Dict[str, Any]],
    force_refresh: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """批量获取美股中文简称、中文细分行业与中文公司概况（带北京时间当日缓存与容错）"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    today_str = datetime.datetime.now(BJ_TZ).strftime("%Y-%m-%d")
    cache_path = os.path.join(CACHE_DIR, f"cn_profiles_{today_str}.json")

    profiles: Dict[str, Dict[str, Any]] = {}
    if not force_refresh and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                profiles = loaded
        except Exception:
            profiles = {}

    missing = [m for m in items_meta if m["symbol"] not in profiles]
    if not missing:
        return profiles

    ex_suffix_map = {"NASDAQ": "O", "NYSE": "N", "AMEX": "A"}
    cols = (
        "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,ORG_NAME,BELONG_INDUSTRY,"
        "FOUND_DATE,BELONG_MARKET,EMP_NUM,COUNTRY,ORG_WEB,ORG_PROFILE"
    )
    meta_by_sym = {m["symbol"]: m for m in missing}
    missing_syms = [m["symbol"] for m in missing]
    f10_hits = 0

    for i in range(0, len(missing_syms), 50):
        batch = missing_syms[i:i + 50]
        in_list = ",".join('"' + s.replace('"', "") + '"' for s in batch)
        flt = urllib.parse.quote(f"(SECURITY_CODE in ({in_list}))")
        url = (
            "https://datacenter.eastmoney.com/securities/api/data/v1/get?"
            f"reportName=RPT_USF10_INFO_ORGPROFILE&columns={cols}&pageSize=200&filter={flt}"
        )
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8-sig", errors="ignore"))
            rows = (data.get("result") or {}).get("data") or []
            grouped: Dict[str, List[Dict[str, Any]]] = {}
            for r in rows:
                sc = str(r.get("SECURITY_CODE") or "").upper()
                if sc:
                    grouped.setdefault(sc, []).append(r)

            for sym in batch:
                cand_rows = grouped.get(sym.upper())
                if not cand_rows:
                    continue
                ex_name = str(meta_by_sym[sym].get("exchange_sym") or "").split(":")[0].upper()
                chosen = _pick_em_f10_row(cand_rows, sym.upper(), ex_suffix_map.get(ex_name, ""))
                if not chosen:
                    continue
                prof_txt = re.sub(r"\s+", " ", str(chosen.get("ORG_PROFILE") or "")).strip()
                emp_raw = chosen.get("EMP_NUM")
                emp_val: Any = ""
                if emp_raw is not None and str(emp_raw).strip() != "":
                    try:
                        emp_val = int(float(emp_raw))
                    except (ValueError, TypeError):
                        emp_val = str(emp_raw).strip()
                profiles[sym] = {
                    "cn_abbr": str(chosen.get("SECURITY_NAME_ABBR") or "").strip(),
                    "cn_org_name": str(chosen.get("ORG_NAME") or "").strip(),
                    "cn_industry": str(chosen.get("BELONG_INDUSTRY") or "").strip(),
                    "cn_profile": prof_txt,
                    "found_date": str(chosen.get("FOUND_DATE") or "").strip(),
                    "emp_num": emp_val,
                    "country": str(chosen.get("COUNTRY") or "").strip(),
                }
                f10_hits += 1
        except Exception as exc:
            print(f"[警告] 获取东方财富 F10 中文简介失败（批次 {i // 50 + 1}）：{exc}")

    # 第二步：对未命中的标的（主要是 ETF / ETN）查 push2 获取中文名称
    still_missing = [m for m in missing if m["symbol"] not in profiles]
    etf_hits = 0
    if still_missing:
        with ThreadPoolExecutor(max_workers=6) as ex:
            fut_map = {}
            for m in still_missing:
                ex_name = str(m.get("exchange_sym") or "").split(":")[0].upper()
                fut_map[ex.submit(_fetch_em_etf_cn_name, m["symbol"], ex_name)] = m
            for fut in as_completed(fut_map):
                m = fut_map[fut]
                sym = m["symbol"]
                try:
                    cn_abbr = fut.result()
                except Exception:
                    cn_abbr = ""
                if cn_abbr:
                    etf_hits += 1
                    profiles[sym] = {
                        "cn_abbr": cn_abbr,
                        "cn_org_name": cn_abbr,
                        "cn_industry": "ETF/指数基金" if m.get("type") == "fund" else "",
                        "cn_profile": "",
                        "found_date": "",
                        "emp_num": "",
                        "country": "",
                    }

    print(
        f"      中文资料同步完成：F10个股详情命中 {f10_hits} 只，"
        f"ETF/兜底中文名命中 {etf_hits} 只（总计覆盖 {len([m for m in items_meta if m['symbol'] in profiles])}/{len(items_meta)} 只）"
    )
    try:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(profiles, f, ensure_ascii=False)
    except Exception as exc:
        print(f"[警告] 写入中文资料缓存失败：{exc}")

    return profiles


def compute_ema_series(bars: List[Dict[str, Any]], period: int) -> List[Optional[float]]:
    """计算指数移动平均线 EMA"""
    out: List[Optional[float]] = []
    if len(bars) < period:
        return [None] * len(bars)
    k = 2.0 / (period + 1.0)
    sma_init = sum(b["c"] for b in bars[:period]) / period
    for i in range(period - 1):
        out.append(None)
    ema = sma_init
    out.append(round(ema, 4))
    for i in range(period, len(bars)):
        ema = bars[i]["c"] * k + ema * (1.0 - k)
        out.append(round(ema, 4))
    return out


def compute_sma_series(bars: List[Dict[str, Any]], period: int) -> List[Optional[float]]:
    """计算简单移动平均线 SMA"""
    out: List[Optional[float]] = []
    acc = 0.0
    for i, b in enumerate(bars):
        acc += b["c"]
        if i >= period:
            acc -= bars[i - period]["c"]
        if i >= period - 1:
            out.append(round(acc / period, 4))
        else:
            out.append(None)
    return out


def calc_adr_pct(bars: List[Dict[str, Any]], period: int = 20) -> float:
    """Qullamaggie TC2000 原版 ADR%（20日平均每日振幅百分比）：mean((H/L - 1) * 100)"""
    seg = bars[-period:] if len(bars) >= period else bars
    ratios = [(b["h"] / b["l"] - 1.0) * 100.0 for b in seg if b["l"] > 0]
    if not ratios:
        return 0.0
    return round(sum(ratios) / len(ratios), 2)


def calc_btc_correlation(
    stock_bars: List[Dict[str, Any]],
    btc_returns: Dict[str, float],
    lookback: int = 60,
) -> Optional[float]:
    if len(stock_bars) < 25 or not btc_returns:
        return None
    pairs: List[Tuple[float, float]] = []
    for i in range(1, len(stock_bars)):
        d = stock_bars[i]["date"]
        if d not in btc_returns:
            continue
        prev_c = stock_bars[i - 1]["c"]
        curr_c = stock_bars[i]["c"]
        if prev_c <= 0:
            continue
        pairs.append(((curr_c - prev_c) / prev_c, btc_returns[d]))
    if len(pairs) < 20:
        return None
    pairs = pairs[-lookback:]
    n = len(pairs)
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return round(num / (dx * dy), 3)


def analyze_market_light(symbol: str, label: str, bars: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """计算 QQQ / SPY 大盘天气红绿灯（10 EMA / 20 EMA / 50 SMA）"""
    if not bars or len(bars) < 55:
        return {"symbol": symbol, "label": label, "light": "yellow", "status": "数据不足", "desc": "暂未获取到足够日线"}

    ema10 = compute_ema_series(bars, 10)
    ema20 = compute_ema_series(bars, 20)
    sma50 = compute_sma_series(bars, 50)
    c = bars[-1]["c"]
    prev_c = bars[-2]["c"]
    chg = (c - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0
    e10 = ema10[-1] or c
    e10_prev = ema10[-4] or e10
    e20 = ema20[-1] or c
    s50 = sma50[-1] or c

    e10_rising = e10 >= e10_prev
    if c > e10 and e10 > e20 and e10_rising:
        light, status, desc = "green", "绿灯 · 适合积极做多", "价格在 10 EMA 上方且 10>20 向上发散"
    elif c < e20 and e10 < e20:
        light, status, desc = "red", "红灯 · 弱势防守/少做", "价格跌破 20 EMA 且 10<20 向下拐头"
    else:
        light, status, desc = "yellow", "黄灯 · 谨慎精选", "大盘震荡过渡，优先盯紧最紧绷的龙头"

    return {
        "symbol": symbol,
        "label": label,
        "date": bars[-1]["date"],
        "close": round(c, 2),
        "chg_pct": round(chg, 2),
        "ema10": round(e10, 2),
        "ema20": round(e20, 2),
        "sma50": round(s50, 2),
        "dist_e10": round((c - e10) / e10 * 100.0, 2) if e10 > 0 else 0.0,
        "dist_e20": round((c - e20) / e20 * 100.0, 2) if e20 > 0 else 0.0,
        "light": light,
        "status": status,
        "desc": desc,
    }


def evaluate_surfing_setup(
    bars: List[Dict[str, Any]],
    ema10: List[Optional[float]],
    ema20: List[Optional[float]],
    sma50: List[Optional[float]],
    adr_pct: float,
) -> Tuple[bool, Optional[float], str]:
    """判定是否正在「踩 10/20 EMA 蓄势整理（冲浪）」，并计算近期突破关注位"""
    last_c = bars[-1]["c"]
    e10 = ema10[-1]
    e20 = ema20[-1]
    s50 = sma50[-1]
    if e10 is None or e20 is None or s50 is None or e10 <= 0 or e20 <= 0:
        return False, None, ""

    bull_ma = (e10 >= e20 * 0.995) and (e20 > s50)
    dist_e10 = (last_c - e10) / e10
    dist_e20 = (last_c - e20) / e20
    near_e10 = -0.035 <= dist_e10 <= 0.06
    near_e20 = -0.025 <= dist_e20 <= 0.05

    high_20d = max(b["h"] for b in bars[-20:])
    dd_20d = (high_20d - last_c) / high_20d if high_20d > 0 else 1.0

    # 近期振幅收缩
    recent5 = bars[-5:]
    adr5 = sum((b["h"] / b["l"] - 1.0) * 100.0 for b in recent5 if b["l"] > 0) / len(recent5)
    tight = adr5 < adr_pct * 0.95

    pivot_high = round(max(b["h"] for b in bars[-10:]), 4)
    is_surfing = bull_ma and (near_e10 or near_e20) and (0.0 <= dd_20d <= 0.16)
    if is_surfing:
        if tight and near_e10:
            label = "紧绷踩10EMA"
        elif near_e10:
            label = "踩10EMA蓄势"
        else:
            label = "踩20EMA蓄势"
        return True, pivot_high, label
    return False, None, ""


def fetch_us_cn_names_bulk(force_refresh: bool = False) -> Dict[str, Tuple[str, str]]:
    """批量拉取全美股东方财富中文简称与细分行业（带北京时间当日缓存与容错）"""
    os.makedirs(CACHE_DIR, exist_ok=True)
    today_str = datetime.datetime.now(BJ_TZ).strftime("%Y-%m-%d")
    cache_path = os.path.join(CACHE_DIR, f"us_cn_names_{today_str}.json")

    if not force_refresh and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if isinstance(cached, dict) and cached:
                out_cached: Dict[str, Tuple[str, str]] = {}
                for k, v in cached.items():
                    if isinstance(v, (list, tuple)) and len(v) >= 2:
                        out_cached[str(k).upper()] = (str(v[0] or ""), str(v[1] or ""))
                print(f"      检测到全美股中文名缓存：{os.path.basename(cache_path)}（{len(out_cached)} 条）")
                return out_cached
        except Exception:
            pass

    base_url = (
        "https://datacenter.eastmoney.com/securities/api/data/v1/get?"
        "reportName=RPT_USF10_INFO_ORGPROFILE&"
        "columns=SECURITY_CODE,SECURITY_NAME_ABBR,BELONG_INDUSTRY&pageSize=500&pageNumber="
    )

    def fetch_page(pn: int) -> Tuple[List[Dict[str, Any]], int]:
        for attempt in range(3):
            try:
                req = urllib.request.Request(f"{base_url}{pn}", headers={"User-Agent": USER_AGENT})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8-sig", errors="ignore"))
                res = data.get("result") or {}
                return (res.get("data") or []), int(res.get("pages") or 1)
            except Exception:
                if attempt < 2:
                    time.sleep(0.6 if attempt == 0 else 1.5)
        return [], 0

    try:
        t0 = time.time()
        first_rows, total_pages = fetch_page(1)
        if not first_rows:
            print("[警告] 全美股中文名批量接口未返回数据，将仅使用内置 ETF 词典与入选中文资料。")
            return {}

        all_rows: List[Dict[str, Any]] = list(first_rows)
        if total_pages > 1:
            with ThreadPoolExecutor(max_workers=4) as ex:
                futs = [ex.submit(fetch_page, pn) for pn in range(2, total_pages + 1)]
                for fut in as_completed(futs):
                    try:
                        rows, _ = fut.result()
                        if rows:
                            all_rows.extend(rows)
                    except Exception:
                        pass

        result: Dict[str, Tuple[str, str]] = {}
        for r in all_rows:
            sym = str(r.get("SECURITY_CODE") or "").upper().strip()
            if not sym:
                continue
            abbr = str(r.get("SECURITY_NAME_ABBR") or "").strip()
            ind = str(r.get("BELONG_INDUSTRY") or "").strip()
            if not abbr and not ind:
                continue
            prev = result.get(sym)
            if prev is None:
                result[sym] = (abbr, ind)
            else:
                prev_abbr, prev_ind = prev
                new_abbr = abbr if (has_cjk(abbr) and not has_cjk(prev_abbr)) else (prev_abbr or abbr)
                new_ind = ind if (has_cjk(ind) and not has_cjk(prev_ind)) else (prev_ind or ind)
                result[sym] = (new_abbr, new_ind)

        print(f"      全美股中文名同步完成：{len(result)} 条（{total_pages} 页，耗时 {time.time() - t0:.1f}s）")
        try:
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump({k: [v[0], v[1]] for k, v in result.items()}, f, ensure_ascii=False)
        except Exception as exc:
            print(f"[警告] 写入全美股中文名缓存失败：{exc}")
        return result
    except Exception as exc:
        print(f"[警告] 批量拉取全美股中文名失败：{exc}")
        return {}


def fetch_full_us_catalog(
    min_price: float,
    min_avg_vol: float,
    min_dollar_vol: float,
    cn_name_map: Dict[str, Tuple[str, str]],
    screened_profiles: Dict[str, Dict[str, Any]],
) -> List[List[Any]]:
    """拉取 NASDAQ / NYSE / AMEX 全部美股与 ETF 紧凑目录（供前端全量搜索）"""
    ex_map = {"NASDAQ": 0, "NYSE": 1, "AMEX": 2}
    columns = [
        "name", "description", "close", "change", "volume",
        "average_volume_30d_calc", "Value.Traded", "market_cap_basic",
        "type", "sector", "Perf.1M", "Perf.3M", "Perf.6M",
        "SMA50", "EMA10", "EMA20", "ATR", "aum",
    ]
    raw_items: List[Dict[str, Any]] = []
    start = 0
    step = 5000
    total_count = None
    try:
        while True:
            end = start + (7000 if start == 5000 else step)
            payload = {
                "filter": [
                    {"left": "type", "operation": "in_range", "right": ["stock", "dr", "fund"]},
                    {"left": "exchange", "operation": "in_range", "right": ["NASDAQ", "NYSE", "AMEX"]},
                    {"left": "close", "operation": "greater", "right": 0},
                ],
                "options": {"lang": "en"},
                "markets": ["america"],
                "symbols": {"query": {"types": []}, "tickers": []},
                "columns": columns,
                "sort": {"sortBy": "Value.Traded", "sortOrder": "desc"},
                "range": [start, end],
            }
            resp = http_post_json("https://scanner.tradingview.com/america/scan", payload, timeout=30)
            batch = resp.get("data") or []
            if total_count is None:
                total_count = int(resp.get("totalCount") or 0)
            raw_items.extend(batch)
            if not batch or end >= total_count or len(raw_items) >= 20000:
                break
            start = end
    except Exception as exc:
        print(f"[警告] 获取全美股搜索目录失败：{exc}")
        return []

    seen: Set[str] = set()
    catalog: List[List[Any]] = []
    for item in raw_items:
        d = item.get("d") or []
        if len(d) < 18:
            continue
        sym = str(d[0] or "").upper().strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)

        ex_name = str(item.get("s") or "").split(":")[0].upper()
        ex_idx = ex_map.get(ex_name, 0)
        en_name = str(d[1] or "").strip()
        close = safe_float(d[2])
        chg = safe_float(d[3])
        avg_vol = safe_float(d[5])
        dv = safe_float(d[6]) or 0.0
        mcap = safe_float(d[7])
        asset_type = str(d[8] or "")
        sector_en = str(d[9] or "")
        p1m = safe_float(d[10])
        p3m = safe_float(d[11])
        p6m = safe_float(d[12])
        sma50 = safe_float(d[13])
        ema10 = safe_float(d[14])
        ema20 = safe_float(d[15])
        atr = safe_float(d[16])
        aum = safe_float(d[17])

        is_fund = (asset_type == "fund")
        cap = mcap if (mcap is not None and mcap > 0) else (aum if (is_fund and aum is not None and aum > 0) else None)
        lev_tag = detect_leverage_tag(sym, en_name, asset_type)
        inv_etf = is_inverse_etf(lev_tag)

        # 中文名优先级：精选中文资料 > 批量东方财富中文名 > 内置热门 ETF 词典
        sp = screened_profiles.get(sym) or {}
        sp_cn = str(sp.get("cn_abbr") or "").strip()
        sp_ind = str(sp.get("cn_industry") or "").strip()
        bulk_pair = cn_name_map.get(sym) or ("", "")
        bulk_cn, bulk_ind = bulk_pair[0], bulk_pair[1]

        cn_name = ""
        if sp_cn and has_cjk(sp_cn):
            cn_name = sp_cn
        elif bulk_cn and has_cjk(bulk_cn):
            cn_name = bulk_cn
        elif sym in POPULAR_ETF_CN_MAP:
            cn_name = POPULAR_ETF_CN_MAP[sym]

        sec_zh = ""
        if sp_ind and has_cjk(sp_ind):
            sec_zh = sp_ind
        elif bulk_ind and has_cjk(bulk_ind):
            sec_zh = bulk_ind
        else:
            sec_zh = SECTOR_ZH_MAP.get(sector_en, "美股ETF" if is_fund else "")

        above_sma50 = bool(close is not None and sma50 is not None and close > sma50)
        bull_stack = bool(
            close is not None and ema10 is not None and ema20 is not None and sma50 is not None
            and close > ema10 > ema20 > sma50
        )
        pass_liq = bool(
            close is not None and close >= min_price
            and avg_vol is not None and avg_vol >= min_avg_vol
            and dv >= min_dollar_vol
        )
        flags = (
            (1 if is_fund else 0)
            | (2 if above_sma50 else 0)
            | (4 if bull_stack else 0)
            | (8 if (lev_tag and not inv_etf) else 0)
            | (16 if inv_etf else 0)
            | (32 if pass_liq else 0)
        )

        atr_p = round(atr / close * 100.0, 1) if (atr is not None and close is not None and close > 0) else None
        dv_k = int(round(dv / 1000.0)) if dv > 0 else 0
        cap_m = int(round(cap / 1e6)) if (cap is not None and cap > 0) else 0

        catalog.append([
            sym,
            ex_idx,
            en_name,
            cn_name,
            round(close, 3) if close is not None else None,
            round(chg, 2) if chg is not None else None,
            dv_k,
            cap_m,
            flags,
            sec_zh,
            round(p1m, 1) if p1m is not None else None,
            round(p3m, 1) if p3m is not None else None,
            round(p6m, 1) if p6m is not None else None,
            atr_p,
            lev_tag,
        ])

    cn_hits = sum(1 for row in catalog if row[3])
    print(f"      全美股搜索目录构建完成：共 {len(catalog)} 只（中文名覆盖 {cn_hits} 只）")
    return catalog


def build_html_report(
    meta: Dict[str, Any],
    items: List[Dict[str, Any]],
    catalog: Optional[List[List[Any]]] = None,
) -> str:
    """生成单文件自包含、原版黑底看盘风、手机与电脑自适应中文 HTML 报告"""
    payload_json = json.dumps(
        {"meta": meta, "items": items, "catalog": catalog or []},
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    )
    payload_json = payload_json.replace("</", "<\\/")

    html = """<!DOCTYPE html>
<html lang="zh-CN" data-theme="dark">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<meta http-equiv="Cache-Control" content="no-cache, no-store, must-revalidate">
<meta http-equiv="Pragma" content="no-cache">
<meta http-equiv="Expires" content="0">
<title>Qullamaggie 原版美股动量选股报告</title>
<style>
  :root, html[data-theme="dark"] {
    --bg: #0d1117;
    --card: #161b22;
    --card-soft: #1c222b;
    --canvas-bg: #0b0f14;
    --grid-line: #1f2937;
    --axis-text: #8b949e;
    --header-bg: linear-gradient(135deg, #0b1119 0%, #16243a 100%);
    --header-text: #f0f6fc;
    --header-sub: #9eb3cc;
    --sticky-bg: rgba(13, 17, 23, 0.95);
    --text: #e6edf3;
    --muted: #8b949e;
    --border: #30363d;
    --chip-bg: #21262d;
    --up: #089981;
    --down: #f23645;
    --tag-green-bg: rgba(16, 185, 129, 0.16);
    --tag-green-fg: #6ee7b7;
    --tag-green-bd: rgba(16, 185, 129, 0.42);
    --tag-red-bg: #dc2626;
    --tag-red-fg: #ffffff;
    --tag-orange-bg: rgba(249, 115, 22, 0.16);
    --tag-orange-fg: #fdba74;
    --tag-orange-bd: rgba(249, 115, 22, 0.4);
    --tag-amber-bg: rgba(245, 158, 11, 0.18);
    --tag-amber-fg: #fcd34d;
    --tag-amber-bd: rgba(245, 158, 11, 0.45);
    --tag-purple-bg: rgba(168, 85, 247, 0.16);
    --tag-purple-fg: #d8b4fe;
    --tag-purple-bd: rgba(168, 85, 247, 0.4);
    --tag-blue-bg: rgba(59, 130, 246, 0.16);
    --tag-blue-fg: #93c5fd;
    --tag-blue-bd: rgba(59, 130, 246, 0.4);
    --tag-gray-bg: rgba(148, 163, 184, 0.14);
    --tag-gray-fg: #cbd5e1;
    --shadow: 0 2px 10px rgba(0, 0, 0, 0.28);
    --btn-bg: #21262d;
    --btn-fg: #e6edf3;
    --btn-bd: #30363d;
    --btn-hover: #30363d;
  }
  html[data-theme="light"] {
    --bg: #f3f5f9;
    --card: #ffffff;
    --card-soft: #f8fafc;
    --canvas-bg: #fcfdff;
    --grid-line: #eef2f7;
    --axis-text: #64748b;
    --header-bg: linear-gradient(135deg, #0f1c2e 0%, #1d324d 100%);
    --header-text: #ffffff;
    --header-sub: #a8bbd3;
    --sticky-bg: rgba(255, 255, 255, 0.96);
    --text: #1b2430;
    --muted: #64748b;
    --border: #e2e8f0;
    --chip-bg: #f8fafc;
    --tag-green-bg: #e6f7f2;
    --tag-green-fg: #047857;
    --tag-green-bd: #a7f3d0;
    --tag-red-bg: #dc2626;
    --tag-red-fg: #ffffff;
    --tag-orange-bg: #fff7ed;
    --tag-orange-fg: #c2410c;
    --tag-orange-bd: #fed7aa;
    --tag-amber-bg: #fef3c7;
    --tag-amber-fg: #b45309;
    --tag-amber-bd: #fcd34d;
    --tag-purple-bg: #f3e8ff;
    --tag-purple-fg: #7e22ce;
    --tag-purple-bd: #d8b4fe;
    --tag-blue-bg: #eff6ff;
    --tag-blue-fg: #1d4ed8;
    --tag-blue-bd: #bfdbfe;
    --tag-gray-bg: #f1f5f9;
    --tag-gray-fg: #475569;
    --shadow: 0 1px 4px rgba(15, 23, 42, 0.08);
    --btn-bg: #f1f5f9;
    --btn-fg: #1e293b;
    --btn-bd: #cbd5e1;
    --btn-hover: #e2e8f0;
  }

  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body {
    margin: 0; padding: 0;
    background: var(--bg); color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    line-height: 1.45;
  }
  .header { background: var(--header-bg); color: var(--header-text); padding: 16px 14px 14px; border-bottom: 1px solid rgba(255,255,255,0.08); }
  .header-inner { max-width: 1320px; margin: 0 auto; }
  .header-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
  .title { font-size: 20px; font-weight: 800; margin: 0 0 4px; letter-spacing: 0.2px; }
  .subtitle { font-size: 12px; color: var(--header-sub); margin: 0; }
  .header-actions { display: flex; gap: 6px; align-items: center; }
  .hd-btn {
    border: 1px solid rgba(255,255,255,0.22);
    background: rgba(255,255,255,0.08);
    color: #f8fafc;
    font-size: 12px;
    font-weight: 600;
    padding: 5px 10px;
    border-radius: 8px;
    cursor: pointer;
  }

  .relax-tip {
    margin-top: 8px;
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid rgba(245, 158, 11, 0.4);
    color: #fde68a;
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    display: none;
  }

  .stats-grid {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 8px;
    margin-top: 10px;
  }
  .stat-box {
    background: rgba(255,255,255,0.07);
    border: 1px solid rgba(255,255,255,0.06);
    border-radius: 10px;
    padding: 7px 8px;
    text-align: center;
  }
  .stat-num { font-size: 18px; font-weight: 800; line-height: 1.2; color: #fff; }
  .stat-lbl { font-size: 11px; color: #b8c7da; margin-top: 2px; }

  .hours-bar {
    margin-top: 10px;
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.12);
    border-radius: 10px;
    padding: 9px 11px;
    display: flex;
    flex-direction: column;
    gap: 7px;
  }
  .hours-head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    color: #dbeafe;
  }
  .hours-pill {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 2px 8px; border-radius: 999px; font-weight: 700; font-size: 11.5px;
    background: rgba(59,130,246,0.22); border: 1px solid rgba(96,165,250,0.45); color: #bfdbfe;
  }
  .hours-pill.open { background: rgba(16,185,129,0.22); border-color: rgba(52,211,153,0.55); color: #a7f3d0; }
  .hours-pill.ext { background: rgba(245,158,11,0.22); border-color: rgba(251,191,36,0.5); color: #fde68a; }
  .hours-pill.closed { background: rgba(148,163,184,0.2); border-color: rgba(148,163,184,0.38); color: #cbd5e1; }
  .hours-clocks { margin-left: auto; font-size: 11.5px; color: #cbd5e1; }
  .hours-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .hours-item {
    border: 1px solid rgba(255,255,255,0.1);
    background: rgba(11,17,25,0.42);
    border-radius: 8px;
    padding: 7px 10px;
    font-size: 11.5px;
    color: #cbd5e1;
    line-height: 1.55;
  }
  .hours-item.active {
    border-color: rgba(52,211,153,0.62);
    background: rgba(16,185,129,0.12);
    color: #e2e8f0;
  }
  .hours-item-title { font-weight: 800; color: #f8fafc; display: flex; align-items: center; gap: 6px; margin-bottom: 2px; flex-wrap: wrap; }
  .hours-now-tag {
    font-size: 10px; font-weight: 800; padding: 1px 6px; border-radius: 999px;
    background: #10b981; color: #052e16;
  }
  .hours-note { font-size: 11px; color: #9eb3cc; }

  .sticky-bar {
    position: sticky;
    top: 0;
    z-index: 50;
    background: var(--sticky-bg);
    backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--border);
  }
  .sticky-inner { max-width: 1320px; margin: 0 auto; padding: 8px 12px; }
  .tabs { display: flex; gap: 6px; overflow-x: auto; padding-bottom: 6px; scrollbar-width: none; }
  .tabs::-webkit-scrollbar { display: none; }
  .tab-btn {
    flex: 0 0 auto;
    border: 1px solid var(--border);
    background: var(--card);
    color: var(--text);
    font-size: 13px;
    font-weight: 700;
    padding: 6px 12px;
    border-radius: 999px;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    white-space: nowrap;
  }
  .tab-btn .badge {
    font-size: 11px;
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--chip-bg);
    color: var(--muted);
    font-weight: 700;
  }
  .tab-btn.active { background: #2563eb; color: #fff; border-color: #2563eb; }
  .tab-btn.active .badge { background: rgba(255,255,255,0.22); color: #fff; }

  .filters {
    display: flex; flex-wrap: wrap; align-items: center; gap: 7px;
    padding-top: 6px; border-top: 1px dashed var(--border); font-size: 12px;
  }
  .chip {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 4px 10px; border-radius: 8px;
    border: 1px solid var(--border); background: var(--chip-bg); color: var(--text);
    cursor: pointer; user-select: none; white-space: nowrap;
  }
  .chip.on { background: rgba(37, 99, 235, 0.18); border-color: #3b82f6; color: #60a5fa; font-weight: 700; }
  html[data-theme="light"] .chip.on { color: #1d4ed8; }
  .search-input, .sort-select {
    height: 30px; border: 1px solid var(--border); border-radius: 8px;
    padding: 0 9px; font-size: 12px; background: var(--card); color: var(--text);
  }
  .search-input { width: 235px; margin-left: auto; }

  .catalog-wrap { margin-top: 18px; display: none; }
  .catalog-wrap.show { display: block; }
  .catalog-head {
    font-size: 13px; font-weight: 800; color: var(--text);
    background: var(--card); border: 1px solid var(--border);
    border-left: 4px solid #3b82f6; border-radius: 10px;
    padding: 9px 12px; margin-bottom: 10px;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 6px;
  }
  .catalog-head .sub { font-size: 11.5px; font-weight: 500; color: var(--muted); }
  .catalog-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .cat-card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: 12px; padding: 12px 13px; display: flex; flex-direction: column; gap: 8px;
  }
  .cat-card.is-in-list { border-color: rgba(16,185,129,0.55); }
  .cat-card.is-leveraged { border-color: rgba(239,68,68,0.65); }
  .cat-ex {
    font-size: 10.5px; font-weight: 700; padding: 1px 6px; border-radius: 5px;
    background: var(--chip-bg); border: 1px solid var(--border); color: var(--muted);
  }

  .main { max-width: 1320px; margin: 12px auto 30px; padding: 0 12px; }
  .result-tip {
    font-size: 12px; color: var(--muted); margin: 0 2px 10px;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px;
  }
  .fav-toolbar {
    display: none;
    background: var(--card);
    border: 1px solid rgba(245,158,11,0.45);
    border-radius: 10px;
    padding: 8px 12px;
    margin-bottom: 12px;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
    font-size: 12.5px;
  }
  .fav-toolbar.show { display: flex; }

  .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    box-shadow: var(--shadow);
    padding: 13px 14px 12px;
    display: flex; flex-direction: column; gap: 8px;
  }
  .card.is-leveraged { border-color: #ef4444; box-shadow: 0 0 0 1px rgba(239,68,68,0.28); }
  .card.is-fav { border-color: #f59e0b; box-shadow: 0 0 0 1px rgba(245,158,11,0.35); }
  .card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 10px; }
  .sym-line { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
  .rank-badge {
    display: inline-flex; align-items: center; justify-content: center;
    min-width: 28px; height: 22px; padding: 0 6px;
    border-radius: 6px; font-size: 12px; font-weight: 800;
    background: rgba(59, 130, 246, 0.2);
    border: 1px solid rgba(59, 130, 246, 0.45);
    color: #93c5fd;
  }
  html[data-theme="light"] .rank-badge {
    background: #eff6ff; border-color: #bfdbfe; color: #1d4ed8;
  }
  .sym { font-size: 20px; font-weight: 800; letter-spacing: 0.3px; color: var(--text); }
  .star-btn {
    border: 1px solid var(--border);
    background: var(--chip-bg);
    color: var(--muted);
    font-size: 12px;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 999px;
    cursor: pointer;
    line-height: 1.4;
  }
  .star-btn.on {
    background: rgba(245, 158, 11, 0.22);
    border-color: #f59e0b;
    color: #fbbf24;
  }
  html[data-theme="light"] .star-btn.on { color: #b45309; }

  .comp-name { font-size: 12px; color: var(--muted); margin-top: 2px; word-break: break-word; }
  .price-box { text-align: right; flex-shrink: 0; }
  .price { font-size: 19px; font-weight: 800; color: var(--text); }
  .chg { font-size: 12.5px; font-weight: 700; }
  .chg.up { color: var(--up); }
  .chg.down { color: var(--down); }

  .tags { display: flex; flex-wrap: wrap; gap: 5px; }
  .tag {
    font-size: 11.2px; font-weight: 600; padding: 2px 7px; border-radius: 6px;
    border: 1px solid transparent; display: inline-flex; align-items: center; gap: 3px;
  }
  .tag-red { background: var(--tag-red-bg); color: var(--tag-red-fg); border-color: #b91c1c; font-weight: 700; }
  .tag-green { background: var(--tag-green-bg); color: var(--tag-green-fg); border-color: var(--tag-green-bd); }
  .tag-amber { background: var(--tag-amber-bg); color: var(--tag-amber-fg); border-color: var(--tag-amber-bd); font-weight: 700; }
  .tag-purple { background: var(--tag-purple-bg); color: var(--tag-purple-fg); border-color: var(--tag-purple-bd); }
  .tag-orange { background: var(--tag-orange-bg); color: var(--tag-orange-fg); border-color: var(--tag-orange-bd); }
  .tag-blue { background: var(--tag-blue-bg); color: var(--tag-blue-fg); border-color: var(--tag-blue-bd); }
  .tag-gray { background: var(--tag-gray-bg); color: var(--tag-gray-fg); border-color: var(--border); }

  .chart-wrap {
    position: relative; width: 100%; height: 245px;
    border: 1px solid var(--border); border-radius: 10px;
    background: var(--canvas-bg); overflow: hidden; cursor: zoom-in;
  }
  .chart-wrap canvas { width: 100%; height: 100%; display: block; }
  .chart-legend {
    position: absolute; left: 8px; top: 5px; font-size: 10px; font-weight: 700;
    display: flex; gap: 8px; pointer-events: none;
    background: rgba(11, 15, 20, 0.72); padding: 1px 6px; border-radius: 4px;
  }
  html[data-theme="light"] .chart-legend { background: rgba(255,255,255,0.88); }
  .chart-hint {
    position: absolute; right: 7px; top: 5px; font-size: 10px; color: var(--axis-text);
    background: rgba(11, 15, 20, 0.6); padding: 1px 6px; border-radius: 4px; pointer-events: none;
  }
  html[data-theme="light"] .chart-hint { background: rgba(255,255,255,0.88); }

  .metrics {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px;
    background: var(--card-soft); border: 1px solid var(--border);
    border-radius: 10px; padding: 8px 10px;
  }
  .m-item { display: flex; flex-direction: column; }
  .m-lbl { font-size: 10.5px; color: var(--muted); }
  .m-val { font-size: 12.5px; font-weight: 700; color: var(--text); }
  .m-val.up { color: var(--up); }
  .m-val.down { color: var(--down); }

  .action-bar { display: flex; flex-wrap: wrap; gap: 6px; }
  .act-btn {
    flex: 1 1 auto; min-width: 82px;
    display: inline-flex; align-items: center; justify-content: center; gap: 4px;
    padding: 7px 9px; border-radius: 8px; font-size: 12px; font-weight: 700;
    text-decoration: none; cursor: pointer;
    border: 1px solid var(--btn-bd); background: var(--btn-bg); color: var(--btn-fg);
  }
  .act-btn:hover { background: var(--btn-hover); }
  .act-btn.tv { background: #2563eb; border-color: #2563eb; color: #fff; }
  .act-btn.tv:hover { background: #1d4ed8; }
  .act-btn.gold { background: rgba(245,158,11,0.2); border-color: #f59e0b; color: #fcd34d; }
  html[data-theme="light"] .act-btn.gold { color: #b45309; }

  .empty-state {
    grid-column: 1 / -1; background: var(--card); border: 1px dashed var(--border);
    border-radius: 12px; padding: 40px 16px; text-align: center; color: var(--muted); font-size: 14px;
  }
  .footer { max-width: 1320px; margin: 0 auto 36px; padding: 0 14px; font-size: 12px; color: var(--muted); line-height: 1.7; }
  .footer-box { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px; }

  .toast {
    position: fixed; left: 50%; bottom: 26px; transform: translateX(-50%) translateY(16px);
    background: #10b981; color: #052e16; font-weight: 800; font-size: 13px;
    padding: 9px 16px; border-radius: 999px; box-shadow: 0 8px 24px rgba(0,0,0,0.35);
    opacity: 0; pointer-events: none; transition: all 0.2s ease; z-index: 300; white-space: nowrap;
  }
  .toast.show { opacity: 1; transform: translateX(-50%) translateY(0); }

  /* 全屏连续翻图弹窗 */
  .modal {
    position: fixed; inset: 0; z-index: 200; background: rgba(0, 0, 0, 0.84);
    display: none; align-items: center; justify-content: center; padding: 10px;
  }
  .modal.open { display: flex; }
  .modal-card {
    background: var(--card); width: 100%; max-width: 980px; border-radius: 14px;
    border: 1px solid var(--border); overflow: hidden; display: flex; flex-direction: column;
  }
  .modal-head {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    padding: 10px 14px; background: #0b1119; color: #fff;
  }
  .modal-title-wrap { min-width: 0; flex: 1; }
  .modal-title { font-size: 15px; font-weight: 800; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .modal-sub { font-size: 11px; color: #94a3b8; }
  .modal-close {
    background: rgba(255,255,255,0.16); border: none; color: #fff;
    font-size: 13px; padding: 5px 12px; border-radius: 8px; cursor: pointer; font-weight: 600; flex-shrink: 0;
  }
  .modal-info {
    padding: 7px 14px; font-size: 12px; color: var(--text);
    background: var(--card-soft); border-bottom: 1px solid var(--border);
    min-height: 34px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
  }
  .modal-chart-wrap {
    position: relative; width: 100%; height: 56vh; min-height: 290px; max-height: 500px;
    background: var(--canvas-bg); touch-action: none;
  }
  .modal-chart-wrap canvas { width: 100%; height: 100%; display: block; }
  .modal-nav {
    padding: 9px 14px; background: var(--card-soft); border-top: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  }
  .nav-group { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }

  /* 公司中文详情弹窗（层级高于 K 线弹窗） */
  .detail-modal {
    position: fixed; inset: 0; z-index: 250; background: rgba(0, 0, 0, 0.78);
    display: none; align-items: center; justify-content: center; padding: 12px;
  }
  .detail-modal.open { display: flex; }
  .detail-card {
    background: var(--card); width: 100%; max-width: 680px; max-height: 88vh;
    border-radius: 14px; border: 1px solid var(--border); overflow: hidden;
    display: flex; flex-direction: column; box-shadow: 0 18px 48px rgba(0,0,0,0.48);
  }
  .detail-head {
    display: flex; justify-content: space-between; align-items: flex-start; gap: 10px;
    padding: 13px 16px; background: #0b1119; color: #fff;
  }
  .detail-title { font-size: 17px; font-weight: 800; line-height: 1.3; word-break: break-word; }
  .detail-sub { font-size: 12px; color: #94a3b8; margin-top: 3px; word-break: break-word; }
  .detail-badges { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
  .detail-body { padding: 14px 16px; overflow-y: auto; display: flex; flex-direction: column; gap: 12px; }
  .detail-grid {
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px;
  }
  .d-cell {
    background: var(--card-soft); border: 1px solid var(--border);
    border-radius: 10px; padding: 9px 10px; display: flex; flex-direction: column; gap: 2px;
  }
  .d-lbl { font-size: 11px; color: var(--muted); }
  .d-val { font-size: 13px; font-weight: 700; color: var(--text); word-break: break-word; }
  .d-val.warn { color: #fbbf24; }
  html[data-theme="light"] .d-val.warn { color: #b45309; }
  .detail-section-title { font-size: 13px; font-weight: 800; color: var(--text); margin-bottom: 5px; }
  .detail-profile {
    background: var(--card-soft); border: 1px solid var(--border);
    border-radius: 10px; padding: 11px 12px; font-size: 13.5px; line-height: 1.75;
    color: var(--text); white-space: pre-wrap; word-break: break-word;
  }
  .detail-foot {
    padding: 10px 14px; background: var(--card-soft); border-top: 1px solid var(--border);
    display: flex; flex-wrap: wrap; gap: 7px;
  }

  @media (max-width: 820px) {
    .grid, .catalog-grid, .hours-grid { grid-template-columns: 1fr; }
    .hours-clocks { margin-left: 0; width: 100%; }
    .stats-grid { grid-template-columns: repeat(3, 1fr); }
    .detail-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .title { font-size: 17px; }
    .search-input { width: 100%; margin-left: 0; flex: 1 1 140px; }
    .chart-wrap { height: 222px; }
  }
</style>
</head>
<body>
<header class="header">
  <div class="header-inner">
    <div class="header-top">
      <div>
        <h1 class="title">Qullamaggie 原版美股动量选股（纯做多）</h1>
        <p class="subtitle" id="metaLine">正在加载数据...</p>
      </div>
      <div class="header-actions">
        <button class="hd-btn" id="themeToggle" type="button">切换浅色</button>
        <button class="hd-btn" id="colorToggle" type="button">绿涨红跌</button>
      </div>
    </div>
    <div class="relax-tip" id="relaxTip"></div>
    <div class="hours-bar" id="hoursBar"></div>
    <div class="stats-grid" id="statsGrid"></div>
  </div>
</header>

<div class="sticky-bar">
  <div class="sticky-inner">
    <div class="tabs" id="tabsBar"></div>
    <div class="filters">
      <label class="chip" id="chipAdr6"><input type="checkbox" id="fltAdr6" style="display:none">只看 ADR≥6%</label>
      <label class="chip" id="chipBull"><input type="checkbox" id="fltBull" style="display:none">只看多头排列(10&gt;20&gt;50)</label>
      <label class="chip" id="chipNoLev"><input type="checkbox" id="fltNoLev" style="display:none">隐藏杠杆ETF</label>
      <label class="chip" id="chipNoBtc"><input type="checkbox" id="fltNoBtc" style="display:none">隐藏高BTC联动</label>
      <select class="sort-select" id="sortSel">
        <option value="score">排序：综合推荐</option>
        <option value="adr_pct">排序：ADR% 从高到低</option>
        <option value="perf_1m">排序：1个月涨幅</option>
        <option value="perf_3m">排序：3个月涨幅</option>
        <option value="perf_6m">排序：6个月涨幅</option>
        <option value="dollar_vol">排序：美股日成交额</option>
        <option value="market_cap_desc">排序：总市值 从大到小</option>
        <option value="market_cap_asc">排序：总市值 从小到大</option>
      </select>
      <input class="search-input" id="searchInput" type="search" placeholder="搜全美股/币安股票（代码/中文名/行业）">
    </div>
  </div>
</div>

<main class="main">
  <div class="fav-toolbar" id="favToolbar">
    <span id="favTip">你在本报告星标收藏的股票会自动保存在当前浏览器中</span>
    <div style="display:flex;gap:6px;">
      <button class="act-btn gold" id="copyAllFavBtn" type="button" style="flex:0 0 auto;">📋 一键复制全部自选代码</button>
      <button class="act-btn" id="clearFavBtn" type="button" style="flex:0 0 auto;">清空自选</button>
    </div>
  </div>
  <div class="result-tip">
    <span id="resultCount"></span>
    <span>操作技巧：点击任意 K 线图可全屏放大，电脑端用键盘 <strong>← / → / 空格键</strong> 极速连翻挑图！</span>
  </div>
  <div class="grid" id="cardsGrid"></div>
  <section class="catalog-wrap" id="catalogSearchWrap">
    <div class="catalog-head" id="catalogSearchHead"></div>
    <div class="catalog-grid" id="catalogSearchGrid"></div>
  </section>
</main>

<footer class="footer">
  <div class="footer-box">
    <strong>Qullamaggie 原版选股规则说明：</strong><br>
    1. 本报告严格复刻瑞典传奇交易员 Kristjan Kullamägi（Qullamaggie）的纯做多海选逻辑：<strong>1M / 3M / 6M 涨幅排名前 3%</strong> + <strong>ADR%(20日) ≥ 4%</strong> + <strong>站稳 50 日均线</strong> + 高流动性（成交额≥$2,000万且日均≥50万股）。<br>
    2. 均线图例：<span style="color:#f59e0b;font-weight:700;">金黄 EMA10</span> · <span style="color:#38bdf8;font-weight:700;">亮蓝 EMA20</span> · <span style="color:#a855f7;font-weight:700;">紫色 SMA50</span> · 橙色虚线为蓄势标的的近期<strong>突破关注高点</strong>。<br>
    3. <strong>全美股搜索：</strong>顶部搜索框支持检索全美股/币安股票库（NASDAQ / NYSE / AMEX，含未入选 Qullamaggie 榜单的标的及未入选原因），可直接一键跳转 TradingView 实时 K 线与东方财富中文资料。<br>
    4. 本报告由 GitHub Actions 云端每日两次自动刷新（夏令时北京时间 05:00 首刷 / 08:30 兜底补刷；冬令时北京时间 06:00 首刷 / 09:30 兜底补刷）；波段交易每天美股收盘后看一次即可，盘中实时价格请点击「TradingView 实时K线」。所有筛选仅供参考，不构成投资建议，下单前请留意财报日并严格止损。
  </div>
</footer>

<div class="modal" id="chartModal" role="dialog" aria-modal="true">
  <div class="modal-card">
    <div class="modal-head">
      <div class="modal-title-wrap">
        <div class="modal-title" id="modalTitle"></div>
        <div class="modal-sub" id="modalSub"></div>
      </div>
      <button class="modal-close" id="modalClose" type="button">关闭</button>
    </div>
    <div class="modal-info" id="modalInfo">在图表上移动鼠标或手指左右滑动查看每日详情</div>
    <div class="modal-chart-wrap">
      <canvas id="modalCanvas"></canvas>
    </div>
    <div class="modal-nav">
      <div class="nav-group">
        <button class="act-btn" id="prevBtn" type="button" style="flex:0 0 auto;">← 上一只</button>
        <button class="act-btn gold" id="modalStarBtn" type="button" style="flex:0 0 auto;">☆ 加入自选</button>
        <button class="act-btn" id="nextBtn" type="button" style="flex:0 0 auto;">下一只 →</button>
      </div>
      <div class="nav-group" id="modalLinks"></div>
    </div>
  </div>
</div>

<div class="detail-modal" id="detailModal" role="dialog" aria-modal="true">
  <div class="detail-card">
    <div class="detail-head">
      <div class="modal-title-wrap">
        <div class="detail-title" id="detailTitle"></div>
        <div class="detail-sub" id="detailSub"></div>
        <div class="detail-badges" id="detailBadges"></div>
      </div>
      <button class="modal-close" id="detailClose" type="button">关闭</button>
    </div>
    <div class="detail-body">
      <div class="detail-grid" id="detailGrid"></div>
      <div>
        <div class="detail-section-title">主营业务与公司概况（中文）</div>
        <div class="detail-profile" id="detailProfile"></div>
      </div>
    </div>
    <div class="detail-foot" id="detailLinks"></div>
  </div>
</div>

<div class="toast" id="toast">已复制</div>

<script id="REPORT_DATA" type="application/json">__PAYLOAD_JSON__</script>
<script>
(function() {
  var raw = JSON.parse(document.getElementById("REPORT_DATA").textContent);
  var META = raw.meta || {};
  var ITEMS = raw.items || [];
  var CATALOG = Array.isArray(raw.catalog) ? raw.catalog : [];
  var EX_NAMES = ["NASDAQ", "NYSE", "AMEX"];
  var ITEM_BY_SYM = {};
  for (var ii = 0; ii < ITEMS.length; ii++) { ITEM_BY_SYM[ITEMS[ii].symbol] = ITEMS[ii]; }
  var FAV_KEY = "qullamaggie_favs_" + (META.latest_bar_date || "default");

  function loadFavs() {
    try {
      var s = localStorage.getItem(FAV_KEY);
      var arr = s ? JSON.parse(s) : [];
      return Array.isArray(arr) ? arr : [];
    } catch (e) { return []; }
  }
  function saveFavs(list) {
    try { localStorage.setItem(FAV_KEY, JSON.stringify(list)); } catch (e) {}
  }

  var state = {
    tab: "all",
    onlyAdr6: false,
    onlyBull: false,
    hideLev: false,
    hideBtc: false,
    sort: "score",
    query: "",
    greenUp: true,
    dark: true,
    favs: loadFavs()
  };

  function isFav(sym) { return state.favs.indexOf(sym) !== -1; }
  function toggleFav(sym) {
    var modalOpen = modal.classList.contains("open");
    var oldIdx = activeIdx;
    var oldSym = (oldIdx >= 0 && oldIdx < currentList.length) ? currentList[oldIdx].symbol : "";
    var idx = state.favs.indexOf(sym);
    if (idx === -1) {
      state.favs.push(sym);
      showToast("⭐ 已将 " + sym + " 加入自选");
    } else {
      state.favs.splice(idx, 1);
      showToast("已将 " + sym + " 移出自选");
    }
    saveFavs(state.favs);
    renderTabs();
    renderCards();
    if (modalOpen) {
      if (!currentList.length) {
        modal.classList.remove("open");
        activeIdx = -1;
      } else {
        var newIdx = -1;
        if (oldSym) {
          for (var i = 0; i < currentList.length; i++) {
            if (currentList[i].symbol === oldSym) { newIdx = i; break; }
          }
        }
        if (newIdx !== -1) {
          activeIdx = newIdx;
          syncModalState();
        } else {
          openModalAt(Math.min(Math.max(0, oldIdx), currentList.length - 1));
        }
      }
    }
  }

  function upColor() { return state.greenUp ? "#089981" : "#f23645"; }
  function downColor() { return state.greenUp ? "#f23645" : "#089981"; }

  function applyThemeAndColors() {
    document.documentElement.setAttribute("data-theme", state.dark ? "dark" : "light");
    document.documentElement.style.setProperty("--up", upColor());
    document.documentElement.style.setProperty("--down", downColor());
    document.getElementById("themeToggle").textContent = state.dark ? "切换浅色" : "切换深色";
    document.getElementById("colorToggle").textContent = state.greenUp ? "绿涨红跌" : "红涨绿跌";
  }

  function fmtMoney(v) {
    if (!v || isNaN(v)) return "-";
    if (v >= 1e8) return "$" + (v / 1e8).toFixed(2) + "亿";
    if (v >= 1e4) return "$" + (v / 1e4).toFixed(0) + "万";
    return "$" + Math.round(v);
  }
  function fmtCap(v) {
    if (v === null || v === undefined || isNaN(v) || v <= 0) return "暂无";
    if (v >= 1e12) return "$" + (v / 1e12).toFixed(2) + "万亿";
    if (v >= 1e11) return "$" + (v / 1e8).toFixed(0) + "亿";
    if (v >= 1e8) return "$" + (v / 1e8).toFixed(1) + "亿";
    if (v >= 1e4) return "$" + (v / 1e4).toFixed(0) + "万";
    return "$" + Math.round(v);
  }
  function hasCjk(s) {
    return /[\u4e00-\u9fff]/.test(String(s || ""));
  }
  function getDisplayCompName(it) {
    var cn = String(it.cn_name || "").trim();
    var en = String(it.name || "").trim();
    if (cn && hasCjk(cn) && cn !== en) {
      return en ? (cn + " · " + en) : cn;
    }
    return en || cn || it.symbol;
  }
  function fmtPrice(v) {
    if (v === null || v === undefined || isNaN(v)) return "-";
    return v >= 100 ? v.toFixed(2) : (v >= 10 ? v.toFixed(2) : v.toFixed(3));
  }
  function fmtPct(v) {
    if (v === null || v === undefined || isNaN(v)) return "-";
    return (v >= 0 ? "+" : "") + Number(v).toFixed(1) + "%";
  }
  function fmtVol(v) {
    if (!v || isNaN(v)) return "-";
    if (v >= 1e8) return (v / 1e8).toFixed(2) + "亿股";
    if (v >= 1e4) return (v / 1e4).toFixed(0) + "万股";
    return Math.round(v) + "股";
  }
  function esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  var toastTimer = null;
  function showToast(msg) {
    var el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function() { el.classList.remove("show"); }, 2000);
  }
  function copyText(text, msg) {
    var done = function() { showToast(msg || ("已复制 " + text)); };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(done).catch(function() { fallbackCopy(text, done); });
    } else { fallbackCopy(text, done); }
  }
  function fallbackCopy(text, cb) {
    var ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    document.body.removeChild(ta);
    if (cb) cb();
  }

  function buildLinksHtml(it, compact) {
    var tvSym = encodeURIComponent(it.exchange_sym || it.symbol);
    var tvUrl = "https://cn.tradingview.com/chart/?symbol=" + tvSym;
    var s = compact ? ' style="flex:0 0 auto;"' : '';
    return '<a class="act-btn tv" href="' + tvUrl + '" target="_blank" rel="noopener"' + s + '>📈 TradingView 实时K线</a>' +
      '<button class="act-btn copy-btn" type="button" data-copy="' + esc(it.symbol) + '"' + s + '>📋 复制代码</button>' +
      '<button class="act-btn detail-btn" type="button" data-sym="' + esc(it.symbol) + '"' + s + '>🏢 公司中文详情</button>';
  }

  function getNyClockInfo(nowDate) {
    var d = nowDate || new Date();
    var nyParts = new Intl.DateTimeFormat("en-US", {
      timeZone: "America/New_York",
      year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit",
      weekday: "short", hour12: false
    }).formatToParts(d);
    var map = {};
    for (var i = 0; i < nyParts.length; i++) { map[nyParts[i].type] = nyParts[i].value; }
    var h = parseInt(map.hour, 10);
    if (h === 24) h = 0;
    var m = parseInt(map.minute, 10);
    var nyAsUtc = Date.UTC(
      parseInt(map.year, 10),
      parseInt(map.month, 10) - 1,
      parseInt(map.day, 10),
      h, m, parseInt(map.second, 10)
    );
    var offsetHours = Math.round((nyAsUtc - d.getTime()) / 3600000);
    var isDst = (offsetHours === -4);
    var wd = map.weekday || "";
    var mins = h * 60 + m;

    // 23/5 全时段（美东时间）：周五 20:00 ~ 周日 21:00 周末休市；周一~周四 20:00~21:00 每日维护停盘
    var statusText = "休市（等待开盘）";
    var statusCls = "closed";
    if (wd === "Sat" || (wd === "Sun" && mins < 1260) || (wd === "Fri" && mins >= 1200)) {
      statusText = "休市（周末）";
    } else if (wd !== "Sun" && mins >= 1200 && mins < 1260) {
      statusText = "⏸ 每日维护停盘";
    } else if (mins >= 1260 || mins < 240) {
      statusText = "🌙 夜盘交易中";
      statusCls = "ext";
    } else if (mins >= 240 && mins < 570) {
      statusText = "🌅 盘前交易中";
      statusCls = "ext";
    } else if (mins >= 570 && mins < 960) {
      statusText = "🟢 美股盘中交易中";
      statusCls = "open";
    } else if (mins >= 960 && mins < 1200) {
      statusText = "🌆 盘后交易中";
      statusCls = "ext";
    }

    var bjParts = new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Shanghai",
      month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false
    }).formatToParts(d);
    var bmap = {};
    for (var j = 0; j < bjParts.length; j++) { bmap[bjParts[j].type] = bjParts[j].value; }
    var bh = bmap.hour === "24" ? "00" : bmap.hour;
    var nyStr = map.month + "-" + map.day + " " + (h < 10 ? "0" + h : h) + ":" + (m < 10 ? "0" + m : m);
    var bjStr = bmap.month + "-" + bmap.day + " " + bh + ":" + bmap.minute;
    return {
      isDst: isDst,
      statusText: statusText,
      statusCls: statusCls,
      nyStr: nyStr,
      bjStr: bjStr
    };
  }

  function renderTradingHours() {
    var box = document.getElementById("hoursBar");
    if (!box) return;
    var info = getNyClockInfo(new Date());
    var tzBadge = info.isDst ? "☀️ 当前：夏令时 (EDT)" : "❄️ 当前：冬令时 (EST)";
    var refreshTxt = info.isDst ? "每日 05:00 / 08:30 自动刷新" : "每日 06:00 / 09:30 自动刷新";
    box.innerHTML =
      '<div class="hours-head">' +
        '<span class="hours-pill">' + tzBadge + '</span>' +
        '<span class="hours-pill ' + info.statusCls + '">' + info.statusText + '</span>' +
        '<span class="hours-pill" style="background:rgba(168,85,247,0.2);border-color:rgba(192,132,252,0.45);color:#e9d5ff;">🔄 ' + refreshTxt + '</span>' +
        '<span class="hours-clocks">美东 ' + info.nyStr + ' ｜ 北京 ' + info.bjStr + '</span>' +
      '</div>' +
      '<div class="hours-grid">' +
        '<div class="hours-item' + (info.isDst ? ' active' : '') + '">' +
          '<div class="hours-item-title">☀️ 夏令时（3月第2个周日～11月第1个周日）' + (info.isDst ? '<span class="hours-now-tag">当前生效</span>' : '') + '</div>' +
          '<div>夜盘 09:00–16:00 ｜ 盘前 16:00–21:30 ｜ <strong>盘中 21:30–次日04:00</strong> ｜ 盘后 04:00–08:00 ｜ 维护停盘 08:00–09:00</div>' +
        '</div>' +
        '<div class="hours-item' + (!info.isDst ? ' active' : '') + '">' +
          '<div class="hours-item-title">❄️ 冬令时（11月第1个周日～次年3月第2个周日）' + (!info.isDst ? '<span class="hours-now-tag">当前生效</span>' : '') + '</div>' +
          '<div>夜盘 10:00–17:00 ｜ 盘前 17:00–22:30 ｜ <strong>盘中 22:30–次日05:00</strong> ｜ 盘后 05:00–09:00 ｜ 维护停盘 09:00–10:00</div>' +
        '</div>' +
      '</div>' +
      '<div class="hours-note">上述均为北京时间（美股 23/5 全时段，周一早至周六早；云端每日两次自动刷新：夏令时 05:00 / 08:30，冬令时 06:00 / 09:30，收盘后首刷 + 盘后兜底补刷）；夜盘是否开放以币安/券商通道为准，链上代币化美股支持 7×24 小时交易。</div>';
  }

  function renderHeader() {
    document.getElementById("metaLine").textContent =
      "生成时间：" + (META.scan_time_bj || "") +
      " ｜ 美股最新交易日：" + (META.latest_bar_date || "-") +
      " ｜ 全库可搜：" + (CATALOG.length || META.catalog_count || ITEMS.length) + " 只" +
      " ｜ ADR%门槛：≥" + (META.effective_min_adr || 4) + "%" +
      " ｜ 日成交额：≥" + fmtMoney(META.min_dollar_vol || 20000000);

    var relaxEl = document.getElementById("relaxTip");
    if (META.relaxed_adr) {
      relaxEl.style.display = "block";
      relaxEl.textContent = "提示：当前行情下满足 ADR% ≥ 4.0% 的强势股不足 50 只，程序已自动温和放宽至 ADR% ≥ 3.5%，方便你保持每天翻阅足够多的领头羊。";
    }

    var multiCnt = ITEMS.filter(function(x){ return x.lists_count >= 2; }).length;
    var surfCnt = ITEMS.filter(function(x){ return x.is_surfing_setup; }).length;
    var avgAdr = ITEMS.length ? (ITEMS.reduce(function(s,x){ return s + (x.adr_pct || 0); }, 0) / ITEMS.length).toFixed(1) + "%" : "-";

    var stats = [
      { n: META.universe_count || 0, l: "活跃美股池" },
      { n: ITEMS.length, l: "原版入选总数" },
      { n: multiCnt, l: "多榜超级龙头" },
      { n: surfCnt, l: "踩10/20EMA蓄势" },
      { n: avgAdr, l: "平均 ADR%" }
    ];
    document.getElementById("statsGrid").innerHTML = stats.map(function(s) {
      return '<div class="stat-box"><div class="stat-num">' + s.n + '</div><div class="stat-lbl">' + s.l + '</div></div>';
    }).join("");
  }

  function renderTabs() {
    var counts = {
      all: ITEMS.length,
      surfing: ITEMS.filter(function(x){ return x.is_surfing_setup; }).length,
      multi: ITEMS.filter(function(x){ return x.lists_count >= 2; }).length,
      in_1m: ITEMS.filter(function(x){ return x.in_1m; }).length,
      in_3m: ITEMS.filter(function(x){ return x.in_3m; }).length,
      in_6m: ITEMS.filter(function(x){ return x.in_6m; }).length,
      fav: ITEMS.filter(function(x){ return isFav(x.symbol); }).length
    };
    var defs = [
      ["all", "📋 原版全榜"],
      ["surfing", "🏄 踩10/20EMA蓄势"],
      ["multi", "🏆 多榜超级龙头"],
      ["in_1m", "📈 1月强势"],
      ["in_3m", "📈 3月强势"],
      ["in_6m", "📈 6月强势"],
      ["fav", "⭐ 我的自选"]
    ];
    var bar = document.getElementById("tabsBar");
    bar.innerHTML = defs.map(function(d) {
      var k = d[0], lbl = d[1];
      var cls = "tab-btn" + (state.tab === k ? " active" : "");
      return '<button type="button" class="' + cls + '" data-tab="' + k + '">' +
        lbl + '<span class="badge">' + counts[k] + '</span></button>';
    }).join("");

    Array.prototype.forEach.call(bar.querySelectorAll(".tab-btn"), function(btn) {
      btn.addEventListener("click", function() {
        state.tab = btn.getAttribute("data-tab");
        renderTabs();
        renderCards();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });

    document.getElementById("favToolbar").classList.toggle("show", state.tab === "fav");
  }

  function getFilteredItems() {
    var q = state.query.trim().toUpperCase();
    var list = ITEMS.filter(function(it) {
      if (state.tab === "surfing" && !it.is_surfing_setup) return false;
      if (state.tab === "multi" && it.lists_count < 2) return false;
      if (state.tab === "in_1m" && !it.in_1m) return false;
      if (state.tab === "in_3m" && !it.in_3m) return false;
      if (state.tab === "in_6m" && !it.in_6m) return false;
      if (state.tab === "fav" && !isFav(it.symbol)) return false;

      if (state.onlyAdr6 && (it.adr_pct || 0) < 6.0) return false;
      if (state.onlyBull && !it.bull_ma_stack) return false;
      if (state.hideLev && it.leverage_tag) return false;
      if (state.hideBtc && it.btc_high_corr) return false;
      if (q) {
        var hay = (
          it.symbol + " " +
          (it.name || "") + " " +
          (it.cn_name || "") + " " +
          (it.cn_org_name || "") + " " +
          (it.cn_industry || "") + " " +
          (it.sector_zh || "")
        ).toUpperCase();
        if (hay.indexOf(q) === -1) return false;
      }
      return true;
    });

    list.sort(function(a, b) {
      var k = state.sort;
      if (k === "market_cap_desc" || k === "market_cap_asc") {
        var avCap = (a.market_cap !== null && a.market_cap !== undefined && !isNaN(a.market_cap) && a.market_cap > 0) ? a.market_cap : null;
        var bvCap = (b.market_cap !== null && b.market_cap !== undefined && !isNaN(b.market_cap) && b.market_cap > 0) ? b.market_cap : null;
        if (avCap === null && bvCap === null) return 0;
        if (avCap === null) return 1;
        if (bvCap === null) return -1;
        return k === "market_cap_desc" ? (bvCap - avCap) : (avCap - bvCap);
      }
      var av = (a[k] === null || a[k] === undefined) ? -999999 : a[k];
      var bv = (b[k] === null || b[k] === undefined) ? -999999 : b[k];
      return bv - av;
    });
    return list;
  }

  function drawKline(canvas, item, opts) {
    opts = opts || {};
    var bars = item.bars || [];
    if (!bars.length) return null;

    var rect = canvas.getBoundingClientRect();
    var w = Math.max(100, rect.width || canvas.parentElement.clientWidth || 320);
    var h = Math.max(120, rect.height || canvas.parentElement.clientHeight || 225);
    var dpr = window.devicePixelRatio || 1;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    var ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    var cs = getComputedStyle(document.documentElement);
    var gridCol = cs.getPropertyValue("--grid-line").trim() || "#1f2937";
    var axisCol = cs.getPropertyValue("--axis-text").trim() || "#8b949e";
    var canvasBg = cs.getPropertyValue("--canvas-bg").trim() || "#0b0f14";

    var padL = opts.modal ? 10 : 6;
    var padR = opts.modal ? 64 : 58;
    var padT = opts.modal ? 24 : 22;
    var padB = opts.modal ? 24 : 18;
    var plotW = w - padL - padR;
    var availH = h - padT - padB;
    var priceH = Math.round(availH * 0.72);
    var gapH = 12;
    var volTop = padT + priceH + gapH;
    var volH = availH - priceH - gapH;

    ctx.fillStyle = canvasBg;
    ctx.fillRect(0, 0, w, h);

    var minP = Infinity, maxP = -Infinity, maxV = 0;
    for (var i = 0; i < bars.length; i++) {
      if (bars[i].l < minP) minP = bars[i].l;
      if (bars[i].h > maxP) maxP = bars[i].h;
      if (bars[i].v > maxV) maxV = bars[i].v;
    }
    if (item.pivot_high && item.pivot_high > maxP) maxP = item.pivot_high;
    var pRange = Math.max(0.01, maxP - minP);
    minP -= pRange * 0.06;
    maxP += pRange * 0.08;
    pRange = maxP - minP;
    if (maxV <= 0) maxV = 1;

    function yPrice(p) { return padT + (1 - (p - minP) / pRange) * priceH; }
    function yVol(v) { return volTop + (1 - Math.min(v, maxV) / maxV) * volH; }

    var n = bars.length;
    var step = plotW / n;
    var cw = Math.max(1.8, Math.min(8.5, step * 0.66));

    // 背景网格
    ctx.strokeStyle = gridCol;
    ctx.lineWidth = 1;
    ctx.font = (opts.modal ? "11px" : "10px") + " -apple-system, BlinkMacSystemFont, sans-serif";
    ctx.fillStyle = axisCol;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (var g = 0; g <= 3; g++) {
      var gp = minP + (pRange * g) / 3;
      var gy = Math.round(yPrice(gp)) + 0.5;
      ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
      ctx.fillText(fmtPrice(gp), w - padR + 4, gy);
    }

    // K 线柱体 + 成交量
    var cUp = upColor(), cDn = downColor();
    for (var j = 0; j < n; j++) {
      var b = bars[j];
      var cx = padL + j * step + step * 0.5;
      var col = b.c >= b.o ? cUp : cDn;
      ctx.strokeStyle = col; ctx.fillStyle = col; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(cx, yPrice(b.h)); ctx.lineTo(cx, yPrice(b.l)); ctx.stroke();
      var yo = yPrice(b.o), yc = yPrice(b.c);
      ctx.fillRect(cx - cw / 2, Math.min(yo, yc), cw, Math.max(1.3, Math.abs(yc - yo)));
      var vy = yVol(b.v);
      ctx.globalAlpha = j === n - 1 ? 0.96 : 0.6;
      ctx.fillRect(cx - cw / 2, vy, cw, Math.max(1, volTop + volH - vy));
      ctx.globalAlpha = 1.0;
    }

    // Qullamaggie 原版三均线：10 EMA / 20 EMA / 50 SMA
    function drawMA(arr, color, lw) {
      if (!arr) return;
      ctx.strokeStyle = color; ctx.lineWidth = lw;
      ctx.beginPath();
      var started = false;
      for (var k = 0; k < n; k++) {
        var val = arr[k];
        if (val === null || val === undefined) continue;
        var mx = padL + k * step + step * 0.5, my = yPrice(val);
        if (!started) { ctx.moveTo(mx, my); started = true; }
        else { ctx.lineTo(mx, my); }
      }
      ctx.stroke();
    }
    drawMA(item.sma50, "#a855f7", 1.35);
    drawMA(item.ema20, "#38bdf8", 1.35);
    drawMA(item.ema10, "#f59e0b", 1.45);

    // 蓄势突破关注位虚线
    if (item.is_surfing_setup && item.pivot_high) {
      var py = yPrice(item.pivot_high);
      var pxStart = padL + Math.max(0, n - 14) * step;
      ctx.save();
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = "#f97316";
      ctx.lineWidth = 1.35;
      ctx.beginPath(); ctx.moveTo(pxStart, py); ctx.lineTo(w - padR, py); ctx.stroke();
      ctx.restore();
      ctx.font = "bold 9.5px -apple-system, sans-serif";
      ctx.fillStyle = state.dark ? "#fdba74" : "#c2410c";
      ctx.textAlign = "right";
      ctx.fillText("突破关注 $" + fmtPrice(item.pivot_high), w - padR - 4, Math.max(padT + 8, py - 7));
    }

    // 20日均量虚线
    if (item.vol_ma20 && item.vol_ma20 > 0) {
      var vmy = yVol(item.vol_ma20);
      ctx.save(); ctx.setLineDash([3, 3]); ctx.strokeStyle = "#f59e0b"; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(padL, vmy); ctx.lineTo(w - padR, vmy); ctx.stroke();
      ctx.restore();
    }

    // 最新价右侧高亮标
    var lastY = yPrice(bars[n - 1].c);
    ctx.fillStyle = bars[n - 1].c >= bars[n - 1].o ? cUp : cDn;
    ctx.fillRect(w - padR + 2, lastY - 8, padR - 4, 16);
    ctx.fillStyle = "#fff"; ctx.font = "bold 10px -apple-system, sans-serif"; ctx.textAlign = "center";
    ctx.fillText(fmtPrice(bars[n - 1].c), w - padR + (padR - 2) / 2, lastY + 0.5);

    // 底部日期刻度
    ctx.fillStyle = axisCol; ctx.font = "10px -apple-system, sans-serif";
    ctx.textAlign = "left"; ctx.fillText(bars[0].date.slice(5), padL, h - 7);
    ctx.textAlign = "center"; ctx.fillText(bars[Math.floor(n / 2)].date.slice(5), padL + plotW / 2, h - 7);
    ctx.textAlign = "right"; ctx.fillText(bars[n - 1].date.slice(5), w - padR, h - 7);

    // 十字准星（仅弹窗）
    if (opts.hoverIdx !== undefined && opts.hoverIdx >= 0 && opts.hoverIdx < n) {
      var hi = opts.hoverIdx;
      var hx = padL + hi * step + step * 0.5;
      var hy = yPrice(bars[hi].c);
      ctx.save(); ctx.setLineDash([3, 3]); ctx.strokeStyle = axisCol; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(hx, padT); ctx.lineTo(hx, volTop + volH); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(padL, hy); ctx.lineTo(w - padR, hy); ctx.stroke();
      ctx.restore();
    }

    return { padL: padL, plotW: plotW, step: step, n: n };
  }

  function searchCatalog(qUpper, excludeSet) {
    if (!qUpper || !CATALOG.length) return { total: 0, rows: [] };
    var matched = [];
    for (var i = 0; i < CATALOG.length; i++) {
      var r = CATALOG[i];
      var sym = String(r[0] || "").toUpperCase();
      if (!sym || excludeSet[sym]) continue;
      var en = String(r[2] || "").toUpperCase();
      var cn = String(r[3] || "").toUpperCase();
      var sec = String(r[9] || "").toUpperCase();
      var tier = -1;
      if (sym === qUpper) tier = 0;
      else if (sym.indexOf(qUpper) === 0) tier = 1;
      else if (cn && cn.indexOf(qUpper) !== -1) tier = 2;
      else if (en.indexOf(qUpper) !== -1 || sec.indexOf(qUpper) !== -1 || sym.indexOf(qUpper) !== -1) tier = 3;
      if (tier >= 0) matched.push({ tier: tier, row: r });
    }
    matched.sort(function(a, b) {
      if (a.tier !== b.tier) return a.tier - b.tier;
      return (b.row[6] || 0) - (a.row[6] || 0);
    });
    var rows = [];
    for (var j = 0; j < Math.min(40, matched.length); j++) rows.push(matched[j].row);
    return { total: matched.length, rows: rows };
  }

  function renderCatalogResults(qUpper, shownSet) {
    var wrap = document.getElementById("catalogSearchWrap");
    var head = document.getElementById("catalogSearchHead");
    var grid = document.getElementById("catalogSearchGrid");
    if (!wrap || !head || !grid) return 0;

    if (!qUpper) {
      wrap.classList.remove("show");
      head.innerHTML = "";
      grid.innerHTML = "";
      return 0;
    }

    var res = searchCatalog(qUpper, shownSet);
    if (!res.total) {
      wrap.classList.remove("show");
      head.innerHTML = "";
      grid.innerHTML = "";
      return 0;
    }

    wrap.classList.add("show");
    var limitNote = res.total > res.rows.length ? ("，按成交额展示前 " + res.rows.length + " 只") : "";
    head.innerHTML =
      '<span>🔎 全美股 / 币安股票库搜索结果（共匹配 ' + res.total + ' 只' + limitNote + '）</span>' +
      '<span class="sub">全库共收录 ' + CATALOG.length + ' 只 NASDAQ / NYSE / AMEX 股票与 ETF</span>';

    var effAdr = META.effective_min_adr || 4.0;
    grid.innerHTML = res.rows.map(function(r) {
      var sym = r[0];
      var ex = EX_NAMES[r[1]] || "NASDAQ";
      var en = r[2] || "";
      var cn = r[3] || "";
      var close = r[4];
      var chg = r[5];
      var dv = (r[6] || 0) * 1000;
      var cap = (r[7] || 0) * 1e6;
      var flags = r[8] || 0;
      var secZh = r[9] || "";
      var p1m = r[10], p3m = r[11], p6m = r[12];
      var atrP = r[13];
      var levTag = r[14] || "";

      var isFund = (flags & 1) !== 0;
      var aboveSma50 = (flags & 2) !== 0;
      var bullStack = (flags & 4) !== 0;
      var isLevLong = (flags & 8) !== 0;
      var isInv = (flags & 16) !== 0;
      var passLiq = (flags & 32) !== 0;
      var inScreened = !!ITEM_BY_SYM[sym];

      var nameDisp = (cn && hasCjk(cn) && cn !== en) ? (en ? (cn + " · " + en) : cn) : (en || cn || sym);
      var chgCls = (chg || 0) >= 0 ? "up" : "down";
      var chgTxt = (chg === null || chg === undefined) ? "-" : (((chg >= 0 ? "+" : "") + Number(chg).toFixed(2) + "%"));

      var tags = [];
      if (inScreened) {
        tags.push('<span class="tag tag-green">✅ 已入选今日原版全榜（被当前标签/开关隐藏）</span>');
      } else {
        var reasons = [];
        if (isInv) reasons.push("反向做空ETF");
        if (!passLiq) reasons.push("未达流动性/股价门槛");
        if (!aboveSma50) reasons.push("低于50日均线");
        if (atrP !== null && atrP !== undefined && atrP < effAdr) reasons.push("波动偏低(ATR<" + effAdr + "%)");
        if (!reasons.length) reasons.push("未进1M/3M/6M前3%");
        tags.push('<span class="tag tag-gray">未入选原因：' + esc(reasons.join(" · ")) + '</span>');
      }
      if (levTag) tags.push('<span class="tag tag-red">🔴 ' + esc(levTag) + '</span>');
      if (bullStack) tags.push('<span class="tag tag-green">✓ 多头排列</span>');
      else if (aboveSma50) tags.push('<span class="tag tag-blue">✓ 站稳50日线</span>');
      if (secZh) tags.push('<span class="tag tag-gray">' + esc(secZh) + '</span>');

      var tvSym = encodeURIComponent(ex + ":" + sym);
      var tvUrl = "https://cn.tradingview.com/chart/?symbol=" + tvSym;
      var emUrl = "https://quote.eastmoney.com/us/" + encodeURIComponent(sym) + ".html";
      var capLabel = isFund ? "基金规模" : "总市值";

      var cardCls = "cat-card" + (inScreened ? " is-in-list" : "") + ((isLevLong || isInv) ? " is-leveraged" : "");
      var switchBtn = inScreened
        ? '<button class="act-btn gold cat-show-btn" type="button" data-sym="' + esc(sym) + '">切到原版全榜看K线</button>'
        : '';

      return '<article class="' + cardCls + '">' +
        '<div class="card-head">' +
          '<div>' +
            '<div class="sym-line">' +
              '<span class="sym">' + esc(sym) + '</span>' +
              '<span class="cat-ex">' + esc(ex) + '</span>' +
            '</div>' +
            '<div class="comp-name">' + esc(nameDisp) + '</div>' +
          '</div>' +
          '<div class="price-box">' +
            '<div class="price">' + (close !== null && close !== undefined ? ("$" + fmtPrice(close)) : "-") + '</div>' +
            '<div class="chg ' + chgCls + '">' + chgTxt + '</div>' +
          '</div>' +
        '</div>' +
        '<div class="tags">' + tags.join("") + '</div>' +
        '<div class="metrics">' +
          '<div class="m-item"><span class="m-lbl">估算振幅(ATR%)</span><span class="m-val">' + (atrP !== null && atrP !== undefined ? (Number(atrP).toFixed(1) + "%") : "-") + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">1个月涨幅</span><span class="m-val ' + ((p1m || 0) >= 0 ? "up" : "down") + '">' + fmtPct(p1m) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">3个月涨幅</span><span class="m-val ' + ((p3m || 0) >= 0 ? "up" : "down") + '">' + fmtPct(p3m) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">6个月涨幅</span><span class="m-val ' + ((p6m || 0) >= 0 ? "up" : "down") + '">' + fmtPct(p6m) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">美股日成交额</span><span class="m-val">' + fmtMoney(dv) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">' + capLabel + '</span><span class="m-val">' + esc(fmtCap(cap)) + '</span></div>' +
        '</div>' +
        '<div class="action-bar">' +
          switchBtn +
          '<a class="act-btn tv" href="' + tvUrl + '" target="_blank" rel="noopener">📈 TradingView 实时K线</a>' +
          '<button class="act-btn copy-btn" type="button" data-copy="' + esc(sym) + '">📋 复制代码</button>' +
          '<a class="act-btn" href="' + emUrl + '" target="_blank" rel="noopener">📊 东方财富中文资料</a>' +
        '</div>' +
      '</article>';
    }).join("");

    Array.prototype.forEach.call(grid.querySelectorAll(".copy-btn"), function(btn) {
      btn.addEventListener("click", function() {
        var sym = btn.getAttribute("data-copy");
        copyText(sym, "已复制 " + sym + "，去币安搜索粘贴即可");
      });
    });
    Array.prototype.forEach.call(grid.querySelectorAll(".cat-show-btn"), function(btn) {
      btn.addEventListener("click", function() {
        state.tab = "all";
        state.onlyAdr6 = false; state.onlyBull = false; state.hideLev = false; state.hideBtc = false;
        ["fltAdr6", "fltBull", "fltNoLev", "fltNoBtc"].forEach(function(id) {
          var el = document.getElementById(id);
          if (el) el.checked = false;
        });
        ["chipAdr6", "chipBull", "chipNoLev", "chipNoBtc"].forEach(function(id) {
          var el = document.getElementById(id);
          if (el) el.classList.remove("on");
        });
        renderTabs();
        renderCards();
        window.scrollTo({ top: 0, behavior: "smooth" });
      });
    });
    return res.total;
  }

  var currentList = [];

  function renderCards() {
    currentList = getFilteredItems();
    var grid = document.getElementById("cardsGrid");
    var qUpper = state.query.trim().toUpperCase();
    var shownSet = {};
    for (var si = 0; si < currentList.length; si++) { shownSet[currentList[si].symbol] = true; }
    var catTotal = renderCatalogResults(qUpper, shownSet);

    if (qUpper && !currentList.length && catTotal > 0) {
      document.getElementById("resultCount").textContent =
        "今日 Qullamaggie 精选榜 0 只命中，已在全美股库中找到 " + catTotal + " 只";
      grid.innerHTML = "";
      return;
    }

    document.getElementById("resultCount").textContent = "当前显示 " + currentList.length + " 只强势领头羊" +
      (qUpper && catTotal > 0 ? ("（下方另附全美股库 " + catTotal + " 只结果）") : "");

    if (!currentList.length) {
      grid.innerHTML = '<div class="empty-state">' + (state.tab === "fav"
        ? "你还没有点 ⭐ 收藏任何股票。去「原版全榜」或全屏翻图时点一下 ☆ 就会收进这里！"
        : (qUpper
          ? ("在今日精选榜和全美股库中均未找到与「" + esc(state.query.trim()) + "」匹配的股票。")
          : "当前筛选条件下暂无符合要求的股票，可切换上方标签或放宽开关。")) + '</div>';
      return;
    }

    grid.innerHTML = currentList.map(function(it, idx) {
      var chgCls = (it.day_chg_pct || 0) >= 0 ? "up" : "down";
      var chgSign = (it.day_chg_pct || 0) >= 0 ? "+" : "";
      var fav = isFav(it.symbol);

      var tags = [];
      if (it.leverage_tag) {
        tags.push('<span class="tag tag-red">🔴 ' + esc(it.leverage_tag) + '</span>');
      }
      if (it.lists_count === 3) {
        tags.push('<span class="tag tag-amber">🏆 1M/3M/6M 三榜超级龙头</span>');
      } else if (it.lists_count === 2) {
        var names = [];
        if (it.in_1m) names.push("1M");
        if (it.in_3m) names.push("3M");
        if (it.in_6m) names.push("6M");
        tags.push('<span class="tag tag-amber">🔥 ' + names.join("/") + ' 双榜龙头</span>');
      } else {
        var one = it.in_1m ? "1M" : (it.in_3m ? "3M" : "6M");
        tags.push('<span class="tag tag-blue">📈 ' + one + '涨幅前3%</span>');
      }
      tags.push('<span class="tag tag-orange">⚡ ADR ' + Number(it.adr_pct).toFixed(2) + '%</span>');
      if (it.is_surfing_setup) {
        tags.push('<span class="tag tag-green">🏄 ' + esc(it.surf_label || "踩10/20EMA") + '</span>');
      }
      if (it.btc_high_corr) {
        var ct = (it.btc_corr !== null && it.btc_corr !== undefined) ? " r=" + it.btc_corr.toFixed(2) : "";
        tags.push('<span class="tag tag-purple">🔗 BTC高联动' + ct + '</span>');
      }
      var indLabel = it.cn_industry || it.sector_zh;
      if (indLabel) {
        tags.push('<span class="tag tag-gray">' + esc(indLabel) + '</span>');
      }

      var capLabel = it.is_fund ? "基金规模" : "总市值";
      var capText = (it.market_cap !== null && it.market_cap !== undefined && !isNaN(it.market_cap) && it.market_cap > 0)
        ? (fmtCap(it.market_cap) + (it.cap_tier ? " · " + it.cap_tier : ""))
        : "暂无";

      var cardCls = "card" + (it.leverage_tag ? " is-leveraged" : "") + (fav ? " is-fav" : "");
      return '<article class="' + cardCls + '">' +
        '<div class="card-head">' +
          '<div>' +
            '<div class="sym-line">' +
              '<span class="rank-badge">#' + (idx + 1) + '</span>' +
              '<span class="sym">' + esc(it.symbol) + '</span>' +
              '<button type="button" class="star-btn' + (fav ? " on" : "") + '" data-star="' + esc(it.symbol) + '">' + (fav ? "★ 已自选" : "☆ 自选") + '</button>' +
            '</div>' +
            '<div class="comp-name">' + esc(getDisplayCompName(it)) + '</div>' +
          '</div>' +
          '<div class="price-box">' +
            '<div class="price">$' + fmtPrice(it.last_close) + '</div>' +
            '<div class="chg ' + chgCls + '">' + chgSign + Number(it.day_chg_pct || 0).toFixed(2) + '%</div>' +
          '</div>' +
        '</div>' +
        '<div class="tags">' + tags.join("") + '</div>' +
        '<div class="chart-wrap" data-idx="' + idx + '">' +
          '<canvas></canvas>' +
          '<div class="chart-legend"><span style="color:#f59e0b">E10</span><span style="color:#38bdf8">E20</span><span style="color:#a855f7">S50</span></div>' +
          '<span class="chart-hint">点击放大连翻</span>' +
        '</div>' +
        '<div class="metrics">' +
          '<div class="m-item"><span class="m-lbl">ADR% (20日)</span><span class="m-val">' + Number(it.adr_pct).toFixed(2) + '%</span></div>' +
          '<div class="m-item"><span class="m-lbl">1个月涨幅</span><span class="m-val ' + ((it.perf_1m || 0) >= 0 ? "up" : "down") + '">' + fmtPct(it.perf_1m) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">3个月涨幅</span><span class="m-val ' + ((it.perf_3m || 0) >= 0 ? "up" : "down") + '">' + fmtPct(it.perf_3m) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">6个月涨幅</span><span class="m-val ' + ((it.perf_6m || 0) >= 0 ? "up" : "down") + '">' + fmtPct(it.perf_6m) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">美股日成交额</span><span class="m-val">' + fmtMoney(it.dollar_vol) + '</span></div>' +
          '<div class="m-item"><span class="m-lbl">' + capLabel + '</span><span class="m-val">' + esc(capText) + '</span></div>' +
        '</div>' +
        '<div class="action-bar">' + buildLinksHtml(it, false) + '</div>' +
      '</article>';
    }).join("");

    Array.prototype.forEach.call(grid.querySelectorAll(".chart-wrap"), function(wrap) {
      var idx = parseInt(wrap.getAttribute("data-idx"), 10);
      var item = currentList[idx];
      var canvas = wrap.querySelector("canvas");
      if (item && canvas) drawKline(canvas, item, {});
      wrap.addEventListener("click", function() { openModalAt(idx); });
    });

    Array.prototype.forEach.call(grid.querySelectorAll(".star-btn"), function(btn) {
      btn.addEventListener("click", function() { toggleFav(btn.getAttribute("data-star")); });
    });

    Array.prototype.forEach.call(grid.querySelectorAll(".copy-btn"), function(btn) {
      btn.addEventListener("click", function() {
        var sym = btn.getAttribute("data-copy");
        copyText(sym, "已复制 " + sym + "，去币安搜索粘贴即可");
      });
    });

    Array.prototype.forEach.call(grid.querySelectorAll(".detail-btn"), function(btn) {
      btn.addEventListener("click", function() {
        openDetailBySym(btn.getAttribute("data-sym"));
      });
    });
  }

  // 公司中文详情弹窗
  var detailModal = document.getElementById("detailModal");
  var detailTitle = document.getElementById("detailTitle");
  var detailSub = document.getElementById("detailSub");
  var detailBadges = document.getElementById("detailBadges");
  var detailGrid = document.getElementById("detailGrid");
  var detailProfile = document.getElementById("detailProfile");
  var detailLinks = document.getElementById("detailLinks");

  function openDetailBySym(sym) {
    var it = null;
    for (var i = 0; i < ITEMS.length; i++) {
      if (ITEMS[i].symbol === sym) { it = ITEMS[i]; break; }
    }
    if (!it) return;
    var rankPos = -1;
    for (var j = 0; j < currentList.length; j++) {
      if (currentList[j].symbol === sym) { rankPos = j; break; }
    }
    var prefix = rankPos >= 0 ? ("#" + (rankPos + 1) + " ") : "";
    var cnMain = (it.cn_org_name && hasCjk(it.cn_org_name))
      ? it.cn_org_name
      : ((it.cn_name && hasCjk(it.cn_name)) ? it.cn_name : it.name);
    detailTitle.textContent = prefix + it.symbol + " · " + cnMain;
    var subParts = [];
    if (it.name && it.name !== cnMain) subParts.push(it.name);
    if (it.country) subParts.push(it.country);
    detailSub.textContent = subParts.join(" ｜ ");

    var bHtml = [];
    if (it.leverage_tag) {
      bHtml.push('<span class="tag tag-red">🔴 ' + esc(it.leverage_tag) + '</span>');
    }
    if (it.cap_tier) {
      bHtml.push('<span class="tag tag-blue">' + esc(it.cap_tier) + '</span>');
    }
    if (it.earnings_soon) {
      bHtml.push('<span class="tag tag-amber">⚠️ 临近财报（' + esc(it.next_earnings) + '）</span>');
    }
    detailBadges.innerHTML = bHtml.join("");

    var capLabel = it.is_fund ? "基金规模" : "总市值";
    var capVal = (it.market_cap && it.market_cap > 0)
      ? (fmtCap(it.market_cap) + (it.cap_tier ? "（" + it.cap_tier + "）" : ""))
      : "暂无";
    var indVal = it.cn_industry || it.sector_zh || "暂无";
    var earnVal = it.next_earnings
      ? (it.next_earnings + (it.earnings_soon ? " · 临近!" : ""))
      : (it.is_fund ? "无财报（基金）" : "暂无");
    var peVal = (it.pe_ttm !== null && it.pe_ttm !== undefined && !isNaN(it.pe_ttm))
      ? (it.pe_ttm > 0 ? Number(it.pe_ttm).toFixed(1) + " 倍" : "亏损/负值")
      : "暂无";
    var revVal = (it.rev_yoy !== null && it.rev_yoy !== undefined && !isNaN(it.rev_yoy))
      ? ((it.rev_yoy >= 0 ? "+" : "") + Number(it.rev_yoy).toFixed(1) + "%")
      : "暂无";
    var empParts = [];
    if (it.found_date) empParts.push(it.found_date + "成立");
    if (it.emp_num !== null && it.emp_num !== undefined && it.emp_num !== "") {
      var empStr = Number(it.emp_num) > 0 ? (Math.round(Number(it.emp_num)).toLocaleString() + "人") : String(it.emp_num);
      empParts.push(empStr);
    }
    var empVal = empParts.length ? empParts.join(" / ") : "暂无";

    detailGrid.innerHTML =
      '<div class="d-cell"><span class="d-lbl">' + capLabel + '</span><span class="d-val">' + esc(capVal) + '</span></div>' +
      '<div class="d-cell"><span class="d-lbl">所属行业</span><span class="d-val">' + esc(indVal) + '</span></div>' +
      '<div class="d-cell"><span class="d-lbl">下次财报日</span><span class="d-val' + (it.earnings_soon ? " warn" : "") + '">' + esc(earnVal) + '</span></div>' +
      '<div class="d-cell"><span class="d-lbl">市盈率 (TTM)</span><span class="d-val">' + esc(peVal) + '</span></div>' +
      '<div class="d-cell"><span class="d-lbl">营收同比增速</span><span class="d-val">' + esc(revVal) + '</span></div>' +
      '<div class="d-cell"><span class="d-lbl">成立时间 / 员工数</span><span class="d-val">' + esc(empVal) + '</span></div>';

    var profText = String(it.cn_profile || "").trim();
    if (!profText) {
      profText = it.is_fund
        ? ("「" + cnMain + "」为美股交易所交易基金/票据（ETF/ETN），暂无详细文字简介，请点击下方中文平台查看。")
        : ("暂未获取到「" + cnMain + "」的中文主营业务简介，你可以点击下方「东方财富中文行情」或「雪球中文讨论」直接查看中文资料。");
    }
    detailProfile.textContent = profText;

    var symEnc = encodeURIComponent(it.symbol);
    var emUrl = "https://quote.eastmoney.com/us/" + symEnc + ".html";

    detailLinks.innerHTML =
      '<a class="act-btn tv" href="' + emUrl + '" target="_blank" rel="noopener">📊 东方财富完整中文资料（公司/财报/新闻）</a>';

    detailModal.classList.add("open");
  }

  document.getElementById("detailClose").addEventListener("click", function() {
    detailModal.classList.remove("open");
  });
  detailModal.addEventListener("click", function(e) {
    if (e.target === detailModal) detailModal.classList.remove("open");
  });

  // 全屏连续翻图弹窗
  var modal = document.getElementById("chartModal");
  var modalCanvas = document.getElementById("modalCanvas");
  var modalInfo = document.getElementById("modalInfo");
  var modalTitle = document.getElementById("modalTitle");
  var modalSub = document.getElementById("modalSub");
  var modalStarBtn = document.getElementById("modalStarBtn");
  var modalLinks = document.getElementById("modalLinks");
  var activeIdx = -1;
  var activeGeom = null;

  function syncModalState() {
    if (activeIdx < 0 || activeIdx >= currentList.length) return;
    var it = currentList[activeIdx];
    var fav = isFav(it.symbol);
    modalStarBtn.textContent = fav ? "★ 已在自选" : "☆ 加入自选";
    modalSub.textContent = "第 " + (activeIdx + 1) + " / " + currentList.length + " 只 ｜ ADR " +
      Number(it.adr_pct).toFixed(2) + "% ｜ 1M " + fmtPct(it.perf_1m) + " / 3M " + fmtPct(it.perf_3m) +
      " / 6M " + fmtPct(it.perf_6m) + (it.is_surfing_setup ? " ｜ " + it.surf_label : "");
  }

  function updateModalInfo(barIdx) {
    var item = currentList[activeIdx];
    if (!item || !item.bars || !item.bars[barIdx]) return;
    var b = item.bars[barIdx];
    var pct = b.o > 0 ? ((b.c - b.o) / b.o * 100).toFixed(2) : "0.00";
    var color = b.c >= b.o ? upColor() : downColor();
    modalInfo.innerHTML =
      '<strong>' + b.date + '</strong>' +
      '<span>开 $' + fmtPrice(b.o) + '</span>' +
      '<span>高 $' + fmtPrice(b.h) + '</span>' +
      '<span>低 $' + fmtPrice(b.l) + '</span>' +
      '<span style="color:' + color + ';font-weight:700;">收 $' + fmtPrice(b.c) + ' (' + (pct >= 0 ? "+" : "") + pct + '%)</span>' +
      '<span>成交量 ' + fmtVol(b.v) + '</span>';
  }

  function openModalAt(idx) {
    if (!currentList.length) return;
    activeIdx = Math.max(0, Math.min(currentList.length - 1, idx));
    var item = currentList[activeIdx];
    modalTitle.textContent = "#" + (activeIdx + 1) + " " + item.symbol + " · " + getDisplayCompName(item) + (item.leverage_tag ? " [" + item.leverage_tag + "]" : "");
    syncModalState();
    modalLinks.innerHTML = buildLinksHtml(item, true);
    Array.prototype.forEach.call(modalLinks.querySelectorAll(".copy-btn"), function(btn) {
      btn.addEventListener("click", function() {
        var sym = btn.getAttribute("data-copy");
        copyText(sym, "已复制 " + sym + "，去币安搜索粘贴即可");
      });
    });
    Array.prototype.forEach.call(modalLinks.querySelectorAll(".detail-btn"), function(btn) {
      btn.addEventListener("click", function() {
        openDetailBySym(btn.getAttribute("data-sym"));
      });
    });
    modal.classList.add("open");
    setTimeout(function() {
      activeGeom = drawKline(modalCanvas, item, { modal: true });
      if (item.bars && item.bars.length) updateModalInfo(item.bars.length - 1);
    }, 20);
  }

  function stepModal(delta) {
    if (!modal.classList.contains("open") || !currentList.length) return;
    var next = (activeIdx + delta + currentList.length) % currentList.length;
    openModalAt(next);
  }

  document.getElementById("prevBtn").addEventListener("click", function() { stepModal(-1); });
  document.getElementById("nextBtn").addEventListener("click", function() { stepModal(1); });
  modalStarBtn.addEventListener("click", function() {
    if (activeIdx >= 0 && activeIdx < currentList.length) toggleFav(currentList[activeIdx].symbol);
  });

  function handlePointer(clientX) {
    var item = currentList[activeIdx];
    if (!item || !activeGeom) return;
    var rect = modalCanvas.getBoundingClientRect();
    var x = clientX - rect.left;
    var barIdx = Math.floor((x - activeGeom.padL) / activeGeom.step);
    barIdx = Math.max(0, Math.min(activeGeom.n - 1, barIdx));
    activeGeom = drawKline(modalCanvas, item, { modal: true, hoverIdx: barIdx });
    updateModalInfo(barIdx);
  }

  modalCanvas.addEventListener("mousemove", function(e) { handlePointer(e.clientX); });
  modalCanvas.addEventListener("touchstart", function(e) {
    if (e.touches && e.touches[0]) handlePointer(e.touches[0].clientX);
  }, { passive: true });
  modalCanvas.addEventListener("touchmove", function(e) {
    if (e.touches && e.touches[0]) handlePointer(e.touches[0].clientX);
  }, { passive: true });

  document.getElementById("modalClose").addEventListener("click", function() {
    modal.classList.remove("open"); activeIdx = -1;
  });
  modal.addEventListener("click", function(e) {
    if (e.target === modal) { modal.classList.remove("open"); activeIdx = -1; }
  });

  // 键盘极速连翻：← / → / 空格 / Esc（优先关闭中文详情弹窗）
  document.addEventListener("keydown", function(e) {
    if (e.key === "Escape") {
      if (detailModal.classList.contains("open")) {
        detailModal.classList.remove("open");
        return;
      }
      if (modal.classList.contains("open")) {
        modal.classList.remove("open");
        activeIdx = -1;
      }
      return;
    }
    if (detailModal.classList.contains("open")) return;
    if (!modal.classList.contains("open")) return;
    if (e.key === "ArrowRight" || e.key === " ") { e.preventDefault(); stepModal(1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); stepModal(-1); }
    else if (e.key === "s" || e.key === "S") {
      if (activeIdx >= 0 && activeIdx < currentList.length) toggleFav(currentList[activeIdx].symbol);
    }
  });

  // 自选栏按钮
  document.getElementById("copyAllFavBtn").addEventListener("click", function() {
    if (!state.favs.length) { showToast("当前没有自选股票"); return; }
    var text = state.favs.join(", ");
    copyText(text, "已复制 " + state.favs.length + " 只自选代码！");
  });
  document.getElementById("clearFavBtn").addEventListener("click", function() {
    if (!state.favs.length) return;
    if (confirm("确定清空今天保存的所有自选吗？")) {
      state.favs = [];
      saveFavs(state.favs);
      renderTabs();
      renderCards();
      showToast("已清空自选");
    }
  });

  function bindChip(chipId, inputId, key) {
    var inp = document.getElementById(inputId);
    var chip = document.getElementById(chipId);
    inp.addEventListener("change", function() {
      state[key] = inp.checked;
      chip.classList.toggle("on", inp.checked);
      renderCards();
    });
  }
  bindChip("chipAdr6", "fltAdr6", "onlyAdr6");
  bindChip("chipBull", "fltBull", "onlyBull");
  bindChip("chipNoLev", "fltNoLev", "hideLev");
  bindChip("chipNoBtc", "fltNoBtc", "hideBtc");

  document.getElementById("sortSel").addEventListener("change", function(e) {
    state.sort = e.target.value; renderCards();
  });
  document.getElementById("searchInput").addEventListener("input", function(e) {
    state.query = e.target.value || ""; renderCards();
  });
  document.getElementById("themeToggle").addEventListener("click", function() {
    state.dark = !state.dark; applyThemeAndColors(); renderCards();
    if (activeIdx >= 0 && modal.classList.contains("open")) activeGeom = drawKline(modalCanvas, currentList[activeIdx], { modal: true });
  });
  document.getElementById("colorToggle").addEventListener("click", function() {
    state.greenUp = !state.greenUp; applyThemeAndColors(); renderCards();
    if (activeIdx >= 0 && modal.classList.contains("open")) activeGeom = drawKline(modalCanvas, currentList[activeIdx], { modal: true });
  });

  var resizeTimer = null;
  window.addEventListener("resize", function() {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function() {
      renderCards();
      if (activeIdx >= 0 && modal.classList.contains("open")) activeGeom = drawKline(modalCanvas, currentList[activeIdx], { modal: true });
    }, 120);
  });

  applyThemeAndColors();
  renderHeader();
  renderTradingHours();
  setInterval(renderTradingHours, 60000);
  renderTabs();
  renderCards();
})();
</script>
</body>
</html>
"""
    return html.replace("__PAYLOAD_JSON__", payload_json)


def run_scan(
    min_price: float,
    min_avg_vol: float,
    min_dollar_vol: float,
    min_adr: float,
    top_pct: float,
    force_refresh: bool,
    open_after: bool,
) -> None:
    t_start = time.time()
    print("=" * 62)
    print("  Qullamaggie 原版美股动量选股工具（纯做多 · 50+领头羊榜）")
    print("=" * 62)

    universe = fetch_us_universe(min_price=min_price, min_avg_vol=min_avg_vol, min_dollar_vol=min_dollar_vol)
    candidates, excluded_inverse = build_qullamaggie_candidates(universe, top_pct=top_pct)

    sym_list = [c["symbol"] for c in candidates]
    all_bars = load_or_fetch_klines(sym_list, force_refresh=force_refresh)

    # 防破坏旧报告保护：大盘基准双失败或候选股拉取比例低于 60% 时中止覆盖
    fetched_cands = sum(1 for s in sym_list if s in all_bars and len(all_bars[s]) > 0)
    if (not all_bars.get("QQQ") and not all_bars.get("SPY")) or (len(sym_list) > 0 and fetched_cands / len(sym_list) < 0.60):
        print(
            f"[错误] 行情拉取异常（QQQ={'OK' if all_bars.get('QQQ') else 'FAIL'}, "
            f"SPY={'OK' if all_bars.get('SPY') else 'FAIL'}, "
            f"候选股成功 {fetched_cands}/{len(sym_list)}），已取消覆盖旧报告。"
        )
        sys.exit(1)

    qqq_light = analyze_market_light("QQQ", "纳指100", all_bars.get("QQQ"))
    spy_light = analyze_market_light("SPY", "标普500", all_bars.get("SPY"))

    btc_bars = all_bars.get("BTC-USD")
    btc_returns: Dict[str, float] = {}
    if btc_bars and len(btc_bars) >= 2:
        for i in range(1, len(btc_bars)):
            prev_c = btc_bars[i - 1]["c"]
            curr_c = btc_bars[i]["c"]
            if prev_c > 0:
                btc_returns[btc_bars[i]["date"]] = (curr_c - prev_c) / prev_c

    print(f"[3/3] 正在精确计算 20日 ADR%、三均线与大盘状态...")
    now_bj = datetime.datetime.now(BJ_TZ)
    computed: List[Dict[str, Any]] = []
    latest_bar_date = qqq_light.get("date", "") or spy_light.get("date", "")

    for c in candidates:
        sym = c["symbol"]
        bars = all_bars.get(sym)
        if not bars or len(bars) < 55:
            continue
        if bars[-1]["date"] > latest_bar_date:
            latest_bar_date = bars[-1]["date"]

        last_c = bars[-1]["c"]
        prev_c = bars[-2]["c"]
        day_chg_pct = (last_c - prev_c) / prev_c * 100.0 if prev_c > 0 else 0.0

        ema10_all = compute_ema_series(bars, 10)
        ema20_all = compute_ema_series(bars, 20)
        sma50_all = compute_sma_series(bars, 50)
        e10 = ema10_all[-1]
        e20 = ema20_all[-1]
        s50 = sma50_all[-1]
        if e10 is None or e20 is None or s50 is None:
            continue

        # 原版趋势硬过滤：必须站稳 50 日均线
        if last_c <= s50:
            continue

        adr_pct = calc_adr_pct(bars, 20)
        is_surfing, pivot_high, surf_label = evaluate_surfing_setup(bars, ema10_all, ema20_all, sma50_all, adr_pct)
        bull_ma_stack = (last_c > e10) and (e10 > e20) and (e20 > s50)

        btc_corr = calc_btc_correlation(bars, btc_returns, lookback=60)
        btc_high_corr = (btc_corr is not None and abs(btc_corr) >= 0.45) or (sym in CRYPTO_PROXY_STOCKS)

        # 综合排序权重
        ranks = [x for x in (c.get("rank_1m_pct"), c.get("rank_3m_pct"), c.get("rank_6m_pct")) if x is not None]
        avg_rank = sum(ranks) / len(ranks) if ranks else 50.0
        score = (
            c["lists_count"] * 22.0
            + avg_rank * 0.35
            + min(adr_pct, 12.0) * 1.8
            + (10.0 if is_surfing else 0.0)
            + (4.0 if c["dollar_vol"] >= 100_000_000 else 0.0)
        )

        show_n = min(100, len(bars))
        vol_ma20_val = round(sum(b["v"] for b in bars[-21:-1]) / 20.0, 1) if len(bars) >= 21 else 0.0
        sector_en = c.get("sector", "")
        sector_zh = SECTOR_ZH_MAP.get(sector_en, "美股ETF" if c.get("type") == "fund" else "")
        is_fund = (c.get("type") == "fund")
        mcap_val = safe_float(c.get("market_cap"))
        if is_fund and (mcap_val is None or mcap_val <= 0):
            mcap_val = safe_float(c.get("aum"))
        if mcap_val is not None and mcap_val <= 0:
            mcap_val = None
        pe_val = safe_float(c.get("pe_ttm"))
        rev_val = safe_float(c.get("rev_yoy"))
        next_earn_str, earn_soon = format_earnings_info(c.get("next_earnings_ts"), now_bj)

        computed.append({
            "symbol": sym,
            "exchange_sym": c.get("exchange_sym", sym),
            "name": c["name"],
            "type": c["type"],
            "is_fund": is_fund,
            "market_cap": round(mcap_val, 0) if mcap_val is not None else None,
            "cap_tier": classify_market_cap(mcap_val, is_fund),
            "pe_ttm": round(pe_val, 1) if pe_val is not None else None,
            "rev_yoy": round(rev_val, 1) if rev_val is not None else None,
            "next_earnings": next_earn_str,
            "earnings_soon": earn_soon,
            "sector_zh": sector_zh,
            "cn_name": "",
            "cn_org_name": "",
            "cn_industry": "",
            "cn_profile": "",
            "found_date": "",
            "emp_num": "",
            "country": "",
            "last_close": round(last_c, 4),
            "day_chg_pct": round(day_chg_pct, 2),
            "dollar_vol": round(c["dollar_vol"], 0),
            "adr_pct": adr_pct,
            "perf_1m": round(float(c["perf_1m"]), 1) if c.get("perf_1m") is not None else None,
            "perf_3m": round(float(c["perf_3m"]), 1) if c.get("perf_3m") is not None else None,
            "perf_6m": round(float(c["perf_6m"]), 1) if c.get("perf_6m") is not None else None,
            "in_1m": bool(c["in_1m"]),
            "in_3m": bool(c["in_3m"]),
            "in_6m": bool(c["in_6m"]),
            "lists_count": int(c["lists_count"]),
            "rank_1m_pct": c.get("rank_1m_pct"),
            "rank_3m_pct": c.get("rank_3m_pct"),
            "rank_6m_pct": c.get("rank_6m_pct"),
            "dist_ema10": round((last_c - e10) / e10 * 100.0, 1) if e10 > 0 else 0.0,
            "bull_ma_stack": bull_ma_stack,
            "is_surfing_setup": is_surfing,
            "surf_label": surf_label,
            "pivot_high": pivot_high,
            "leverage_tag": c.get("leverage_tag", ""),
            "btc_corr": btc_corr,
            "btc_high_corr": btc_high_corr,
            "score": round(score, 1),
            "bars": bars[-show_n:],
            "ema10": ema10_all[-show_n:],
            "ema20": ema20_all[-show_n:],
            "sma50": sma50_all[-show_n:],
            "vol_ma20": vol_ma20_val,
        })

    # ADR 硬门槛：默认 4.0%，若不足 50 只则自动温和放宽至 3.5%
    results = [x for x in computed if x["adr_pct"] >= min_adr]
    relaxed_adr = False
    effective_min_adr = min_adr
    if len(results) < 50 and min_adr > 3.5:
        results = [x for x in computed if x["adr_pct"] >= 3.5]
        relaxed_adr = True
        effective_min_adr = 3.5

    results.sort(key=lambda x: x["score"], reverse=True)

    # 仅对最终入选标的拉取东方财富中文简称、行业与公司概况（速度快且请求量极小）
    cn_profiles = fetch_cn_profiles(results, force_refresh=force_refresh)
    for it in results:
        prof = cn_profiles.get(it["symbol"]) or {}
        cn_abbr = str(prof.get("cn_abbr") or "").strip()
        if not cn_abbr and it["symbol"] in POPULAR_ETF_CN_MAP:
            cn_abbr = POPULAR_ETF_CN_MAP[it["symbol"]]
        cn_org = str(prof.get("cn_org_name") or "").strip()
        cn_ind = str(prof.get("cn_industry") or "").strip()
        cn_prof = str(prof.get("cn_profile") or "").strip()
        if it.get("is_fund") and not cn_prof:
            cn_prof = build_etf_cn_profile(
                it["symbol"], cn_abbr, it.get("name", ""), it.get("leverage_tag", ""), it.get("market_cap")
            )
        it["cn_name"] = cn_abbr
        it["cn_org_name"] = cn_org
        it["cn_industry"] = cn_ind
        it["cn_profile"] = cn_prof
        it["found_date"] = str(prof.get("found_date") or "").strip()
        it["emp_num"] = prof.get("emp_num", "")
        it["country"] = str(prof.get("country") or "").strip()

    print("[附加] 正在构建全美股/币安股票搜索目录（含中文名）...")
    bulk_cn_map = fetch_us_cn_names_bulk(force_refresh=force_refresh)
    full_catalog = fetch_full_us_catalog(
        min_price=min_price,
        min_avg_vol=min_avg_vol,
        min_dollar_vol=min_dollar_vol,
        cn_name_map=bulk_cn_map,
        screened_profiles=cn_profiles,
    )

    scan_time_bj = datetime.datetime.now(BJ_TZ).strftime("%Y-%m-%d %H:%M")

    meta = {
        "scan_time_bj": scan_time_bj,
        "latest_bar_date": latest_bar_date,
        "min_price": min_price,
        "min_avg_vol": min_avg_vol,
        "min_dollar_vol": min_dollar_vol,
        "min_adr": min_adr,
        "effective_min_adr": effective_min_adr,
        "relaxed_adr": relaxed_adr,
        "top_pct": top_pct,
        "excluded_inverse": excluded_inverse,
        "universe_count": len(universe),
        "catalog_count": len(full_catalog),
        "total_hits": len(results),
        "markets": [qqq_light, spy_light],
    }

    html = build_html_report(meta, results, catalog=full_catalog)
    for out_path in (OUTPUT_HTML, INDEX_HTML):
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(html)

    multi_cnt = sum(1 for x in results if x["lists_count"] >= 2)
    surf_cnt = sum(1 for x in results if x["is_surfing_setup"])
    print("=" * 62)
    print(f"  扫描完成！总耗时 {time.time() - t_start:.1f} 秒")
    print(f"  大盘天气：QQQ {qqq_light['status']} ｜ SPY {spy_light['status']}")
    print(
        f"  原版入选：{len(results)} 只（ADR≥{effective_min_adr}%）｜ "
        f"多榜超级龙头：{multi_cnt} 只 ｜ 踩10/20EMA蓄势：{surf_cnt} 只"
    )
    print(f"  本地报告：{OUTPUT_HTML}")
    print(f"  网页入口：{INDEX_HTML}")
    print("=" * 62)

    if open_after:
        if sys.platform == "win32" and hasattr(os, "startfile"):
            os.startfile(OUTPUT_HTML)
        else:
            subprocess.run(["open", OUTPUT_HTML], check=False)


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="Qullamaggie 原版美股动量选股工具（纯做多）")
    parser.add_argument("--refresh", action="store_true", help="忽略今日缓存，强制重新拉取最新日线")
    parser.add_argument("--min-price", type=float, default=5.0, help="最低股价（美元），默认 5")
    parser.add_argument("--min-avg-vol", type=float, default=500000.0, help="30日最低日均成交量（股），默认 500000")
    parser.add_argument("--min-dv", type=float, default=20000000.0, help="最低日成交额（美元），默认 20000000")
    parser.add_argument("--min-adr", type=float, default=4.0, help="20日最低 ADR% 门槛，默认 4.0")
    parser.add_argument("--top-pct", type=float, default=0.03, help="1M/3M/6M 各取前百分比，默认 0.03（前3%）")
    parser.add_argument("--open", action="store_true", help="完成后用系统浏览器打开报告")
    args = parser.parse_args()

    run_scan(
        min_price=args.min_price,
        min_avg_vol=args.min_avg_vol,
        min_dollar_vol=args.min_dv,
        min_adr=args.min_adr,
        top_pct=args.top_pct,
        force_refresh=args.refresh,
        open_after=args.open,
    )


if __name__ == "__main__":
    main()
