# TECHERGV 综合 DAR：策略文字流程图与执行口径

实验日期：2026-12-07  
状态：`RETROSPECTIVE / NOT_OOS / NO_PRODUCTION_CHANGE`

标签约定：

```text
TECHERGV = ER_GLOBAL_VIX
```

本文中的基线、DAR 并行风控和 DAR 直接替换 VIX 都绑定同一冻结父实验
`ER_GLOBAL_VIX@20261123`。

## 1. 具体策略文字架构

三条路径共享完全相同的科技腿。区别只在于：科技收益最终使用哪个
敞口乘数 `f_t`。

### 1.1 共享的科技腿

```text
每月末
  W_BASE ─┐
          ├→ EFFECTIVE_RANK_HIGH_W 选择器 → 当月科技袖套
  V2_BASE ┘                                      │
                                                 ▼
                                            ER_BASE_t
```

`ER_BASE_t` 是科技腿当天、100% 科技敞口下的袖套收益。下面的 VIX 和
DAR 都不会回头改变这个科技腿内部的选择结果。

### 1.2 现有 TECHERGV / VIX

```text
VIX lane
────────
VIX daily close
  → 映射到 A股交易日 s，取 A股日期 s 前最后可得收盘 v_s
  → 对 v_s 做一日滞后，计算过去252日时序百分位 q_s
  → raw VIX 状态: q_s >= 80% ? g_raw_s=0.5 : g_raw_s=1.0
  → 再滞后一个 A股交易日
  → f_vix_t = g_raw_{t-1}

Capital allocation
──────────────────
ER_BASE_t ─────────────┐
                        │
f_vix_t ────────────────┼→ f_t = f_vix_t
                        │
                        ▼
r_t = f_t × ER_BASE_t + (1-f_t) × 债券残差_t
      - cost × |f_t - f_{t-1}|
```

### 1.3 加综合 DAR 风控

DAR 与 VIX 是两条独立的风控腿，最后在资本配置层取“更低敞口”：

```text
┌──────────────────────────────────────────────┐
│ A. TECHNOLOGY LEG                            │
│                                              │
│ W_BASE / V2_BASE                             │
│   → EFFECTIVE_RANK_HIGH_W selector           │
│   → selected technology sleeve               │
│   → ER_BASE_t                                │
└──────────────────────────────────────────────┘

┌──────────────────────────────────────────────┐
│ B. VIX CONTROLLER                            │
│                                              │
│ VIX daily close                              │
│   → align to A-share axis                    │
│   → shift one A-share session                │
│   → 252-day rolling time-series percentile   │
│   → raw state = 0.5 if percentile >= 80%     │
│   → shift one A-share session                │
│   → f_vix_t ∈ {0.5, 1.0}                     │
└──────────────────────────────────────────────┘

┌──────────────────────────────────────────────┐
│ C. DAR CONTROLLER                            │
│                                              │
│ W16-A10 style panel ─┐                       │
│                      ├→ combined DAR signal  │
│ SW1 industry panel ──┘                       │
│   → 5-day confirmation                       │
│   → 20-day state lock                        │
│   → p_t ∈ {0, 0.5, 1}                        │
│   → one-session execution lag                │
│   → dar_lag_t ∈ {0, 0.5, 1}                  │
└──────────────────────────────────────────────┘

┌──────────────────────────────────────────────┐
│ D. CAPITAL ALLOCATION                        │
│                                              │
│ f_t = min(f_vix_t, dar_lag_t)                │
│                                              │
│ technology weight = f_t                      │
│ bond residual weight = 1 - f_t               │
│                                              │
│ r_t = f_t × ER_BASE_t                        │
│       + (1 - f_t) × bond_residual_t          │
│       - cost × |f_t - f_{t-1}|               │
└──────────────────────────────────────────────┘

Relationship:

  A.ER_BASE_t ───────────────┐
                            │
  B.f_vix_t ──────┐         │
                   ├→ D.f_t ─┴→ final return
  C.dar_lag_t ────┘
```

对应的策略伪代码：

```python
# A. technology sleeve
er_base_t = effective_rank_selector(W_base_t, V2_base_t)

# B. VIX exposure multiplier
vix_lagged_s = last_vix_close_before_A_share_date_s
vix_pct_252_s = rolling_252_session_percentile(vix_lagged_s)
raw_vix_state_s = 0.5 if vix_pct_252_s >= 0.80 else 1.0
f_vix_t = raw_vix_state_s.shift(1)

# C. combined DAR exposure multiplier
p_t = locked_dar_position(
    combine_signal(sw1_industry_signal_t, w16a10_style_signal_t),
    confirm_days=5,
    lock_days=20,
)
dar_lag_t = p_t.shift(1)

# D. parallel cap
f_t = min(f_vix_t, dar_lag_t)
return_t = (
    f_t * er_base_t
    + (1.0 - f_t) * bond_residual_t
    - cost * abs(f_t - f_t.shift(1))
)
```

所以 DAR 的判断语法是：

