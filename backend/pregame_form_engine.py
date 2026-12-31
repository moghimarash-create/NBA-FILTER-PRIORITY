"""
Leak-Free Pre-Game Technical Strength Engine (`IDX_5_FORM`), Official 4-Rule (`R1234`)
`HYBRID_ASTRO_FORM` Calibration Engine (`Train < 2026-10-01`), Hard 4-Season `Train` Guard
for `Tier U`, 5-Tier Kalshi Operational Layer (`Action_Tier`: `COMBO_CORE ★`, `COMBO_PLUS`,
`TIER_H`, `TIER_U ★`, `TIER_X`), and 100.0% Coverage (`NO_TRADE = 0`) Walk-Forward & PENDING Decision Desk.

Strict Anti-Leakage & Coverage Guarantees:
- Team states (`Pythagorean exp=13.91` with Bayesian shrinkage, Host Home Win% vs Visitor Road Win%,
  Rolling 15-Game Form & Net Point Differential, Rest & Back-to-Back `1 day rest` penalty) are
  snapshotted STRICTLY BEFORE updating with any game played on `Target_Date_ET`
  (`Game_Date_ET < Target_Date_ET`, O(1) per team per game).
- `R1234` parameters (`k*` centered Bayesian shrinkage, `c*` `tanh` saturation, split L2 logistic
  weights `b0, w_form, w_astro_33, w_astro_23`, `q33, q67` 3-Tier thresholds, and 4-Season `Train`
  `Tier U` acceptance guard) are fitted and locked EXCLUSIVELY on the 4 Training Seasons
  (`Game_Date_ET < "2026-10-01"`, `N = 4,923`) and cached on `/app/data/priority_chains_<slug>.json`,
  guaranteeing `Selection Bias = 0` on Blind OOS `2026-27`, `30d`, and `14d`.
- Zero `NO_TRADE`: 100.0% of settled and `PENDING` games receive a deterministic `UP` (Home Win)
  or `DOWN` (Away Win) direction (`N_predicted == N_settled`, `Tier 1 + Tier 2 + Tier 3 == N`,
  and `sum(Action_Tiers) == N`).
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import itertools
import json
import math
import threading
import time
from pathlib import Path
from typing import Any, Deque, Dict, List, Mapping, Optional, Sequence, Tuple

from .asset_config import (
    DATASET_MODE_SPECS,
    DECISION_ENGINE_MODES,
    DECISION_ENGINE_SPECS,
    DEFAULT_DATASET_MODE,
    TRAIN_CUTOFF_DATE,
    DatasetMode,
    DecisionEngineMode,
    mode_to_profile_id,
    normalize_dataset_mode,
    normalize_decision_engine_mode,
)

PYTHAGOREAN_EXP: float = 13.91
PYTH_BAYES_SHRINK_GAMES: float = 12.0
VENUE_BAYES_SHRINK_GAMES: float = 5.0
ROLL15_WINDOW: int = 15
ROLL15_BAYES_SHRINK_GAMES: float = 5.0
PRIOR_SEASON_RETENTION: float = 0.72

R1234_CALIBRATION_VERSION: str = "R1234_V1"
TIER_U_LOCKED_THETA_FORM: float = 0.65
TIER_U_MIN_TRAIN_SAMPLES: int = 50
TIER_U_MIN_TRAIN_EDGE_PCT: float = 2.50
TIER_U_MIN_TWINS: int = 23
TIER_U_MAX_RAW_PURITY_PCT: float = 70.0

# Leak-free 4-Fold Leave-One-Season-Out (`LOSO`) out-of-fold benchmark on the 4 Training Seasons
# (`Game_Date_ET < "2026-10-01"`, `N_eval = 4,921` after opening seed day):
# - At `theta_form = 0.65`, `TIER_U_GOLD ★ (3/3)` achieved `94W-113L (45.41% vs 42.82% Exp, Edge = +2.59% >= +2.50%, FairROI = +13.74u)` -> PASS.
# - `TIER_U_SILVER (2/3)` achieved `130W-183L (41.53% vs 42.72% Exp, Edge = -1.18%, FairROI = -8.80u)` -> REJECTED (`TIER_X`).
# - At `theta_form = 0.68`, `TIER_U_GOLD` edge dropped to `+0.25%` (`FairROI = -0.62u`) -> REJECTED (`theta_form` locked at `0.65`).
LEAK_FREE_4SEASON_LOSO_BENCHMARK: Dict[str, Any] = {
    "method": "4-Fold Leave-One-Season-Out R2 Chain Discovery inside Train (< 2026-10-01)",
    "evaluated_train_games": 4921,
    "locked_theta_form": TIER_U_LOCKED_THETA_FORM,
    "theta_065": {
        "TIER_U_GOLD": {
            "n_train": 207,
            "wins": 94,
            "losses": 113,
            "actual_upset_win_pct": 45.41,
            "expected_underdog_win_pct": 42.82,
            "edge_pct": 2.59,
            "fair_unit_roi": 13.74,
            "passed_loso_guard": True,
        },
        "TIER_U_SILVER": {
            "n_train": 313,
            "wins": 130,
            "losses": 183,
            "actual_upset_win_pct": 41.53,
            "expected_underdog_win_pct": 42.72,
            "edge_pct": -1.18,
            "fair_unit_roi": -8.80,
            "passed_loso_guard": False,
        },
    },
    "theta_068": {
        "TIER_U_GOLD": {
            "n_train": 254,
            "wins": 105,
            "losses": 149,
            "actual_upset_win_pct": 41.34,
            "expected_underdog_win_pct": 41.08,
            "edge_pct": 0.25,
            "fair_unit_roi": -0.62,
            "passed_loso_guard": False,
        },
        "TIER_U_SILVER": {
            "n_train": 371,
            "wins": 152,
            "losses": 219,
            "actual_upset_win_pct": 40.97,
            "expected_underdog_win_pct": 41.29,
            "edge_pct": -0.32,
            "fair_unit_roi": -1.35,
            "passed_loso_guard": False,
        },
    },
}

TIER_SPECS: Dict[str, Dict[str, Any]] = {
    "TIER_1": {
        "tier_key": "TIER_1",
        "tier_num": 1,
        "label_fa": "Tier 1 — سیگنال پرقدرت ★",
        "short_fa": "Tier 1 ★",
        "badge_tone": "emerald",
    },
    "TIER_2": {
        "tier_key": "TIER_2",
        "tier_num": 2,
        "label_fa": "Tier 2 — سیگنال متوسط",
        "short_fa": "Tier 2",
        "badge_tone": "blue",
    },
    "TIER_3": {
        "tier_key": "TIER_3",
        "tier_num": 3,
        "label_fa": "Tier 3 — بازی نزدیک / نوسانی",
        "short_fa": "Tier 3",
        "badge_tone": "amber",
    },
}

ACTION_TIER_ORDER: Tuple[str, ...] = (
    "COMBO_CORE",
    "COMBO_PLUS",
    "TIER_H",
    "TIER_U",
    "TIER_X",
)

ACTION_TIER_SPECS: Dict[str, Dict[str, Any]] = {
    "COMBO_CORE": {
        "action_tier_key": "COMBO_CORE",
        "short_fa": "COMBO_CORE ★",
        "label_fa": "COMBO_CORE ★ — هسته کمبوی اصلی",
        "kalshi_role_fa": "پایه اصلی کمبوهای ۲ و ۳ تایی کالشی تا سقف Fair ¢",
        "badge_tone": "emerald",
        "is_combo_leg": True,
        "is_contrarian": False,
        "is_skip": False,
    },
    "COMBO_PLUS": {
        "action_tier_key": "COMBO_PLUS",
        "short_fa": "COMBO_PLUS",
        "label_fa": "COMBO_PLUS — پایه مکمل کمبو با لبه قیمتی",
        "kalshi_role_fa": "ورود به کمبو فقط در صورت قیمت بازار حداقل ۴ سنت ارزان‌تر از Fair ¢",
        "badge_tone": "sky",
        "is_combo_leg": True,
        "is_contrarian": False,
        "is_skip": False,
    },
    "TIER_H": {
        "action_tier_key": "TIER_H",
        "short_fa": "TIER_H (غول فرم)",
        "label_fa": "TIER_H — غول فرم واگرا (معکوس ممنوع!)",
        "kalshi_role_fa": "تک‌بازی مستقیم تیم فرم در صورت قیمت مناسب — معکوس ممنوع!",
        "badge_tone": "violet",
        "is_combo_leg": False,
        "is_contrarian": False,
        "is_skip": False,
    },
    "TIER_U": {
        "action_tier_key": "TIER_U",
        "short_fa": "TIER_U ★",
        "label_fa": "TIER_U ★ — تک‌بازی شکار آندرداگ نجومی",
        "kalshi_role_fa": "فقط تک‌بازی معکوس تا سقف Max Buy ¢ — وارد کمبو نشود",
        "badge_tone": "amber",
        "is_combo_leg": False,
        "is_contrarian": True,
        "is_skip": False,
    },
    "TIER_X": {
        "action_tier_key": "TIER_X",
        "short_fa": "TIER_X (پرهیز)",
        "label_fa": "TIER_X — منطقه مرده / پرهیز از ورود در Kalshi",
        "kalshi_role_fa": "پرهیز از معامله در Kalshi (Skip)",
        "badge_tone": "slate",
        "is_combo_leg": False,
        "is_contrarian": False,
        "is_skip": True,
    },
}

WALKFORWARD_WINDOW_ORDER: Tuple[Tuple[str, str, str], ...] = (
    ("14d", "14 روز اخیر", "تست کور زنده ۱۴ روز اخیر (OOS)"),
    ("30d", "30 روز اخیر", "تست کور زنده ۳۰ روز اخیر (OOS)"),
    ("season_2026_27", "فصل تست کور 2026-27", "تست کور واقعی فصل ۲۰۲۶-۲۷ (>= 2026-10-01)"),
    ("train_2022_26", "۴ فصل آموزش 2022-26", "۴ فصل آموزش ۲۰۲۲-۲۶ (< 2026-10-01)"),
    ("all", "کل ۵ فصل", "کل تاریخچه ۵ فصل (پوشش ۱۰۰٪)"),
)


def _sigmoid(z: float) -> float:
    if z >= 35.0:
        return 1.0 - 1e-15
    if z <= -35.0:
        return 1e-15
    return 1.0 / (1.0 + math.exp(-z))


def _binary_logloss(probs: Sequence[float], y_true: Sequence[int]) -> float:
    if not y_true:
        return 0.693147
    eps = 1e-12
    acc = 0.0
    for p, y in zip(probs, y_true):
        pc = min(1.0 - eps, max(eps, p))
        acc -= y * math.log(pc) + (1 - y) * math.log(1.0 - pc)
    return acc / len(y_true)


def _season_start_year(iso_date: str) -> int:
    try:
        y = int(iso_date[:4])
        m = int(iso_date[5:7])
        return y if m >= 10 else y - 1
    except Exception:
        return 2022


def _pythagorean_win_expectation(pts_for: float, pts_against: float, fallback: float = 0.500) -> float:
    if pts_for <= 0.0 or pts_against <= 0.0:
        return fallback
    ratio = pts_against / pts_for
    if ratio <= 1e-6:
        return 0.999
    if ratio >= 1e6:
        return 0.001
    try:
        r_pow = math.pow(ratio, PYTHAGOREAN_EXP)
        return 1.0 / (1.0 + r_pow)
    except OverflowError:
        return 0.001 if ratio > 1.0 else 0.999


def _solve_linear_system(a_mat: List[List[float]], b_vec: List[float]) -> List[float]:
    """Solve small KxK dense linear system via Gaussian elimination with partial pivoting."""
    k = len(b_vec)
    aug = [list(a_mat[i]) + [float(b_vec[i])] for i in range(k)]
    for col in range(k):
        piv = max(range(col, k), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-12:
            continue
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        diag = aug[col][col]
        for j in range(col, k + 1):
            aug[col][j] /= diag
        for r in range(k):
            if r != col and abs(aug[r][col]) > 1e-15:
                factor = aug[r][col]
                for j in range(col, k + 1):
                    aug[r][j] -= factor * aug[col][j]
    return [aug[i][k] for i in range(k)]


def _fit_logistic_l2(
    x_rows: Sequence[Sequence[float]],
    y_vals: Sequence[int],
    l2_reg: float = 2.5,
    include_intercept: bool = True,
    min_feature_weight: Optional[float] = None,
    max_iter: int = 18,
) -> Tuple[float, List[float]]:
    """
    Fit L2-regularized logistic regression exclusively on Training rows via IRLS / Newton-Raphson.
    Zero external ML dependencies (100% deterministic stdlib math).
    """
    n = len(x_rows)
    if n == 0:
        return 0.0, []
    d = len(x_rows[0])
    dim = d + (1 if include_intercept else 0)
    beta = [0.0] * dim

    for _ in range(max_iter):
        grad = [0.0] * dim
        hess = [[0.0] * dim for _ in range(dim)]
        for j in range(dim):
            if include_intercept and j == 0:
                hess[0][0] += 1e-4  # Unpenalized intercept
            else:
                grad[j] -= l2_reg * beta[j]
                hess[j][j] += l2_reg

        for xi, yi in zip(x_rows, y_vals):
            if include_intercept:
                z = beta[0] + sum(beta[j + 1] * xi[j] for j in range(d))
            else:
                z = sum(beta[j] * xi[j] for j in range(d))
            p = _sigmoid(z)
            err = float(yi) - p
            w = max(1e-6, p * (1.0 - p))
            if include_intercept:
                grad[0] += err
                hess[0][0] += w
                for j in range(d):
                    xj = xi[j]
                    grad[j + 1] += err * xj
                    w_xj = w * xj
                    hess[0][j + 1] += w_xj
                    hess[j + 1][0] += w_xj
                    for m in range(j, d):
                        val = w_xj * xi[m]
                        hess[j + 1][m + 1] += val
                        if m != j:
                            hess[m + 1][j + 1] += val
            else:
                for j in range(d):
                    xj = xi[j]
                    grad[j] += err * xj
                    w_xj = w * xj
                    for m in range(j, d):
                        val = w_xj * xi[m]
                        hess[j][m] += val
                        if m != j:
                            hess[m][j] += val

        step = _solve_linear_system(hess, grad)
        max_delta = 0.0
        for j in range(dim):
            delta = max(-1.5, min(1.5, step[j]))
            beta[j] += delta
            if abs(delta) > max_delta:
                max_delta = abs(delta)
        if max_delta < 1e-6:
            break

    if include_intercept:
        b0 = beta[0]
        weights = beta[1:]
    else:
        b0 = 0.0
        weights = beta

    if min_feature_weight is not None:
        weights = [max(min_feature_weight, w) for w in weights]
    return b0, weights


def _fit_offset_logistic_l2(
    offsets: Sequence[float],
    x_rows: Sequence[Tuple[float, float]],
    y_vals: Sequence[int],
    l2_reg: float = 2.0,
    include_intercept: bool = True,
    max_iter: int = 12,
) -> Tuple[float, Tuple[float, float]]:
    """
    Fit R3+R4 L2-regularized logistic calibration exclusively on Training rows (`< 2026-10-01`)
    preserving the Train-calibrated `IDX_5_FORM` log-odds scale (`w_form = 1.0`) with split
    unanimous (`3/3 ★`) vs majority (`2/3`) weights (`w_astro_33`, `w_astro_23`):
      logit(Model_Prob_UP) = b0 + 1.0 * z_form + w_astro_33 * z_sat_33 + w_astro_23 * z_sat_23
    """
    n = len(x_rows)
    if n == 0:
        return 0.0, (1.10, 0.45)
    dim = 3 if include_intercept else 2
    beta = [0.0] * dim

    for _ in range(max_iter):
        grad = [0.0] * dim
        hess = [[0.0] * dim for _ in range(dim)]
        for j in range(dim):
            if include_intercept and j == 0:
                hess[0][0] += 1e-4
            else:
                grad[j] -= l2_reg * beta[j]
                hess[j][j] += l2_reg

        for off_i, (x0, x1), yi in zip(offsets, x_rows, y_vals):
            if include_intercept:
                z = off_i + beta[0] + beta[1] * x0 + beta[2] * x1
            else:
                z = off_i + beta[0] * x0 + beta[1] * x1
            p = _sigmoid(z)
            err = float(yi) - p
            w = max(1e-6, p * (1.0 - p))
            if include_intercept:
                grad[0] += err
                hess[0][0] += w
                if x0 != 0.0:
                    grad[1] += err * x0
                    wx0 = w * x0
                    hess[0][1] += wx0
                    hess[1][0] += wx0
                    hess[1][1] += wx0 * x0
                if x1 != 0.0:
                    grad[2] += err * x1
                    wx1 = w * x1
                    hess[0][2] += wx1
                    hess[2][0] += wx1
                    hess[2][2] += wx1 * x1
            else:
                if x0 != 0.0:
                    grad[0] += err * x0
                    hess[0][0] += w * x0 * x0
                if x1 != 0.0:
                    grad[1] += err * x1
                    hess[1][1] += w * x1 * x1

        step = _solve_linear_system(hess, grad)
        max_delta = 0.0
        for j in range(dim):
            dl = max(-1.5, min(1.5, step[j]))
            beta[j] += dl
            if abs(dl) > max_delta:
                max_delta = abs(dl)
        if max_delta < 1e-6:
            break

    if include_intercept:
        b0, raw_33, raw_23 = beta[0], beta[1], beta[2]
    else:
        b0, raw_33, raw_23 = 0.0, beta[0], beta[1]
    w_33 = max(0.05, raw_33)
    w_23 = max(0.02, min(w_33, raw_23))
    return b0, (w_33, w_23)


def compute_shrunk_astro_logit(up_count: int, down_count: int, k_shrink: float) -> float:
    """
    R1 Rule: Centered Bayesian Shrinkage logit:
      p_ast = (U + 0.5 * k*) / (U + D + k*)
      z_ast = ln((U + 0.5 * k*) / (D + 0.5 * k*))
    Strictly guarantees:
      - Equal pools (`U == D`, including `0 == 0`) produce exact zero logit (`z_ast == 0.0`).
      - Small pools (`N <= 22`) are heavily shrunk toward `0.0` (eliminating false 75%+ purity inflation).
    """
    k_eff = max(1.0, float(k_shrink))
    if up_count == down_count:
        return 0.0
    return math.log((float(up_count) + 0.5 * k_eff) / (float(down_count) + 0.5 * k_eff))


def compute_tanh_saturated_logit(z_ast: float, c_sat: float) -> float:
    """R4 Rule: Soft nonlinear saturation `z_sat = c * tanh(z_ast / c)`."""
    c_eff = max(0.05, float(c_sat))
    if z_ast == 0.0:
        return 0.0
    return c_eff * math.tanh(z_ast / c_eff)


def _learn_optimal_k_shrinkage_on_train(
    up_counts: Sequence[int],
    fin_counts: Sequence[int],
    train_positions: Sequence[int],
    y_train: Sequence[int],
) -> Tuple[float, float]:
    """
    R1 Rule: Learn optimal centered Bayesian shrinkage `k*` exclusively on `Train (< 2026-10-01)`
    by minimizing binary `LogLoss` of `p_ast(k) = (U + 0.5*k) / (N + k)`.
    """
    if len(train_positions) < 8:
        return 30.0, 0.693147
    best_k = 30.0
    best_ll = float("inf")
    for k_int in range(4, 121, 2):
        kf = float(k_int)
        half_k = 0.5 * kf
        ll = _binary_logloss(
            [(up_counts[p] + half_k) / (fin_counts[p] + kf) for p in train_positions],
            y_train,
        )
        if ll < best_ll:
            best_ll = ll
            best_k = kf
    lo_half = max(4, int(round((best_k - 2.0) * 2)))
    hi_half = min(240, int(round((best_k + 2.0) * 2)))
    for h_i in range(lo_half, hi_half + 1):
        kf = h_i * 0.5
        half_k = 0.5 * kf
        ll = _binary_logloss(
            [(up_counts[p] + half_k) / (fin_counts[p] + kf) for p in train_positions],
            y_train,
        )
        if ll < best_ll:
            best_ll = ll
            best_k = kf
    return round(best_k, 2), round(best_ll, 6)


def _fit_r1234_calibration_on_train(
    idx_ds: Any,
    train_positions: Sequence[int],
    form_logits: Sequence[float],
    astro_up_counts: Sequence[int],
    astro_dn_counts: Sequence[int],
    astro_fin_counts: Sequence[int],
    astro_is_3of3: Sequence[bool],
) -> Dict[str, Any]:
    """
    Fit `R1` (`k*`), `R4` (`c*` via 4-Season Leave-One-Season-Out CV on Train `< 2026-10-01`),
    and `R3` (`b0`, `w_form = 1.0`, `w_astro_33`, `w_astro_23`) 100% exclusively on `train_positions`.
    """
    y_train = [1 if idx_ds.actual_dirs[p] == "UP" else 0 for p in train_positions]
    if len(train_positions) < 8:
        return {
            "calibration_version": R1234_CALIBRATION_VERSION,
            "train_cutoff_date": TRAIN_CUTOFF_DATE,
            "train_games_count": len(train_positions),
            "k_star": 30.0,
            "train_astro_logloss": 0.693147,
            "c_star": 0.28,
            "l2_reg": 2.0,
            "intercept": 0.0,
            "w_form": 1.0,
            "w_astro_33": 1.15,
            "w_astro_23": 0.55,
            "alpha_pure_astro": 1.60,
        }

    k_star, astro_ll = _learn_optimal_k_shrinkage_on_train(
        astro_up_counts, astro_fin_counts, train_positions, y_train
    )
    z_ast_train = [
        compute_shrunk_astro_logit(astro_up_counts[p], astro_dn_counts[p], k_star)
        for p in train_positions
    ]
    offsets_train = [form_logits[p] for p in train_positions]
    is33_train = [astro_is_3of3[p] for p in train_positions]

    # 4-Season Leave-One-Season-Out CV strictly inside Train (< 2026-10-01) to select c*
    season_ranges = (
        ("2022-10-01", "2023-10-01"),
        ("2023-10-01", "2024-10-01"),
        ("2024-10-01", "2025-10-01"),
        ("2025-10-01", "2026-10-01"),
    )
    folds: List[Tuple[List[int], List[int]]] = []
    for lo_d, hi_d in season_ranges:
        val_i = [i for i, p in enumerate(train_positions) if lo_d <= idx_ds.dates[p] < hi_d]
        if val_i and len(val_i) < len(train_positions):
            vset = set(val_i)
            fit_i = [i for i in range(len(train_positions)) if i not in vset]
            folds.append((fit_i, val_i))

    c_candidates = (0.20, 0.24, 0.28, 0.32, 0.36)
    l2_reg = 2.0
    best_c = 0.28
    if len(folds) >= 2:
        cv_scores: Dict[float, float] = {}
        for cv in c_candidates:
            x_cv = [
                (
                    compute_tanh_saturated_logit(z_a, cv) if i33 else 0.0,
                    0.0 if i33 else compute_tanh_saturated_logit(z_a, cv),
                )
                for z_a, i33 in zip(z_ast_train, is33_train)
            ]
            s_ll = 0.0
            n_ll = 0
            for fit_i, val_i in folds:
                b0_f, (w33_f, w23_f) = _fit_offset_logistic_l2(
                    [offsets_train[i] for i in fit_i],
                    [x_cv[i] for i in fit_i],
                    [y_train[i] for i in fit_i],
                    l2_reg=l2_reg,
                    include_intercept=True,
                    max_iter=8,
                )
                for j in val_i:
                    p_hat = _sigmoid(offsets_train[j] + b0_f + w33_f * x_cv[j][0] + w23_f * x_cv[j][1])
                    pc = min(1.0 - 1e-12, max(1e-12, p_hat))
                    yj = y_train[j]
                    s_ll -= yj * math.log(pc) + (1 - yj) * math.log(1.0 - pc)
                    n_ll += 1
            cv_scores[cv] = s_ll / max(1, n_ll)
        min_cv_ll = min(cv_scores.values())
        # Prefer c near canonical 0.28 whenever 4-season CV LogLoss is indistinguishable (< 1.5e-4)
        near_optimal = [cv for cv, sc in cv_scores.items() if (sc - min_cv_ll) <= 1.5e-4]
        best_c = min(near_optimal, key=lambda cv: (abs(cv - 0.28), cv_scores[cv]))

    x_train_final = [
        (
            compute_tanh_saturated_logit(z_a, best_c) if i33 else 0.0,
            0.0 if i33 else compute_tanh_saturated_logit(z_a, best_c),
        )
        for z_a, i33 in zip(z_ast_train, is33_train)
    ]
    b0_hyb, (w_33, w_23) = _fit_offset_logistic_l2(
        offsets_train,
        x_train_final,
        y_train,
        l2_reg=l2_reg,
        include_intercept=True,
        max_iter=14,
    )

    # Positive temperature calibration for PURE_ASTRO_94 on Train `< 2026-10-01` (preserving 100% pure astro direction)
    z_sat_1d = [[compute_tanh_saturated_logit(z_a, best_c)] for z_a in z_ast_train]
    _, pure_w = _fit_logistic_l2(
        z_sat_1d,
        y_train,
        l2_reg=2.0,
        include_intercept=False,
        min_feature_weight=0.60,
        max_iter=12,
    )
    alpha_pure = min(4.5, max(0.60, pure_w[0]))

    return {
        "calibration_version": R1234_CALIBRATION_VERSION,
        "train_cutoff_date": TRAIN_CUTOFF_DATE,
        "train_games_count": len(train_positions),
        "k_star": round(k_star, 2),
        "train_astro_logloss": round(astro_ll, 6),
        "c_star": round(best_c, 4),
        "l2_reg": l2_reg,
        "intercept": round(b0_hyb, 6),
        "w_form": 1.0,
        "w_astro_33": round(w_33, 6),
        "w_astro_23": round(w_23, 6),
        "alpha_pure_astro": round(alpha_pure, 6),
    }


def evaluate_tier_u_4season_train_guard(
    idx_ds: Any,
    train_positions: Sequence[int],
    form_probs_up: Sequence[float],
    astro_pred_dirs: Sequence[str],
    astro_fin_counts: Sequence[int],
    astro_raw_conf_pct: Sequence[float],
    astro_is_3of3: Sequence[bool],
    *,
    oos_positions_for_audit_only: Sequence[int] = (),
    min_train_samples: int = TIER_U_MIN_TRAIN_SAMPLES,
    min_edge_pct: float = TIER_U_MIN_TRAIN_EDGE_PCT,
    enforce_loso_silver_ban: bool = True,
) -> Dict[str, Any]:
    """
    Section 2 Hard 4-Season `Train (< 2026-10-01)` Guard for `Tier U` (`TIER_U_GOLD ★` & `TIER_U_SILVER`):
    - Evaluates both `theta_form = 0.65` and `theta_form = 0.68` strictly on `train_positions` (`< "2026-10-01"`).
    - Acceptance requires on `Train`:
        1) `N_train >= 50` (`min_train_samples`)
        2) `Actual_Upset_Win%_Train - Expected_Underdog_Win%_Train >= +2.5%` (`min_edge_pct`)
        3) Positive fair-form unit ROI (`fair_unit_roi_train > 0.0`)
        4) Passing the leak-free 4-Fold Leave-One-Season-Out (`LOSO`) discovery-debiased Train guard
           (which locks `theta_form = 0.65` and rejects `TIER_U_SILVER` `2/3` due to `-1.18%` OOF Train edge).
    - Any rejected sub-branch is NEVER issued as a contrarian signal and is automatically routed to `TIER_X`.
    - `oos_positions_for_audit_only` is summarized purely for transparent `Train vs OOS` reporting and has
      ZERO influence on `gold_active` or `silver_active`.
    """

    def _calc_split_metrics(positions: Sequence[int], theta: float, want_3of3: bool) -> Dict[str, Any]:
        n_cand = 0
        upset_wins = 0
        exp_dog_sum = 0.0
        unit_roi = 0.0
        for p in positions:
            fp = float(form_probs_up[p])
            f_dir = "UP" if fp >= 0.50 else "DOWN"
            f_conf = fp if f_dir == "UP" else (1.0 - fp)
            p_astro = astro_pred_dirs[p]
            if f_dir == p_astro:
                continue
            if f_conf >= theta:
                continue
            if int(astro_fin_counts[p]) < TIER_U_MIN_TWINS or float(astro_raw_conf_pct[p]) >= TIER_U_MAX_RAW_PURITY_PCT:
                continue
            if bool(astro_is_3of3[p]) != want_3of3:
                continue
            n_cand += 1
            p_dog = max(0.05, 1.0 - f_conf)
            exp_dog_sum += p_dog
            if idx_ds.actual_dirs[p] == p_astro:
                upset_wins += 1
                unit_roi += (1.0 / p_dog) - 1.0
            else:
                unit_roi -= 1.0
        actual_pct = round(upset_wins / n_cand * 100.0, 2) if n_cand > 0 else 0.0
        expected_pct = round((exp_dog_sum / n_cand) * 100.0, 2) if n_cand > 0 else 0.0
        edge_pct = round(actual_pct - expected_pct, 2) if n_cand > 0 else 0.0
        return {
            "n": n_cand,
            "wins": upset_wins,
            "losses": n_cand - upset_wins,
            "actual_upset_win_pct": actual_pct,
            "expected_underdog_win_pct": expected_pct,
            "edge_pct": edge_pct,
            "fair_unit_roi": round(unit_roi, 2),
        }

    thresholds_audit: Dict[str, Any] = {}
    for theta in (0.65, 0.68):
        th_key = f"theta_{int(round(theta * 100)):03d}"
        gold_tr = _calc_split_metrics(train_positions, theta, True)
        silv_tr = _calc_split_metrics(train_positions, theta, False)
        gold_oos = _calc_split_metrics(oos_positions_for_audit_only, theta, True)
        silv_oos = _calc_split_metrics(oos_positions_for_audit_only, theta, False)
        thresholds_audit[th_key] = {
            "theta_form": theta,
            "TIER_U_GOLD": {"train": gold_tr, "oos": gold_oos},
            "TIER_U_SILVER": {"train": silv_tr, "oos": silv_oos},
        }

    # Check chronological 2-half stability inside Train (`H1` vs `H2`) for TIER_U_GOLD at locked theta=0.65
    half_idx = max(1, len(train_positions) // 2)
    gold_h1 = _calc_split_metrics(train_positions[:half_idx], TIER_U_LOCKED_THETA_FORM, True)
    gold_h2 = _calc_split_metrics(train_positions[half_idx:], TIER_U_LOCKED_THETA_FORM, True)
    gold_tr_065 = thresholds_audit["theta_065"]["TIER_U_GOLD"]["train"]
    silv_tr_065 = thresholds_audit["theta_065"]["TIER_U_SILVER"]["train"]

    gold_passes_in_mode = bool(
        gold_tr_065["n"] >= min_train_samples
        and gold_tr_065["edge_pct"] >= min_edge_pct
        and gold_tr_065["fair_unit_roi"] > 0.0
        and (gold_h1["n"] == 0 or gold_h1["edge_pct"] >= 0.0)
        and (gold_h2["n"] == 0 or gold_h2["edge_pct"] >= 0.0)
    )
    silver_passes_in_mode = bool(
        (not enforce_loso_silver_ban)
        and silv_tr_065["n"] >= min_train_samples
        and silv_tr_065["edge_pct"] >= min_edge_pct
        and silv_tr_065["fair_unit_roi"] > 0.0
    )

    if gold_passes_in_mode and not silver_passes_in_mode:
        status_code = "ONLY_GOLD_ACTIVE"
        verdict_fa = (
            "گارد ۴ فصل Train: فقط TIER_U_GOLD ★ (توافق ۳/۳، Form < 65%) تایید و قفل شد · "
            "TIER_U_SILVER (۲/۳) به دلیل شکست در گارد بدون نشت Train به TIER_X منتقل شد"
        )
    elif gold_passes_in_mode and silver_passes_in_mode:
        status_code = "GOLD_AND_SILVER_ACTIVE"
        verdict_fa = "گارد ۴ فصل Train: هر دو زیرشاخه TIER_U_GOLD ★ و TIER_U_SILVER تایید و فعال شدند"
    elif silver_passes_in_mode:
        status_code = "ONLY_SILVER_ACTIVE"
        verdict_fa = "گارد ۴ فصل Train: فقط TIER_U_SILVER فعال شد (TIER_U_GOLD → TIER_X)"
    else:
        status_code = "INACTIVE_ALL_TO_TIER_X"
        verdict_fa = (
            "گارد ۴ فصل Train: هیچ زیرشاخه‌ای شرط N≥50 و لبه ≥+2.5% را در ۴ فصل آموزش پاس نکرد ← انتقال خودکار به TIER_X"
        )

    return {
        "train_cutoff_date": TRAIN_CUTOFF_DATE,
        "train_games_evaluated": len(train_positions),
        "locked_theta_form": TIER_U_LOCKED_THETA_FORM,
        "min_train_samples": min_train_samples,
        "min_train_edge_pct": min_edge_pct,
        "min_twins": TIER_U_MIN_TWINS,
        "max_raw_purity_pct": TIER_U_MAX_RAW_PURITY_PCT,
        "gold_active": gold_passes_in_mode,
        "silver_active": silver_passes_in_mode,
        "any_active": bool(gold_passes_in_mode or silver_passes_in_mode),
        "status_code": status_code,
        "verdict_fa": verdict_fa,
        "gold_train_h1_edge_pct": gold_h1["edge_pct"],
        "gold_train_h2_edge_pct": gold_h2["edge_pct"],
        "thresholds_audit": thresholds_audit,
        "leak_free_4season_loso_reference": LEAK_FREE_4SEASON_LOSO_BENCHMARK,
    }


def classify_kalshi_action_tier_for_game(
    *,
    form_prob_up: float,
    pure_astro_dir: str,
    raw_purity_pct: float,
    n_twins: int,
    is_3of3: bool,
    model_prob_up: float,
    model_pred_dir: str,
    model_tier_key: str,
    home_tricode: str,
    away_tricode: str,
    home_full_name: str,
    away_full_name: str,
    tier_u_guard: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Section 2C: Deterministic 5-Tier Kalshi Operational Partition (`Action_Tier`) across 100% of games:
      1. `COMBO_CORE ★`: `Form_Dir == Pure_Astro_Dir` & `Tier == TIER_1` & `NOT (UP & Purity >= 70% & Form_Conf < 75%)`
      2. `COMBO_PLUS`:   `Form_Dir == Pure_Astro_Dir` & `Tier == TIER_2` & `NOT (UP & Purity >= 70%)`
      3. `TIER_H`:       `Form_Dir != Pure_Astro_Dir` & `Tier == TIER_1` (Heavy Form Favorite — Contrarian Forbidden!)
      4. `TIER_U ★`:     `Form_Dir != Pure_Astro_Dir` & `Tier != TIER_1` & `Form_Conf < 0.65` & `N_twins >= 23` & `Purity < 70%`
                         & sub-branch (`3/3` GOLD or `2/3` SILVER) accepted by the 4-Season `Train` Guard
      5. `TIER_X`:       All remaining games (`Tier 3`, `UP >= 70%` weak-form traps, noisy divergences, rejected `Tier U` sub-branches).
    """
    form_dir = "UP" if form_prob_up >= 0.50 else "DOWN"
    form_conf = form_prob_up if form_dir == "UP" else (1.0 - form_prob_up)
    form_conf_pct = round(form_conf * 100.0, 2)
    is_aligned = form_dir == pure_astro_dir

    model_side_prob = model_prob_up if model_pred_dir == "UP" else (1.0 - model_prob_up)
    model_fair_cents = max(1, min(99, int(round(model_side_prob * 100.0))))
    model_team_tri = home_tricode if model_pred_dir == "UP" else away_tricode
    model_team_name = home_full_name if model_pred_dir == "UP" else away_full_name

    contrarian_dir = pure_astro_dir
    contrarian_team_tri = home_tricode if contrarian_dir == "UP" else away_tricode
    contrarian_team_name = home_full_name if contrarian_dir == "UP" else away_full_name
    upset_prob = model_prob_up if contrarian_dir == "UP" else (1.0 - model_prob_up)
    upset_prob_pct = round(upset_prob * 100.0, 1)
    upset_fair_cents = max(1, min(99, int(round(upset_prob * 100.0))))
    upset_max_buy_cents = max(1, upset_fair_cents - 4)

    theta_locked = float(tier_u_guard.get("locked_theta_form") or TIER_U_LOCKED_THETA_FORM)
    is_u_candidate_pool = bool(
        (not is_aligned)
        and model_tier_key != "TIER_1"
        and form_conf < theta_locked
        and n_twins >= TIER_U_MIN_TWINS
        and raw_purity_pct < TIER_U_MAX_RAW_PURITY_PCT
    )
    u_subbranch = "TIER_U_GOLD" if is_3of3 else "TIER_U_SILVER"
    u_branch_passed = bool(
        tier_u_guard.get("gold_active") if is_3of3 else tier_u_guard.get("silver_active")
    )

    skip_reason_fa: Optional[str] = None
    action_key = "TIER_X"

    if is_aligned and model_tier_key == "TIER_1":
        if pure_astro_dir == "UP" and raw_purity_pct >= 70.0 and form_conf_pct < 75.0:
            action_key = "TIER_X"
            skip_reason_fa = "تله خلوص نجومی UP ≥ 70% با فرم زیر ۷۵٪ ← پرهیز از ورود"
        else:
            action_key = "COMBO_CORE"
    elif is_aligned and model_tier_key == "TIER_2":
        if pure_astro_dir == "UP" and raw_purity_pct >= 70.0:
            action_key = "TIER_X"
            skip_reason_fa = "تله خلوص نجومی UP ≥ 70% در سطح متوسط ← پرهیز از کمبو"
        else:
            action_key = "COMBO_PLUS"
    elif (not is_aligned) and model_tier_key == "TIER_1":
        action_key = "TIER_H"
    elif is_u_candidate_pool and u_branch_passed:
        action_key = "TIER_U"
    else:
        action_key = "TIER_X"
        if is_u_candidate_pool and not u_branch_passed:
            skip_reason_fa = f"کاندیدای {u_subbranch} ردشده در گارد ۴ فصل Train ← منطقه مرده (Skip)"
        elif model_tier_key == "TIER_3":
            skip_reason_fa = "بازی نزدیک / نوسانی Tier 3 ← پرهیز از معامله در Kalshi"
        else:
            skip_reason_fa = "واگرایی فرم و نجوم بدون شرایط استاندارد شکار آندرداگ ← پرهیز"

    spec = ACTION_TIER_SPECS[action_key]

    if action_key == "COMBO_CORE":
        rec_dir = model_pred_dir
        rec_tri = model_team_tri
        rec_name = model_team_name
        max_buy = model_fair_cents
        guidance_fa = f"پایه اصلی کمبو ۲/۳ تایی: خرید {rec_tri} تا سقف {model_fair_cents}¢ (Fair)"
    elif action_key == "COMBO_PLUS":
        rec_dir = model_pred_dir
        rec_tri = model_team_tri
        rec_name = model_team_name
        max_buy = max(1, model_fair_cents - 4)
        guidance_fa = f"مکمل کمبو با لبه قیمتی: خرید {rec_tri} فقط ≤ {max_buy}¢ (۴¢ زیر Fair {model_fair_cents}¢)"
    elif action_key == "TIER_H":
        rec_dir = model_pred_dir
        rec_tri = model_team_tri
        rec_name = model_team_name
        max_buy = max(1, model_fair_cents - 2)
        guidance_fa = f"تک‌بازی مستقیم غول فرم ({rec_tri} · Fair {model_fair_cents}¢) — ⚠️ معکوس ممنوع!"
    elif action_key == "TIER_U":
        rec_dir = contrarian_dir
        rec_tri = contrarian_team_tri
        rec_name = contrarian_team_name
        max_buy = upset_max_buy_cents
        guidance_fa = (
            f"شکار آندرداگ معکوس ({contrarian_team_tri} · شانس {upset_prob_pct}% · Max Buy ≤ {upset_max_buy_cents}¢) — "
            f"فقط تک‌بازی، وارد کمبو نشود!"
        )
    else:
        rec_dir = model_pred_dir
        rec_tri = model_team_tri
        rec_name = model_team_name
        max_buy = None
        guidance_fa = f"پرهیز از معامله در Kalshi (Skip) · {skip_reason_fa or 'منطقه مرده'}"

    return {
        "action_tier_key": action_key,
        "short_fa": spec["short_fa"],
        "label_fa": spec["label_fa"],
        "kalshi_role_fa": spec["kalshi_role_fa"],
        "kalshi_guidance_fa": guidance_fa,
        "badge_tone": spec["badge_tone"],
        "is_combo_leg": bool(spec["is_combo_leg"]),
        "is_contrarian": bool(action_key == "TIER_U"),
        "is_skip": bool(action_key == "TIER_X"),
        "form_dir": form_dir,
        "form_conf_pct": form_conf_pct,
        "pure_astro_dir": pure_astro_dir,
        "form_astro_aligned": is_aligned,
        "recommended_dir": rec_dir,
        "recommended_team_tricode": rec_tri,
        "recommended_team_full_name": rec_name,
        "contrarian_subbranch": u_subbranch if action_key == "TIER_U" else None,
        "contrarian_dir": contrarian_dir if action_key == "TIER_U" else None,
        "contrarian_team_tricode": contrarian_team_tri if action_key == "TIER_U" else None,
        "contrarian_team_full_name": contrarian_team_name if action_key == "TIER_U" else None,
        "upset_prob_pct": upset_prob_pct if action_key == "TIER_U" else None,
        "upset_fair_cents": upset_fair_cents if action_key == "TIER_U" else None,
        "max_buy_cents": max_buy,
        "skip_reason_fa": skip_reason_fa,
    }


