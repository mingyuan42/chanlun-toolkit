#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一行情数据采集（A 股 / 港股 / 美股 / 全球指数）—— chanlun-toolkit Skill 数据层。

接口与解析规则移植自两个 Apache-2.0 开源仓库（在此致谢）：
  * simonlin1212/a-stock-data        —— A 股：腾讯 K 线、同花顺 K 线、新浪复权因子、腾讯行情
  * simonlin1212/global-stock-data   —— 港美股 / 全球：Yahoo K 线、新浪美股日 K、腾讯港美股 K 线、
                                         同花顺港美股 K 线、腾讯 / 新浪实时行情
逐条来源与降级顺序见 references/data_sources.md。

统一出口：
    fetch_kline(symbol, period='day', adjust=None, start=None, end=None,
                limit=None, source='auto', market=None) -> dict
    fetch_quote(symbol, market=None) -> dict
    write_csv(result, path) -> str
    resolve_symbol(symbol, market=None) -> dict

输出 K 线行统一为：
    {"date": "YYYY-MM-DD"（分钟线 "YYYY-MM-DD HH:MM"）, "open", "high", "low", "close",
     "volume": 股/份/张（统一换算为股，见下）, "amount": 元/当地货币成交额或 None}

成交量口径（统一为「股」，A 股规则来自 a-stock-data §1.2）：
  * 腾讯 A 股：科创板 688/689 返回股，其余（主板/创业板/ETF/指数等）返回手 → ×100；
  * 同花顺 A 股 / 港美股：一律返回股；
  * 腾讯港美股、新浪美股、Yahoo：返回股。

复权口径：
  * A 股默认前复权 qfq（腾讯/同花顺均为等差口径，出现 ≤0 价格直接报错并可降级）；
  * 港股/美股默认 qfq：Yahoo 用 adj_close / close 的比例因子归一化到最新价；
    腾讯港美股仅支持 '' / qfq；同花顺港美股仅支持港股日线复权；
  * 分钟线只能不复权（adjust=''）。

CLI：
    python3 market_data.py 688825 --period day --limit 120 --out daily.csv --meta daily.meta.json
    python3 market_data.py 688825 --period m30 --limit 320 --out m30.csv
    python3 market_data.py 00700.HK --period day --limit 120 --out hk.csv
    python3 market_data.py AAPL --period day --limit 120 --out us.csv
    python3 market_data.py 688825 --quote
