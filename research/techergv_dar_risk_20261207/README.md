# TECHERGV + 综合 DAR 风控 / 替换 VIX

本包收录 2026-12-07 的冻结实验：把已有的 `W16-A10 风格 DAR + SW1
大类行业 DAR` 综合仓位分别作为 TECHERGV 的并行风控层，或直接替换
现有全球 VIX 乘数。完整规则见
[`ALGORITHM.md`](ALGORITHM.md)，冻结规格与验证结论见
[`PREREG.json`](PREREG.json) / [`validation.json`](validation.json)。

标签口径：

```text
TECHERGV = ER_GLOBAL_VIX
```

下表中的“现有 TECHERGV / VIX”、综合 DAR 并行风控、综合 DAR 直接
替换 VIX 三者都以 `ER_GLOBAL_VIX@20261123` 为共同基线。前两者保留
VIX 层，并用综合 DAR 并行压低敞口；第三者用综合 DAR 直接替换该
VIX 层。

两个 DAR 变体中的 `f` 都是科技袖套总敞口乘数，不是行业权重或截面
百分位。VIX 原始收盘先转成过去 252 日的时序百分位，再按前一交易日
百分位映射为 `0.5/1.0`；综合 DAR 原始信号先经过风格+行业综合、
5 日确认和 20 日锁定，输出 `0/0.5/1`，再滞后一日。详细转换链见
[`ALGORITHM.md`](ALGORITHM.md)。

## 结论

```text
RETROSPECTIVE_INCREMENTAL_AUDIT_NOT_OOS
PRODUCTION_CHANGE: NO
INDEPENDENT_OOS: NOT_AVAILABLE
FUTURE_PROFITABILITY: NOT_ASSESSED
```

主结果来自 `2019-08-01..2026-11-16`、5bp 成本：

| 策略 | CAGR | Sharpe | 最大回撤 | Calmar |
| --- | ---: | ---: | ---: | ---: |
| 现有 TECHERGV / VIX（即 `ER_GLOBAL_VIX`） | 68.42% | 2.566 | -20.42% | 3.351 |
| **综合 DAR 并行风控** | **72.94%** | **2.801** | -20.42% | **3.572** |
| 综合 DAR 并行风控，10bp | 72.51% | 2.784 | -20.42% | 3.551 |
| **综合 DAR 直接替换 VIX** | **74.42%** | 2.710 | -20.42% | **3.645** |

并行 DAR 层相对现有基线：CAGR `+4.52pp`、Sharpe `+0.235`、
Calmar `+0.221`；最大回撤不变。直接替换 VIX 的 Calmar 更高，但
Sharpe 从 `2.801` 降到 `2.710`。

关键判定：

- 主 Sharpe 增量 63 日移动块 bootstrap 区间为 `[-0.106,+0.672]`，
  BH q=`0.8108`，不能确认稳健增量。
- 两个 DAR 姿势都没有规避 `2020-07-13..2020-08-26` 的全期最大回撤；
  当时综合 DAR 连续为 `100%`。
- 改善集中在 2022 年以后，2019–2021 为负增量。
- 实际 ETF 共同历史 `2022-12-05..2026-09-30` 中，综合 DAR 风控
  CAGR `91.25%`、Sharpe `3.455`、MDD `-14.91%`，方向一致但仍未通过
  统计确认。

## 文件

| 文件 | 内容 |
| --- | --- |
| `ALGORITHM.md` | 策略文字流程图、信号转换链、公式、时点和绩效解释 |
| `REPORT.md` | 完整实验报告 |
| `run.py` | 冻结实验代码 |
| `PREREG.json` | 运行前冻结规格 |
| `validation.json` | 分项验证结论 |
| `outputs/metrics.csv` | 全期与分段指标 |
| `outputs/bootstrap.csv` | 主对照 bootstrap |
| `outputs/segment_bootstrap.csv` | 分段 bootstrap |
| `outputs/yearly_returns.csv` | 年度收益 |
| `outputs/drawdown_episodes.csv` | 回撤区间 |
| `outputs/attribution.csv` / `outputs/branch_attribution.csv` | W/V2 分支归因 |
| `outputs/actual_etf_metrics.csv` / `outputs/actual_etf_bootstrap.csv` | 实际 ETF 稳健性 |
| `outputs/summary.json` | 机器可读汇总 |

## 复现

本包源实验依赖本地冻结的父实验收益、VIX 状态、DAR 仓位和债券快照；
`run.py` 中保留了原始输入路径。它不能仅凭本仓库文件独立重放。

```bash
python research/techergv_dar_risk_20261207/run.py
```

父实验基线已在 `run.py` 内做精确重建校验，最大日收益差为 0；
两个执行的结果文件 byte-identical。
