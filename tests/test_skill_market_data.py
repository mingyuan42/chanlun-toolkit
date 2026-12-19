#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""market_data.py 离线单元测试（不联网；验证符号解析、周期/复权归一化、降级链、CSV 输出）。"""
import csv
import importlib.util
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULE_PATH = os.path.join(ROOT, "skill", "a-share-chan-report", "scripts", "market_data.py")

spec = importlib.util.spec_from_file_location("market_data", MODULE_PATH)
md = importlib.util.module_from_spec(spec)
spec.loader.exec_module(md)


def _bars(dates, base=10.0, step=1.0):
    rows = []
    for i, d in enumerate(dates):
        p = base + i * step
        rows.append({"date": d, "open": p, "high": p + 0.5, "low": p - 0.5, "close": p + 0.2, "volume": 1000 + i})
    return rows


class SymbolTests(unittest.TestCase):
    def test_a_share(self):
        self.assertEqual(md.resolve_symbol("688825")["tencent"], "sh688825")
        self.assertEqual(md.resolve_symbol("688825.SH")["code"], "688825")
        self.assertEqual(md.resolve_symbol("SH688825")["a_prefix"], "sh")
        self.assertEqual(md.resolve_symbol("000001")["tencent"], "sz000001")
        self.assertEqual(md.resolve_symbol("000001.XSHG")["kind"], "index")
        self.assertEqual(md.resolve_symbol("sh000001")["kind"], "index")
        self.assertEqual(md.resolve_symbol("920982")["a_prefix"], "bj")
        self.assertEqual(md.resolve_symbol("510300")["kind"], "etf")
        # 显式前缀与号段矛盾必须报错，不能静默换市场
        with self.assertRaises(ValueError):
            md.resolve_symbol("SZ600519")
        with self.assertRaises(ValueError):
            md.resolve_symbol("bj000001")

    def test_hk_us_global(self):
        self.assertEqual(md.resolve_symbol("00700.HK")["code"], "00700")
        self.assertEqual(md.resolve_symbol("700.HK")["yahoo"], "0700.HK")
        self.assertEqual(md.resolve_symbol("hk00700")["tencent"], "hk00700")
        self.assertEqual(md.resolve_symbol("5.HK")["code"], "00005")
        self.assertEqual(md.resolve_symbol("AAPL")["yahoo"], "AAPL")
        self.assertEqual(md.resolve_symbol("BRK-B")["code"], "BRK.B")
        self.assertEqual(md.resolve_symbol("usAAPL")["code"], "AAPL")
        self.assertEqual(md.resolve_symbol("7203.T")["market"], "global")
        self.assertEqual(md.resolve_symbol("^GSPC")["kind"], "index")
        self.assertEqual(md.resolve_symbol("GC=F")["kind"], "future")
        self.assertEqual(md.resolve_symbol("600519", market="a")["code"], "600519")
        with self.assertRaises(ValueError):
            md.resolve_symbol("not-a-ticker!!")