```text
VIX = 1.0，DAR = 1.0  -> 科技 100%，债券 0%
VIX = 1.0，DAR = 0.5  -> 科技 50%，债券 50%
VIX = 0.5，DAR = 1.0  -> 科技 50%，债券 50%
VIX = 0.5，DAR = 0.0  -> 科技 0%，债券 100%
```

两个风险信号谁要求更低的科技敞口，最终就采用谁；不会取平均。

### 1.4 综合 DAR 直接替换 VIX

```text
┌──────────────────────────────────────────────┐
│ A. TECHNOLOGY LEG                            │
│                                              │
│ W_BASE / V2_BASE                             │
│   → EFFECTIVE_RANK_HIGH_W selector           │
│   → selected technology sleeve               │
│   → ER_BASE_t                                │
└──────────────────────────────────────────────┘

┌──────────────────────────────────────────────┐
│ C. DAR CONTROLLER                            │
│                                              │
│ W16-A10 style panel ─┐                       │
│                      ├→ combined DAR signal  │
│ SW1 industry panel ──┘                       │
│   → 5-day confirmation                       │
│   → 20-day state lock                        │
│   → p_t ∈ {0, 0.5, 1}                        │
│   → one-session execution lag                │
│   → dar_lag_t ∈ {0, 0.5, 1}                  │
└──────────────────────────────────────────────┘

┌──────────────────────────────────────────────┐
│ D. CAPITAL ALLOCATION                        │
│                                              │
│ f_t = dar_lag_t                              │
│                                              │
│ technology weight = f_t                      │
│ bond residual weight = 1 - f_t               │
│                                              │
│ r_t = f_t × ER_BASE_t                        │
│       + (1 - f_t) × bond_residual_t          │
│       - cost × |f_t - f_{t-1}|               │
└──────────────────────────────────────────────┘

Removed:

  VIX controller does not enter the allocation function.
  It remains only as the baseline comparison arm.
```

对应策略伪代码：

```python
er_base_t = effective_rank_selector(W_base_t, V2_base_t)

p_t = locked_dar_position(
    combine_signal(sw1_industry_signal_t, w16a10_style_signal_t),
    confirm_days=5,
    lock_days=20,
)
f_t = p_t.shift(1)

return_t = (
    f_t * er_base_t
    + (1.0 - f_t) * bond_residual_t
    - cost * abs(f_t - f_t.shift(1))
)
```

此时：

```text
f_t = dar_lag_t
```

VIX 的 `0.5/1.0` 状态被整体移除，不再是并行约束。W/V2 选择器、
行业、ETF 和债券残差来源均保持不变。

## 2. 关键约定

- 样本：`2019-08-01..2026-11-16`，1,767 个交易日。
- 成本：袖套敞口变化按单边 `5bp` 收取；另报告 `10bp` 压力。
- `DAR_COMBINED_CAP`：`f_t = min(VIX multiplier_t, DAR_{t-1})`。
- `DAR_COMBINED_REPLACE_VIX`：`f_t = DAR_{t-1}`。
- 债券残差沿用父实验的 `511260` / `511090` 拼接收益。
- 所有仓位只做敞口乘数，不改变科技腿内部选择器。

## 3. 原始信号如何转成仓位乘数

`f_t` 不是行业权重、截面百分位或 VIX/DAR 原始值本身；它是科技袖套
当日总敞口乘数。因此两个风险信号必须先分别变成 `0..1` 的仓位，再
进入 `min()`。

### 3.1 VIX 原始收盘 -> VIX 仓位乘数

```text
VIX close
  -> 映射到 A股交易日 s，取 s 前最后可得的 VIX close
  -> 一日滞后，得到 vix_close_lagged_s
  -> 计算过去 252 个 A股交易日的时序百分位
  -> vix_pct_252_s
  -> raw state：
       vix_pct_252_s >= 80% -> raws_s = 0.5
       否则                  -> raws_s = 1.0
  -> 再滞后一个 A股交易日：
       f_vix_t = raws_{t-1}
```

这里的分位是 **VIX 自己的时间序列分位**，不是横截面分位。进入
`min()` 的不是 VIX 点位（例如 20.83），而是
`f_vix_t ∈ {0.5, 1.0}`。

代码校验关系为：

```python
expected = np.where(
    state["vix_pct_252"].shift(1).ge(0.80),
    0.5,
    1.0,
)
# expected 必须等于 state["vix_multiplier"]
```

其中 `state["vix_pct_252"]` 已由 `vix_close_lagged` 计算，而
`vix_close_lagged` 已经取自 A股日期前最后可得的 VIX 收盘。因此
`f_vix_t` 不会使用 A股交易日 `t` 当天或当天盘中才可知的信息。

### 3.2 风格/行业 DAR -> 综合仓位

DAR 也不用 z-score、吸收比率或短长期触发值直接进入 `min()`。上游
冻结信号先经过以下流程：

