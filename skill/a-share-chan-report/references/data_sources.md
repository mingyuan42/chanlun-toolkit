# 统一行情数据采集（data_sources）

`scripts/market_data.py` 是本 Skill 的统一数据入口：把 **A 股 / 港股 / 美股 / 全球指数** 的 K 线与实时行情收敛为一个可追溯的采集层，输出 `chan_engine.py` 可直接消费的 CSV（`date,open,high,low,close,volume,amount`）与记录来源的元数据 JSON。

接口与解析规则移植自两个 Apache-2.0 开源仓库（在其基础上做了统一输出、降级链与口径归一）：

| 来源仓库 | 版本参考 | 负责 | 许可证 |
|---|---|---|---|
| [simonlin1212/a-stock-data](https://github.com/simonlin1212/a-stock-data) | V3.11.2 | A 股腾讯 K 线 / 同花顺 K 线 / 腾讯行情等 | Apache-2.0 |
| [simonlin1212/global-stock-data](https://github.com/simonlin1212/global-stock-data) | V2.4 | 港美股 / 全球指数 Yahoo / 新浪 / 腾讯 / 同花顺 K 线与行情 | Apache-2.0 |

## 一、统一出口

```python
from market_data import fetch_kline, fetch_quote, write_csv, resolve_symbol

res = fetch_kline("688825", period="day", limit=120)   # 返回 dict：rows/source/source_url/adjust/warnings/fallbacks...
write_csv(res, "cxkj_daily.csv")
```

CLI：

```bash
# A 股日线（默认前复权 qfq，不传 --limit 取全部可得历史）
python3 scripts/market_data.py 688825 --period day --limit 300 --out 688825_daily.csv --meta 688825_daily.meta.json

# A 股 30 分钟（分钟线只能不复权；腾讯最多最近 320 根，更早用同花顺）
python3 scripts/market_data.py 688825 --period m30 --limit 320 --out 688825_30m.csv

# 港股 / 美股 / 全球指数
python3 scripts/market_data.py 00700.HK --period day --limit 200 --out 00700.csv
python3 scripts/market_data.py AAPL --period day --limit 200 --out aapl.csv
python3 scripts/market_data.py ^GSPC --period day --limit 200 --out spx.csv

# 实时行情 / 指定数据源 / 区间
python3 scripts/market_data.py 688825 --quote
python3 scripts/market_data.py 688825 --period day --start 2026-01-01 --end 2026-06-30
python3 scripts/market_data.py 688825 --period day --source ths --limit 50
```

`fetch_kline` 返回结构：

| 字段 | 说明 |
|---|---|
| `symbol` / `market` / `kind` | 规范标的（如 `sh688825` / `a` / `stock`；`00700.HK` / `hk`；`AAPL` / `us`；`^GSPC` / `global`） |
| `period` | `day / week / month / m1 / m5 / m15 / m30 / m60` |
| `adjust` | **实际使用**的复权口径 `qfq / hfq / none`（源不支持请求口径时会降级并在 `warnings` 说明） |
| `source` / `source_url` | 实际命中的适配器（`tencent / ths / yahoo / sina`）与端点 |
| `fetched_at` | 采集时间（带时区） |
| `count / start / end` | 根数与首末时间 |
| `rows` | `[{"date","open","high","low","close","volume","amount"?}, ...]`，升序；日线 `date=YYYY-MM-DD`，分钟线 `YYYY-MM-DD HH:MM` |
| `warnings` | 口径提示（如「同花顺港美股不提供复权，已按不复权返回」） |
| `fallbacks` | 降级记录：每个失败源及其原因（可追溯为什么走到当前源） |

## 二、标的写法（`resolve_symbol`）

| 市场 | 输入示例 | 规范化 |
|---|---|---|
| A 股 | `688825`、`sh688825`、`688825.SH`、`688825.XSHG` | 6 位代码 + `sh/sz/bj` 前缀（沿用 a-stock-data `get_prefix/norm_ticker`：92 开头→北交所，000xxx 沪指数白名单，显式前缀与号段矛盾直接报错） |
| A 股指数 | `sh000001`、`000001.XSHG`、`000300` | `kind=index` |
| 港股 | `00700.HK`、`700.HK`、`hk00700`、`00700` | 5 位补零 |
| 美股 | `AAPL`、`BRK-B`、`usAAPL` | `BRK-B` 规范为 `BRK.B` |
| 全球 | `7203.T`、`2330.TW`、`005930.KS`、`^GSPC`、`GC=F`、`0700.HK` | Yahoo 代码；`^` 开头为指数 |

## 三、数据源链与降级

| 市场 | 默认链路（依次降级） | 覆盖 | 周期 | 复权 |
|---|---|---|---|---|
| A 股 | `tencent`（a-stock-data §1.2）→ `ths`（§1.9） | 沪深京个股 / ETF / 指数 | 日/周/月 + 1/5/15/30/60 分 | 腾讯 qfq/hfq/不复权；同花顺 qfq/hfq/不复权；分钟线不复权 |
| 港股 | `yahoo`（global §2.1）→ `tencent`（§2.4）→ `ths`（§2.4） | 港股个股 / 恒指系列 | 日/周/月 + 分钟（Yahoo≤60天、同花顺近 30 天、腾讯仅日周月） | Yahoo `adj_close` 比例；腾讯仅 qfq/不复权；同花顺仅港股日线复权 |
| 美股 | `yahoo` → `tencent`（§2.4）→ `ths`（§2.4）→ `sina`（§2.1） | 美股个股 / 美股指数（腾讯）；新浪为最后备胎（仅不复权） | 日/周/月 + 分钟（同花顺近 30 天） | 同上；新浪不复权 |
| 全球 | `yahoo`（§2.3）→ `tencent`（仅 `^HSI/^HSCE/^GSPC/^IXIC/^DJI/HSTECH.HK`）→ `ths`（仅恒指系列）→ `sina`（§2.5，9 个海外指数） | 日/周/月 + 分钟（Yahoo） | Yahoo 复权；其余不复权 |

要点（均来自被移植仓库的实测结论，保留在代码注释中）：

- **腾讯 A 股 K 线** 走新接口 `newfqkline/get`，三个入口（`web.ifzq.gtimg.cn` / `proxy.finance.qq.com/ifzqgtimg` / `ifzq.gtimg.cn`）轮换并冷却 120 秒；旧接口 `fqkline/get` 会把缓存历史与实时价拼接导致后复权最后一根错误，不使用。
- **腾讯 A 股成交量**：科创板 `688/689` 是股，其余（主板/创业板/ETF/指数）是手 → 统一 ×100 换算为股；`amount` 来源单位万元 → ×10000 换成元。
- **同花顺 A 股**（含北交所 `920xxx`）：`single_kline` 接口，成交量一律为股，带成交额；周/月线时间戳按周期末交易日，分钟线按北京时间。
- **Yahoo**：`close` 已按拆股调整，`adj_close` 含分红；`qfq` 用 `adj_close/close` 归一化到最新价、`hfq` 归一化到最早价；时间按交易所时区输出；不直接用 Yahoo 原生周/月线，而是日线按当地日历合成（与 global-stock-data 一致）。
- **腾讯港美股**：美股代码不带交易所后缀会返回不相干的 K 线，先用 `qt.gtimg.cn` 行情取全称（`AAPL.OQ` / `JPM.N`）；`usfqkline/get` 前复权最新一根会滞后，代码用不复权最新页按重叠日收盘比例补齐；休市日补的零成交平线会被剔除。
- **腾讯/同花顺港美股** 没有原生周/月线时，用日线按周一起 / 每月 1 日合并。
- **新浪美股日 K**（`us_stock_kline_sina`）可回溯到 1984 年但只有不复权，只作最后备胎；**新浪海外指数**（`world_index_sina`）只覆盖 9 个已逐日核对过的指数。

## 四、复权与口径约定

- 默认复权：日/周/月 `qfq`，分钟线 `none`（可用 `--adjust hfq|none|qfq` 覆盖）；源不支持时降级为 `none` 并在 `warnings` 标注，`fetch_kline()["adjust"]` 始终是**实际**口径。
- 腾讯/同花顺 A 股的前复权是「逐次减去每股分红」的等差口径，高分红老股早年可能出现 ≤0 价格，代码直接报错并降级到下一源；长区间回测建议 `--adjust none` 配合比例因子复权（原仓库 §1.6）。
- 成交量统一为**股**（A 股 ETF/LOF 为份、可转债为张），`amount` 为元（港股为港元、美股为美元）。

## 五、离线测试与已知限制

- 离线单测：`tests/test_skill_market_data.py`（覆盖符号解析、周期/复权归一化、排序过滤、周/月合成、降级链元数据、CSV 输出），已加入 `tests/run_tests.sh` 第 3 阶段；不联网。
- Yahoo 在部分网络环境返回 403（本次实测即如此），此时港美股自动走腾讯 → 同花顺，A 股不受影响。
- 非港美/非指数标的（如日本 `7203.T`、欧洲 `.L`、期货 `GC=F`）只有 Yahoo 一个源，Yahoo 不可用时会报错「全部数据源失败」。
- 财报、研报、资金流、宏观等非 K 线接口未纳入本模块；如需可参考原仓库对应章节。