class NormalizationTests(unittest.TestCase):
    def test_period_and_adjust(self):
        self.assertEqual(md._norm_period("1d"), "day")
        self.assertEqual(md._norm_period("weekly"), "week")
        self.assertEqual(md._norm_period("1M"), "month")
        self.assertEqual(md._norm_period("month"), "month")
        self.assertEqual(md._norm_period("30m"), "m30")
        # month 不能按分钟线处理
        self.assertEqual(md._norm_adjust(None, "month"), "qfq")
        self.assertEqual(md._norm_adjust(None, "m30"), "")
        self.assertEqual(md._norm_adjust("none", "day"), "")
        self.assertEqual(md._norm_adjust("forward", "day"), "qfq")
        self.assertEqual(md._norm_adjust("后复权", "day"), "hfq")

    def test_finalize_sorts_dedupes_filters(self):
        rows = [
            {"date": "2026-01-05", "open": 2, "high": 3, "low": 1, "close": 2.5, "volume": 10},
            {"date": "2026-01-03", "open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10},
            {"date": "2026-01-03", "open": 1.1, "high": 2.1, "low": 0.6, "close": 1.6, "volume": 11},
            {"date": "2026-01-06", "open": 3, "high": 4, "low": 2, "close": 3.5, "volume": 12},
        ]
        out = md._finalize(rows, "day", start="2026-01-03", end="2026-01-05")
        self.assertEqual([r["date"] for r in out], ["2026-01-03", "2026-01-05"])
        self.assertEqual(out[0]["close"], 1.6)  # 同日后写覆盖
        out2 = md._finalize(rows, "day", limit=2)
        self.assertEqual([r["date"] for r in out2], ["2026-01-05", "2026-01-06"])
        with self.assertRaises(md.MarketDataError):
            md._finalize([{"date": "2026-01-01", "open": 1, "high": 1, "low": 2, "close": 1, "volume": 1}], "day")

    def test_resample_week_and_month(self):
        dates = ["2026-11-27", "2026-11-30", "2026-12-01", "2026-12-04", "2026-12-07"]
        rows = _bars(dates)
        wk = md._resample(rows, "week")
        # 2026-11-27(周五) 归 11-23 周；11-30~12-04 归 11-30 周；12-07 归 12-07 周
        self.assertEqual([r["date"] for r in wk], ["2026-11-23", "2026-11-30", "2026-12-07"])
        self.assertEqual(wk[1]["open"], rows[1]["open"])
        self.assertEqual(wk[1]["close"], rows[3]["close"])
        self.assertEqual(wk[1]["high"], max(r["high"] for r in rows[1:4]))
        self.assertEqual(wk[1]["low"], min(r["low"] for r in rows[1:4]))
        mo = md._resample(rows, "month")
        self.assertEqual([r["date"] for r in mo], ["2026-11-01", "2026-12-01"])
        self.assertEqual(mo[0]["volume"], rows[0]["volume"] + rows[1]["volume"])


class FetchChainTests(unittest.TestCase):
    def setUp(self):
        self._orig = dict(md._ADAPTERS)
        self._orig_chains = {k: list(v) for k, v in md._CHAINS.items()}

    def tearDown(self):
        md._ADAPTERS.clear()
        md._ADAPTERS.update(self._orig)
        md._CHAINS.clear()
        md._CHAINS.update(self._orig_chains)

    def test_fallback_and_metadata(self):
        calls = []

        def failing(sym, period, adjust, start, end, limit):
            calls.append("first")
            raise md.MarketDataError("模拟主源被限流")

        def ok(sym, period, adjust, start, end, limit):
            calls.append("second")
            rows = _bars(["2026-01-02", "2026-01-05"])
            return rows, {"source": "ths", "source_url": "https://example.test/ths", "adjust_used": "none"}

        md._ADAPTERS.clear()
        md._ADAPTERS.update({"fake_fail": failing, "fake_ok": ok})
        md._CHAINS["a"] = [("fake_fail", "tencent"), ("fake_ok", "ths")]
        res = md.fetch_kline("688825", "day", limit=5)
        self.assertEqual(calls, ["first", "second"])
        self.assertEqual(res["source"], "ths")
        self.assertEqual(res["count"], 2)
        self.assertEqual(res["adjust"], "none")  # 来自 meta.adjust_used
        self.assertEqual(len(res["fallbacks"]), 1)
        self.assertIn("模拟主源被限流", res["fallbacks"][0]["error"])
        text = md.format_summary(res)
        self.assertIn("来源=ths", text)
        self.assertIn("降级记录", text)

    def test_all_sources_fail(self):
        def bad(sym, period, adjust, start, end, limit):
            raise md.MarketDataError("不可用")

        md._ADAPTERS.clear()
        md._ADAPTERS.update({"bad": bad})
        md._CHAINS["a"] = [("bad", "tencent")]
        with self.assertRaises(md.MarketDataError) as ctx:
            md.fetch_kline("688825", "day")
        self.assertIn("不可用", str(ctx.exception))

    def test_explicit_source_selection(self):
        used = []

        def make(name):
            def fn(sym, period, adjust, start, end, limit):
                used.append(name)
                return _bars(["2026-01-02"]), {"source": name, "source_url": "u", "adjust_used": adjust or "none"}
            return fn

        md._ADAPTERS.clear()
        md._ADAPTERS.update({"k_t": make("tencent"), "k_s": make("ths")})
        md._CHAINS["a"] = [("k_t", "tencent"), ("k_s", "ths")]
        res = md.fetch_kline("688825", "day", source="ths")
        self.assertEqual(used, ["ths"])
        self.assertEqual(res["source"], "ths")
        with self.assertRaises(ValueError):
            md.fetch_kline("688825", "day", source="yahoo")


class CsvTests(unittest.TestCase):
    def test_write_csv(self):
        res = {
            "rows": [
                {"date": "2026-01-02", "open": 10.5, "high": 11, "low": 10, "close": 10.8,
                 "volume": 12345.0, "amount": 133000.0},
                {"date": "2026-01-05 10:30", "open": 10.8, "high": 11.2, "low": 10.6,
                 "close": 11.0, "volume": 6789.5},
            ]
        }
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "out.csv")
            md.write_csv(res, path)
            with open(path, encoding="utf-8", newline="") as f:
                rows = list(csv.reader(f))
        self.assertEqual(rows[0], ["date", "open", "high", "low", "close", "volume", "amount"])
        self.assertEqual(rows[1], ["2026-01-02", "10.5", "11", "10", "10.8", "12345", "133000"])
        self.assertEqual(rows[2][0], "2026-01-05 10:30")
        self.assertEqual(rows[2][-1], "")


if __name__ == "__main__":
    unittest.main(verbosity=1)