```text
W16-A10 风格面板
  -> 250日滚动协方差，指数权重半衰期125日
  -> 取前3个主成分的方差解释比例 AR_style
  -> AR_style 的5日均值 AR5
     DAR_long  = (AR5 - AR5的250日均值) / AR5的250日标准差
     DAR_short = (AR5 - AR5的125日均值) / AR5的125日标准差
  -> DAR 长短周期触发
  -> 风格信号 s_style ∈ {-1, 0, 1}

SW1 大类行业面板
  -> 250日滚动协方差，指数权重半衰期125日
  -> 取前3个主成分的方差解释比例 AR_industry
  -> 同上的长短周期 DAR
  -> DAR 长短周期触发
  -> 行业信号 s_industry ∈ {-1, 0, 1}

综合信号
  avg = (s_industry + s_style) / 2
       >= +0.5 ->  +1
       <= -0.5 ->  -1
       否则   ->   0

仓位确认与锁定
  avg 的 5 日均值 >= +0.5 -> 风险关闭，p = 0，锁定20日
  avg 的 5 日均值 <= -0.5 -> 风险正常，p = 1，锁定20日
  否则                    -> 中性，p = 0.5
```

单腿 `DAR_long` / `DAR_short` 的阈值是 `+1/-1`。若长短周期结论矛盾，
用 `AR5` 的日变化方向做同向确认；没有确认时为 `0`。因此 DAR 是
“风险开/关状态”，不是每个行业或每只 ETF 的连续打分。

因此 `W16_A10__SW1` 是已经冻结好的风险仓位序列，不是原始 DAR
z-score。它的取值只有：

```text
p_t = 0.0  -> 科技腿当天应保留 0% 仓位
p_t = 0.5  -> 科技腿当天应保留 50% 仓位
p_t = 1.0  -> 科技腿当天应保留 100% 仓位
```

TECHERGV 回放时再统一执行一日滞后：

```text
dar_lag_t = p_{t-1}
```

### 3.3 两个乘数的合成

进入主公式的两个输入分别是：

```text
f_vix_t ∈ {0.5, 1.0}
dar_lag_t ∈ {0.0, 0.5, 1.0}
```

并行风控：

```text
f_t = min(f_vix_t, dar_lag_t)
```

示例：

| VIX 乘数 | DAR 滞后仓位 | 并行风控 f |
| ---: | ---: | ---: |
| 1.0 | 1.0 | 1.0 |
| 1.0 | 0.5 | 0.5 |
| 0.5 | 1.0 | 0.5 |
| 0.5 | 0.0 | 0.0 |
| 1.0 | 0.0 | 0.0 |

直接替换 VIX：

```text
f_t = dar_lag_t
```

不再使用 VIX 乘数；此时 VIX 只作为被替换的对照层存在。

## 4. 指标定义

```text
CAGR  = NAV_end ^ (250 / n_days) - 1
Vol   = daily_return.std(ddof=1) × sqrt(250)
Sharpe= CAGR / Vol
MDD   = min(NAV / running_max - 1)
Calmar= CAGR / |MDD|
```

## 5. 输入与执行时点

1. `ER_BASE` 与 `ER_GLOBAL_VIX` 来自冻结父实验
   `effective_rank_global_vix_20261123`。
2. VIX 乘数直接使用父实验的 `vix_state.csv`。
3. `W16_A10__SW1` 来自已冻结的综合 DAR 信号，但回放时统一
   `shift(1)`。
4. 早期风格 DAR 历史使用指数代理重建；`2022-12-05` 后另有实际 ETF
   共同历史稳健性检查。

## 6. 主策略对比

| 策略 | CAGR | Sharpe | 最大回撤 | Calmar |
| --- | ---: | ---: | ---: | ---: |
| 现有 TECHERGV / VIX（即 `ER_GLOBAL_VIX`） | 68.42% | 2.566 | -20.42% | 3.351 |
| 综合 DAR 并行风控 | 72.94% | 2.801 | -20.42% | 3.572 |
| 综合 DAR 并行风控，10bp | 72.51% | 2.784 | -20.42% | 3.551 |
| 综合 DAR 直接替换 VIX | 74.42% | 2.710 | -20.42% | 3.645 |

`DAR 并行风控`的收益路径优于“相同平均敞口控制”，但这仍是历史复盘；
相对现有 VIX 基线的 Sharpe 增量 `+0.235` 的 95% 区间为
`[-0.106, +0.672]`，统计上未确认。

## 7. 风控信号何时有效

- 全期最大回撤在 `2020-07-13..2020-08-26`；该段综合 DAR 一直是
  `100%`，所以两种 DAR 姿势都没有规避这次回撤。
- 改善主要来自 `2022-2024` 和 `2025-2026`；`2019-2021` 的
  Sharpe 反而略低。
- 分支归因显示：选 `V2` 且 DAR 额外减仓时日均增量 `+0.0474%`；
  选 `W` 时为 `-0.0405%`。这是事后观察，本轮没有据此改规则。

## 8. 边界

- 不是独立 OOS；样本已多次用于研究。
- TECHERGV 是袖套级重放，不是逐笔订单复现。
- 早期 DAR 使用指数代理，供应商 vintage 未完全认证。
- 综合 DAR 是广义 A 股风格/行业风险，不是科技专属估值或拥挤度。
- 未来盈利 `NOT_ASSESSED`，不作为生产配置。