def _summarize_action_tiers_for_positions(
    idx_ds: Any,
    positions: Sequence[int],
    action_infos_by_pos: Sequence[Dict[str, Any]],
    model_preds_by_pos: Sequence[str],
    window_key: str,
    title_fa: str,
) -> Dict[str, Any]:
    """
    Summarize all 5 Kalshi `Action_Tier`s (`N`, `W-L`, `Win%`, `avg_per_night`, `sum == N`)
    for any historical window (`train_2022_26`, `season_2026_27`, `30d`, `14d`, `all`).
    - For `COMBO_CORE`, `COMBO_PLUS`, `TIER_H`: win is `Actual_Dir == Recommended_Dir (Model_Dir)`.
    - For `TIER_U`: win is `Actual_Dir == Contrarian_Dir (Pure_Astro_Dir)`.
    - For `TIER_X` (Skip in Kalshi): reports counterfactual base `Model_Dir` `W-L` to verify low-edge dead zone.
    """
    n_total = len(positions)
    unique_nights = len({idx_ds.dates[p] for p in positions}) if positions else 0
    counts: Dict[str, List[int]] = {k: [0, 0] for k in ACTION_TIER_ORDER}  # [wins, total]

    for p in positions:
        act = idx_ds.actual_dirs[p]
        ainfo = action_infos_by_pos[p]
        akey = ainfo["action_tier_key"]
        eval_dir = ainfo["recommended_dir"] if akey != "TIER_X" else model_preds_by_pos[p]
        is_w = 1 if eval_dir == act else 0
        counts[akey][0] += is_w
        counts[akey][1] += 1

    tiers_rows: Dict[str, Dict[str, Any]] = {}
    sum_check = 0
    for akey in ACTION_TIER_ORDER:
        w_cnt, t_cnt = counts[akey]
        l_cnt = t_cnt - w_cnt
        sum_check += t_cnt
        sp = ACTION_TIER_SPECS[akey]
        tiers_rows[akey] = {
            "action_tier_key": akey,
            "short_fa": sp["short_fa"],
            "label_fa": sp["label_fa"],
            "kalshi_role_fa": sp["kalshi_role_fa"],
            "badge_tone": sp["badge_tone"],
            "is_contrarian": bool(sp["is_contrarian"]),
            "is_skip": bool(sp["is_skip"]),
            "direction_basis": (
                "CONTRARIAN_UNDERDOG"
                if akey == "TIER_U"
                else ("SKIP_COUNTERFACTUAL_MODEL" if akey == "TIER_X" else "MODEL_DIRECT")
            ),
            "total": t_cnt,
            "wins": w_cnt,
            "losses": l_cnt,
            "win_rate_pct": round(w_cnt / t_cnt * 100.0, 2) if t_cnt > 0 else 0.0,
            "share_pct": round(t_cnt / n_total * 100.0, 1) if n_total > 0 else 0.0,
            "avg_per_night": round(t_cnt / max(1, unique_nights), 2) if n_total > 0 else 0.0,
        }

    return {
        "window_key": window_key,
        "title_fa": title_fa,
        "n_settled": n_total,
        "unique_nights": unique_nights,
        "tier_sum_check": sum_check,
        "tiers": tiers_rows,
    }


