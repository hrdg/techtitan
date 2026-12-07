# TECHERGV 综合 DAR：策略文字流程图与执行口径

实验日期：2026-12-07  
状态：`RETROSPECTIVE / NOT_OOS / NO_PRODUCTION_CHANGE`

标签约定：

```text
TECHERGV = ER_GLOBAL_VIX
```

本文中的基线、DAR 并行风控和 DAR 直接替换 VIX 都绑定同一冻结父实验
`ER_GLOBAL_VIX@20261123`。

## 1. 总体流程

```text
每个交易日 t
  ├─ 科技腿选择层（冻结 TECHERGV / 有效秩）
  │     W_BASE / V2_BASE -> 选中科技袖套 -> ER_BASE_t
  │
  ├─ 现有 VIX 风控层
  │     VIX252 分位数_{t-1} >= 80% -> f_vix_t = 0.5
  │     否则                        -> f_vix_t = 1.0
  │
  ├─ 综合 DAR 风险层
  │     W16-A10 风格 DAR + SW1 大类行业 DAR
  │     -> 5 日确认
  │     -> 20 日状态锁定
  │     -> DAR 仓位 p_t ∈ {0%, 50%, 100%}
  │     -> 执行用 p_{t-1}
  │
  ├─ 组合方式 A：DAR 并行风控
  │     f_t = min(f_vix_t, p_{t-1})
  │
  ├─ 组合方式 B：DAR 直接替换 VIX
  │     f_t = p_{t-1}
  │
  └─ 净收益
        r_t = f_t × ER_BASE_t
              + (1 - f_t) × 债券残差_t
              - cost × |f_t - f_{t-1}|
```

## 2. 关键约定

- 样本：`2019-08-01..2026-11-16`，1,767 个交易日。
- 成本：袖套敞口变化按单边 `5bp` 收取；另报告 `10bp` 压力。
- `DAR_COMBINED_CAP`：`f_t = min(VIX multiplier_t, DAR_{t-1})`。
- `DAR_COMBINED_REPLACE_VIX`：`f_t = DAR_{t-1}`。
- 债券残差沿用父实验的 `511260` / `511090` 拼接收益。
- 所有仓位只做敞口乘数，不改变科技腿内部选择器。

## 3. 指标定义

```text
CAGR  = NAV_end ^ (250 / n_days) - 1
Vol   = daily_return.std(ddof=1) × sqrt(250)
Sharpe= CAGR / Vol
MDD   = min(NAV / running_max - 1)
Calmar= CAGR / |MDD|
```

## 4. 输入与执行时点

1. `ER_BASE` 与 `ER_GLOBAL_VIX` 来自冻结父实验
   `effective_rank_global_vix_20261123`。
2. VIX 乘数直接使用父实验的 `vix_state.csv`。
3. `W16_A10__SW1` 来自已冻结的综合 DAR 信号，但回放时统一
   `shift(1)`。
4. 早期风格 DAR 历史使用指数代理重建；`2022-12-05` 后另有实际 ETF
   共同历史稳健性检查。

## 5. 主策略对比

| 策略 | CAGR | Sharpe | 最大回撤 | Calmar |
| --- | ---: | ---: | ---: | ---: |
| 现有 TECHERGV / VIX（即 `ER_GLOBAL_VIX`） | 68.42% | 2.566 | -20.42% | 3.351 |
| 综合 DAR 并行风控 | 72.94% | 2.801 | -20.42% | 3.572 |
| 综合 DAR 并行风控，10bp | 72.51% | 2.784 | -20.42% | 3.551 |
| 综合 DAR 直接替换 VIX | 74.42% | 2.710 | -20.42% | 3.645 |

`DAR 并行风控`的收益路径优于“相同平均敞口控制”，但这仍是历史复盘；
相对现有 VIX 基线的 Sharpe 增量 `+0.235` 的 95% 区间为
`[-0.106, +0.672]`，统计上未确认。

## 6. 风控信号何时有效

- 全期最大回撤在 `2020-07-13..2020-08-26`；该段综合 DAR 一直是
  `100%`，所以两种 DAR 姿势都没有规避这次回撤。
- 改善主要来自 `2022-2024` 和 `2025-2026`；`2019-2021` 的
  Sharpe 反而略低。
- 分支归因显示：选 `V2` 且 DAR 额外减仓时日均增量 `+0.0474%`；
  选 `W` 时为 `-0.0405%`。这是事后观察，本轮没有据此改规则。

## 7. 边界

- 不是独立 OOS；样本已多次用于研究。
- TECHERGV 是袖套级重放，不是逐笔订单复现。
- 早期 DAR 使用指数代理，供应商 vintage 未完全认证。
- 综合 DAR 是广义 A 股风格/行业风险，不是科技专属估值或拥挤度。
- 未来盈利 `NOT_ASSESSED`，不作为生产配置。