"""
import argparse
import csv
import json
import math
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone

try:
    import requests
except ImportError:  # 离线工具函数（符号解析/整理/CSV）仍可用，仅联网取数时报错
    requests = None

if requests is not None:
    RequestException = requests.RequestException
else:  # pragma: no cover
    class RequestException(Exception):
        """requests 缺失时的占位异常（网络层不会被调用）。"""

__all__ = [
    "MarketDataError",
    "resolve_symbol",
    "fetch_kline",
    "fetch_quote",
    "write_csv",
    "format_summary",
    "SUPPORTED_PERIODS",
]

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


class _LazySession:
    """延迟创建 requests.Session：模块导入与离线测试不依赖 requests。"""
    _s = None

    def _session(self):
        if self._s is None:
            if requests is None:
                raise MarketDataError("缺少依赖 requests，请先执行: pip install requests")
            self._s = requests.Session()
            self._s.headers.update({"User-Agent": UA})
        return self._s

    def __getattr__(self, name):
        return getattr(self._session(), name)


_SESSION = _LazySession()

BEIJING = timezone(timedelta(hours=8))
SUPPORTED_PERIODS = ("day", "week", "month", "m1", "m5", "m15", "m30", "m60")


class MarketDataError(RuntimeError):
    """数据源不可用 / 返回格式变化 / 参数错误。调用方按数据源降级处理。"""


# ──────────────────────────────────────────────────────────────────────────────
# 通用数值 / 日期 / HTTP 工具
# ──────────────────────────────────────────────────────────────────────────────

def _num(value):
    """宽松数值解析：空串 / '-' / None → None；布尔值报错（避免 True 被当 1.0）。"""
    if value is None:
        return None
    if isinstance(value, bool):
        raise MarketDataError(f"来源在数值字段给了布尔值 {value!r}")
    if isinstance(value, (int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        return float(value)
    text = str(value).replace(",", "").strip()
    if text in ("", "-", "--", "None", "null"):
        return None
    try:
        number = float(text)
    except ValueError as exc:
        raise MarketDataError(f"来源返回了无法识别的数值 {value!r}") from exc
    return number if math.isfinite(number) else None


def _req_num(value, what):
    """必填数值：空值 / 非有限值报错。"""
    number = _num(value)
    if number is None:
        raise MarketDataError(f"来源的 {what} 为空或不是有限数值: {value!r}")
    return number


def _parse_day(value, name="date"):
    """'YYYY-MM-DD' / 'YYYYMMDD' / date / datetime → date 对象。"""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    fmt = "%Y%m%d" if re.fullmatch(r"\d{8}", text) else "%Y-%m-%d"
    try:
        return datetime.strptime(text, fmt).date()
    except ValueError as exc:
        raise ValueError(f"{name} 要写成 YYYY-MM-DD 或 YYYYMMDD，收到 {value!r}") from exc


def _today_utc():
    return datetime.now(timezone.utc).date()


def _http_get(url, params=None, headers=None, timeout=20):
    merged = {"User-Agent": UA}
    merged.update(headers or {})
    try:
        resp = _SESSION.get(url, params=params, headers=merged, timeout=timeout)
        resp.raise_for_status()
        return resp
    except RequestException as exc:
        raise MarketDataError(f"请求 {url[:90]} 失败: {type(exc).__name__}: {exc}") from exc


def _http_json(resp):
    try:
        return resp.json()
    except ValueError as exc:
        raise MarketDataError(f"{getattr(resp, 'url', '')[:90]} 返回的不是 JSON") from exc


# ──────────────────────────────────────────────────────────────────────────────
# 标的解析（A 股规则移植自 a-stock-data 的 get_prefix / norm_ticker）
# ──────────────────────────────────────────────────────────────────────────────

# 沪市指数白名单：与深市 000xxx 个股同段
_A_SH_INDEX = {"000300", "000905", "000016", "000688", "000852", "000010"}
_A_TICKER_RE = re.compile(
    r"^(?:(sh|sz|bj)(\d{6})|(\d{6})(?:\.(sh|sz|bj|xshg|xshe))?)$", re.IGNORECASE)
_A_JQ_SUFFIX = {"xshg": "sh", "xshe": "sz"}

# 全球市场 Yahoo 后缀（非美/港）
_GLOBAL_SUFFIXES = {
    "T", "TW", "TWO", "KS", "KQ", "NS", "BO", "L", "DE", "PA", "AS", "SW", "SI", "AX", "TO", "SA",
    "MI", "ST", "V", "F", "OL", "CO", "HE", "IR", "LS", "MC", "BR", "VI", "TA", "JK", "KL", "BK",
    "NZ", "NS", "TW", "SS", "SZ", "HK",
}


def _a_natural_market(digits):
    if digits.startswith(("4", "8", "92")):
        return "bj"
    if digits[0] in ("5", "6", "9"):
        return "sh"
    return "sz"


def _a_prefix(digits, explicit=None):
    """6 位代码 → sh / sz / bj。显式前缀优先；000xxx 按沪指数白名单区分。"""
    if explicit:
        return explicit
    if digits.startswith("92"):
        return "bj"
    if digits.startswith(("5", "6", "9")):
        return "sh"
    if digits.startswith(("4", "8")):
        return "bj"
    if digits in _A_SH_INDEX:
        return "sh"
    return "sz"


def _parse_a_ticker(raw):
    m = _A_TICKER_RE.match(raw)
    if not m:
        raise ValueError(f"无法解析为 6 位 A 股代码: {raw!r}")
    digits = m.group(2) or m.group(3)
    market_flag = (m.group(1) or m.group(4) or "").lower()
    market_flag = _A_JQ_SUFFIX.get(market_flag, market_flag)
    if market_flag:
        if digits.startswith("000"):
            if market_flag == "bj":
                raise ValueError(f"{raw!r} 市场标识与号段矛盾：000xxx 不属北交所")
        else:
            nat = _a_natural_market(digits)
            if market_flag != nat:
                raise ValueError(f"{raw!r} 市场标识与号段矛盾：{digits} 属 {nat} 市，而不是 {market_flag} 市")
    prefix = _a_prefix(digits, market_flag or None)
    is_index = (prefix == "sh" and digits.startswith("000")) or (prefix == "sz" and digits.startswith("399"))
    if prefix == "sh" and digits.startswith(("50", "51", "52", "56", "58")):
        kind = "etf"
    elif prefix == "sz" and digits.startswith(("15", "16", "18")):
        kind = "etf"
    elif is_index:
        kind = "index"
    else:
        kind = "stock"
    yahoo = None
    if prefix == "sh":
        yahoo = f"{digits}.SS"
    elif prefix == "sz":
        yahoo = f"{digits}.SZ"
    return {
        "input": raw, "market": "a", "kind": kind, "code": digits,
        "a_prefix": prefix, "tencent": prefix + digits, "yahoo": yahoo, "ths": (digits, prefix),
        "display": prefix + digits,
    }


def _parse_hk(raw):
    text = raw.strip().upper()
    if text.endswith(".HK"):
        text = text[:-3]
    elif text.startswith("HK"):
        text = text[2:]
    elif text.startswith("R_HK"):
        text = text[4:]
    text = text.lstrip("0") or "0"
    if not text.isdigit() or len(text) > 5:
        raise ValueError(f"无法解析为港股代码: {raw!r}")
    code = text.zfill(5)
    yahoo_code = str(int(code)).zfill(4)
    return {
        "input": raw, "market": "hk", "kind": "stock", "code": code,
        "tencent": "hk" + code, "yahoo": yahoo_code + ".HK", "ths": "HK" + code[1:],
        "display": code + ".HK",
    }


def _parse_us(raw):
    raw = raw.strip()
    text = raw.upper()
    if text.endswith(".US"):
        text = text[:-3]
    elif raw.startswith("us") and len(raw) > 2 and raw[2].isupper():
        text = raw[2:].upper()  # usAAPL / usBRK-B
    if not re.fullmatch(r"[A-Z]{1,6}(?:[.-][A-Z]{1,2})?", text):
        raise ValueError(f"无法解析为美股代码: {raw!r}")
    return {
        "input": raw, "market": "us", "kind": "stock", "code": text.replace("-", "."),
        "tencent": "us" + text, "yahoo": text, "ths": text, "display": text,
    }


def _parse_global(raw):
    text = raw.strip().upper()
    if text.startswith("^"):
        kind = "index"
    elif text.endswith(("=X", "=F")):
        kind = "future"
    else:
        kind = "stock"
    return {
        "input": raw, "market": "global", "kind": kind, "code": text,
        "tencent": None, "yahoo": text, "ths": None, "display": text,
    }


def resolve_symbol(symbol, market=None):
    """任意写法 → 统一标的描述（market / code / 各数据源代码）。

    支持：A 股 688825 / sh688825 / 688825.SH / 000001.XSHG（含北交所 920xxx）、
          港股 00700 / 700.HK / hk00700、美股 AAPL / BRK-B / AAPL.US、
          全球 7203.T / 2330.TW / ^GSPC / GC=F。
    """
    raw = str(symbol).strip()
    if not raw:
        raise ValueError("股票代码不能为空")
    market = (market or "auto").strip().lower()
    if market in ("cn", "a-share", "ashare", "a股"):
        market = "a"
    if market == "a":
        return _parse_a_ticker(raw)
    if market == "hk":
        return _parse_hk(raw)
    if market == "us":
        return _parse_us(raw)
    if market in ("global", "intl", "world"):
        return _parse_global(raw)

    # auto
    if _A_TICKER_RE.match(raw) and not raw.upper().endswith(".HK"):
        return _parse_a_ticker(raw)  # 含前缀/后缀矛盾时给出具体错误，不静默换市场
    upper = raw.upper()
    if re.fullmatch(r"\d{1,5}", upper) or upper.endswith(".HK") or re.fullmatch(r"(?:HK|R_HK)\d{1,5}", upper):
        return _parse_hk(raw)
    if upper.startswith(("^",)) or re.search(r"=X$|=F$", upper):
        return _parse_global(raw)
    m = re.fullmatch(r"([A-Za-z0-9.\-]+)\.([A-Za-z]{1,4})", raw)
    if m and m.group(2).upper() not in ("US", "HK", "SH", "SZ", "BJ", "XSHG", "XSHE"):
        if m.group(2).upper() in _GLOBAL_SUFFIXES:
            return _parse_global(raw)
    if re.fullmatch(r"[A-Za-z]{1,6}(?:[.\-][A-Za-z]{1,2})?", upper):
        return _parse_us(raw)
    raise ValueError(f"无法识别股票代码 {symbol!r}；可显式指定 --market a|hk|us|global")


# ──────────────────────────────────────────────────────────────────────────────
# 周期 / 复权归一化
# ──────────────────────────────────────────────────────────────────────────────

def _norm_period(period):
    p = str(period).strip()
    if p in ("1M", "M"):
        return "month"
    pl = p.lower()
    aliases = {
        "day": "day", "d": "day", "1d": "day", "daily": "day", "101": "day",
        "week": "week", "w": "week", "1w": "week", "wk": "week", "weekly": "week", "102": "week",
        "month": "month", "mo": "month", "1mo": "month", "monthly": "month", "103": "month",
        "m1": "m1", "1m": "m1", "min": "m1", "minute": "m1",
        "m5": "m5", "5m": "m5", "m15": "m15", "15m": "m15",
        "m30": "m30", "30m": "m30", "m60": "m60", "60m": "m60",
    }
    if pl not in aliases:
        raise ValueError(f"period 只能是 {' / '.join(SUPPORTED_PERIODS)}，收到 {period!r}")
    return aliases[pl]


def _norm_adjust(adjust, period):
    if adjust is None:
        return "" if _is_intraday(period) else "qfq"
    text = str(adjust).strip().lower()
    if text in ("", "none", "actual", "no", "不复权"):
        return ""
    if text in ("qfq", "forward", "前复权", "1"):
        return "qfq"
    if text in ("hfq", "backward", "后复权", "2"):
        return "hfq"
    raise ValueError(f"adjust 只能是 qfq / hfq / ''（不复权），收到 {adjust!r}")


def _is_intraday(period):
    return period in ("m1", "m5", "m15", "m30", "m60")


# ──────────────────────────────────────────────────────────────────────────────
# 输出整理：排序、去重、过滤、复权比例、周期合成
# ──────────────────────────────────────────────────────────────────────────────

def _clean_row(row, want_amount=True):
    """校验并规范化一行 K 线；缺少收盘价或价格非有限值时报错。"""
    try:
        o = _num(row.get("open"))
        h = _num(row.get("high"))
        l = _num(row.get("low"))
        c = _num(row.get("close"))
    except MarketDataError:
        raise
    if c is None:
        raise MarketDataError(f"{row.get('date')} 缺少收盘价")
    for name, val in (("open", o), ("high", h), ("low", l)):
        if val is None:
            raise MarketDataError(f"{row.get('date')} 的 {name} 为空")
    if any(abs(v) >= 1e15 for v in (o, h, l, c)):
        raise MarketDataError(f"{row.get('date')} 的 K 线价格不合理: {(o, h, l, c)}")
    if h < l:
        raise MarketDataError(f"{row.get('date')} 最高价低于最低价: high={h} low={l}")
    vol = _num(row.get("volume"))
    out = {
        "date": str(row["date"]),
        "open": o, "high": h, "low": l, "close": c,
        "volume": 0.0 if vol is None else vol,
    }
    amount = _num(row.get("amount")) if want_amount and "amount" in row else None
    if amount is not None:
        out["amount"] = amount
    return out


def _finalize(rows, period, start=None, end=None, limit=None):
    """排序去重、按区间过滤、取最近 limit 根；统一价格保留合理精度。"""
    by_date = {}
    for row in rows:
        if not row.get("date"):
            continue
        key = row["date"]
        by_date[key] = _clean_row(row)
    out = [by_date[k] for k in sorted(by_date)]
    if start:
        s = _parse_day(start).isoformat()
        out = [r for r in out if r["date"][:10] >= s]
    if end:
        e = _parse_day(end).isoformat()
        out = [r for r in out if r["date"][:10] <= e]
    if limit is not None:
        limit = int(limit)
        if limit <= 0:
            raise ValueError("limit 必须为正整数（0 表示不限请直接省略）")
        out = out[-limit:]
    if not out:
        raise MarketDataError("区间内没有 K 线数据（未上市 / 停牌 / 代码有误 / 时间范围过窄）")
    # 价格保留 5 位小数去噪（Yahoo 单精度噪声、基金净值 3 位等），成交量保留 2 位
    for r in out:
        for k in ("open", "high", "low", "close"):
            r[k] = round(r[k], 5)
        r["volume"] = round(r["volume"], 2) if r.get("volume") is not None else 0.0
        if "amount" in r and r["amount"] is not None:
            r["amount"] = round(r["amount"], 2)
    return out


def _apply_ratio_adjust(rows, ratios):
    """按逐 bar 比例因子复权（qfq 归一化到最新价，hfq 归一化到最早价）。"""
    if not rows:
        return rows
    last_ratio = ratios[-1] or 1.0
    first_ratio = ratios[0] or last_ratio
    if not last_ratio or not first_ratio:
        return rows
    out = []
    for row, ratio in zip(rows, ratios):
        if not ratio or ratio <= 0:
            out.append(row)
            continue
        factor = ratio / last_ratio  # qfq
        factor_h = ratio / first_ratio  # hfq
        out.append(dict(row, _qfq_factor=factor, _hfq_factor=factor_h))
    return out


def _scale_rows(rows, adjust):
    if not rows or adjust not in ("qfq", "hfq"):
        return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]
    key = "_qfq_factor" if adjust == "qfq" else "_hfq_factor"
    out = []
    for r in rows:
        f = r.get(key)
        if f:
            r = dict(r)
            for c in ("open", "high", "low", "close"):
                r[c] = r[c] * f
        out.append({k: v for k, v in r.items() if not k.startswith("_")})
    return out


def _resample(rows, period):
    """日线合并为周线（周一为标签）/ 月线（每月 1 日为标签），与 global-stock-data 口径一致。"""
    if period not in ("week", "month"):
        return rows
    buckets = {}
    order = []
    for r in sorted(rows, key=lambda x: x["date"]):
        d = _parse_day(r["date"][:10])
        if period == "week":
            key = (d - timedelta(days=d.weekday())).isoformat()
        else:
            key = d.replace(day=1).isoformat()
        if key not in buckets:
            buckets[key] = {
                "date": key, "open": r["open"], "high": r["high"], "low": r["low"],
                "close": r["close"], "volume": r.get("volume") or 0.0, "_has_amount": "amount" in r,
                "amount": r.get("amount") or 0.0,
            }
            order.append(key)
        else:
            b = buckets[key]
            b["high"] = max(b["high"], r["high"])
            b["low"] = min(b["low"], r["low"])
            b["close"] = r["close"]
            b["volume"] += r.get("volume") or 0.0
            if "amount" in r and r.get("amount") is not None:
                b["amount"] += r["amount"]
            else:
                b["_has_amount"] = False
    out = []
    for k in order:
        b = buckets[k]
        if not b.pop("_has_amount", False):
            b.pop("amount", None)
        out.append(b)
    return out


# ──────────────────────────────────────────────────────────────────────────────
# A 股：腾讯 K 线（移植自 a-stock-data §1.2 tencent_kline）
# ──────────────────────────────────────────────────────────────────────────────

_TENCENT_KLINE_HOSTS = [
    "https://web.ifzq.gtimg.cn",
    "https://proxy.finance.qq.com/ifzqgtimg",
    "https://ifzq.gtimg.cn",
]
_TENCENT_HOST_COOLDOWN = 120
_tencent_host_down_until = {}
_TENCENT_MINUTES = ("m1", "m5", "m15", "m30", "m60")
_TENCENT_SPAN_DAYS = {"day": 700, "week": 3650, "month": 18250}


def _tencent_kline_call(path, param):
    """按顺序尝试三个入口；空响应/异常视为该入口被限流，冷却后换下一个。"""
    errors = []
    for host in _TENCENT_KLINE_HOSTS:
        if _tencent_host_down_until.get(host, 0) > time.time():
            continue
        try:
            resp = _SESSION.get(host + path, params={"param": param},
                                headers={"Referer": "https://gu.qq.com/"}, timeout=(8, 20))
            resp.raise_for_status()
            payload = resp.json() if resp.text.strip() else {}
        except (RequestException, ValueError) as exc:
            errors.append(f"{host}: {type(exc).__name__}")
            _tencent_host_down_until[host] = time.time() + _TENCENT_HOST_COOLDOWN
            continue
        if not isinstance(payload, dict):
            errors.append(f"{host}: 顶层不是对象")
            _tencent_host_down_until[host] = time.time() + _TENCENT_HOST_COOLDOWN
            continue
        if payload.get("msg") == "param error":
            raise MarketDataError(f"腾讯 K 线参数错误（区间过长或代码不存在）: {param}")
        data = payload.get("data")
        symbol = param.split(",")[0]
        if isinstance(data, dict) and symbol in data:
            return data, host
        errors.append(f"{host}: " + ("返回的不是这只" if data else "空响应"))
        _tencent_host_down_until[host] = time.time() + _TENCENT_HOST_COOLDOWN
    raise MarketDataError("腾讯 K 线三个入口均不可用（可能被限流）: " + "; ".join(errors))


def _a_vol_to_shares(digits, volume):
    """腾讯 A 股成交量：科创板 688/689 为股，其余为手 → 统一换算成股。"""
    if digits.startswith(("688", "689")):
        return volume
    return volume * 100.0


def _a_tencent_kline(sym, period, adjust, start, end, limit):
    if sym["a_prefix"] == "bj":
        raise MarketDataError("腾讯 K 线不支持北交所，改用同花顺源")
    symbol = sym["tencent"]
    digits = sym["code"]

    if period in _TENCENT_MINUTES:
        if adjust:
            raise MarketDataError("腾讯分钟线只有不复权数据，adjust 需留空")
        if start or end:
            raise ValueError("腾讯分钟线只能取最近 count 根，不支持 start/end（可改用同花顺源）")
        count = 320 if limit is None else int(limit)
        if not 1 <= count <= 320:
            raise ValueError("腾讯分钟线 count 范围 1–320")
        data, host = _tencent_kline_call("/appstock/app/kline/mkline", f"{symbol},{period},,{count}")
        node = data.get(symbol)
        items = node.get(period) if isinstance(node, dict) else None
        if not isinstance(items, list) or not items:
            raise MarketDataError(f"腾讯分钟线 {symbol} 返回里没有 {period} 数据")
        rows, seen = [], set()
        for item in items:
            try:
                stamp = datetime.strptime(item[0], "%Y%m%d%H%M")
                if stamp in seen:
                    raise MarketDataError(f"腾讯分钟线 {symbol} 同一时刻 {stamp} 出现两次")
                seen.add(stamp)
                rows.append({
                    "date": stamp.strftime("%Y-%m-%d %H:%M"),
                    "open": _req_num(item[1], "open"), "high": _req_num(item[3], "high"),
                    "low": _req_num(item[4], "low"), "close": _req_num(item[2], "close"),
                    "volume": _a_vol_to_shares(digits, _req_num(item[5], "volume")),
                })
            except (ValueError, TypeError, IndexError, KeyError) as exc:
                raise MarketDataError(f"腾讯分钟线 {symbol} 行格式改变: {exc}") from exc
        rows = _finalize(rows, period, start=None, end=None, limit=limit)
        return rows, {"source": "tencent", "source_url": host + "/appstock/app/kline/mkline",
                      "adjust_used": "none"}

    if period not in _TENCENT_SPAN_DAYS:
        raise ValueError("period 只能是 day/week/month 或 m1/m5/m15/m30/m60")
    if adjust not in ("qfq", "hfq", ""):
        raise ValueError("adjust 只能是 'qfq' / 'hfq' / ''")

    if start:
        first = _parse_day(start, "start")
        last = _parse_day(end, "end") if end else _today_utc()
        if first > last:
            raise ValueError("start 不能晚于 end")
    elif end:
        raise ValueError("只给 end 时请同时给 start")
    else:
        last = _today_utc()
        if limit is not None:
            limit = int(limit)
            if limit <= 0:
                raise ValueError("limit 必须为正整数")
            span = {"day": limit * 2 + 30, "week": limit * 9 + 60, "month": limit * 40 + 120}[period]
            first = max(date(1990, 1, 1), last - timedelta(days=span))
        else:
            first = date(1990, 1, 1)  # 全量历史：分段取

    windows, cursor = [], first
    while cursor <= last:
        stop = min(cursor + timedelta(days=_TENCENT_SPAN_DAYS[period] - 1), last)
        windows.append((cursor.isoformat(), stop.isoformat(), 640))
        cursor = stop + timedelta(days=1)

    by_date, used_hosts = {}, []
    for s, e, n in windows:
        data, host = _tencent_kline_call(
            "/appstock/app/newfqkline/get", f"{symbol},{period},{s},{e},{n},{adjust}")
        if host not in used_hosts:
            used_hosts.append(host)
        node = data.get(symbol)
        key = adjust + period
        items = node.get(key, node.get(period)) if isinstance(node, dict) else None
        if items == {"-1": {"9": "1"}}:
            items = []
        if not isinstance(items, list):
            raise MarketDataError(
                f"腾讯 K 线 {symbol} {s}~{e} 返回里没有 {key} / {period}，格式可能已变")
        if key != period and key in node and not items and node.get(period):
            raise MarketDataError(
                f"腾讯 K 线 {symbol} {s}~{e} 的 {key} 为空、{period} 却有数据，不能拿原始价冒充复权价")
        try:
            for item in items:
                day = _parse_day(str(item[0])[:10]).isoformat()
                if key != period and key not in node and len(item) > 6 and item[6]:
                    raise MarketDataError(
                        f"腾讯 K 线 {symbol} {day} 有除权记录，返回里却没有 {key}，不能拿原始价冒充复权价")
                if day > e:
                    raise MarketDataError(f"腾讯 K 线 {symbol} 请求 {s}~{e} 却返回了 {day}")
                if day < s:
                    continue
                if day in by_date:
                    raise MarketDataError(f"腾讯 K 线 {symbol} 日期 {day} 出现两次")
                vol = _a_vol_to_shares(digits, _req_num(item[5], "volume"))
                row = {
                    "date": day,
                    "open": _req_num(item[1], "open"), "high": _req_num(item[3], "high"),
                    "low": _req_num(item[4], "low"), "close": _req_num(item[2], "close"),
                    "volume": vol,
                }
                if len(item) > 8:
                    amount = _num(item[8])
                    if amount is not None:
                        row["amount"] = round(amount * 10000, 2)  # 来源单位万元
                if len(item) > 7:
                    tr = _num(item[7])
                    if tr is not None:
                        row["turnover_rate_pct"] = tr
                by_date[day] = row
        except (ValueError, TypeError, IndexError, KeyError) as exc:
            if isinstance(exc, MarketDataError):
                raise
            raise MarketDataError(f"腾讯 K 线 {symbol} 行格式改变: {exc}") from exc

    rows = [by_date[k] for k in sorted(by_date)]
    if not rows:
        raise MarketDataError(f"腾讯 K 线 {symbol} {period} 在 {first}~{last} 区间内 0 根（未上市/停牌/代码有误）")
    if any(min(r["open"], r["high"], r["low"], r["close"]) <= 0 for r in rows):
        raise MarketDataError(
            f"腾讯 {adjust or '原始'} 价格出现 ≤0（等差复权口径副作用）；长区间请用不复权 + 比例复权")
    for r in rows:
        r.pop("turnover_rate_pct", None)
    rows = _finalize(rows, period, start=start, end=end, limit=limit)
    return rows, {"source": "tencent", "source_url": used_hosts[0] + "/appstock/app/newfqkline/get",
                  "adjust_used": adjust or "none"}


# ──────────────────────────────────────────────────────────────────────────────
# A 股：同花顺 K 线（移植自 a-stock-data §1.9 ths_kline）
# ──────────────────────────────────────────────────────────────────────────────

_THS_KLINE_URL = "https://quota-h.10jqka.com.cn/fuyao/common_hq_aggr/quote/v1/single_kline"
_THS_PERIODS = {"day": "day_1", "week": "week_1", "month": "month_1", "m1": "min_1",
                "m5": "min_5", "m15": "min_15", "m30": "min_30", "m60": "min_60"}
_THS_ADJUST = {"": "actual", "qfq": "forward", "hfq": "backward"}
_THS_A_FIELDS = ["1", "7", "8", "9", "11", "13", "19"]


def _ths_a_symbol(sym):
    digits = sym["code"]
    prefix = sym["a_prefix"]
    if prefix == "bj":
        return digits, "151", "bj" + digits
    if prefix == "sh":
        if digits.startswith("000"):
            return ("1A" if digits in ("000001", "000002", "000003") else "1B") + digits[2:], "16", "sh" + digits
        if digits.startswith("5"):
            return digits, "20", "sh" + digits
        return digits, ("18" if digits.startswith("900") else "17"), "sh" + digits
    if digits.startswith("399"):
        return digits, "32", "sz" + digits
    if digits.startswith(("15", "16", "18")):
        return digits, "36", "sz" + digits
    if digits.startswith("12"):
        return digits, "35", "sz" + digits
    if digits.startswith("11"):
        return digits, "19", "sh" + digits
    return digits, ("34" if digits.startswith("200") else "33"), "sz" + digits


def _a_ths_kline(sym, period, adjust, start, end, limit):
    if period not in _THS_PERIODS:
        raise ValueError("period 只能是 " + " / ".join(_THS_PERIODS))
    if adjust not in _THS_ADJUST:
        raise ValueError("adjust 只能是 '' / 'qfq' / 'hfq'")
    ths_code, market, symbol = _ths_a_symbol(sym)
    is_minute = _is_intraday(period)
    if adjust and is_minute:
        raise MarketDataError("同花顺分钟线没有复权价，adjust 需留空")
    first = None
    if start:
        first = datetime.strptime(_parse_day(start, "start").isoformat(), "%Y-%m-%d").replace(tzinfo=BEIJING)
    last = (datetime.strptime(_parse_day(end, "end").isoformat(), "%Y-%m-%d").replace(tzinfo=BEIJING)
            if end else datetime.now(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1))
    if first and first >= last:
        raise ValueError("start 不能晚于 end")
    body = {
        "code_list": [{"codes": [ths_code], "market": market}],
        "data_fields": _THS_A_FIELDS, "trade_class": "intraday",
        "time_period": _THS_PERIODS[period], "trade_date": -1,
        "begin_time": int(first.timestamp() * 1000) if first else 0,
        "end_time": int(last.timestamp() * 1000) - 1,
        "adjust_type": _THS_ADJUST[adjust],
    }
    try:
        resp = _SESSION.post(_THS_KLINE_URL, json=body, timeout=(8, 40), headers={
            "Content-Type": "application/json", "Referer": "https://stock.10jqka.com.cn/"})
        resp.raise_for_status()
        payload = resp.json()
    except (RequestException, ValueError) as exc:
        raise MarketDataError(f"同花顺 K 线请求失败: {type(exc).__name__}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("status_code") != 0 or not isinstance(payload.get("data"), dict):
        raise MarketDataError(f"同花顺 K 线返回错误: {str(payload)[:140]}")
    series = payload["data"].get("quote_data")
    if not isinstance(series, list):
        raise MarketDataError("同花顺 K 线 quote_data 格式异常")
    bars = series[0].get("value") if series and isinstance(series[0], dict) else None
    if bars and (str(series[0].get("code")), str(series[0].get("market"))) != (ths_code, market):
        raise MarketDataError(
            f"同花顺返回的是 {series[0].get('market')}:{series[0].get('code')}，不是 {market}:{ths_code}")
    if bars and series[0].get("data_fields") != _THS_A_FIELDS:
        raise MarketDataError(f"同花顺 K 线的列变了: {series[0].get('data_fields')}")
    if not bars:
        raise MarketDataError(f"同花顺没有 {symbol} 在所给区间的 {period} K 线")
    rows, previous = [], None
    for bar in bars:
        if not isinstance(bar, list) or len(bar) != 7:
            raise MarketDataError(f"同花顺 K 线行格式改变: {str(bar)[:120]}")
        stamp = datetime.fromtimestamp(_req_num(bar[0], "time") / 1000, BEIJING)
        if previous is not None and stamp <= previous:
            raise MarketDataError(f"同花顺 K 线 {symbol} 时间没有递增（{stamp}）")
        previous = stamp
        if (first is not None and stamp < first) or stamp >= last:
            continue
        row = {"date": stamp.strftime("%Y-%m-%d %H:%M" if is_minute else "%Y-%m-%d")}
        for name, value in zip(("open", "high", "low", "close", "volume"), bar[1:6]):
            row[name] = _req_num(value, name)
        amt = _num(bar[6])
        if amt is not None:
            row["amount"] = amt
        rows.append(row)
    if not rows:
        raise MarketDataError(f"同花顺没有 {symbol} 在所给区间的 {period} K 线")
    if any(min(r["open"], r["high"], r["low"], r["close"]) <= 0 for r in rows):
        raise MarketDataError("同花顺价格出现 ≤0（等差复权口径副作用）；请改用不复权再按比例因子复权")
    rows = _finalize(rows, period, start=start, end=end, limit=limit)
    return rows, {"source": "ths", "source_url": _THS_KLINE_URL, "adjust_used": adjust or "none"}


# ──────────────────────────────────────────────────────────────────────────────
# 港股 / 美股 / 全球：Yahoo K 线（移植自 global-stock-data §2.1 stock_kline_yahoo）
# ──────────────────────────────────────────────────────────────────────────────

_YAHOO_INTERVALS = {"day": "1d", "week": "1wk", "month": "1mo",
                    "m1": "1m", "m5": "5m", "m15": "15m", "m30": "30m", "m60": "60m"}
_YAHOO_INTRADAY = {"1m", "2m", "5m", "15m", "30m", "60m", "90m", "1h", "4h"}
_YAHOO_RANGE_BY_PERIOD = {"m1": "5d", "m5": "1mo", "m15": "1mo", "m30": "1mo", "m60": "3mo"}


def _yahoo_tz(meta, intraday):
    try:
        from zoneinfo import ZoneInfo  # Python 3.9+
        return ZoneInfo(meta["exchangeTimezoneName"]), 0
    except Exception:
        tz = timezone(timedelta(seconds=meta.get("gmtoffset") or 0))
        return tz, (0 if intraday else 3 * 3600)


def _g_yahoo_kline(sym, period, adjust, start, end, limit):
    interval = _YAHOO_INTERVALS[period]
    intraday = interval in _YAHOO_INTRADAY
    symbol = sym["yahoo"]
    if not symbol:
        raise MarketDataError(f"{sym['display']} 没有 Yahoo 代码")

    def _day(s, name):
        try:
            return datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            raise ValueError(f"{name} 要写成 YYYY-MM-DD，收到 {s!r}") from None

    d0 = _day(_parse_day(start, "start").isoformat(), "start") if start else None
    d1 = _day(_parse_day(end, "end").isoformat(), "end") if end else None
    if d0 and d1 and d0 > d1:
        raise ValueError(f"start {start} 晚于 end {end}")

    params = {"interval": interval, "events": "div,split"}
    if d0 or d1:
        pad = timedelta(hours=14) if intraday else timedelta(days=1)
        params["period1"] = int((d0 - pad).timestamp()) if d0 else -2208988800
        if intraday:
            days = {"1m": 30, "60m": 730, "1h": 730, "4h": 730}.get(interval, 60)
            edge = int(time.time()) - days * 86400 + 600
            for d, name, v in ((d0, "start", start), (d1, "end", end)):
                if d and d.timestamp() + 86400 <= edge:
                    raise ValueError(f"{interval} 线 Yahoo 只给最近 {days} 天，{name} {v} 超出范围")
            params["period1"] = max(params["period1"], edge)
        tail = timedelta(hours=30) if intraday else timedelta(days=2)
        params["period2"] = min(int((d1 + tail).timestamp()) if d1 else 2 ** 31, int(time.time()))
        if params["period1"] >= params["period2"]:
            raise MarketDataError("start 是今天或未来，Yahoo 还没有成交数据")
    elif intraday:
        params["range"] = _YAHOO_RANGE_BY_PERIOD.get(period, "1mo")
    else:
        params["period1"], params["period2"] = -2208988800, int(time.time())

    url = f"https://query2.finance.yahoo.com/v8/finance/chart/{symbol}"
    try:
        resp = _SESSION.get(url, params=params, timeout=20, headers={"User-Agent": UA})
    except RequestException as exc:
        raise MarketDataError(f"Yahoo 请求失败: {type(exc).__name__}: {exc}") from exc
    if resp.status_code == 404:
        raise MarketDataError(f"Yahoo 找不到 {symbol!r}（代码不对或已退市）")
    if resp.status_code == 429:
        raise MarketDataError("Yahoo 限流（429），稍后重试或换腾讯/同花顺源")
    if resp.status_code in (400, 422):
        try:
            desc = ((resp.json().get("chart") or {}).get("error") or {}).get("description")
        except ValueError:
            desc = None
        if desc and desc.startswith("Data doesn't exist"):
            raise MarketDataError(f"Yahoo 区间内没有 {symbol} 的数据")
        raise MarketDataError(f"Yahoo 拒绝请求: {desc or resp.text[:160]}")
    if resp.status_code == 403:
        raise MarketDataError("Yahoo 返回 403（网络/风控），改走腾讯/同花顺/新浪源")
    if resp.status_code != 200:
        raise MarketDataError(f"Yahoo HTTP {resp.status_code}")

    payload = _http_json(resp)
    chart = ((payload.get("chart") or {}).get("result") or [None])[0] or {}
    meta = chart.get("meta") or {}
    timestamps = chart.get("timestamp") or []
    indicators = chart.get("indicators") or {}
    quote = (indicators.get("quote") or [{}])[0]
    adj = ((indicators.get("adjclose") or [{}])[0]).get("adjclose")
    tz, nudge = _yahoo_tz(meta, intraday)
    live_ts = meta.get("regularMarketTime")
    fmt = "%Y-%m-%d %H:%M" if intraday else "%Y-%m-%d"

    def _local(ts):
        return datetime.fromtimestamp(ts + (0 if ts == live_ts else nudge), tz)

    def _v(key, i):
        arr = quote.get(key) or []
        x = arr[i] if i < len(arr) else None
        return float(f"{x:.7g}") if x is not None else None

    rows, ratios = [], []
    for i, ts in enumerate(timestamps):
        close = _v("close", i)
        if close is None:
            continue
        row = {
            "date": _local(ts).strftime(fmt),
            "open": _v("open", i), "high": _v("high", i), "low": _v("low", i), "close": close,
            "volume": _req_num((quote.get("volume") or [None] * len(timestamps))[i] or 0, "volume"),
        }
        ratios.append((adj[i] / close) if (adj and i < len(adj) and adj[i] is not None and close) else 1.0)
        rows.append(row)
    if not rows:
        raise MarketDataError(f"Yahoo 没有返回 {symbol} 的 K 线")
    # 按交易所当地日期筛选（start/end 与 limit 在 _finalize 统一处理）
    rows = [r for r in rows if r["close"] is not None]
    # Yahoo 区间端点的行可能多带，统一交给 _finalize 过滤
    if start or end:
        s = _parse_day(start).isoformat() if start else None
        e = _parse_day(end).isoformat() if end else None
        pair = [(r, rt) for r, rt in zip(rows, ratios)
                if (not s or r["date"][:10] >= s) and (not e or r["date"][:10] <= e)]
        rows = [p[0] for p in pair]
        ratios = [p[1] for p in pair]
    else:
        rows = list(rows)
        ratios = list(ratios)
    # 复权：默认 qfq（比例因子归一化到最新），hfq 归一化到最早，'' 不复权
    if adjust in ("qfq", "hfq"):
        last = ratios[-1] or 1.0
        first = ratios[0] or last
        for r, rt in zip(rows, ratios):
            factor = (rt / last) if adjust == "qfq" else (rt / first)
            if factor and factor > 0:
                for c in ("open", "high", "low", "close"):
                    r[c] = r[c] * factor
    if limit is not None:
        rows = rows[-int(limit):]
    rows = _finalize(rows, period, start=None, end=None, limit=None)
    return rows, {"source": "yahoo", "source_url": url, "adjust_used": adjust or "none"}


# ──────────────────────────────────────────────────────────────────────────────
# 港股 / 美股 / 全球：腾讯 K 线（移植自 global-stock-data §2.4 stock_kline_tencent）
# ──────────────────────────────────────────────────────────────────────────────

_CN_TENCENT_BARS = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/"
_CN_INDEX = {
    "^HSI": ("hkHSI", "HSI"), "^HSCE": ("hkHSCEI", "HSCEI"), "HSTECH.HK": ("hkHSTECH", "HS2083"),
    "^GSPC": ("us.INX", None), "^IXIC": ("us.IXIC", None), "^DJI": ("us.DJI", None),
}
_HK_SHUT = frozenset("""
    1989-01-02 1989-02-06 1989-02-07 1989-02-08 1989-03-24 1989-03-27 1989-04-05 1989-06-08 1989-06-19
    1989-08-28 1989-09-15 1989-10-09 1989-12-25 1989-12-26 1990-06-18 1990-08-27 1991-08-26 1992-06-15
    1992-07-22 1992-08-31 1993-06-24 1994-08-29 1995-06-19 1995-08-28 1996-06-17 1996-08-26 1997-08-18
    1998-08-17""".split())
_tencent_us_code_cache = {}


def _cn_symbol(symbol):
    """Yahoo 写法 → (类别, 代码)：0700.HK / hk00700 / 9988.HK / AAPL / BRK-B / ^HSI / ^GSPC。"""
    s = str(symbol).strip().upper()
    if s in _CN_INDEX:
        return "index", s
    if s.startswith("HK") and s[2:].isdigit():
        return "hk", s[2:].zfill(5)
    m = re.fullmatch(r"(?:HK)?0*(\d{1,5})(?:\.HK)?", s)
    if m:
        return "hk", m.group(1).zfill(5)
    if re.fullmatch(r"[A-Z]{1,6}(?:[.\-][A-Z]{1,2})?", s) and not s.endswith(".HK"):
        return "us", s.replace("-", ".")
    raise ValueError(f"{symbol!r} 不认识：港股写 0700.HK，美股写 AAPL / BRK-B，指数仅支持 {sorted(_CN_INDEX)}")


def _cn_days(start, end):
    out = []
    for name, v in (("start", start), ("end", end)):
        try:
            out.append(_parse_day(v, name) if v is not None else None)
        except ValueError:
            raise
    if out[0] and out[1] and out[0] > out[1]:
        raise ValueError(f"start {start} 晚于 end {end}")
    return out[0], out[1]


def _cn_call(url, params=None, body=None):
    h = {"User-Agent": UA, "Referer": "https://stock.10jqka.com.cn/" if body else "https://gu.qq.com/"}
    try:
        r = _SESSION.post(url, json=body, headers=h, timeout=30) if body \
            else _SESSION.get(url, params=params, headers=h, timeout=30)
        r.raise_for_status()
        j = r.json()
    except (RequestException, ValueError) as exc:
        raise MarketDataError(f"请求失败 {url[:80]} — {type(exc).__name__}: {str(exc)[:120]}") from exc
    if not isinstance(j, dict):
        raise MarketDataError(f"{url[:80]} 返回格式变了：{str(j)[:120]}")
    return j


def _cn_bar(day, o, h, l, c, v, amount=None):
    try:
        vals = [None if x is None or x == "" else float(x) for x in (o, h, l, c, v)]
    except (TypeError, ValueError):
        raise MarketDataError(f"{day} 的 K 线字段不是数字：{(o, h, l, c, v)}") from None
    o, h, l, c, v = vals
    if c is None or not all(abs(x) < 1e15 for x in (o, h, l, c, v) if x is not None) \
            or (h is not None and l is not None and h < l):
        raise MarketDataError(f"{day} 的 K 线价格不合理：{(o, h, l, c)}")
    row = {"date": day, "open": o, "high": h, "low": l, "close": c,
           "volume": None if v is None else max(v, 0.0)}
    if amount is not None:
        row["amount"] = float(amount)
    return row


def _cn_check_positive(out, hint):
    if any(x[k] is not None and x[k] <= 0 for x in out for k in ("open", "high", "low", "close")):
        raise MarketDataError(hint)
    return out


def _tencent_us_code(ticker):
    """美股要带交易所后缀（AAPL.OQ / JPM.N / SPY.AM）；不带后缀时腾讯会回两根不相干的 K 线。"""
    ticker = ticker.upper()
    if ticker in _tencent_us_code_cache:
        return _tencent_us_code_cache[ticker]
    try:
        resp = _SESSION.get("https://qt.gtimg.cn/q=us" + ticker, timeout=15, headers={"User-Agent": UA})
        resp.raise_for_status()
    except RequestException as exc:
        raise MarketDataError(f"腾讯行情请求失败 — {type(exc).__name__}: {str(exc)[:120]}") from exc
    text = resp.content.decode("gbk", "replace").strip()
    if not text.startswith("v_"):
        raise MarketDataError(f"腾讯行情返回了认不出的内容：{text[:80]!r}")
    f = text.split("~")
    code = f[2].strip() if len(f) > 3 else ""
    if not re.fullmatch(re.escape(ticker) + r"\.[A-Z]{1,3}", code):
        raise MarketDataError(f"腾讯没有美股 {ticker}（代码不对或已退市）")
    _tencent_us_code_cache[ticker] = code
    return code


def _g_tencent_kline(sym, period, adjust, start, end, limit):
    warnings = []
    if period not in ("day", "week", "month"):
        raise MarketDataError("腾讯港美股 K 线仅支持日/周/月线（分钟线请用同花顺或 Yahoo）")
    kind, code = _cn_symbol(sym["yahoo"] or sym["display"])
    if kind == "index" and adjust:
        warnings.append("指数没有复权价，已按不复权返回")
        adjust = ""
    elif adjust == "hfq":
        warnings.append("腾讯港美股不提供后复权，已按不复权返回")
        adjust = ""
    d_date = date.today()
    d0, d1 = _cn_days(start, end)
    # 不给 end 时用当天（而非 +1 天）：实测腾讯对超出最新交易日的结束日会截掉最后一根
    d1 = d1 or d_date
    if kind == "index":
        tcode = _CN_INDEX[code][0]
    elif kind == "hk":
        tcode = "hk" + code
    else:
        tcode = "us" + _tencent_us_code(code)

    def page(a, b, n):
        path = "kline/kline" if not adjust else f"{kind}fqkline/get"
        j = _cn_call(_CN_TENCENT_BARS + path,
                     {"param": f"{tcode},day,{a or ''},{b},{n}" + (",qfq" if adjust else "")})
        if j.get("code") != 0:
            raise MarketDataError(f"腾讯 K 线返回错误：{str(j)[:150]}")
        data = j.get("data")
        box = data.get(tcode) if isinstance(data, dict) else None
        if not isinstance(box, dict):
            return []
        bars = box.get("qfqday") if adjust else box.get("day")
        if bars is None and adjust:
            if box.get("day"):
                raise MarketDataError(f"腾讯没有给 {sym['display']} 的前复权价（只回了不复权的）")
            bars = []
        return [_cn_bar(str(x[0])[:10], x[1], x[3], x[4], x[2], x[5]) for x in bars or []]

    def traded(rows):
        """去掉腾讯在休市日补的假行（零成交、开高低收全相同；指数 2010 年前只认核对过的休市日）。"""
        out, prev = [], None
        us = kind == "us" or code in ("^GSPC", "^IXIC", "^DJI")
        for day in sorted(rows):
            x = rows[day]
            fake = not x["volume"] and x["high"] == x["low"]
            if kind == "index":
                fake = (fake and day >= "2010-01-01" and x["close"] == prev) or (not us and day in _HK_SHUT)
            if not fake and not (us and day == "2009-09-07") and not (code == "^HSCE" and day == "2006-09-26"):
                out.append(x)
            prev = x["close"]
        return out

    # 周/月线由日线合并：limit 根周/月线需要更多日历天的日线
    span_mult = {"day": 1, "week": 9, "month": 40}[period]
    need_days = None if limit is None else int(limit) * span_mult + 30

    rows_by_date = {}
    if d0 is not None or limit is None:
        # 全量或给了 start
        if kind == "index" or adjust:
            # 复权/指数接口只按结束日往前翻，一次 640 根
            b, guard = d1, 0
            while guard < 200:
                guard += 1
                raw = page(None, b, 640)
                got = [x for x in raw if x["date"] <= str(b)]
                rows_by_date.update({x["date"]: x for x in got})
                if len(raw) < 640:
                    break
                first = min((x["date"] for x in got), default=None)
                if first is None or (d0 and first <= str(d0)):
                    break
                b = _parse_day(first) - timedelta(days=1)
        else:
            a = d0 - timedelta(days=15)
            while a <= d1:
                b = min(date(a.year + 4, 12, 31), d1)
                rows_by_date.update({x["date"]: x for x in page(a, b, 2000)
                                     if str(a) <= x["date"] <= str(b)})
                a = b + timedelta(days=1)
    else:
        # 只给 limit：从 end 往回翻，够数（含假行余量）即停
        b, guard = d1, 0
        step = min(max(need_days, int(limit) + 10), 2000)
        while guard < 200:
            guard += 1
            raw = page(None, b, step)
            got = [x for x in raw if x["date"] <= str(b)]
            rows_by_date.update({x["date"]: x for x in got})
            first = min((x["date"] for x in got), default=None)
            if len(raw) < step or first is None:
                break
            if len(traded(rows_by_date)) > need_days:
                break
            b = _parse_day(first) - timedelta(days=1)

    out = [x for x in traded(rows_by_date) if d0 is None or x["date"] >= str(d0)]
    if not out:
        raise MarketDataError(f"腾讯没有 {sym['display']} 在该区间的日 K")

    # 腾讯美股前复权接口（usfqkline/get）最新一根会滞后（实测 2026-12-19 只到 12-17，
    # 不复权接口已有 12-18）：取不复权最新页，按重叠日 qfq/原始 收盘比例补上更新的交易日。
    if kind == "us" and adjust == "qfq" and out:
        try:
            n_raw = min(max(int(limit or 60) + 20, 40), 2000)
            j_raw = _cn_call(_CN_TENCENT_BARS + "kline/kline",
                             {"param": f"{tcode},day,,{d1},{n_raw}"})
            box_raw = (j_raw.get("data") or {}).get(tcode) if isinstance(j_raw.get("data"), dict) else None
            raw_bars = box_raw.get("day") if isinstance(box_raw, dict) else None
            raw_rows = [_cn_bar(str(x[0])[:10], x[1], x[3], x[4], x[2], x[5]) for x in raw_bars or []]
            raw_rows = traded({x["date"]: x for x in raw_rows})
            last_qfq = out[-1]
            anchor = next((x for x in raw_rows if x["date"] == last_qfq["date"]), None)
            if anchor and anchor["close"]:
                ratio = last_qfq["close"] / anchor["close"]
                for x in raw_rows:
                    if x["date"] > last_qfq["date"]:
                        y = dict(x)
                        for c in ("open", "high", "low", "close"):
                            y[c] = round(y[c] * ratio, 5)
                        out.append(y)
        except (MarketDataError, ValueError, TypeError, KeyError):
            pass  # 补最新一根失败不影响已有复权序列

    if kind == "index":
        out = [dict(x, volume=None) for x in out]
    _cn_check_positive(out, f"{sym['display']} 的价格出现 ≤0（前复权等差口径副作用），请改用不复权")
    if period != "day":
        out = _resample(out, period)
    out = _finalize(out, period, start=start, end=end, limit=limit)
    meta = {"source": "tencent", "source_url": _CN_TENCENT_BARS, "adjust_used": adjust or "none"}
    if warnings:
        meta["warnings"] = warnings
    return out, meta


# ──────────────────────────────────────────────────────────────────────────────
# 港股 / 美股 / 全球：同花顺 K 线（移植自 global-stock-data §2.4 stock_kline_ths）
# ──────────────────────────────────────────────────────────────────────────────

_THS_BARS = "https://quota-h.10jqka.com.cn/fuyao/common_hq_aggr/quote/v1/single_kline"
_THS_INTERVALS = {"day": "day_1", "m1": "min_1", "m5": "min_5", "m15": "min_15",
                  "m30": "min_30", "m60": "min_60"}
_THS_MARKETS = {"hk": ("177", "180", "178", "179"), "us": ("185", "169", "170"), "index": ("176",)}
_THS_FIELDS = ["1", "7", "8", "9", "11", "13", "19"]
_ths_market_cache = {}


def _g_ths_kline(sym, period, adjust, start, end, limit):
    if period not in _THS_INTERVALS and period not in ("week", "month"):
        raise MarketDataError(f"同花顺港美股 K 线仅支持 day/week/month 与分钟线（{' / '.join(_THS_INTERVALS)}）")
    kind, code = _cn_symbol(sym["yahoo"] or sym["display"])
    warnings = []
    # 同花顺港美股复权仅支持港股日线；其余情况降级为不复权并写明
    if adjust and not (kind == "hk" and period == "day"):
        warnings.append(f"同花顺港美股{('指数' if kind == 'index' else '该周期/市场')}不提供复权，已按不复权返回")
        adjust = ""
    if adjust not in ("", "qfq", "hfq"):
        raise ValueError('adjust 只能是 "" / "qfq" / "hfq"')
    resample = period in ("week", "month")
    api_period = "day" if resample else period
    if kind == "hk" and code[0] != "0":
        raise MarketDataError("同花顺不认 5 位港股人民币柜台代码（80700 会被截成 8070），请用腾讯或 Yahoo")
    tcode = _CN_INDEX[code][1] if kind == "index" else ("HK" + code[1:] if kind == "hk" else code)
    if tcode is None:
        raise MarketDataError(f"同花顺没有 {sym['display']}")
    intraday = api_period != "day"
    if intraday:
        try:
            from zoneinfo import ZoneInfo
            tz = ZoneInfo("America/New_York" if kind == "us" else "Asia/Hong_Kong")
        except Exception as exc:
            raise MarketDataError("分钟线需要 tzdata（pip install tzdata）") from exc
    else:
        tz = timezone.utc
    d0, d1 = _cn_days(start, end)
    d1 = d1 or date.today() + timedelta(days=1)
    if d0 is None and intraday:
        a = d1 - timedelta(days=30)
    else:
        a = d0 or date(1970, 1, 1)

    def ms(d):
        return int(datetime(d.year, d.month, d.day, tzinfo=timezone.utc).timestamp() * 1000)

    key = (kind, tcode)
    markets = (_ths_market_cache[key],) if key in _ths_market_cache else _THS_MARKETS[kind]
    bars = None
    used_market = None
    for market in markets:
        j = _cn_call(_THS_BARS, body={
            "code_list": [{"codes": [tcode], "market": market}],
            "data_fields": _THS_FIELDS, "trade_class": "intraday",
            "time_period": _THS_INTERVALS[api_period], "trade_date": -1,
            "begin_time": ms(a), "end_time": ms(d1 + timedelta(days=1)) - 1,
            "adjust_type": {"": "actual", "qfq": "forward", "hfq": "backward"}[adjust]})
        data = j.get("data")
        if j.get("status_code") != 0 or not isinstance(data, dict):
            raise MarketDataError(f"同花顺 K 线返回错误：{str(j)[:150]}")
        q = next((x for x in data.get("quote_data") or [] if isinstance(x, dict) and x.get("value")), None)
        if q:
            if (str(q.get("code")), str(q.get("market"))) != (tcode, market):
                raise MarketDataError(
                    f"同花顺返回的是 {q.get('market')}:{q.get('code')}，不是 {market}:{tcode}")
            if q.get("data_fields") != _THS_FIELDS:
                raise MarketDataError(f"同花顺 K 线的列变了：{q.get('data_fields')}")
            _ths_market_cache[key], bars, used_market = market, q["value"], market
            break
    if bars and adjust and used_market == "180":
        raise MarketDataError(f"{sym['display']} 是 ETF / REIT，同花顺复权漏算分红，请改用腾讯")
    if not bars:
        raise MarketDataError(f"同花顺没有 {sym['display']} 在该区间的 {period} K 线")
    out = []
    for x in bars:
        if x[4] is None:
            continue
        t = datetime.fromtimestamp(x[0] / 1000, timezone.utc)
        day = t.astimezone(tz).strftime("%Y-%m-%d %H:%M") if intraday else t.strftime("%Y-%m-%d")
        if out and day <= out[-1]["date"]:
            raise MarketDataError(f"同花顺 {sym['display']} 的时间没有递增（{day}）")
        if str(a) <= day[:10] <= str(d1):
            out.append(_cn_bar(day, x[1], x[2], x[3], x[4], x[5], x[6]))
    if not out:
        raise MarketDataError(f"同花顺没有 {sym['display']} 在该区间的 {period} K 线")
    if resample:
        out = _resample(out, period)
    if period != "day" and not intraday:
        out = _finalize(out, period, start=start, end=end, limit=limit)
    else:
        out = _finalize(out, period, start=start, end=end, limit=limit)
    meta = {"source": "ths", "source_url": _THS_BARS, "adjust_used": adjust or "none"}
    if warnings:
        meta["warnings"] = warnings
    return out, meta


# ──────────────────────────────────────────────────────────────────────────────
# 美股 / 全球：新浪 K 线（移植自 global-stock-data §2.1 us_stock_kline_sina / §2.5 world_index_sina）
# ──────────────────────────────────────────────────────────────────────────────

_SINA_WORLD_INDEX = {
    "^TWII": "TWJQ", "^STI": "STI", "^FTSE": "UKX", "^GDAXI": "DAX", "^FCHI": "CAC",
    "FTSEMIB.MI": "FTSEMIB", "^AEX": "AEX", "^SSMI": "SWI20", "^GSPTSE": "GSPTSE",
}


def _g_sina_us_kline(sym, period, adjust, start, end, limit):
    if period not in ("day", "week", "month"):
        raise MarketDataError("新浪美股日 K 仅支持日/周/月线")
    warnings = []
    if adjust:
        warnings.append("新浪美股日 K 只有不复权数据，已按不复权返回")
        adjust = ""
    ticker = sym["code"].upper()
    url = "https://stock.finance.sina.com.cn/usstock/api/jsonp.php/var/US_MinKService.getDailyK"
    try:
        resp = _SESSION.get(url, params={"symbol": ticker, "num": 5000},
                            headers={"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"}, timeout=20)
        resp.raise_for_status()
        text = resp.text
    except RequestException as exc:
        raise MarketDataError(f"新浪美股 K 线请求失败: {type(exc).__name__}: {exc}") from exc
    m = re.search(r"\((\[.+\])\)", text)
    if not m:
        raise MarketDataError(f"新浪美股 K 线返回不是 JSONP（{ticker} 代码可能不对）")
    try:
        items = json.loads(m.group(1))
    except ValueError as exc:
        raise MarketDataError(f"新浪美股 K 线 JSON 解析失败: {exc}") from exc
    rows = []
    for item in items:
        rows.append({
            "date": item.get("d"), "open": item.get("o"), "high": item.get("h"),
            "low": item.get("l"), "close": item.get("c"), "volume": item.get("v"),
        })
    if not rows:
        raise MarketDataError(f"新浪美股没有 {ticker} 的日 K")
    if period != "day":
        rows = _resample(rows, period)
    rows = _finalize(rows, period, start=start, end=end, limit=limit)
    meta = {"source": "sina", "source_url": url, "adjust_used": "none"}
    if warnings:
        meta["warnings"] = warnings
    return rows, meta


def _g_sina_world_kline(sym, period, adjust, start, end, limit):
    key = (sym["yahoo"] or sym["display"]).upper()
    if key not in _SINA_WORLD_INDEX:
        raise MarketDataError(f"新浪海外指数备用源不支持 {key}")
    if period not in ("day", "week", "month"):
        raise MarketDataError("新浪海外指数仅支持日线")
    warnings = []
    if adjust:
        warnings.append("新浪海外指数不复权，已按不复权返回")
        adjust = ""
    url = "https://gi.finance.sina.com.cn/hq/daily"
    try:
        resp = _SESSION.get(url, params={"symbol": _SINA_WORLD_INDEX[key], "num": 1000},
                            headers={"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"}, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
        rows = payload["result"]["data"]
    except (RequestException, ValueError, KeyError, TypeError) as exc:
        raise MarketDataError(f"新浪指数接口出错 — {type(exc).__name__}: {str(exc)[:120]}") from exc
    if not rows:
        raise MarketDataError(f"新浪没有 {key}")
    out = []
    for x in rows:
        bar = _cn_bar(x["d"], x["o"], x["h"], x["l"], x["c"], 0)
        bar.pop("volume", None)
        out.append(bar)
    if period != "day":
        out = _resample(out, period)
    out = _finalize(out, period, start=start, end=end, limit=limit)
    meta = {"source": "sina", "source_url": url, "adjust_used": "none"}
    if warnings:
        meta["warnings"] = warnings
    return out, meta


# ──────────────────────────────────────────────────────────────────────────────
# 统一入口 fetch_kline
# ──────────────────────────────────────────────────────────────────────────────

_ADAPTERS = {
    "tencent_a": _a_tencent_kline,
    "ths_a": _a_ths_kline,
    "yahoo": _g_yahoo_kline,
    "tencent_g": _g_tencent_kline,
    "ths_g": _g_ths_kline,
    "sina_us": _g_sina_us_kline,
    "sina_world": _g_sina_world_kline,
}
_CHAINS = {
    "a": [("tencent_a", "tencent"), ("ths_a", "ths")],
    "hk": [("yahoo", "yahoo"), ("tencent_g", "tencent"), ("ths_g", "ths")],
    # 新浪美股只有不复权数据，放在腾讯/同花顺之后作最后备胎，避免默认 qfq 被静默降级
    "us": [("yahoo", "yahoo"), ("tencent_g", "tencent"), ("ths_g", "ths"), ("sina_us", "sina")],
    "global": [("yahoo", "yahoo"), ("tencent_g", "tencent"), ("ths_g", "ths"), ("sina_world", "sina")],
}


def fetch_kline(symbol, period="day", adjust=None, start=None, end=None,
                limit=None, source="auto", market=None):
    """统一 K 线采集：按市场自动路由 + 多源降级。

    返回 dict：
      symbol / market / period / adjust / source / source_url / fetched_at /
      count / start / end / rows / fallbacks（失败源记录）
    """
    sym = resolve_symbol(symbol, market)
    period = _norm_period(period)
    adjust = _norm_adjust(adjust, period)
    source = (source or "auto").strip().lower()
    chain = list(_CHAINS[sym["market"]])
    if source != "auto":
        chosen = [(k, name) for k, name in chain if name == source]
        # 允许显式指定不在默认链里的适配器名（如 tencent_a / ths_a / sina_world）
        if not chosen:
            for key, fn in _ADAPTERS.items():
                if key == source or source in key:
                    chosen = [(key, source.rstrip("_ag") or source)]
                    break
        if not chosen:
            raise ValueError(f"市场 {sym['market']} 不存在数据源 {source!r}（可选: "
                             f"{' / '.join(n for _, n in chain)}）")
        chain = chosen

    fallbacks = []
    for adapter_key, source_name in chain:
        fn = _ADAPTERS.get(adapter_key)
        if fn is None:
            continue
        try:
            rows, meta = fn(sym, period, adjust, start, end, limit)
            return {
                "symbol": sym["display"],
                "market": sym["market"],
                "kind": sym["kind"],
                "period": period,
                "adjust": meta.get("adjust_used", adjust or "none"),
                "source": meta.get("source", source_name),
                "source_url": meta.get("source_url", ""),
                "fetched_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                "count": len(rows),
                "start": rows[0]["date"],
                "end": rows[-1]["date"],
                "rows": rows,
                "warnings": meta.get("warnings", []),
                "fallbacks": fallbacks,
            }
        except (MarketDataError, ValueError) as exc:
            fallbacks.append({"source": adapter_key, "error": str(exc)})
            continue
    detail = "; ".join(f"{f['source']}: {f['error']}" for f in fallbacks)
    raise MarketDataError(f"{sym['display']} {period} K 线全部数据源失败 —— {detail}")


# ──────────────────────────────────────────────────────────────────────────────
# 实时行情（腾讯 / 新浪）
# ──────────────────────────────────────────────────────────────────────────────

def _quote_a(sym):
    url = "https://qt.gtimg.cn/q=" + sym["tencent"]
    try:
        resp = _SESSION.get(url, timeout=10, headers={"User-Agent": UA})
        resp.raise_for_status()
        text = resp.content.decode("gbk", "replace")
    except RequestException as exc:
        raise MarketDataError(f"腾讯行情请求失败: {type(exc).__name__}: {exc}") from exc
    if '"' not in text:
        raise MarketDataError(f"腾讯行情没有返回 {sym['display']}")
    vals = text.split('"')[1].split("~")
    if len(vals) < 53:
        raise MarketDataError(f"腾讯行情字段数异常（{len(vals)}）")
    price = _num(vals[3]) or 0.0
    last_close = _num(vals[4]) or 0.0
    amount_wan = _num(vals[37]) or 0.0
    return {
        "symbol": sym["display"], "market": "a", "source": "tencent",
        "name": vals[1], "price": price, "prev_close": last_close,
        "open": _num(vals[5]) or 0.0, "high": _num(vals[33]) or 0.0, "low": _num(vals[34]) or 0.0,
        "change_pct": _num(vals[32]) or 0.0,
        "volume": _num(vals[6]) and _a_vol_to_shares(sym["code"], _num(vals[6])),
        "amount": round(amount_wan * 10000, 2) if amount_wan else 0.0,
        "turnover_pct": _num(vals[38]) or 0.0,
        "pe_ttm": _num(vals[39]) or 0.0, "pb": _num(vals[46]) or 0.0,
        "mcap_yi": _num(vals[45]) or 0.0, "float_mcap_yi": _num(vals[44]) or 0.0,
        "vol_ratio": _num(vals[49]) or 0.0,
        "timestamp": vals[30] if len(vals) > 30 else "",
        "stale": bool(amount_wan == 0 and price == last_close and price > 0),
        "currency": "CNY",
    }


def _quote_tencent_hk_us(sym, market):
    if market == "hk":
        url = "https://qt.gtimg.cn/q=r_hk" + sym["code"]
    else:
        url = "https://qt.gtimg.cn/q=us" + sym["code"]
    try:
        resp = _SESSION.get(url, timeout=10, headers={"User-Agent": UA})
        resp.raise_for_status()
        text = resp.content.decode("gbk", "replace")
    except RequestException as exc:
        raise MarketDataError(f"腾讯行情请求失败: {type(exc).__name__}: {exc}") from exc
    if '"' not in text:
        raise MarketDataError(f"腾讯行情没有返回 {sym['display']}")
    f = text.split('"')[1].split("~")
    need = 78 if market == "hk" else 52
    if len(f) < need:
        raise MarketDataError(f"腾讯{'港股' if market == 'hk' else '美股'}行情字段数异常（{len(f)}）")
    if market == "hk":
        return {
            "symbol": sym["display"], "market": "hk", "source": "tencent",
            "name": f[1], "price": _num(f[3]) or 0.0, "prev_close": _num(f[4]) or 0.0,
            "open": _num(f[5]) or 0.0, "high": _num(f[33]) or 0.0, "low": _num(f[34]) or 0.0,
            "change_pct": _num(f[32]) or 0.0,
            "volume": _num(f[6]) or 0.0, "amount": _num(f[37]) or 0.0,
            "pe_ttm": _num(f[39]) or 0.0, "pb": _num(f[58]) or 0.0,
            "mcap_yi": _num(f[45]) or 0.0, "currency": f[75] if len(f) > 75 else "HKD",
            "timestamp": f[30], "name_en": f[46] if len(f) > 46 else "",
        }
    return {
        "symbol": sym["display"], "market": "us", "source": "tencent",
        "name": f[1], "name_en": f[46] if len(f) > 46 else "",
        "price": _num(f[3]) or 0.0, "prev_close": _num(f[4]) or 0.0,
        "open": _num(f[5]) or 0.0, "high": _num(f[33]) or 0.0, "low": _num(f[34]) or 0.0,
        "change_pct": _num(f[32]) or 0.0,
        "volume": _num(f[6]) or 0.0,
        "pe_ttm": _num(f[39]) or 0.0, "pb": _num(f[51]) or 0.0,
        "mcap_yi": (_num(f[45]) or 0.0), "currency": f[35] if len(f) > 35 else "USD",
        "timestamp": f[30],
    }


def _quote_sina_us(sym):
    url = f"https://hq.sinajs.cn/list=gb_{sym['code'].lower()}"
    try:
        resp = _SESSION.get(url, timeout=10, headers={"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"})
        resp.raise_for_status()
        resp.encoding = "gbk"
        text = resp.text
    except RequestException as exc:
        raise MarketDataError(f"新浪美股行情请求失败: {type(exc).__name__}: {exc}") from exc
    m = re.search(r'"(.+)"', text)
    if not m:
        raise MarketDataError(f"新浪美股行情没有返回 {sym['display']}")
    f = m.group(1).split(",")
    if len(f) < 30:
        raise MarketDataError("新浪美股行情字段数异常")
    return {
        "symbol": sym["display"], "market": "us", "source": "sina",
        "name": f[0], "price": _num(f[1]) or 0.0, "change_pct": _num(f[2]) or 0.0,
        "timestamp": f[3], "open": _num(f[5]) or 0.0, "high": _num(f[6]) or 0.0,
        "low": _num(f[7]) or 0.0, "prev_close": _num(f[26]) or 0.0,
        "volume": _num(f[10]) or 0.0, "pe_ttm": _num(f[14]) or 0.0,
        "currency": "USD",
    }


def _quote_sina_hk(sym):
    url = f"https://hq.sinajs.cn/list=rt_hk{sym['code']}"
    try:
        resp = _SESSION.get(url, timeout=10, headers={"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"})
        resp.raise_for_status()
        resp.encoding = "gbk"
        text = resp.text
    except RequestException as exc:
        raise MarketDataError(f"新浪港股行情请求失败: {type(exc).__name__}: {exc}") from exc
    m = re.search(r'"(.+)"', text)
    if not m:
        raise MarketDataError(f"新浪港股行情没有返回 {sym['display']}")
    f = m.group(1).split(",")
    if len(f) < 15:
        raise MarketDataError("新浪港股行情字段数异常")
    return {
        "symbol": sym["display"], "market": "hk", "source": "sina",
        "name": f[1], "name_en": f[0], "open": _num(f[2]) or 0.0, "prev_close": _num(f[3]) or 0.0,
        "high": _num(f[4]) or 0.0, "low": _num(f[5]) or 0.0, "price": _num(f[6]) or 0.0,
        "change_pct": _num(f[8]) or 0.0, "amount": _num(f[11]) or 0.0,
        "volume": _num(f[12]) or 0.0, "currency": "HKD",
    }


def fetch_quote(symbol, market=None):
    """统一实时行情（A 股：腾讯；港股：腾讯→新浪；美股：腾讯→新浪）。"""
    sym = resolve_symbol(symbol, market)
    errors = []
    if sym["market"] == "a":
        try:
            return _quote_a(sym)
        except MarketDataError as exc:
            raise MarketDataError(f"{sym['display']} 实时行情获取失败: {exc}") from exc
    if sym["market"] == "global":
        raise MarketDataError("全球指数/其他市场暂不提供实时行情（K 线请用 fetch_kline）")
    attempt = [("tencent", lambda: _quote_tencent_hk_us(sym, sym["market"]))]
    if sym["market"] == "us":
        attempt.append(("sina", lambda: _quote_sina_us(sym)))
    else:
        attempt.append(("sina", lambda: _quote_sina_hk(sym)))
    for name, fn in attempt:
        try:
            return fn()
        except MarketDataError as exc:
            errors.append(f"{name}: {exc}")
    raise MarketDataError(f"{sym['display']} 实时行情全部数据源失败 —— " + "; ".join(errors))


# ──────────────────────────────────────────────────────────────────────────────
# CSV / 元数据 / CLI
# ──────────────────────────────────────────────────────────────────────────────

def _fmt_num(v, digits=4):
    if v is None:
        return ""
    if float(v).is_integer():
        return str(int(v))
    return f"{v:.{digits}f}".rstrip("0").rstrip(".")


def write_csv(result, path):
    """写 chan_engine.py 可直接消费的 CSV：date,open,high,low,close,volume,amount。"""
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "high", "low", "close", "volume", "amount"])
        for r in result["rows"]:
            w.writerow([
                r["date"], _fmt_num(r["open"]), _fmt_num(r["high"]), _fmt_num(r["low"]),
                _fmt_num(r["close"]), _fmt_num(r.get("volume", 0.0), 2),
                "" if r.get("amount") is None else _fmt_num(r["amount"], 2),
            ])
    return path


def format_summary(result):
    rows = result["rows"]
    last = rows[-1]
    prev = rows[-2] if len(rows) > 1 else None
    chg = (last["close"] / prev["close"] - 1) * 100 if prev and prev["close"] else 0.0
    lines = [
        f"[market_data] {result['symbol']} · {result['market']} · {result['period']} · "
        f"adjust={result['adjust']} · {result['count']} 根 · 来源={result['source']}",
        f"  区间: {result['start']} ~ {result['end']}",
        f"  最新: {last['date']}  O={last['open']} H={last['high']} L={last['low']} "
        f"C={last['close']} ({chg:+.2f}%) V={last.get('volume', 0)}"
        + (f" A={last['amount']}" if last.get("amount") is not None else ""),
        f"  采集: {result['fetched_at']} · {result['source_url']}",
    ]
    if result.get("warnings"):
        lines.append("  提示: " + "; ".join(result["warnings"]))
    if result.get("fallbacks"):
        lines.append("  降级记录: " + "; ".join(f"{x['source']}: {x['error']}" for x in result["fallbacks"]))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="chanlun-toolkit 统一行情数据采集（A股/港股/美股/全球指数）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python3 market_data.py 688825 --period day --limit 120 --out cxkj_daily.csv --meta cxkj_daily.meta.json\n"
            "  python3 market_data.py 688825 --period m30 --limit 320 --out cxkj_30min.csv\n"
            "  python3 market_data.py 00700.HK --period day --limit 120 --out hk.csv\n"
            "  python3 market_data.py AAPL --period day --limit 120 --out us.csv\n"
            "  python3 market_data.py 688825 --quote\n"
        ))
    ap.add_argument("symbol", help="标的：688825 / sh600519 / 920982 / 00700.HK / AAPL / 7203.T / ^GSPC")
    ap.add_argument("--market", default="auto", choices=["auto", "a", "hk", "us", "global"],
                    help="市场（默认 auto 自动识别）")
    ap.add_argument("--period", default="day", help="day/week/month/m1/m5/m15/m30/m60（默认 day）")
    ap.add_argument("--adjust", default=None, help="qfq（默认日线）/ hfq / none（分钟线仅不复权）")
    ap.add_argument("--start", default=None, help="起始日期 YYYY-MM-DD")
    ap.add_argument("--end", default=None, help="截止日期 YYYY-MM-DD")
    ap.add_argument("--limit", type=int, default=None, help="取最近 N 根（默认取全部可得历史）")
    ap.add_argument("--source", default="auto", help="指定数据源：auto/tencent/ths/yahoo/sina")
    ap.add_argument("--out", default=None, help="输出 CSV 路径（date,open,high,low,close,volume,amount）")
    ap.add_argument("--meta", default=None, help="输出元数据 JSON 路径（来源/区间/降级记录）")
    ap.add_argument("--quote", action="store_true", help="只取实时行情并输出 JSON")
    ap.add_argument("--json", dest="as_json", action="store_true", help="标准输出完整 JSON")
    args = ap.parse_args(argv)

    try:
        if args.quote:
            q = fetch_quote(args.symbol, args.market)
            print(json.dumps(q, ensure_ascii=False, indent=2))
            return 0
        result = fetch_kline(args.symbol, period=args.period, adjust=args.adjust,
                             start=args.start, end=args.end, limit=args.limit,
                             source=args.source, market=args.market)
        if args.out:
            write_csv(result, args.out)
        meta_out = dict(result)
        if args.meta:
            with open(args.meta, "w", encoding="utf-8") as f:
                json.dump(meta_out, f, ensure_ascii=False, indent=2)
        if args.as_json:
            print(json.dumps(meta_out, ensure_ascii=False, indent=2))
        else:
            print(format_summary(result))
            if args.out:
                print(f"  已写入 CSV: {args.out}（{result['count']} 行）")
            if args.meta:
                print(f"  已写入元数据: {args.meta}")
        return 0
    except (MarketDataError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