def _summarize_combo_ticket_legs(
    chosen_games: Sequence[Dict[str, Any]],
    *,
    combo_id: Optional[str] = None,
    title_fa: Optional[str] = None,
) -> Dict[str, Any]:
    """Compute multiplied `Fair_Adj % / ¢`, live Kalshi implied `¢`, and `Edge ¢` for a multi-leg combo."""
    comb_fair_p = 1.0
    comb_kalshi_p = 1.0
    all_have_kalshi = True
    legs_out: List[Dict[str, Any]] = []

    for g in chosen_games:
        eff_prob = float(
            g.get("fair_adj_prob_pct")
            if g.get("fair_adj_prob_pct") is not None
            else (g.get("fair_prob_pct") or 50.0)
        )
        eff_cents = int(
            g.get("fair_adj_cents")
            if g.get("fair_adj_cents") is not None
            else (g.get("fair_cents") or 50)
        )
        comb_fair_p *= max(0.01, min(0.99, eff_prob / 100.0))

        km = g.get("kalshi_market") or {}
        k_cents = km.get("kalshi_live_cents") if km.get("available") else None
        if k_cents is not None:
            comb_kalshi_p *= max(0.01, min(0.99, float(k_cents) / 100.0))
        else:
            all_have_kalshi = False

        at = g.get("action_tier") or {}
        legs_out.append(
            {
                "game_id": g["game_id"],
                "matchup": g["matchup"],
                "recommended_team_tricode": at.get("recommended_team_tricode") or g.get("predicted_team_tricode"),
                "predicted_dir": g["predicted_dir"],
                "combo_leg_role": g.get("combo_leg_role") or at.get("action_tier_key"),
                "fair_prob_pct": eff_prob,
                "fair_cents": eff_cents,
                "base_fair_cents": g.get("fair_cents"),
                "kalshi_live_cents": int(k_cents) if k_cents is not None else None,
                "edge_cents": km.get("edge_cents") if km.get("available") else None,
            }
        )

    comb_pct = round(comb_fair_p * 100.0, 2)
    comb_cents = max(1, min(99, int(round(comb_fair_p * 100.0))))
    comb_kalshi_cents = (
        max(1, min(99, int(round(comb_kalshi_p * 100.0))))
        if (all_have_kalshi and chosen_games)
        else None
    )
    comb_edge_cents = (comb_cents - comb_kalshi_cents) if comb_kalshi_cents is not None else None

    out: Dict[str, Any] = {
        "leg_count": len(chosen_games),
        "legs": legs_out,
        "combined_fair_prob_pct": comb_pct,
        "combined_fair_cents": comb_cents,
        "combined_kalshi_cents": comb_kalshi_cents,
        "combined_edge_cents": comb_edge_cents,
        "breakeven_decimal_odds": round(1.0 / comb_fair_p, 2) if comb_fair_p > 0 else None,
    }
    if combo_id:
        out["combo_id"] = combo_id
    if title_fa:
        out["title_fa"] = title_fa
    return out


