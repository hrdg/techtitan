"""Audit the W16-A10/SW1 DAR composite as a TECHERGV risk-control layer."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
TECH_ROOT = HERE.parents[2]
ABS_ROOT = Path("/Users/hsh/Documents/Quant/大类择时")

PARENT = TECH_ROOT / "research/runs/effective_rank_global_vix_20261123"
DAILY_PATH = PARENT / "outputs/tech_daily_returns.csv"
VIX_PATH = Path(
    "/Users/hsh/.codex/worktrees/theme-rotation-publish/风格轮动/"
    "tech-rotation/w13612-global-vix-20261116/data/vix_state.csv"
)
BOND_PATH = Path(
    "/Users/hsh/Documents/Quant/因子择时/HA_market_attention_etf_momentum/"
    "research/runs/ha_77to30_20261116/"
    "adjusted_close_snapshot_20261116.parquet"
)
POSITION_PATH = (
    ABS_ROOT
    / "research/runs/sw_absorb_style_n_only_long_sw2_20261112/"
    "results/positions.csv"
)
SELECTION_PATH = (
    TECH_ROOT
    / "research/runs/v2_w13612_selectors_20261117/"
    "artifacts/monthly_selections.csv"
)

ABSORB = ABS_ROOT / "research/runs/sw_absorb_20261107"
W16_RUN = ABS_ROOT / "research/runs/sw_absorb_w16a_style_dar_20261112"
EARLY_RUN = ABS_ROOT / "research/runs/sw_absorb_w16a10_index_early_20261112"

START = pd.Timestamp("2019-08-01")
END = pd.Timestamp("2026-11-16")
COST = 0.0005
COST_STRESS = 0.001
BLOCK = 63
DRAWS = 5000
SEEDS = (20261207, 20261208)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def performance(values: pd.Series) -> dict:
    clean = values.dropna().astype(float)
    nav = (1.0 + clean).cumprod()
    years = len(clean) / 250.0
    cagr = float(nav.iloc[-1] ** (1.0 / years) - 1.0)
    vol = float(clean.std(ddof=1) * np.sqrt(250.0))
    downside = float(
        np.sqrt(np.mean(np.minimum(clean.to_numpy(float), 0.0) ** 2))
        * np.sqrt(250.0)
    )
    mdd = float((nav / nav.cummax() - 1.0).min())
    return {
        "start": str(clean.index.min().date()),
        "end": str(clean.index.max().date()),
        "cagr": cagr,
        "vol": vol,
        "sharpe": cagr / vol if vol > 0 else np.nan,
        "sortino": cagr / downside if downside > 0 else np.nan,
        "mdd": mdd,
        "calmar": cagr / abs(mdd) if mdd < 0 else np.nan,
        "total_return": float(nav.iloc[-1] - 1.0),
        "n_days": int(len(clean)),
    }


def drawdown_episode(values: pd.Series) -> dict:
    clean = values.dropna()
    nav = (1.0 + clean).cumprod()
    drawdown = nav / nav.cummax() - 1.0
    trough = drawdown.idxmin()
    peak = nav.loc[:trough].idxmax()
    recovered = nav.loc[trough:][nav.loc[trough:] >= nav.at[peak]]
    return {
        "peak": str(peak.date()),
        "trough": str(trough.date()),
        "recovery": str(recovered.index[0].date()) if len(recovered) else "",
        "max_drawdown": float(drawdown.min()),
    }


def paired_bootstrap(candidate: pd.Series, control: pd.Series, seed: int) -> dict:
    frame = pd.concat(
        [candidate.rename("candidate"), control.rename("control")], axis=1
    ).dropna()
    values = frame.to_numpy(float)
    n = len(frame)
    rng = np.random.default_rng(seed)
    starts = rng.integers(0, n, size=(DRAWS, int(np.ceil(n / BLOCK))))
    offsets = np.arange(BLOCK)
    idx = (starts[:, :, None] + offsets[None, None, :]) % n
    idx = idx.reshape(DRAWS, -1)[:, :n]
    sampled = values[idx]

    def metrics(draws: np.ndarray) -> dict[str, np.ndarray]:
        nav = np.cumprod(1.0 + draws, axis=1)
        years = draws.shape[1] / 250.0
        cagr = nav[:, -1] ** (1.0 / years) - 1.0
        vol = draws.std(axis=1, ddof=1) * np.sqrt(250.0)
        mdd = (nav / np.maximum.accumulate(nav, axis=1) - 1.0).min(axis=1)
        return {
            "cagr": cagr,
            "vol": vol,
            "sharpe": np.divide(
                cagr, vol, out=np.full_like(cagr, np.nan), where=vol > 0
            ),
            "mdd": mdd,
            "calmar": np.divide(
                cagr,
                np.abs(mdd),
                out=np.full_like(cagr, np.nan),
                where=mdd < 0,
            ),
        }

    cand = metrics(sampled[:, :, 0])
    ctrl = metrics(sampled[:, :, 1])
    result = {
        "seed": seed,
        "paths": DRAWS,
        "days": n,
        "candidate_metrics": performance(candidate),
        "control_metrics": performance(control),
    }
    for key in ("cagr", "vol", "sharpe", "mdd", "calmar"):
        delta = cand[key] - ctrl[key]
        result[f"{key}_point_delta"] = float(
            result["candidate_metrics"][key] - result["control_metrics"][key]
        )
        result[f"{key}_ci025"] = float(np.nanquantile(delta, 0.025))
        result[f"{key}_ci975"] = float(np.nanquantile(delta, 0.975))
        result[f"{key}_p_two_sided"] = float(
            min(1.0, 2.0 * min(np.mean(delta <= 0.0), np.mean(delta >= 0.0)))
        )
    return result


def bh_adjust(frame: pd.DataFrame, p_col: str, q_col: str) -> None:
    p = frame[p_col].to_numpy(float)
    order = np.argsort(p)
    q = np.empty(len(p), dtype=float)
    running = 1.0
    for rank in range(len(p) - 1, -1, -1):
        row = order[rank]
        running = min(running, p[row] * len(p) / (rank + 1))
        q[row] = running
    frame[q_col] = np.clip(q, 0.0, 1.0)


def apply_exposure(sleeve: pd.Series, bond: pd.Series, f: pd.Series, cost: float) -> pd.Series:
    frame = pd.concat(
        [sleeve.rename("sleeve"), bond.rename("bond"), f.rename("f")],
        axis=1,
        join="inner",
    ).dropna()
    f = frame["f"].clip(0.0, 1.0)
    turnover = f.diff().abs().fillna(0.0)
    return (
        f * frame["sleeve"]
        + (1.0 - f) * frame["bond"]
        - cost * turnover
    ).rename("net")


def json_safe(value):
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_safe(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, (pd.Timestamp, pd.Period)):
        return str(value)
    return value


def main() -> None:
    out = HERE / "outputs"
    logs = HERE / "logs"
    out.mkdir(parents=True, exist_ok=True)
    logs.mkdir(parents=True, exist_ok=True)

    daily = pd.read_csv(DAILY_PATH, parse_dates=["date"]).set_index("date").loc[START:END]
    sleeve = daily["ER_BASE"].astype(float).rename("sleeve")
    baseline = daily["ER_GLOBAL_VIX"].astype(float).rename("baseline")

    vix = (
        pd.read_csv(VIX_PATH, parse_dates=["date"])
        .set_index("date")["vix_multiplier"]
        .astype(float)
        .reindex(daily.index)
        .ffill()
        .clip(0.0, 1.0)
    )
    if vix.isna().any():
        raise RuntimeError("VIX multiplier missing on the TECHERGV axis")

    prices = pd.read_parquet(BOND_PATH).sort_index()
    bond10 = prices["511260.XSHG"].pct_change(fill_method=None)
    bond30 = prices["511090.XSHG"].pct_change(fill_method=None)
    first30 = bond30.first_valid_index()
    bond = bond10.copy()
    bond.loc[first30:] = bond30.loc[first30:]
    bond = bond.reindex(daily.index).fillna(0.0).astype(float)

    reconstructed = apply_exposure(sleeve, bond, vix, COST)
    reconstruction_diff = float((reconstructed - baseline).abs().max())
    if reconstruction_diff > 1e-10:
        raise RuntimeError(
            f"TECHERGV baseline reconstruction failed: max diff {reconstruction_diff}"
        )

    positions = pd.read_csv(POSITION_PATH, index_col=0, parse_dates=[0]).sort_index()
    combined_lag = positions["W16_A10__SW1"].sort_index().shift(1).reindex(
        daily.index
    ).ffill()
    industry_lag = positions["SW1_INDUSTRY_ONLY"].sort_index().shift(1).reindex(
        daily.index
    ).ffill()

    # Recreate the style-only position with the frozen W16-A10 early proxy panel.
    sys.path[:0] = [str(ABSORB), str(W16_RUN), str(EARLY_RUN)]
    import aligned_report as A  # noqa: E402
    import run_absorb as R  # noqa: E402
    import run as W16  # noqa: E402

    early = load_module("tech_dar_early", EARLY_RUN / "run.py")
    benchmark = R.load_bench()
    _, early_levels = early.load_levels()
    w16_returns, _ = early.prepare_returns(early_levels, benchmark)
    style_data = W16.signal_from_panel(w16_returns[early.INDEX_MEMBERS], R.K_STYLE)
    style_position = R.locked_timing(style_data["sig"])
    style_lag = style_position.sort_index().shift(1).reindex(daily.index).ffill()
    if combined_lag.isna().any() or industry_lag.isna().any() or style_lag.isna().any():
        raise RuntimeError("DAR position missing after the one-session execution lag")

    risk_only = combined_lag.where(combined_lag.gt(0.0), 0.5)
    f_dar = np.minimum(vix, combined_lag)
    f_risk_only = np.minimum(vix, risk_only)
    f_replace = combined_lag
    f_industry = np.minimum(vix, industry_lag)
    f_style = np.minimum(vix, style_lag)

    exposures = {
        "DAR_COMBINED_CAP": f_dar,
        "DAR_RISK_ONLY_CAP": f_risk_only,
        "DAR_COMBINED_REPLACE_VIX": f_replace,
        "DAR_INDUSTRY_CAP": f_industry,
        "DAR_STYLE_CAP": f_style,
    }
    returns = {"ER_GLOBAL_VIX": baseline}
    exposures_out = {"ER_GLOBAL_VIX": vix}
    for name, f in exposures.items():
        returns[name] = apply_exposure(sleeve, bond, f.reindex(daily.index), COST)
        exposures_out[name] = f.reindex(daily.index)
    returns["DAR_COMBINED_CAP_10BP"] = apply_exposure(
        sleeve, bond, f_dar.reindex(daily.index), COST_STRESS
    )
    exposures_out["DAR_COMBINED_CAP_10BP"] = f_dar.reindex(daily.index)

    avg_f = float(f_dar.mean())
    returns["DAR_COMBINED_SAME_AVG"] = apply_exposure(
        sleeve, bond, pd.Series(avg_f, index=daily.index), 0.0
    )
    exposures_out["DAR_COMBINED_SAME_AVG"] = pd.Series(avg_f, index=daily.index)

    windows = {
        "FULL": (START, END),
        "2019_2021": (START, pd.Timestamp("2021-12-31")),
        "2022_2024": (pd.Timestamp("2022-01-01"), pd.Timestamp("2024-12-31")),
        "2025_2026": (pd.Timestamp("2025-01-01"), END),
        "2026": (pd.Timestamp("2026-01-01"), END),
    }
    metric_rows = []
    for name, series in returns.items():
        for window, (start, end) in windows.items():
            metric_rows.append(
                {"strategy": name, "window": window, **performance(series.loc[start:end])}
            )
    metrics = pd.DataFrame(metric_rows)
    metrics.to_csv(out / "metrics.csv", index=False, encoding="utf-8-sig")

    returns_frame = pd.DataFrame(returns)
    returns_frame.to_csv(out / "daily_returns.csv", encoding="utf-8-sig")
    exposures_frame = pd.DataFrame(exposures_out)
    exposures_frame.to_csv(out / "exposure_multipliers.csv", encoding="utf-8-sig")

    annual = returns_frame.groupby(returns_frame.index.year).apply(
        lambda block: (1.0 + block).prod() - 1.0
    )
    annual.to_csv(out / "yearly_returns.csv", encoding="utf-8-sig")
    drawdowns = pd.DataFrame(
        [{"strategy": name, **drawdown_episode(series)} for name, series in returns.items()]
    )
    drawdowns.to_csv(out / "drawdown_episodes.csv", index=False, encoding="utf-8-sig")

    comparison_names = [
        "DAR_COMBINED_CAP",
        "DAR_RISK_ONLY_CAP",
        "DAR_COMBINED_REPLACE_VIX",
        "DAR_INDUSTRY_CAP",
        "DAR_STYLE_CAP",
    ]
    boot_rows = []
    for name in comparison_names:
        for seed in SEEDS:
            boot_rows.append(
                {
                    "candidate": name,
                    "control": "ER_GLOBAL_VIX",
                    **paired_bootstrap(returns[name], returns["ER_GLOBAL_VIX"], seed),
                }
            )
    for seed in SEEDS:
        boot_rows.append(
            {
                "candidate": "DAR_COMBINED_CAP",
                "control": "DAR_COMBINED_SAME_AVG",
                **paired_bootstrap(
                    returns["DAR_COMBINED_CAP"],
                    returns["DAR_COMBINED_SAME_AVG"],
                    seed,
                ),
            }
        )
    bootstrap = pd.DataFrame(boot_rows)
    first_seed = bootstrap["seed"].eq(SEEDS[0])
    temp = bootstrap.loc[
        first_seed & bootstrap["control"].eq("ER_GLOBAL_VIX")
    ].copy()
    bh_adjust(temp, "sharpe_p_two_sided", "sharpe_q_bh")
    bh_adjust(temp, "cagr_p_two_sided", "cagr_q_bh")
    bootstrap["sharpe_q_bh"] = np.nan
    bootstrap["cagr_q_bh"] = np.nan
    bootstrap.loc[
        first_seed & bootstrap["control"].eq("ER_GLOBAL_VIX"), "sharpe_q_bh"
    ] = temp["sharpe_q_bh"].to_numpy()
    bootstrap.loc[
        first_seed & bootstrap["control"].eq("ER_GLOBAL_VIX"), "cagr_q_bh"
    ] = temp["cagr_q_bh"].to_numpy()
    bootstrap.to_csv(out / "bootstrap.csv", index=False, encoding="utf-8-sig")

    segment_boot_rows = []
    for window in ("2019_2021", "2022_2024", "2025_2026", "2026"):
        start, end = windows[window]
        for control in ("ER_GLOBAL_VIX", "DAR_COMBINED_SAME_AVG"):
            segment_boot_rows.append(
                {
                    "window": window,
                    "candidate": "DAR_COMBINED_CAP",
                    "control": control,
                    **paired_bootstrap(
                        returns["DAR_COMBINED_CAP"].loc[start:end],
                        returns[control].loc[start:end],
                        SEEDS[0],
                    ),
                }
            )
    segment_bootstrap = pd.DataFrame(segment_boot_rows)
    segment_bootstrap.to_csv(
        out / "segment_bootstrap.csv", index=False, encoding="utf-8-sig"
    )

    # Robustness check with the actual W16-A10 ETF overlay where available.
    actual_close = pd.concat(
        [W16.load_w16_prices(), W16.load_extra_indices()],
        axis=1,
        sort=True,
    ).reindex(columns=W16.W16_A10).dropna(how="any")
    actual_style = W16.signal_from_panel(
        actual_close.pct_change(fill_method=None).dropna(how="any"), R.K_STYLE
    )
    actual_industry = A.build_signal(A.industry_panel(), R.K_INDUSTRY)
    actual_signal = R.combine_signal(
        actual_industry["sig"].reindex(actual_style.index).ffill(),
        actual_style["sig"],
    )
    actual_position = (
        R.locked_timing(actual_signal)
        .sort_index()
        .shift(1)
        .reindex(daily.index)
        .ffill()
    )
    actual_start = max(
        START,
        actual_style[["dar_long", "dar_short"]].dropna().index.min(),
        actual_industry[["dar_long", "dar_short"]].dropna().index.min(),
    )
    actual_end = min(
        END,
        actual_close.index.max(),
        actual_position.dropna().index.max(),
    )
    actual_days = daily.loc[actual_start:actual_end].index
    actual_f = np.minimum(vix.reindex(actual_days), actual_position.reindex(actual_days))
    actual_candidate = apply_exposure(
        sleeve.reindex(actual_days),
        bond.reindex(actual_days),
        actual_f,
        COST,
    )
    actual_candidate_10bp = apply_exposure(
        sleeve.reindex(actual_days),
        bond.reindex(actual_days),
        actual_f,
        COST_STRESS,
    )
    actual_control = baseline.reindex(actual_days)
    actual_metrics = pd.DataFrame(
        [
            {"strategy": name, **performance(values)}
            for name, values in {
                "ER_GLOBAL_VIX": actual_control,
                "DAR_COMBINED_CAP": actual_candidate,
                "DAR_COMBINED_CAP_10BP": actual_candidate_10bp,
            }.items()
        ]
    )
    actual_metrics.to_csv(
        out / "actual_etf_metrics.csv", index=False, encoding="utf-8-sig"
    )
    actual_boot = []
    for seed in SEEDS:
        actual_boot.append(
            {
                "candidate": "DAR_COMBINED_CAP",
                "control": "ER_GLOBAL_VIX",
                **paired_bootstrap(actual_candidate, actual_control, seed),
            }
        )
    pd.DataFrame(actual_boot).to_csv(
        out / "actual_etf_bootstrap.csv", index=False, encoding="utf-8-sig"
    )

    state = pd.DataFrame(
        {
            "er_base": sleeve,
            "baseline": baseline,
            "vix_multiplier": vix,
            "dar_combined_lag": combined_lag,
            "dar_industry_lag": industry_lag,
            "dar_style_lag": style_lag,
            "f_primary": f_dar,
        }
    )
    state["vix_alert"] = state["vix_multiplier"].lt(1.0)
    state["dar_half"] = state["dar_combined_lag"].eq(0.5)
    state["dar_off"] = state["dar_combined_lag"].eq(0.0)
    state["added_derisk"] = state["f_primary"].lt(state["vix_multiplier"])
    if SELECTION_PATH.exists():
        selections = pd.read_csv(SELECTION_PATH, parse_dates=["decision_date"])
        selections = selections[
            selections["selector"].eq("EFFECTIVE_RANK_HIGH_W")
        ]
        month_branch = selections.set_index("month")["selected"]
        state["branch"] = (
            state.index.to_period("M").astype(str).to_series(index=state.index)
            .map(month_branch)
            .fillna("W")
        )
    else:
        state["branch"] = "UNKNOWN"
    state["candidate_delta_vs_baseline"] = (
        returns["DAR_COMBINED_CAP"] - returns["ER_GLOBAL_VIX"]
    )
    state.to_csv(out / "daily_state.csv", encoding="utf-8-sig")

    attribution_rows = []
    for key, mask in {
        "ALL": pd.Series(True, index=state.index),
        "VIX_ALERT": state["vix_alert"],
        "DAR_FULL": state["dar_combined_lag"].eq(1.0),
        "DAR_HALF": state["dar_half"],
        "DAR_OFF": state["dar_off"],
        "ADDED_DERISK": state["added_derisk"],
        "ADDED_DERISK_VS_VIX_ALERT": state["added_derisk"] & state["vix_alert"],
        "ADDED_DERISK_VS_VIX_NORMAL": state["added_derisk"] & ~state["vix_alert"],
    }.items():
        subset = state.loc[mask]
        attribution_rows.append(
            {
                "condition": key,
                "days": len(subset),
                "share": float(mask.mean()),
                "er_base_mean": float(subset["er_base"].mean()),
                "baseline_mean": float(subset["baseline"].mean()),
                "candidate_mean": float(
                    returns["DAR_COMBINED_CAP"].loc[subset.index].mean()
                ),
                "candidate_delta_vs_baseline": float(
                    subset["candidate_delta_vs_baseline"].mean()
                ),
            }
        )
    attribution = pd.DataFrame(attribution_rows)
    attribution.to_csv(out / "attribution.csv", index=False, encoding="utf-8-sig")

    branch_rows = []
    for branch in sorted(state["branch"].unique()):
        for added in (True, False):
            subset = state.loc[state["branch"].eq(branch) & state["added_derisk"].eq(added)]
            if len(subset) == 0:
                continue
            branch_rows.append(
                {
                    "branch": branch,
                    "added_derisk": added,
                    "days": len(subset),
                    "er_base_mean": float(subset["er_base"].mean()),
                    "baseline_mean": float(subset["baseline"].mean()),
                    "candidate_mean": float(
                        returns["DAR_COMBINED_CAP"].loc[subset.index].mean()
                    ),
                    "candidate_delta_vs_baseline": float(
                        subset["candidate_delta_vs_baseline"].mean()
                    ),
                }
            )
    branch_attr = pd.DataFrame(branch_rows)
    branch_attr.to_csv(out / "branch_attribution.csv", index=False, encoding="utf-8-sig")

    full = metrics[metrics["window"].eq("FULL")].set_index("strategy")
    first_boot = bootstrap[bootstrap["seed"].eq(SEEDS[0])]
    primary_boot = first_boot[
        first_boot["candidate"].eq("DAR_COMBINED_CAP")
        & first_boot["control"].eq("ER_GLOBAL_VIX")
    ].iloc[0]
    same_avg_boot = first_boot[
        first_boot["candidate"].eq("DAR_COMBINED_CAP")
        & first_boot["control"].eq("DAR_COMBINED_SAME_AVG")
    ].iloc[0]
    checks = {
        "sharpe_at_least_plus_0_05": bool(
            full.at["DAR_COMBINED_CAP", "sharpe"]
            >= full.at["ER_GLOBAL_VIX", "sharpe"] + 0.05
        ),
        "cagr_within_minus_2pp": bool(
            full.at["DAR_COMBINED_CAP", "cagr"]
            >= full.at["ER_GLOBAL_VIX", "cagr"] - 0.02
        ),
        "mdd_not_worse": bool(
            full.at["DAR_COMBINED_CAP", "mdd"]
            >= full.at["ER_GLOBAL_VIX", "mdd"] - 1e-12
        ),
        "calmar_at_least_plus_0_05": bool(
            full.at["DAR_COMBINED_CAP", "calmar"]
            >= full.at["ER_GLOBAL_VIX", "calmar"] + 0.05
        ),
        "sharpe_bootstrap_lower_bound_positive": bool(
            primary_boot["sharpe_ci025"] > 0.0
        ),
        "beats_same_average_exposure": bool(
            full.at["DAR_COMBINED_CAP", "sharpe"]
            > full.at["DAR_COMBINED_SAME_AVG", "sharpe"]
            or full.at["DAR_COMBINED_CAP", "mdd"]
            > full.at["DAR_COMBINED_SAME_AVG", "mdd"]
        ),
    }
    all_pass = all(checks.values())
    point_improves = bool(
        full.at["DAR_COMBINED_CAP", "sharpe"]
        >= full.at["ER_GLOBAL_VIX", "sharpe"] + 0.05
        and full.at["DAR_COMBINED_CAP", "cagr"]
        >= full.at["ER_GLOBAL_VIX", "cagr"] - 0.02
        and full.at["DAR_COMBINED_CAP", "mdd"]
        >= full.at["ER_GLOBAL_VIX", "mdd"] - 1e-12
        and checks["beats_same_average_exposure"]
    )
    summary = {
        "experiment_id": "TECHERGV_DAR_RISK_LAYER_20261207",
        "classification": "RETROSPECTIVE_INCREMENTAL_AUDIT_NOT_OOS",
        "sample": {
            "start": str(daily.index.min().date()),
            "end": str(daily.index.max().date()),
            "days": len(daily),
        },
        "baseline": "ER_GLOBAL_VIX",
        "primary_candidate": "DAR_COMBINED_CAP",
        "signal_mapping": "f=min(current VIX multiplier, lagged W16-A10/SW1 DAR position)",
        "reconstruction_max_abs_diff": reconstruction_diff,
        "primary_average_exposure": float(f_dar.mean()),
        "primary_exposure_changes": int(f_dar.diff().abs().gt(1e-12).sum()),
        "primary_turnover": float(f_dar.diff().abs().fillna(0.0).sum()),
        "primary_added_derisk_days": int(state["added_derisk"].sum()),
        "primary_overlap_with_vix_alert_days": int(
            (state["added_derisk"] & state["vix_alert"]).sum()
        ),
        "metrics_full": full.to_dict(orient="index"),
        "primary_bootstrap": json_safe(primary_boot.to_dict()),
        "same_average_exposure_bootstrap": json_safe(same_avg_boot.to_dict()),
        "checks": checks,
        "decision": (
            "PROMISING_NOT_CONFIRMED"
            if all_pass
            else (
                "POINT_ESTIMATE_IMPROVEMENT_STATISTICALLY_INCONCLUSIVE"
                if point_improves
                else "NO_INCREMENT"
            )
        ),
        "actual_etf_robustness": {
            "sample": {
                "start": str(actual_days.min().date()),
                "end": str(actual_days.max().date()),
                "days": len(actual_days),
            },
            "metrics": actual_metrics.to_dict(orient="records"),
            "bootstrap": json_safe(pd.DataFrame(actual_boot).to_dict(orient="records")),
        },
        "production_change": False,
        "future_profitability": "NOT_ASSESSED",
        "inputs": {
            "tech_daily_returns": {"path": str(DAILY_PATH), "sha256": sha256(DAILY_PATH)},
            "vix_state": {"path": str(VIX_PATH), "sha256": sha256(VIX_PATH)},
            "dar_positions": {"path": str(POSITION_PATH), "sha256": sha256(POSITION_PATH)},
            "bond_snapshot": {"path": str(BOND_PATH), "sha256": sha256(BOND_PATH)},
        },
        "limitations": [
            "W16-A10 uses index proxies before the actual ETF common history.",
            "TECHERGV is a sleeve-level replay rather than order-by-order replay.",
            "The full sample is retrospective and was not held out.",
            "The broad DAR signal is not technology-specific.",
            "Future profitability is not assessed.",
        ],
    }
    (out / "summary.json").write_text(
        json.dumps(json_safe(summary), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(metrics[metrics["window"].eq("FULL")].to_string(index=False))
    print("\nBootstrap (seed 1)")
    print(
        bootstrap[bootstrap["seed"].eq(SEEDS[0])][
            [
                "candidate",
                "control",
                "cagr_point_delta",
                "cagr_ci025",
                "cagr_ci975",
                "sharpe_point_delta",
                "sharpe_ci025",
                "sharpe_ci975",
                "sharpe_p_two_sided",
                "sharpe_q_bh",
            ]
        ].to_string(index=False)
    )
    print("\nChecks")
    print(json.dumps(checks, ensure_ascii=False, indent=2))
if __name__ == "__main__":
    main()