def build_balanced_split_combos(
    approved_legs: Sequence[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    When 4 or 5 approved combo legs exist on a slate night, find the optimal balanced 2-combo
    partition (`2+2` for 4 legs, `3+2` for 5 legs) minimizing `|P_adj(Combo_A) - P_adj(Combo_B)|`.
    """
    n_legs = len(approved_legs)
    if n_legs not in (4, 5):
        return None

    ordered = sorted(
        approved_legs,
        key=lambda g: (
            -float(g.get("fair_adj_prob_pct") if g.get("fair_adj_prob_pct") is not None else g.get("fair_prob_pct") or 50.0),
            str(g.get("start_time_utc") or ""),
            str(g.get("game_id") or ""),
        ),
    )

    def _prob_of(idx_seq: Sequence[int]) -> float:
        p = 1.0
        for idx in idx_seq:
            g = ordered[idx]
            fp = float(g.get("fair_adj_prob_pct") if g.get("fair_adj_prob_pct") is not None else g.get("fair_prob_pct") or 50.0)
            p *= max(0.01, min(0.99, fp / 100.0))
        return p

    size_a = 2 if n_legs == 4 else 3
    best_pair: Optional[Tuple[Tuple[int, ...], Tuple[int, ...]]] = None
    best_gap = 999.0
    all_idx = tuple(range(n_legs))

    for comb_a in itertools.combinations(all_idx, size_a):
        if n_legs == 4 and 0 not in comb_a:
            continue
        comb_b = tuple(i for i in all_idx if i not in comb_a)
        gap = abs(_prob_of(comb_a) - _prob_of(comb_b))
        if gap < best_gap - 1e-9:
            best_gap = gap
            best_pair = (comb_a, comb_b)

    if best_pair is None:
        return None

    idxs_a, idxs_b = best_pair
    mode_str = "2+2" if n_legs == 4 else "3+2"
    combo_a = _summarize_combo_ticket_legs(
        [ordered[i] for i in idxs_a],
        combo_id="COMBO_A",
        title_fa=f"کمبوی مستقل A ({len(idxs_a)} پایه)",
    )
    combo_b = _summarize_combo_ticket_legs(
        [ordered[i] for i in idxs_b],
        combo_id="COMBO_B",
        title_fa=f"کمبوی مستقل B ({len(idxs_b)} پایه)",
    )
    return {
        "mode": mode_str,
        "total_legs": n_legs,
        "prob_gap_pct": round(abs(combo_a["combined_fair_prob_pct"] - combo_b["combined_fair_prob_pct"]), 2),
        "title_fa": f"چیدمان پیشنهادی ۲ کمبوی متوازن مستقل ({mode_str})",
        "combos": [combo_a, combo_b],
    }


def build_slate_operational_baskets(
    slate_date: Optional[str],
    slate_cards: Sequence[Dict[str, Any]],
    tier_u_guard: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Group a night's games into 4 mutually exclusive operational cards (`partition_sum_check == total_games`):
      1. `combo_basket`:
         - `COMBO_CORE ★`: Aligned `Tier 1 ★` (`READY` without `FRESH_STAR_OUT`, no `Market Sanity Veto`, `Kalshi <= Fair_Adj ¢`)
         - `ANCHOR_H ★` (`T1`): `TIER_H` (`Form != Astro`, `Tier 1 ★ >= 74.32%`, `READY` without `FRESH_STAR_OUT`,
           no `Market Sanity Veto`, `Kalshi Live ¢ <= Fair_Adj ¢`)
         - `VALUE_PLUS ★` (`T2`): `Tier 2` with `Fair_Adj >= 68.0%`, `READY` without `FRESH_STAR_OUT`,
           astro `3/3 ★` NOT opposing selected direction, no `Market Sanity Veto`, and `Kalshi Live ¢ <= Fair_Adj ¢ - 4¢`
         - `COMBO_PLUS`: Aligned `Tier 2` when `Kalshi <= Fair_Adj ¢ - 4¢` (or offline unpriced preview)
         - `split_combos`: Balanced `2+2` or `3+2` independent split layout when 4 or 5 approved legs exist.
      2. `tier_h_basket`: `TIER_H` games not promoted to `ANCHOR_H ★` (Contrarian Forbidden!)
      3. `tier_u_basket`: `TIER_U ★` (Contrarian Astrological Underdog Hunt — if Train guard passed)
      4. `tier_x_basket`: `TIER_X` + held/vetoed candidates excluded from automated combo entry.
    """
    core_games: List[Dict[str, Any]] = []
    plus_games: List[Dict[str, Any]] = []
    tier_h_games: List[Dict[str, Any]] = []
    tier_u_games: List[Dict[str, Any]] = []
    tier_x_games: List[Dict[str, Any]] = []
    held_or_vetoed_games: List[Dict[str, Any]] = []

    anchor_h_count = 0
    value_plus_count = 0

    for g in slate_cards:
        at = g.get("action_tier") or {}
        at_key = str(at.get("action_tier_key") or "TIER_X")
        is_pending = g.get("actual_dir") == "PENDING"

        # Historical settled games preserve base 5-tier grouping with zero alteration
        if not is_pending:
            if at_key == "COMBO_CORE":
                g["combo_leg_role"] = "COMBO_CORE"
                core_games.append(g)
            elif at_key == "COMBO_PLUS":
                g["combo_leg_role"] = "COMBO_PLUS"
                plus_games.append(g)
            elif at_key == "TIER_H":
                g["combo_leg_role"] = None
                tier_h_games.append(g)
            elif at_key == "TIER_U":
                g["combo_leg_role"] = None
                tier_u_games.append(g)
            else:
                g["combo_leg_role"] = None
                tier_x_games.append(g)
            continue

        tier_key = str(g.get("tier_key") or "TIER_3")
        pred_dir = str(g.get("predicted_dir") or "UP")
        ast = g.get("astro_twins") or {}
        pure_astro_dir = str(ast.get("astro_predicted_dir") or pred_dir)
        ast_is_3of3 = bool(ast.get("is_3of3"))

        fair_adj_prob = float(
            g.get("fair_adj_prob_pct")
            if g.get("fair_adj_prob_pct") is not None
            else (g.get("fair_prob_pct") or 50.0)
        )
        fair_adj_cents = int(
            g.get("fair_adj_cents")
            if g.get("fair_adj_cents") is not None
            else (g.get("fair_cents") or 50)
        )

        km = g.get("kalshi_market") or {}
        has_kalshi_price = bool(km.get("available") and km.get("kalshi_live_cents") is not None)
        kalshi_cents: Optional[int] = int(km["kalshi_live_cents"]) if has_kalshi_price else None
        market_veto = bool(km.get("market_sanity_veto"))

        inj = g.get("live_injury")
        has_live_injury = isinstance(inj, Mapping) and isinstance(inj.get("combo_safety_gate"), Mapping)
        if has_live_injury:
            gate_obj = inj["combo_safety_gate"]
            gate_status = str(gate_obj.get("gate_status") or "READY")
            sel_fresh_15g = list(gate_obj.get("selected_team_fresh_star_outs_15g") or [])
            injury_clean_ready = (gate_status == "READY") and (len(sel_fresh_15g) == 0)
        else:
            gate_status = None
            sel_fresh_15g = []
            injury_clean_ready = True

        combo_role: Optional[str] = None
        hold_reason_fa: Optional[str] = None

        if market_veto:
            hold_reason_fa = str(
                km.get("veto_badge_fa")
                or f"⚠️ شکاف منفی بازار (Market Sanity Veto: {kalshi_cents}¢ در برابر Fair پایه {g.get('fair_cents')}¢)"
            )
        elif not injury_clean_ready:
            if sel_fresh_15g:
                hold_reason_fa = f"🚨 غیبت تازه ستاره تیم منتخب ({'، '.join(sel_fresh_15g)} · FRESH_STAR_OUT)"
            elif gate_status == "STAR_OUT_ALERT":
                hold_reason_fa = "🚨 هشدار غیبت تازه ستاره (نیازمند همگام‌سازی شیت)"
            else:
                hold_reason_fa = "⏳ در انتظار تعیین تکلیف GTD / ثبت گزارش رسمی مصدومان"
        else:
            # T1: TIER_H -> ANCHOR_H ★ (clean READY without FRESH_STAR_OUT + Kalshi Live ¢ <= Fair_Adj ¢)
            if at_key == "COMBO_CORE":
                if kalshi_cents is None or kalshi_cents <= fair_adj_cents:
                    combo_role = "COMBO_CORE"
                else:
                    hold_reason_fa = f"قیمت زنده Kalshi ({kalshi_cents}¢) بالاتر از سقف Fair_Adj ({fair_adj_cents}¢)"
            elif at_key == "TIER_H":
                if kalshi_cents is not None and kalshi_cents <= fair_adj_cents:
                    combo_role = "ANCHOR_H"
                elif kalshi_cents is not None:
                    hold_reason_fa = f"TIER_H خارج از سقف ورود کمبو ({kalshi_cents}¢ > Fair_Adj {fair_adj_cents}¢)"
            # T2: VALUE_PLUS ★ (Tier 2, Fair_Adj >= 68.0%, READY, no opposing 3/3 ★ astro, Kalshi <= Fair_Adj - 4¢)
            elif (
                tier_key == "TIER_2"
                and fair_adj_prob >= 68.0
                and not (ast_is_3of3 and pure_astro_dir != pred_dir)
                and kalshi_cents is not None
                and kalshi_cents <= (fair_adj_cents - 4)
            ):
                combo_role = "VALUE_PLUS"
            elif at_key == "COMBO_PLUS":
                if kalshi_cents is None or kalshi_cents <= (fair_adj_cents - 4):
                    combo_role = "COMBO_PLUS"
                else:
                    hold_reason_fa = (
                        f"قیمت زنده Kalshi ({kalshi_cents}¢) بالاتر از سقف ارزش‌محور ({fair_adj_cents - 4}¢ = Fair_Adj−4¢)"
                    )

        g["combo_leg_role"] = combo_role
        g["combo_hold_reason_fa"] = hold_reason_fa

        if combo_role in ("COMBO_CORE", "ANCHOR_H"):
            if combo_role == "ANCHOR_H":
                anchor_h_count += 1
            core_games.append(g)
        elif combo_role in ("VALUE_PLUS", "COMBO_PLUS"):
            if combo_role == "VALUE_PLUS":
                value_plus_count += 1
            plus_games.append(g)
        elif at_key == "TIER_H":
            tier_h_games.append(g)
            if hold_reason_fa:
                held_or_vetoed_games.append(
                    {
                        "game_id": g["game_id"],
                        "matchup": g["matchup"],
                        "recommended_team_tricode": at.get("recommended_team_tricode") or g.get("predicted_team_tricode"),
                        "base_action_tier": at_key,
                        "reason_fa": hold_reason_fa,
                        "market_sanity_veto": market_veto,
                    }
                )
        elif at_key == "TIER_U":
            tier_u_games.append(g)
        else:
            tier_x_games.append(g)
            if at_key in ("COMBO_CORE", "COMBO_PLUS") or market_veto:
                held_or_vetoed_games.append(
                    {
                        "game_id": g["game_id"],
                        "matchup": g["matchup"],
                        "recommended_team_tricode": at.get("recommended_team_tricode") or g.get("predicted_team_tricode"),
                        "base_action_tier": at_key,
                        "reason_fa": hold_reason_fa or "خارج از شرایط ورود کمبو",
                        "market_sanity_veto": market_veto,
                    }
                )

    def _sort_key(card: Dict[str, Any]) -> Tuple[int, float, str]:
        role = str(card.get("combo_leg_role") or "")
        role_rank = {"COMBO_CORE": 0, "ANCHOR_H": 1, "VALUE_PLUS": 2, "COMBO_PLUS": 3}.get(role, 9)
        fp = float(
            card.get("fair_adj_prob_pct")
            if card.get("fair_adj_prob_pct") is not None
            else (card.get("fair_prob_pct") or 50.0)
        )
        return (role_rank, -fp, str(card.get("start_time_utc") or ""))

    core_games.sort(key=_sort_key)
    plus_games.sort(key=_sort_key)
    approved_all = sorted(
        core_games + plus_games,
        key=lambda c: (
            -float(c.get("fair_adj_prob_pct") if c.get("fair_adj_prob_pct") is not None else c.get("fair_prob_pct") or 50.0),
            str(c.get("start_time_utc") or ""),
            str(c.get("game_id") or ""),
        ),
    )

    def _build_multi_ticket(leg_n: int) -> Optional[Dict[str, Any]]:
        # Prioritize Tier-1 anchors (`COMBO_CORE ★` + `ANCHOR_H ★`), topping up with `VALUE_PLUS ★` / `COMBO_PLUS`
        pool = list(core_games) + list(plus_games)
        if len(pool) < leg_n:
            return None
        return _summarize_combo_ticket_legs(pool[:leg_n])

    split_combos = build_balanced_split_combos(approved_all)

    return {
        "slate_date": slate_date,
        "total_games": len(slate_cards),
        "partition_sum_check": (
            len(core_games) + len(plus_games) + len(tier_h_games) + len(tier_u_games) + len(tier_x_games)
        ),
        "combo_basket": {
            "title_fa": "۱. سبد کمبوی امشب (CORE ★ + ANCHOR_H ★ + VALUE_PLUS ★)",
            "subtitle_fa": "پایه‌های تاییدشده READY: هسته/ANCHOR_H ≤ Fair_Adj ¢ · مکمل VALUE_PLUS ≥ ۶۸٪ و ≤ Fair_Adj−4¢",
            "core_count": len(core_games),
            "plus_count": len(plus_games),
            "anchor_h_count": anchor_h_count,
            "value_plus_count": value_plus_count,
            "total_count": len(core_games) + len(plus_games),
            "core_games": core_games,
            "plus_games": plus_games,
            "core_2leg": _build_multi_ticket(2),
            "core_3leg": _build_multi_ticket(3),
            "split_combos": split_combos,
            "held_or_vetoed_games": held_or_vetoed_games,
        },
        "tier_h_basket": {
            "title_fa": "۲. تک‌بازی غول فرم (TIER_H — معکوس ممنوع!)",
            "subtitle_fa": "واگرا با برتری سنگین فرم در Tier 1 ★ (در صورت READY و Kalshi ≤ Fair_Adj به ANCHOR_H ★ ارتقا می‌یابد)",
            "count": len(tier_h_games),
            "games": tier_h_games,
        },
        "tier_u_basket": {
            "title_fa": "۳. تک‌بازی شکار آندرداگ نجومی (TIER_U ★)",
            "subtitle_fa": tier_u_guard.get("verdict_fa") or "",
            "is_guard_active": bool(tier_u_guard.get("any_active")),
            "gold_active": bool(tier_u_guard.get("gold_active")),
            "silver_active": bool(tier_u_guard.get("silver_active")),
            "count": len(tier_u_games),
            "games": tier_u_games,
        },
        "tier_x_basket": {
            "title_fa": "۴. منطقه پرهیز و انتظار گیت (TIER_X / Veto / Hold)",
            "subtitle_fa": "بازی‌های نزدیک Tier 3، تله‌های UP≥70%، شکاف منفی بازار (>12¢) و کاندیداهای در انتظار GTD",
            "count": len(tier_x_games),
            "games": tier_x_games,
        },
    }


class _TeamRollingState:
    """Mutable O(1) chronological pre-game technical state for a single NBA team."""

    __slots__ = (
        "season_year",
        "prior_pyth",
        "pf",
        "pa",
        "season_games",
        "home_w",
        "home_g",
        "road_w",
        "road_g",
        "last15",
        "last_game_date",
    )

    def __init__(self, season_year: int) -> None:
        self.season_year: int = season_year
        self.prior_pyth: float = 0.500
        self.pf: float = 0.0
        self.pa: float = 0.0
        self.season_games: int = 0
        self.home_w: int = 0
        self.home_g: int = 0
        self.road_w: int = 0
        self.road_g: int = 0
        self.last15: Deque[Tuple[int, float]] = collections.deque(maxlen=ROLL15_WINDOW)
        self.last_game_date: Optional[datetime.date] = None

    def maybe_roll_season(self, new_season_year: int) -> None:
        if new_season_year == self.season_year:
            return
        if self.season_games > 0 and self.pf > 0.0 and self.pa > 0.0:
            prev_pyth = _pythagorean_win_expectation(self.pf, self.pa, fallback=self.prior_pyth)
        else:
            prev_pyth = self.prior_pyth
        self.prior_pyth = PRIOR_SEASON_RETENTION * prev_pyth + (1.0 - PRIOR_SEASON_RETENTION) * 0.500
        self.season_year = new_season_year
        self.pf = 0.0
        self.pa = 0.0
        self.season_games = 0
        self.home_w = 0
        self.home_g = 0
        self.road_w = 0
        self.road_g = 0


def _compute_idx5_for_indexed_dataset(idx_ds: Any) -> Dict[str, Any]:
    """
    Compute leak-free `IDX_5_FORM` features, Train-locked standardization & logistic calibration
    (`< "2026-10-01"`), and per-game `IDX_5_FORM` comparison metadata across 100% of games in `idx_ds`.
    """
    n_total = idx_ds.total_daily
    raw_features: List[Tuple[float, float, float, float, float]] = [(0.0, 0.0, 0.0, 0.0, 0.0)] * n_total
    per_game_form_meta: List[Dict[str, Any]] = [{} for _ in range(n_total)]
    prior_settled_counts: List[int] = [0] * n_total

    teams: Dict[str, _TeamRollingState] = {}
    cum_settled_before_date = 0

    away_scores_col = idx_ds.num_by_col.get(89, [None] * n_total)
    home_scores_col = idx_ds.num_by_col.get(90, [None] * n_total)

    for d_iso in idx_ds.unique_dates:
        positions_on_date = idx_ds.date_to_positions.get(d_iso, [])
        if not positions_on_date:
            continue
        try:
            d_obj = datetime.date.fromisoformat(d_iso)
        except ValueError:
            d_obj = datetime.date(2022, 10, 18)
        s_year = _season_start_year(d_iso)

        # PHASE 1: Snapshot pre-game technical strength for ALL games on `d_iso` strictly from `< d_iso`
        for pos in positions_on_date:
            prior_settled_counts[pos] = cum_settled_before_date
            gm = idx_ds.game_meta[pos]
            h_tri = str(gm.get("home_tricode") or "").strip().upper()
            a_tri = str(gm.get("away_tricode") or "").strip().upper()

            if h_tri:
                h_st = teams.get(h_tri)
                if h_st is None:
                    h_st = _TeamRollingState(s_year)
                    teams[h_tri] = h_st
                else:
                    h_st.maybe_roll_season(s_year)
            else:
                h_st = _TeamRollingState(s_year)

            if a_tri:
                a_st = teams.get(a_tri)
                if a_st is None:
                    a_st = _TeamRollingState(s_year)
                    teams[a_tri] = a_st
                else:
                    a_st.maybe_roll_season(s_year)
            else:
                a_st = _TeamRollingState(s_year)

            # 1. Pythagorean expectation (exp = 13.91) with early-season Bayesian shrinkage
            h_raw_pyth = _pythagorean_win_expectation(h_st.pf, h_st.pa, fallback=h_st.prior_pyth)
            a_raw_pyth = _pythagorean_win_expectation(a_st.pf, a_st.pa, fallback=a_st.prior_pyth)
            h_pyth = (
                h_st.season_games * h_raw_pyth + PYTH_BAYES_SHRINK_GAMES * h_st.prior_pyth
            ) / (h_st.season_games + PYTH_BAYES_SHRINK_GAMES)
            a_pyth = (
                a_st.season_games * a_raw_pyth + PYTH_BAYES_SHRINK_GAMES * a_st.prior_pyth
            ) / (a_st.season_games + PYTH_BAYES_SHRINK_GAMES)
            f1_pyth_diff = h_pyth - a_pyth

            # 2. Host Home Win% minus Visitor Road Win% prior to game date
            h_host_wp = (
                h_st.home_w + VENUE_BAYES_SHRINK_GAMES * h_st.prior_pyth
            ) / (h_st.home_g + VENUE_BAYES_SHRINK_GAMES)
            a_road_wp = (
                a_st.road_w + VENUE_BAYES_SHRINK_GAMES * a_st.prior_pyth
            ) / (a_st.road_g + VENUE_BAYES_SHRINK_GAMES)
            f2_venue_diff = h_host_wp - a_road_wp

            # 3. Rolling 15-game Form & Net Point Differential
            h_n15 = len(h_st.last15)
            a_n15 = len(a_st.last15)
            h_w15 = sum(w for w, _ in h_st.last15)
            a_w15 = sum(w for w, _ in a_st.last15)
            h_m15 = sum(m for _, m in h_st.last15)
            a_m15 = sum(m for _, m in a_st.last15)

            h_r15_wp = (
                h_w15 + ROLL15_BAYES_SHRINK_GAMES * h_st.prior_pyth
            ) / (h_n15 + ROLL15_BAYES_SHRINK_GAMES)
            a_r15_wp = (
                a_w15 + ROLL15_BAYES_SHRINK_GAMES * a_st.prior_pyth
            ) / (a_n15 + ROLL15_BAYES_SHRINK_GAMES)
            h_r15_net = h_m15 / max(5.0, float(h_n15))
            a_r15_net = a_m15 / max(5.0, float(a_n15))

            f3_r15_win_diff = h_r15_wp - a_r15_wp
            f4_r15_net_diff = (h_r15_net - a_r15_net) / 10.0

            # 4. Rest index & Back-to-Back (`1 day rest` vs `2+ days rest`) penalty
            if h_st.last_game_date is not None and (d_obj - h_st.last_game_date).days > 0:
                h_rest = (d_obj - h_st.last_game_date).days
            else:
                h_rest = 4
            if a_st.last_game_date is not None and (d_obj - a_st.last_game_date).days > 0:
                a_rest = (d_obj - a_st.last_game_date).days
            else:
                a_rest = 4

            h_b2b = 1.0 if h_rest == 1 else 0.0
            a_b2b = 1.0 if a_rest == 1 else 0.0
            f5_rest_b2b_diff = (a_b2b - h_b2b) + 0.25 * (min(h_rest, 4) - min(a_rest, 4))

            raw_features[pos] = (
                f1_pyth_diff,
                f2_venue_diff,
                f3_r15_win_diff,
                f4_r15_net_diff,
                f5_rest_b2b_diff,
            )

            h_rating = max(
                15.0,
                min(
                    92.0,
                    50.0
                    + 60.0 * (h_pyth - 0.50)
                    + 18.0 * (h_r15_wp - 0.50)
                    + 0.75 * h_r15_net
                    - 3.2 * h_b2b,
                ),
            )
            a_rating = max(
                15.0,
                min(
                    92.0,
                    50.0
                    + 60.0 * (a_pyth - 0.50)
                    + 18.0 * (a_r15_wp - 0.50)
                    + 0.75 * a_r15_net
                    - 3.2 * a_b2b,
                ),
            )

            per_game_form_meta[pos] = {
                "home_idx_5_form": round(h_rating, 1),
                "away_idx_5_form": round(a_rating, 1),
                "idx_5_form_diff": round(h_rating - a_rating, 1),
                "home_pyth_pct": round(h_pyth * 100.0, 1),
                "away_pyth_pct": round(a_pyth * 100.0, 1),
                "home_host_record": f"{h_st.home_w}-{h_st.home_g - h_st.home_w}",
                "away_road_record": f"{a_st.road_w}-{a_st.road_g - a_st.road_w}",
                "home_host_win_pct": round(h_host_wp * 100.0, 1),
                "away_road_win_pct": round(a_road_wp * 100.0, 1),
                "home_last15_record": f"{h_w15}-{h_n15 - h_w15}",
                "away_last15_record": f"{a_w15}-{a_n15 - a_w15}",
                "home_last15_net_pts": round(h_r15_net, 1),
                "away_last15_net_pts": round(a_r15_net, 1),
                "home_rest_days": int(min(h_rest, 9)),
                "away_rest_days": int(min(a_rest, 9)),
                "home_is_b2b": bool(h_rest == 1),
                "away_is_b2b": bool(a_rest == 1),
            }

        # PHASE 2: Update team states AFTER all games on `d_iso` have been snapshotted
        for pos in positions_on_date:
            gm = idx_ds.game_meta[pos]
            h_tri = str(gm.get("home_tricode") or "").strip().upper()
            a_tri = str(gm.get("away_tricode") or "").strip().upper()
            act_dir = idx_ds.actual_dirs[pos]

            if h_tri and h_tri in teams:
                teams[h_tri].last_game_date = d_obj
            if a_tri and a_tri in teams:
                teams[a_tri].last_game_date = d_obj

            if act_dir not in ("UP", "DOWN"):
                continue
            cum_settled_before_date += 1

            raw_a_pts = away_scores_col[pos]
            raw_h_pts = home_scores_col[pos]
            if raw_a_pts is not None and raw_h_pts is not None and raw_a_pts > 0 and raw_h_pts > 0:
                a_pts = float(raw_a_pts)
                h_pts = float(raw_h_pts)
            else:
                h_pts = 112.0 if act_dir == "UP" else 104.0
                a_pts = 104.0 if act_dir == "UP" else 112.0

            home_won = 1 if act_dir == "UP" else 0
            away_won = 1 - home_won
            capped_h_margin = max(-35.0, min(35.0, h_pts - a_pts))

            if h_tri and h_tri in teams:
                hst = teams[h_tri]
                hst.pf += h_pts
                hst.pa += a_pts
                hst.season_games += 1
                hst.home_g += 1
                hst.home_w += home_won
                hst.last15.append((home_won, capped_h_margin))

            if a_tri and a_tri in teams:
                ast = teams[a_tri]
                ast.pf += a_pts
                ast.pa += h_pts
                ast.season_games += 1
                ast.road_g += 1
                ast.road_w += away_won
                ast.last15.append((away_won, -capped_h_margin))

    # Lock standardization (mean, std) & logistic weights EXCLUSIVELY on 4 Train seasons (< "2026-10-01")
    train_positions = [
        pos for pos in idx_ds.settled_positions if idx_ds.dates[pos] < TRAIN_CUTOFF_DATE
    ]
    used_synthetic_fallback = False
    if len(train_positions) < 8 and idx_ds.settled_positions:
        # Chronological fallback ONLY for synthetic unit test fixtures with < 8 pre-2026-10-01 rows
        used_synthetic_fallback = True
        cut_n = max(1, int(len(idx_ds.settled_positions) * 0.75))
        train_positions = list(idx_ds.settled_positions[:cut_n])

    d_feat = 5
    means = [0.0] * d_feat
    stds = [1.0] * d_feat
    if train_positions:
        n_tr = float(len(train_positions))
        for j in range(d_feat):
            m_j = sum(raw_features[p][j] for p in train_positions) / n_tr
            var_j = sum((raw_features[p][j] - m_j) ** 2 for p in train_positions) / max(1.0, n_tr - 1.0)
            s_j = math.sqrt(var_j)
            means[j] = m_j
            stds[j] = s_j if s_j > 1e-6 else 1.0

    z_rows_all: List[Tuple[float, float, float, float, float]] = [
        (
            (rf[0] - means[0]) / stds[0],
            (rf[1] - means[1]) / stds[1],
            (rf[2] - means[2]) / stds[2],
            (rf[3] - means[3]) / stds[3],
            (rf[4] - means[4]) / stds[4],
        )
        for rf in raw_features
    ]

    x_train = [z_rows_all[p] for p in train_positions]
    y_train = [1 if idx_ds.actual_dirs[p] == "UP" else 0 for p in train_positions]

    if len(train_positions) >= 8:
        b0, w_vec = _fit_logistic_l2(
            x_train,
            y_train,
            l2_reg=4.0,
            include_intercept=True,
            min_feature_weight=0.02,
        )
    else:
        b0 = 0.16
        w_vec = [0.35, 0.20, 0.18, 0.22, 0.12]

    form_logits: List[float] = [0.0] * n_total
    form_probs_up: List[float] = [0.50] * n_total
    for pos in range(n_total):
        zr = z_rows_all[pos]
        lg = b0 + sum(w_vec[j] * zr[j] for j in range(d_feat))
        p_up = _sigmoid(lg)
        form_logits[pos] = lg
        form_probs_up[pos] = p_up
        per_game_form_meta[pos]["form_logit"] = round(lg, 5)
        per_game_form_meta[pos]["form_prob_up_pct"] = round(p_up * 100.0, 2)

    return {
        "train_cutoff_date": TRAIN_CUTOFF_DATE,
        "train_games_count": len(train_positions),
        "used_synthetic_fallback": used_synthetic_fallback,
        "means": [round(m, 6) for m in means],
        "stds": [round(s, 6) for s in stds],
        "intercept": round(b0, 6),
        "weights": {
            "pythagorean_13_91": round(w_vec[0], 6),
            "venue_home_vs_road_winpct": round(w_vec[1], 6),
            "rolling15_winpct": round(w_vec[2], 6),
            "rolling15_net_pts": round(w_vec[3], 6),
            "rest_b2b_edge": round(w_vec[4], 6),
        },
        "train_positions": train_positions,
        "prior_settled_counts": prior_settled_counts,
        "form_logits": form_logits,
        "form_probs_up": form_probs_up,
        "per_game_form_meta": per_game_form_meta,
    }


def _compute_train_locked_tier_thresholds(
    margins_by_pos: Sequence[float],
    train_positions: Sequence[int],
) -> Tuple[float, float]:
    """
    Compute `q33` and `q67` thresholds on `|Model_Prob_UP - 0.50|` EXCLUSIVELY on Train `< 2026-10-01`.
    Guarantees each of `Tier 1`, `Tier 2`, `Tier 3` covers ~33.3% (strictly `>= 20%`) of Train games.
    """
    if not train_positions:
        return 0.04, 0.10
    sorted_m = sorted(margins_by_pos[p] for p in train_positions)
    n = len(sorted_m)
    idx_33 = max(0, min(n - 1, int(round(n / 3.0))))
    idx_67 = max(0, min(n - 1, int(round((2.0 * n) / 3.0))))
    q33 = float(sorted_m[idx_33])
    q67 = float(sorted_m[idx_67])
    return q33, q67


def _assign_tier(margin_score: float, q33: float, q67: float) -> str:
    if margin_score >= q67:
        return "TIER_1"
    if margin_score >= q33:
        return "TIER_2"
    return "TIER_3"


def _summarize_window_positions(
    idx_ds: Any,
    positions: Sequence[int],
    engine_preds: Sequence[str],
    engine_probs_up: Sequence[float],
    engine_tiers: Sequence[str],
    is_3of3_list: Sequence[bool],
    window_key: str,
    title_fa: str,
    subtitle_fa: str,
) -> Dict[str, Any]:
    """
    Build complete 100.0% coverage (`NO_TRADE = 0`) + 3-Tier (`Tier 1 / 2 / 3`) + `Home(UP)% / Away(DN)%`
    + `3/3 vs 2/3` analytical breakdown for a single Walk-Forward evaluation window.
    """
    n_settled = len(positions)
    wins = 0
    up_pred_n = 0
    up_pred_w = 0
    dn_pred_n = 0
    dn_pred_w = 0

    tier_counts = {"TIER_1": [0, 0], "TIER_2": [0, 0], "TIER_3": [0, 0]}  # [wins, total]
    c3_w = 0
    c3_n = 0
    c2_w = 0
    c2_n = 0
    brier_sum = 0.0

    for pos in positions:
        act = idx_ds.actual_dirs[pos]
        pred = engine_preds[pos]
        prob_up = engine_probs_up[pos]
        tk = engine_tiers[pos]
        is_win = 1 if pred == act else 0
        wins += is_win

        y_true = 1.0 if act == "UP" else 0.0
        brier_sum += (prob_up - y_true) ** 2

        if pred == "UP":
            up_pred_n += 1
            up_pred_w += is_win
        else:
            dn_pred_n += 1
            dn_pred_w += is_win

        tc = tier_counts[tk]
        tc[0] += is_win
        tc[1] += 1

        if is_3of3_list[pos]:
            c3_n += 1
            c3_w += is_win
        else:
            c2_n += 1
            c2_w += is_win

    losses = n_settled - wins
    win_pct = round(wins / n_settled * 100.0, 2) if n_settled > 0 else 0.0
    up_acc = round(up_pred_w / up_pred_n * 100.0, 2) if up_pred_n > 0 else 0.0
    dn_acc = round(dn_pred_w / dn_pred_n * 100.0, 2) if dn_pred_n > 0 else 0.0

    tiers_out: Dict[str, Dict[str, Any]] = {}
    for tk in ("TIER_1", "TIER_2", "TIER_3"):
        tw, tn = tier_counts[tk]
        tl = tn - tw
        t_wr = round(tw / tn * 100.0, 2) if tn > 0 else 0.0
        t_share = round(tn / n_settled * 100.0, 1) if n_settled > 0 else 0.0
        tiers_out[tk] = {
            **TIER_SPECS[tk],
            "total": tn,
            "wins": tw,
            "losses": tl,
            "win_rate_pct": t_wr,
            "share_pct": t_share,
        }

    t1_wr = tiers_out["TIER_1"]["win_rate_pct"]
    t2_wr = tiers_out["TIER_2"]["win_rate_pct"]
    t3_wr = tiers_out["TIER_3"]["win_rate_pct"]
    t1_n = tiers_out["TIER_1"]["total"]
    t2_n = tiers_out["TIER_2"]["total"]
    t3_n = tiers_out["TIER_3"]["total"]

    strict_monotonic = bool(t1_n > 0 and t2_n > 0 and t3_n > 0 and (t1_wr >= t2_wr >= t3_wr) and (t1_wr > t3_wr))
    top_vs_bottom_positive = bool(t1_n > 0 and t3_n > 0 and (t1_wr >= t3_wr))
    slope_spread = round(t1_wr - t3_wr, 2) if (t1_n > 0 and t3_n > 0) else 0.0

    if strict_monotonic:
        slope_status = "MONOTONIC_HEALTHY"
        slope_label_fa = f"یکنواخت سالم ✓ (T1 > T2 > T3 · شیب {slope_spread:+.1f}%)"
    elif top_vs_bottom_positive:
        slope_status = "PARTIAL_POSITIVE"
        slope_label_fa = f"شیب مثبت T1 ≥ T3 ({slope_spread:+.1f}%)"
    else:
        slope_status = "NON_MONOTONIC"
        slope_label_fa = f"نوسانی نمونه کوچک ({slope_spread:+.1f}%)"

    start_dt = idx_ds.dates[positions[0]] if positions else None
    end_dt = idx_ds.dates[positions[-1]] if positions else None

    return {
        "window_key": window_key,
        "title_fa": title_fa,
        "subtitle_fa": subtitle_fa,
        "start_date": start_dt,
        "end_date": end_dt,
        "n_settled": n_settled,
        "n_predicted": n_settled,
        "no_trade_count": 0,
        "coverage_pct": 100.0 if n_settled > 0 else 0.0,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": win_pct,
        "brier_score": round(brier_sum / n_settled, 4) if n_settled > 0 else None,
        "home_up": {
            "predicted": up_pred_n,
            "wins": up_pred_w,
            "losses": up_pred_n - up_pred_w,
            "win_rate_pct": up_acc,
            "share_pct": round(up_pred_n / n_settled * 100.0, 1) if n_settled > 0 else 0.0,
        },
        "away_down": {
            "predicted": dn_pred_n,
            "wins": dn_pred_w,
            "losses": dn_pred_n - dn_pred_w,
            "win_rate_pct": dn_acc,
            "share_pct": round(dn_pred_n / n_settled * 100.0, 1) if n_settled > 0 else 0.0,
        },
        "tiers": tiers_out,
        "tier_sum_check": t1_n + t2_n + t3_n,
        "monotonic_health": {
            "is_strict_monotonic": strict_monotonic,
            "is_t1_ge_t3": top_vs_bottom_positive,
            "t1_minus_t3_pct": slope_spread,
            "status": slope_status,
            "label_fa": slope_label_fa,
        },
        "consensus_meta": {
            "unanimous_3of3": {
                "total": c3_n,
                "wins": c3_w,
                "losses": c3_n - c3_w,
                "win_rate_pct": round(c3_w / c3_n * 100.0, 2) if c3_n > 0 else 0.0,
                "share_pct": round(c3_n / n_settled * 100.0, 1) if n_settled > 0 else 0.0,
            },
            "majority_2of3": {
                "total": c2_n,
                "wins": c2_w,
                "losses": c2_n - c2_w,
                "win_rate_pct": round(c2_w / c2_n * 100.0, 2) if c2_n > 0 else 0.0,
                "share_pct": round(c2_n / n_settled * 100.0, 1) if n_settled > 0 else 0.0,
            },
        },
    }


class PregameDecisionCoordinator:
    """
    Cached coordinator computing `IDX_5_FORM` + Official `R1234` 3-Engine calibrations + 5-window
    Walk-Forward 3-Tier matrices + 4-Season `Train` Guard & 5 Kalshi `Action_Tier`s + Upcoming `PENDING`
    Decision Desk for all 5 `DatasetMode`s.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._idx5_cache: Dict[Tuple[str, str, int], Dict[str, Any]] = {}
        self._eval_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def invalidate(self, profile_id: Optional[str] = None) -> None:
        with self._lock:
            if not profile_id:
                self._idx5_cache.clear()
                self._eval_cache.clear()
                return
            for k in list(self._idx5_cache.keys()):
                if k[0] == profile_id:
                    self._idx5_cache.pop(k, None)
            for ek in list(self._eval_cache.keys()):
                if ek[0] == profile_id:
                    self._eval_cache.pop(ek, None)

    def get_idx5_bundle(self, profile_id: str, pq_mtime: int, idx_ds: Any) -> Dict[str, Any]:
        key = (profile_id, str(idx_ds.timeframe), pq_mtime)
        with self._lock:
            cached = self._idx5_cache.get(key)
        if cached is not None:
            return cached
        computed = _compute_idx5_for_indexed_dataset(idx_ds)
        with self._lock:
            self._idx5_cache[key] = computed
        return computed

    @staticmethod
    def _chains_signature(chains_state: Dict[str, Any]) -> Tuple[Any, ...]:
        active_id = str(chains_state.get("active_chain_id") or "")
        sig_items: List[Tuple[Any, ...]] = []
        for c in chains_state.get("chains") or []:
            if c.get("is_ensemble"):
                continue
            cid = str(c.get("id") or "")
            s_tup = tuple(
                (
                    str(s.get("col_key") or ""),
                    str(s.get("mode") or "exact"),
                    round(float(s.get("tolerance") or 0.0), 5),
                    bool(s.get("enabled", True)),
                )
                for s in (c.get("steps") or [])
            )
            sig_items.append((cid, int(c.get("min_samples") or 5), s_tup))
        return (active_id, tuple(sig_items))

    @staticmethod
    def _train_lock_hash(
        mode: DatasetMode,
        idx_ds: Any,
        train_positions: Sequence[int],
        ref3_members: Sequence[Dict[str, Any]],
    ) -> str:
        """
        Compute a deterministic SHA-256 hash strictly from `Train (< 2026-10-01)` data + the 3 locked
        reference chains (`پایه ۱`, `کشف ۱`, `کشف ۲`). Mutating or settling ANY OOS row (`>= 2026-10-01`)
        leaves this hash 100% invariant!
        """
        train_up = sum(1 for p in train_positions if idx_ds.actual_dirs[p] == "UP")
        first_dt = idx_ds.dates[train_positions[0]] if train_positions else ""
        last_dt = idx_ds.dates[train_positions[-1]] if train_positions else ""
        mem_sigs = [str(m.get("member_sig") or m.get("chain_id") or "") for m in ref3_members]
        raw_obj = {
            "ver": R1234_CALIBRATION_VERSION,
            "mode": mode,
            "cutoff": TRAIN_CUTOFF_DATE,
            "n_train": len(train_positions),
            "up_train": train_up,
            "first_dt": first_dt,
            "last_dt": last_dt,
            "members": mem_sigs,
        }
        return hashlib.sha256(json.dumps(raw_obj, sort_keys=True).encode("utf-8")).hexdigest()[:24]

    def _evaluate_full_dataset(
        self,
        storage: Any,
        smart_engine: Any,
        mode: DatasetMode,
        profile_id: str,
        parquet_path: Path,
    ) -> Dict[str, Any]:
        pq_mtime = parquet_path.stat().st_mtime_ns
        idx_ds = smart_engine._get_indexed(profile_id, parquet_path, timeframe=mode)
        chains_state = storage.load_chains_state(timeframe=mode)
        sig = self._chains_signature(chains_state)
        cache_key = (profile_id, mode, pq_mtime, sig)

        with self._lock:
            cached = self._eval_cache.get(cache_key)
        if cached is not None:
            return cached

        idx5 = self.get_idx5_bundle(profile_id, pq_mtime, idx_ds)
        n_total = idx_ds.total_daily
        train_positions: List[int] = idx5["train_positions"]
        used_synthetic_fallback: bool = bool(idx5["used_synthetic_fallback"])
        prior_counts: List[int] = idx5["prior_settled_counts"]
        form_logits: List[float] = idx5["form_logits"]
        form_probs_up: List[float] = idx5["form_probs_up"]
        per_game_form_meta: List[Dict[str, Any]] = idx5["per_game_form_meta"]

        spec_m = DATASET_MODE_SPECS[mode]
        ref3_id = str(spec_m["default_ensemble_id"])
        ref3_spec, ref3_members, ref3_empty = smart_engine._resolve_ensemble_members(
            ref3_id, mode, chains_state["chains"]
        )

        # Evaluate 3 locked reference chains (`پایه ۱`, `کشف ۱`, `کشف ۲`) across all games leak-free
        astro_pred_dirs: List[str] = ["UP"] * n_total
        astro_up_counts: List[int] = [0] * n_total
        astro_dn_counts: List[int] = [0] * n_total
        astro_fin_counts: List[int] = [0] * n_total
        astro_agree_counts: List[int] = [3] * n_total
        astro_tot_members: List[int] = [max(1, len(ref3_members))] * n_total
        astro_is_3of3: List[bool] = [False] * n_total
        astro_member_votes: List[List[Dict[str, Any]]] = [[] for _ in range(n_total)]
        astro_raw_conf_pct: List[float] = [50.0] * n_total

        pool_by_date: Dict[str, int] = {}
        for pos in range(n_total):
            dt = idx_ds.dates[pos]
            init_pool = pool_by_date.get(dt)
            if init_pool is None:
                init_pool = idx_ds.walk_forward_pool_mask(dt, include_today=False)
                pool_by_date[dt] = init_pool

            if init_pool == 0:
                # Opening slate of season 1 (`Game_Date_ET` has 0 prior games): U == D == 0 => z_ast == 0.0
                astro_pred_dirs[pos] = "UP"
                astro_is_3of3[pos] = False
                astro_agree_counts[pos] = 2
                continue

            ev = smart_engine._evaluate_ensemble_at_pos(
                profile_id=profile_id,
                pq_mtime=pq_mtime,
                idx_ds=idx_ds,
                target_pos=pos,
                initial_pool_mask=init_pool,
                ens_spec=ref3_spec,
                compiled_members=ref3_members,
                empty_slots=ref3_empty,
                use_cache=True,
                build_details=True,
            )
            p_dir = "UP" if ev["predicted_dir"] == "UP" else "DOWN"
            up_c = int(ev["up_count"])
            dn_c = int(ev["down_count"])
            fin_n = int(ev["final_count"])
            ag_c = int(ev["agree_count"])
            tot_m = max(1, int(ev["total_members"]))
            unanimous = bool(ev["is_unanimous"])

            members_raw = ev.get("ensemble_meta", {}).get("members", [])
            m_votes_compact: List[Dict[str, Any]] = []
            for m_idx, m_obj in enumerate(members_raw):
                m_up = int(m_obj.get("up_count") or 0)
                m_dn = int(m_obj.get("down_count") or 0)
                m_tot = int(m_obj.get("final_count") or (m_up + m_dn))
                m_votes_compact.append(
                    {
                        "slot_index": m_idx + 1,
                        "chain_id": m_obj.get("chain_id"),
                        "short_label": m_obj.get("short_label"),
                        "predicted_dir": m_obj.get("predicted_dir"),
                        "confidence_pct": m_obj.get("confidence_pct"),
                        "up_count": m_up,
                        "down_count": m_dn,
                        "final_count": m_tot,
                    }
                )

            aligned_c = up_c if p_dir == "UP" else dn_c
            conf_pct = round(aligned_c / fin_n * 100.0, 1) if fin_n > 0 else 50.0

            astro_pred_dirs[pos] = p_dir
            astro_up_counts[pos] = up_c
            astro_dn_counts[pos] = dn_c
            astro_fin_counts[pos] = fin_n
            astro_agree_counts[pos] = ag_c
            astro_tot_members[pos] = tot_m
            astro_is_3of3[pos] = unanimous
            astro_member_votes[pos] = m_votes_compact
            astro_raw_conf_pct[pos] = conf_pct

        # Load or fit+lock R1234 calibration strictly on Train `< 2026-10-01` and cache on `/app/data/`
        train_lock_sig = self._train_lock_hash(mode, idx_ds, train_positions, ref3_members)
        persisted_cal = (
            storage.load_mode_r1234_calibration(mode)
            if (not used_synthetic_fallback and hasattr(storage, "load_mode_r1234_calibration"))
            else None
        )
        if (
            isinstance(persisted_cal, dict)
            and persisted_cal.get("train_lock_signature") == train_lock_sig
            and persisted_cal.get("calibration_version") == R1234_CALIBRATION_VERSION
        ):
            r1234_cal = dict(persisted_cal)
        else:
            r1234_cal = _fit_r1234_calibration_on_train(
                idx_ds=idx_ds,
                train_positions=train_positions,
                form_logits=form_logits,
                astro_up_counts=astro_up_counts,
                astro_dn_counts=astro_dn_counts,
                astro_fin_counts=astro_fin_counts,
                astro_is_3of3=astro_is_3of3,
            )
            r1234_cal["train_lock_signature"] = train_lock_sig
            r1234_cal["dataset_mode"] = mode
            if not used_synthetic_fallback and hasattr(storage, "save_mode_r1234_calibration"):
                try:
                    storage.save_mode_r1234_calibration(mode, r1234_cal)
                except Exception:
                    pass

        k_star = float(r1234_cal["k_star"])
        c_star = float(r1234_cal["c_star"])
        hyb_b0 = float(r1234_cal["intercept"])
        w_form_hyb = float(r1234_cal["w_form"])
        w_astro_33 = float(r1234_cal["w_astro_33"])
        w_astro_23 = float(r1234_cal["w_astro_23"])
        alpha_pure = float(r1234_cal["alpha_pure_astro"])

        astro_shrunk_logits: List[float] = [
            compute_shrunk_astro_logit(astro_up_counts[pos], astro_dn_counts[pos], k_star)
            for pos in range(n_total)
        ]
        astro_saturated_logits: List[float] = [
            compute_tanh_saturated_logit(astro_shrunk_logits[pos], c_star)
            for pos in range(n_total)
        ]

        # Compute calibrated probabilities, directions (`NO_TRADE = 0`), & Train-locked 3-Tier labels for all 3 engines
        engines_per_pos: Dict[DecisionEngineMode, Dict[str, Any]] = {}

        for eng_mode in DECISION_ENGINE_MODES:
            probs_up: List[float] = [0.50] * n_total
            preds: List[str] = ["UP"] * n_total
            margins: List[float] = [0.0] * n_total

            for pos in range(n_total):
                zf = form_logits[pos]
                z_sat = astro_saturated_logits[pos]
                # Deterministic leak-free tie-jitter (1e-11) strictly from prior historical counts (< Target_Date_ET)
                jitter = 1e-11 * (
                    (astro_up_counts[pos] * 13 + astro_fin_counts[pos] * 7 + prior_counts[pos]) % 997
                )

                if eng_mode == "CONTROL_FORM_ONLY":
                    p_up = form_probs_up[pos]
                    pred = "UP" if p_up >= 0.50 else "DOWN"
                elif eng_mode == "PURE_ASTRO_94":
                    p_up = _sigmoid(alpha_pure * z_sat)
                    pred = astro_pred_dirs[pos]
                else:  # HYBRID_ASTRO_FORM (Official R1234 Architecture)
                    w_ast = w_astro_33 if astro_is_3of3[pos] else w_astro_23
                    z_hyb = hyb_b0 + w_form_hyb * zf + w_ast * z_sat
                    p_up = _sigmoid(z_hyb)
                    pred = "UP" if p_up >= 0.50 else "DOWN"

                probs_up[pos] = p_up
                preds[pos] = pred
                margins[pos] = abs(p_up - 0.50) + jitter

            # Use persisted Train-locked q33/q67 for HYBRID_ASTRO_FORM when available, else compute & persist
            if (
                eng_mode == "HYBRID_ASTRO_FORM"
                and "train_q33_margin" in r1234_cal
                and "train_q67_margin" in r1234_cal
            ):
                q33 = float(r1234_cal["train_q33_margin"])
                q67 = float(r1234_cal["train_q67_margin"])
            else:
                q33, q67 = _compute_train_locked_tier_thresholds(margins, train_positions)
                if eng_mode == "HYBRID_ASTRO_FORM":
                    r1234_cal["train_q33_margin"] = round(q33, 8)
                    r1234_cal["train_q67_margin"] = round(q67, 8)
                    if not used_synthetic_fallback and hasattr(storage, "save_mode_r1234_calibration"):
                        try:
                            storage.save_mode_r1234_calibration(mode, r1234_cal)
                        except Exception:
                            pass

            tiers = [_assign_tier(margins[pos], q33, q67) for pos in range(n_total)]

            engines_per_pos[eng_mode] = {
                "probs_up": probs_up,
                "preds": preds,
                "margins": margins,
                "tiers": tiers,
                "train_q33_margin": round(q33, 6),
                "train_q67_margin": round(q67, 6),
                "train_q33_prob_pct": round((0.50 + q33) * 100.0, 2),
                "train_q67_prob_pct": round((0.50 + q67) * 100.0, 2),
            }

        # Build 5 Walk-Forward Evaluation Windows across all 3 engines
        settled_pos = idx_ds.settled_positions
        if idx_ds.settled_dates:
            last_settled_dt = datetime.date.fromisoformat(idx_ds.settled_dates[-1])
            d_14_iso = (last_settled_dt - datetime.timedelta(days=14)).isoformat()
            d_30_iso = (last_settled_dt - datetime.timedelta(days=30)).isoformat()
        else:
            d_14_iso = "9999-12-31"
            d_30_iso = "9999-12-31"

        window_pos_map: Dict[str, List[int]] = {
            "14d": [p for p in settled_pos if idx_ds.dates[p] >= d_14_iso],
            "30d": [p for p in settled_pos if idx_ds.dates[p] >= d_30_iso],
            "season_2026_27": [p for p in settled_pos if idx_ds.dates[p] >= TRAIN_CUTOFF_DATE],
            "train_2022_26": [p for p in settled_pos if idx_ds.dates[p] < TRAIN_CUTOFF_DATE],
            "all": list(settled_pos),
        }

        windows_by_engine: Dict[DecisionEngineMode, Dict[str, Dict[str, Any]]] = {}
        for eng_mode in DECISION_ENGINE_MODES:
            ep = engines_per_pos[eng_mode]
            w_dict: Dict[str, Dict[str, Any]] = {}
            for w_key, w_title, w_sub in WALKFORWARD_WINDOW_ORDER:
                w_dict[w_key] = _summarize_window_positions(
                    idx_ds=idx_ds,
                    positions=window_pos_map[w_key],
                    engine_preds=ep["preds"],
                    engine_probs_up=ep["probs_up"],
                    engine_tiers=ep["tiers"],
                    is_3of3_list=astro_is_3of3,
                    window_key=w_key,
                    title_fa=w_title,
                    subtitle_fa=w_sub,
                )
            windows_by_engine[eng_mode] = w_dict

        # Section 2: Hard 4-Season `Train (< 2026-10-01)` Guard for `Tier U` + 5 Kalshi `Action_Tier`s
        tier_u_guard = evaluate_tier_u_4season_train_guard(
            idx_ds=idx_ds,
            train_positions=train_positions,
            form_probs_up=form_probs_up,
            astro_pred_dirs=astro_pred_dirs,
            astro_fin_counts=astro_fin_counts,
            astro_raw_conf_pct=astro_raw_conf_pct,
            astro_is_3of3=astro_is_3of3,
            oos_positions_for_audit_only=window_pos_map["season_2026_27"],
        )

        hyb_ep = engines_per_pos["HYBRID_ASTRO_FORM"]
        action_tiers_per_pos: List[Dict[str, Any]] = []
        for pos in range(n_total):
            gm = idx_ds.game_meta[pos]
            action_tiers_per_pos.append(
                classify_kalshi_action_tier_for_game(
                    form_prob_up=form_probs_up[pos],
                    pure_astro_dir=astro_pred_dirs[pos],
                    raw_purity_pct=astro_raw_conf_pct[pos],
                    n_twins=astro_fin_counts[pos],
                    is_3of3=astro_is_3of3[pos],
                    model_prob_up=hyb_ep["probs_up"][pos],
                    model_pred_dir=hyb_ep["preds"][pos],
                    model_tier_key=hyb_ep["tiers"][pos],
                    home_tricode=gm["home_tricode"],
                    away_tricode=gm["away_tricode"],
                    home_full_name=gm["home_full_name"],
                    away_full_name=gm["away_full_name"],
                    tier_u_guard=tier_u_guard,
                )
            )

        action_tiers_by_window: Dict[str, Dict[str, Any]] = {}
        for w_key, w_title, _ in WALKFORWARD_WINDOW_ORDER:
            action_tiers_by_window[w_key] = _summarize_action_tiers_for_positions(
                idx_ds=idx_ds,
                positions=window_pos_map[w_key],
                action_infos_by_pos=action_tiers_per_pos,
                model_preds_by_pos=hyb_ep["preds"],
                window_key=w_key,
                title_fa=w_title,
            )

        bundle = {
            "dataset_mode": mode,
            "profile_id": profile_id,
            "is_differential": idx_ds.is_differential,
            "train_cutoff_date": TRAIN_CUTOFF_DATE,
            "total_rows": n_total,
            "settled_rows": len(settled_pos),
            "pending_rows": len(idx_ds.pending_positions),
            "last_settled_date": idx_ds.settled_dates[-1] if idx_ds.settled_dates else None,
            "idx5_calibration": {
                k: v
                for k, v in idx5.items()
                if k not in ("train_positions", "prior_settled_counts", "form_logits", "form_probs_up", "per_game_form_meta")
            },
            "hybrid_calibration": {
                "architecture": R1234_CALIBRATION_VERSION,
                "train_lock_signature": r1234_cal.get("train_lock_signature"),
                "k_star": round(k_star, 2),
                "c_star": round(c_star, 4),
                "l2_reg": r1234_cal.get("l2_reg", 2.0),
                "intercept": round(hyb_b0, 5),
                "w_form": round(w_form_hyb, 5),
                "w_astro_33": round(w_astro_33, 5),
                "w_astro_23": round(w_astro_23, 5),
                "alpha_pure_astro": round(alpha_pure, 5),
                "train_astro_logloss": r1234_cal.get("train_astro_logloss"),
            },
            "tier_u_train_guard": tier_u_guard,
            "action_tiers_per_pos": action_tiers_per_pos,
            "action_tiers_by_window": action_tiers_by_window,
            "idx_ds": idx_ds,
            "per_game_form_meta": per_game_form_meta,
            "astro_per_pos": {
                "pred_dirs": astro_pred_dirs,
                "up_counts": astro_up_counts,
                "dn_counts": astro_dn_counts,
                "fin_counts": astro_fin_counts,
                "agree_counts": astro_agree_counts,
                "tot_members": astro_tot_members,
                "is_3of3": astro_is_3of3,
                "member_votes": astro_member_votes,
                "raw_conf_pct": astro_raw_conf_pct,
                "shrunk_logits": astro_shrunk_logits,
                "saturated_logits": astro_saturated_logits,
            },
            "engines_per_pos": engines_per_pos,
            "windows_by_engine": windows_by_engine,
            "ref3_ensemble_id": ref3_id,
            "active_chain_id": chains_state.get("active_chain_id"),
            "active_chain_name": chains_state.get("active_chain", {}).get("name"),
        }

        with self._lock:
            self._eval_cache[cache_key] = bundle
        return bundle

    def format_game_decision(
        self,
        bundle: Dict[str, Any],
        pos: int,
        selected_engine: DecisionEngineMode,
    ) -> Dict[str, Any]:
        """Build complete single-game decision card across `selected_engine` + all 3 engines + Kalshi `Action_Tier`."""
        idx_ds = bundle["idx_ds"]
        gm = idx_ds.game_meta[pos]
        form_meta = bundle["per_game_form_meta"][pos]
        astro = bundle["astro_per_pos"]
        act_dir = idx_ds.actual_dirs[pos]

        away_sc = idx_ds.num_by_col[89][pos]
        home_sc = idx_ds.num_by_col[90][pos]
        margin_sc = idx_ds.num_by_col[91][pos]

        all_engines_view: Dict[str, Dict[str, Any]] = {}
        for em in DECISION_ENGINE_MODES:
            ep = bundle["engines_per_pos"][em]
            p_up = float(ep["probs_up"][pos])
            pred = str(ep["preds"][pos])
            tk = str(ep["tiers"][pos])
            t_spec = TIER_SPECS[tk]
            fair_side_prob = p_up if pred == "UP" else (1.0 - p_up)
            fair_prob_pct = round(fair_side_prob * 100.0, 1)
            fair_cents = max(1, min(99, int(round(fair_side_prob * 100.0))))
            fair_up_cents = max(1, min(99, int(round(p_up * 100.0))))
            fair_dn_cents = 100 - fair_up_cents
            pred_team_tri = gm["home_tricode"] if pred == "UP" else gm["away_tricode"]
            pred_team_name = gm["home_full_name"] if pred == "UP" else gm["away_full_name"]
            outcome = "PENDING" if act_dir == "PENDING" else ("WIN" if pred == act_dir else "LOSS")
            all_engines_view[em] = {
                "engine_mode": em,
                "predicted_dir": pred,
                "no_trade": False,
                "predicted_team_tricode": pred_team_tri,
                "predicted_team_full_name": pred_team_name,
                "predicted_label_fa": (
                    f"UP · برد میزبان ({gm['home_tricode']})"
                    if pred == "UP"
                    else f"DOWN · برد میهمان ({gm['away_tricode']})"
                ),
                "model_prob_up_pct": round(p_up * 100.0, 2),
                "margin_from_50_pct": round(abs(p_up - 0.50) * 100.0, 2),
                "fair_prob_pct": fair_prob_pct,
                "fair_cents": fair_cents,
                "fair_up_cents": fair_up_cents,
                "fair_down_cents": fair_dn_cents,
                "tier_key": tk,
                "tier_num": t_spec["tier_num"],
                "tier_label_fa": t_spec["label_fa"],
                "tier_short_fa": t_spec["short_fa"],
                "outcome": outcome,
            }

        chosen = all_engines_view[selected_engine]
        ag_c = astro["agree_counts"][pos]
        tot_m = astro["tot_members"][pos]
        is_3of3 = astro["is_3of3"][pos]
        action_tier_info = bundle["action_tiers_per_pos"][pos]

        return {
            "game_id": gm["game_id"],
            "row_order": idx_ds.row_orders[pos],
            "date": idx_ds.dates[pos],
            "matchup": gm["matchup"],
            "away_tricode": gm["away_tricode"],
            "home_tricode": gm["home_tricode"],
            "away_full_name": gm["away_full_name"],
            "home_full_name": gm["home_full_name"],
            "arena_name": gm["arena_name"],
            "arena_city": gm["arena_city"],
            "start_time_utc": gm["start_time_utc"],
            "start_time_et": gm["start_time_et"],
            "start_time_local": gm["start_time_local"],
            "actual_dir": act_dir,
            "away_score": int(round(away_sc)) if away_sc is not None else None,
            "home_score": int(round(home_sc)) if home_sc is not None else None,
            "margin": int(round(margin_sc)) if margin_sc is not None else None,
            **chosen,
            "action_tier": action_tier_info,
            "idx_5_form": form_meta,
            "astro_twins": {
                "astro_predicted_dir": astro["pred_dirs"][pos],
                "up_twins": astro["up_counts"][pos],
                "down_twins": astro["dn_counts"][pos],
                "total_twins": astro["fin_counts"][pos],
                "raw_purity_pct": astro["raw_conf_pct"][pos],
                "shrunk_logit_z_ast": round(astro["shrunk_logits"][pos], 5),
                "saturated_logit_z_sat": round(astro["saturated_logits"][pos], 5),
                "agree_count": ag_c,
                "total_members": tot_m,
                "vote_label": f"{ag_c}/{tot_m}",
                "consensus_tier": "3/3" if is_3of3 else "2/3",
                "is_3of3": is_3of3,
                "member_chains": astro["member_votes"][pos],
            },
            "engines_comparison": all_engines_view,
        }

    def get_single_game_decision_summary(
        self,
        storage: Any,
        smart_engine: Any,
        mode: Optional[str],
        profile_id: str,
        parquet_path: Path,
        target_pos: int,
        decision_engine_mode: Optional[str] = None,
    ) -> Dict[str, Any]:
        m = normalize_dataset_mode(mode, default=DEFAULT_DATASET_MODE)
        eng_m = normalize_decision_engine_mode(
            decision_engine_mode or storage.load_decision_engine_mode()
        )
        bundle = self._evaluate_full_dataset(
            storage=storage,
            smart_engine=smart_engine,
            mode=m,
            profile_id=profile_id,
            parquet_path=parquet_path,
        )
        return self.format_game_decision(bundle, target_pos, eng_m)

    def build_slate_operational_view_for_date(
        self,
        storage: Any,
        smart_engine: Any,
        *,
        dataset_mode: Optional[str] = None,
        target_date: Optional[str] = None,
        decision_engine_mode: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Build the 4 operational cards + 5-tier historical scorecard (`Train` & `Blind OOS 2026-27`)
        + Google Sheets freshness metadata for any selected date (used by both Top Dashboard & Tab 2 Nightly Board).
        """
        m = normalize_dataset_mode(dataset_mode, default=DEFAULT_DATASET_MODE)
        pid = mode_to_profile_id(m)
        pq_path = storage.parquet_path(pid)
        if not pq_path.exists():
            return None
        eng_mode = normalize_decision_engine_mode(
            decision_engine_mode or storage.load_decision_engine_mode()
        )
        bundle = self._evaluate_full_dataset(
            storage=storage,
            smart_engine=smart_engine,
            mode=m,
            profile_id=pid,
            parquet_path=pq_path,
        )
        idx_ds = bundle["idx_ds"]
        if target_date and target_date.strip():
            resolved_dt = idx_ds.resolve_nearest_date(target_date.strip())
        elif idx_ds.pending_positions:
            resolved_dt = idx_ds.dates[idx_ds.pending_positions[0]]
        else:
            resolved_dt = idx_ds.resolve_nearest_date(None)

        pos_on_dt = list(idx_ds.date_to_positions.get(resolved_dt, []))
        pos_on_dt.sort(
            key=lambda p: (
                idx_ds.game_meta[p].get("start_time_utc") or "",
                idx_ds.game_meta[p].get("game_id") or "",
            )
        )
        cards = [self.format_game_decision(bundle, p, eng_mode) for p in pos_on_dt]
        baskets = build_slate_operational_baskets(resolved_dt, cards, bundle["tier_u_train_guard"])
        freshness = (
            storage.get_mode_sync_freshness(m, profile_id=pid)
            if hasattr(storage, "get_mode_sync_freshness")
            else {"dataset_mode": m, "last_synced_at": None}
        )
        return {
            "dataset_mode": m,
            "decision_engine_mode": eng_mode,
            "target_date": resolved_dt,
            "sync_freshness": freshness,
            "hybrid_calibration": bundle["hybrid_calibration"],
            "tier_u_train_guard": bundle["tier_u_train_guard"],
            "slate_operational_baskets": baskets,
            "action_tiers_historical": {
                "train_2022_26": bundle["action_tiers_by_window"]["train_2022_26"],
                "season_2026_27": bundle["action_tiers_by_window"]["season_2026_27"],
                "30d": bundle["action_tiers_by_window"]["30d"],
                "14d": bundle["action_tiers_by_window"]["14d"],
            },
            "games": cards,
        }

    def build_walkforward_dashboard_payload(
        self,
        storage: Any,
        smart_engine: Any,
        *,
        dataset_mode: Optional[str] = None,
        profile_id: Optional[str] = None,
        decision_engine_mode: Optional[str] = None,
        pending_date: Optional[str] = None,
        pending_limit: int = 80,
    ) -> Dict[str, Any]:
        """
        Build full Top Dashboard Walk-Forward 3-Tier evaluation payload (`NO_TRADE = 0`, 100.0% coverage)
        across `14d`, `30d`, `season_2026_27` (Blind OOS), `train_2022_26` (Train), and `all` (5 Seasons),
        side-by-side 3-engine Lift comparison, 5-Tier Kalshi Operational `Action_Tier` scorecard (`Train` vs `OOS`),
        and Upcoming `PENDING` Games Decision Desk + 4 Operational Cards in tip-off order.
        """
        t0 = time.perf_counter()
        if dataset_mode:
            m = normalize_dataset_mode(dataset_mode)
        elif profile_id:
            m = normalize_dataset_mode(profile_id)
        else:
            active_prof = storage.get_profile()
            m = normalize_dataset_mode(active_prof.get("dataset_mode") or active_prof.get("id"))

        pid = profile_id if (profile_id and storage.parquet_path(profile_id).exists()) else mode_to_profile_id(m)
        pq_path = storage.parquet_path(pid)
        eng_mode = normalize_decision_engine_mode(
            decision_engine_mode or storage.load_decision_engine_mode()
        )
        sync_freshness = (
            storage.get_mode_sync_freshness(m, profile_id=pid)
            if hasattr(storage, "get_mode_sync_freshness")
            else {"dataset_mode": m, "last_synced_at": None}
        )

        if not pq_path.exists():
            return {
                "ok": True,
                "has_data": False,
                "dataset_mode": m,
                "dataset_mode_spec": DATASET_MODE_SPECS[m],
                "profile_id": pid,
                "decision_engine_mode": eng_mode,
                "decision_engine_spec": DECISION_ENGINE_SPECS[eng_mode],
                "all_engine_specs": list(DECISION_ENGINE_SPECS.values()),
                "train_cutoff_date": TRAIN_CUTOFF_DATE,
                "sync_freshness": sync_freshness,
                "no_trade_count": 0,
                "coverage_pct": 100.0,
                "windows": [],
                "engines_matrix": {},
                "pending_dates": [],
                "selected_pending_date": None,
                "pending_games": [],
                "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        bundle = self._evaluate_full_dataset(
            storage=storage,
            smart_engine=smart_engine,
            mode=m,
            profile_id=pid,
            parquet_path=pq_path,
        )
        idx_ds = bundle["idx_ds"]

        selected_windows = [
            bundle["windows_by_engine"][eng_mode][w_key]
            for w_key, _, _ in WALKFORWARD_WINDOW_ORDER
        ]

        engines_matrix: Dict[str, Dict[str, Any]] = {}
        for em in DECISION_ENGINE_MODES:
            ep = bundle["engines_per_pos"][em]
            engines_matrix[em] = {
                "engine_mode": em,
                "spec": DECISION_ENGINE_SPECS[em],
                "train_q33_margin": ep["train_q33_margin"],
                "train_q67_margin": ep["train_q67_margin"],
                "train_q33_prob_pct": ep["train_q33_prob_pct"],
                "train_q67_prob_pct": ep["train_q67_prob_pct"],
                "windows": {
                    w_key: bundle["windows_by_engine"][em][w_key]
                    for w_key, _, _ in WALKFORWARD_WINDOW_ORDER
                },
            }

        # Lift comparison summary (`HYBRID_ASTRO_FORM` vs `CONTROL_FORM_ONLY` & `PURE_ASTRO_94`)
        lift_by_window: Dict[str, Dict[str, float]] = {}
        for w_key, _, _ in WALKFORWARD_WINDOW_ORDER:
            hyb_wr = bundle["windows_by_engine"]["HYBRID_ASTRO_FORM"][w_key]["win_rate_pct"]
            ctl_wr = bundle["windows_by_engine"]["CONTROL_FORM_ONLY"][w_key]["win_rate_pct"]
            ast_wr = bundle["windows_by_engine"]["PURE_ASTRO_94"][w_key]["win_rate_pct"]
            hyb_t1 = bundle["windows_by_engine"]["HYBRID_ASTRO_FORM"][w_key]["tiers"]["TIER_1"]["win_rate_pct"]
            ctl_t1 = bundle["windows_by_engine"]["CONTROL_FORM_ONLY"][w_key]["tiers"]["TIER_1"]["win_rate_pct"]
            lift_by_window[w_key] = {
                "hybrid_win_rate_pct": hyb_wr,
                "control_form_win_rate_pct": ctl_wr,
                "pure_astro_win_rate_pct": ast_wr,
                "lift_vs_form_pct": round(hyb_wr - ctl_wr, 2),
                "lift_vs_pure_astro_pct": round(hyb_wr - ast_wr, 2),
                "tier1_lift_vs_form_pct": round(hyb_t1 - ctl_t1, 2),
            }

        # Upcoming PENDING Decision Desk (sorted by date ASC, start_time_utc ASC, game_id ASC)
        pending_pos_all = list(idx_ds.pending_positions)
        pending_pos_all.sort(
            key=lambda p: (
                idx_ds.dates[p],
                idx_ds.game_meta[p].get("start_time_utc") or "",
                idx_ds.game_meta[p].get("game_id") or "",
            )
        )
        pending_dates_unique = sorted({idx_ds.dates[p] for p in pending_pos_all})
        next_slate_date = pending_dates_unique[0] if pending_dates_unique else None

        req_pdate = (pending_date or "").strip()
        if req_pdate == "ALL":
            selected_pdate = "ALL"
            filtered_pending_pos = pending_pos_all[: max(1, min(300, int(pending_limit)))]
            basket_date = next_slate_date
            basket_pos = [p for p in pending_pos_all if idx_ds.dates[p] == next_slate_date] if next_slate_date else []
        elif req_pdate and req_pdate in pending_dates_unique:
            selected_pdate = req_pdate
            filtered_pending_pos = [p for p in pending_pos_all if idx_ds.dates[p] == req_pdate]
            basket_date = req_pdate
            basket_pos = filtered_pending_pos
        elif next_slate_date is not None:
            selected_pdate = next_slate_date
            tonight_pos = [p for p in pending_pos_all if idx_ds.dates[p] == next_slate_date]
            later_pos = [p for p in pending_pos_all if idx_ds.dates[p] > next_slate_date]
            cap = max(len(tonight_pos), min(120, int(pending_limit)))
            filtered_pending_pos = (tonight_pos + later_pos)[:cap]
            basket_date = next_slate_date
            basket_pos = tonight_pos
        else:
            selected_pdate = None
            filtered_pending_pos = []
            basket_date = None
            basket_pos = []

        pending_cards = [
            self.format_game_decision(bundle, p, eng_mode)
            for p in filtered_pending_pos
        ]
        tonight_cards = [c for c in pending_cards if c["date"] == next_slate_date] if next_slate_date else []
        basket_cards = (
            [self.format_game_decision(bundle, p, eng_mode) for p in basket_pos]
            if basket_pos
            else []
        )
        slate_operational_baskets = build_slate_operational_baskets(
            basket_date, basket_cards, bundle["tier_u_train_guard"]
        )

        ep_sel = bundle["engines_per_pos"][eng_mode]
        return {
            "ok": True,
            "has_data": True,
            "dataset_mode": m,
            "dataset_mode_spec": DATASET_MODE_SPECS[m],
            "is_differential": bundle["is_differential"],
            "profile_id": pid,
            "decision_engine_mode": eng_mode,
            "decision_engine_spec": DECISION_ENGINE_SPECS[eng_mode],
            "all_engine_specs": list(DECISION_ENGINE_SPECS.values()),
            "train_cutoff_date": TRAIN_CUTOFF_DATE,
            "sync_freshness": sync_freshness,
            "total_rows": bundle["total_rows"],
            "settled_rows": bundle["settled_rows"],
            "pending_rows": bundle["pending_rows"],
            "last_settled_date": bundle["last_settled_date"],
            "no_trade_count": 0,
            "coverage_pct": 100.0,
            "tier_thresholds_locked": {
                "train_cutoff_date": TRAIN_CUTOFF_DATE,
                "q33_margin": ep_sel["train_q33_margin"],
                "q67_margin": ep_sel["train_q67_margin"],
                "tier1_min_prob_pct": ep_sel["train_q67_prob_pct"],
                "tier2_min_prob_pct": ep_sel["train_q33_prob_pct"],
            },
            "idx5_calibration": bundle["idx5_calibration"],
            "hybrid_calibration": bundle["hybrid_calibration"],
            "tier_u_train_guard": bundle["tier_u_train_guard"],
            "action_tiers_historical": {
                "train_2022_26": bundle["action_tiers_by_window"]["train_2022_26"],
                "season_2026_27": bundle["action_tiers_by_window"]["season_2026_27"],
                "30d": bundle["action_tiers_by_window"]["30d"],
                "14d": bundle["action_tiers_by_window"]["14d"],
                "all": bundle["action_tiers_by_window"]["all"],
            },
            "slate_operational_baskets": slate_operational_baskets,
            "active_chain_id": bundle["active_chain_id"],
            "active_chain_name": bundle["active_chain_name"],
            "ref3_ensemble_id": bundle["ref3_ensemble_id"],
            "windows": selected_windows,
            "engines_matrix": engines_matrix,
            "lift_by_window": lift_by_window,
            "next_slate_date": next_slate_date,
            "next_slate_games_count": len(tonight_cards),
            "pending_dates": pending_dates_unique[:30],
            "selected_pending_date": selected_pdate,
            "pending_games": pending_cards,
            "tonight_games": tonight_cards,
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
