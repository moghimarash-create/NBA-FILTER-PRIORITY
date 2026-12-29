"""
Leak-Free Pre-Game Technical Strength Engine (`IDX_5_FORM`), 3-Way Decision Engine
(`HYBRID_ASTRO_FORM`, `PURE_ASTRO_94`, `CONTROL_FORM_ONLY`), and 100.0% Coverage (`NO_TRADE = 0`)
Train-Locked Monotonic 3-Tier (`Tier 1 / 2 / 3`) Walk-Forward & PENDING Decision Desk.

Strict Anti-Leakage Guarantees:
- Team states (`Pythagorean exp=13.91` with Bayesian shrinkage, Host Home Win% vs Visitor Road Win%,
  Rolling 15-Game Form & Net Point Differential, Rest & Back-to-Back `1 day rest` penalty) are
  snapshotted STRICTLY BEFORE updating with any game played on `Target_Date_ET`
  (`Game_Date_ET < Target_Date_ET`, O(1) per team per game).
- Feature standardization (`mean`, `std`), logistic calibration weights, and 3-Tier confidence
  thresholds (`q33`, `q67` on `|Model_Prob_UP - 0.50|`) are fitted and locked EXCLUSIVELY on the
  4 Training Seasons (`Game_Date_ET < "2026-10-01"`), guaranteeing `Selection Bias = 0` on
  Blind OOS `2026-27`, `30d`, and `14d`.
- Zero `NO_TRADE`: 100.0% of settled and `PENDING` games receive a deterministic `UP` (Home Win)
  or `DOWN` (Away Win) direction (`N_predicted == N_settled`, `Tier 1 + Tier 2 + Tier 3 == N`).
"""
from __future__ import annotations

import bisect
import collections
import datetime
import math
import threading
import time
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

from .asset_config import (
    DATASET_MODE_SPECS,
    DECISION_ENGINE_MODES,
    DECISION_ENGINE_SPECS,
    DEFAULT_DATASET_MODE,
    DEFAULT_DECISION_ENGINE_MODE,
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


def _logit(p: float) -> float:
    pc = max(1e-6, min(1.0 - 1e-6, float(p)))
    return math.log(pc / (1.0 - pc))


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
    Cached coordinator computing `IDX_5_FORM` + 3 Decision Engine calibrations + 5-window
    Walk-Forward 3-Tier matrices + Upcoming `PENDING` Decision Desk for all 5 `DatasetMode`s.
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
        astro_signed_scores: List[float] = [0.0] * n_total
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
                # Opening slate of season 1 (`Game_Date_ET` has 0 prior games): neutral prior, deterministic UP
                astro_pred_dirs[pos] = "UP"
                astro_signed_scores[pos] = 1e-4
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
            mem_aligned_excess_sum = 0.0
            for m_idx, m_obj in enumerate(members_raw):
                m_up = int(m_obj.get("up_count") or 0)
                m_dn = int(m_obj.get("down_count") or 0)
                m_tot = int(m_obj.get("final_count") or (m_up + m_dn))
                m_p_up = (m_up + 1.5) / (m_tot + 3.0)
                m_aligned_p = m_p_up if p_dir == "UP" else (1.0 - m_p_up)
                mem_aligned_excess_sum += max(0.0, m_aligned_p - 0.50)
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

            mean_mem_excess = mem_aligned_excess_sum / max(1, len(members_raw))
            pool_p_up = (up_c + 2.0) / (fin_n + 4.0)
            pool_aligned_excess = max(0.0, (pool_p_up - 0.50) if p_dir == "UP" else (0.50 - pool_p_up))
            depth_bonus = 0.014 * min(3.5, math.log1p(fin_n))
            unanimous_bonus = 0.075 if unanimous else 0.015

            raw_mag = max(
                1e-4,
                0.48 * pool_aligned_excess + 0.38 * mean_mem_excess + unanimous_bonus + depth_bonus,
            )
            signed_z = raw_mag if p_dir == "UP" else -raw_mag

            aligned_c = up_c if p_dir == "UP" else dn_c
            conf_pct = round(aligned_c / fin_n * 100.0, 1) if fin_n > 0 else 50.0

            astro_pred_dirs[pos] = p_dir
            astro_signed_scores[pos] = signed_z
            astro_up_counts[pos] = up_c
            astro_dn_counts[pos] = dn_c
            astro_fin_counts[pos] = fin_n
            astro_agree_counts[pos] = ag_c
            astro_tot_members[pos] = tot_m
            astro_is_3of3[pos] = unanimous
            astro_member_votes[pos] = m_votes_compact
            astro_raw_conf_pct[pos] = conf_pct

        # Calibrate PURE_ASTRO_94 positive temperature on Train `< 2026-10-01` (preserving 100% astro direction)
        y_train = [1 if idx_ds.actual_dirs[p] == "UP" else 0 for p in train_positions]
        if len(train_positions) >= 8:
            _, astro_w = _fit_logistic_l2(
                [[astro_signed_scores[p]] for p in train_positions],
                y_train,
                l2_reg=2.0,
                include_intercept=False,
                min_feature_weight=0.60,
            )
            alpha_astro = min(4.5, max(0.60, astro_w[0]))
        else:
            alpha_astro = 1.60

        # Calibrate HYBRID_ASTRO_FORM strictly on Train `< 2026-10-01`:
        # Combines IDX_5_FORM log-odds + Astro twin score + Close-Game Astro tie-breaker!
        tau_close = 0.42
        x_hybrid_train: List[Tuple[float, float, float]] = []
        for p in train_positions:
            zf = form_logits[p]
            za = alpha_astro * astro_signed_scores[p]
            closeness = math.exp(-((zf / tau_close) ** 2))
            x_hybrid_train.append((zf, za, closeness * za))

        if len(train_positions) >= 8:
            hyb_b0, hyb_w = _fit_logistic_l2(
                x_hybrid_train,
                y_train,
                l2_reg=3.0,
                include_intercept=True,
            )
            w_form_hyb = max(0.55, hyb_w[0])
            w_astro_hyb = max(0.15, hyb_w[1])
            w_close_hyb = max(0.35, hyb_w[2])
        else:
            hyb_b0 = 0.0
            w_form_hyb = 0.92
            w_astro_hyb = 0.25
            w_close_hyb = 0.45

        # Compute calibrated probabilities, directions (`NO_TRADE = 0`), & Train-locked 3-Tier labels for all 3 engines
        engines_per_pos: Dict[DecisionEngineMode, Dict[str, Any]] = {}

        for eng_mode in DECISION_ENGINE_MODES:
            probs_up: List[float] = [0.50] * n_total
            preds: List[str] = ["UP"] * n_total
            margins: List[float] = [0.0] * n_total

            for pos in range(n_total):
                zf = form_logits[pos]
                za = alpha_astro * astro_signed_scores[pos]
                # Deterministic leak-free tie-jitter (1e-11) strictly from prior historical counts (< Target_Date_ET)
                jitter = 1e-11 * (
                    (astro_up_counts[pos] * 13 + astro_fin_counts[pos] * 7 + prior_counts[pos]) % 997
                )

                if eng_mode == "CONTROL_FORM_ONLY":
                    p_up = form_probs_up[pos]
                    pred = "UP" if p_up >= 0.50 else "DOWN"
                elif eng_mode == "PURE_ASTRO_94":
                    p_up = _sigmoid(za)
                    pred = astro_pred_dirs[pos]
                else:  # HYBRID_ASTRO_FORM
                    closeness = math.exp(-((zf / tau_close) ** 2))
                    z_hyb = hyb_b0 + w_form_hyb * zf + w_astro_hyb * za + w_close_hyb * (closeness * za)
                    p_up = _sigmoid(z_hyb)
                    pred = "UP" if p_up >= 0.50 else "DOWN"

                probs_up[pos] = p_up
                preds[pos] = pred
                margins[pos] = abs(p_up - 0.50) + jitter

            q33, q67 = _compute_train_locked_tier_thresholds(margins, train_positions)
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
                "alpha_astro": round(alpha_astro, 5),
                "tau_close_game": tau_close,
                "intercept": round(hyb_b0, 5),
                "w_form": round(w_form_hyb, 5),
                "w_astro": round(w_astro_hyb, 5),
                "w_close_tiebreak": round(w_close_hyb, 5),
            },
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
        """Build complete single-game decision card across `selected_engine` + all 3 engines for comparison."""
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
            "idx_5_form": form_meta,
            "astro_twins": {
                "astro_predicted_dir": astro["pred_dirs"][pos],
                "up_twins": astro["up_counts"][pos],
                "down_twins": astro["dn_counts"][pos],
                "total_twins": astro["fin_counts"][pos],
                "raw_purity_pct": astro["raw_conf_pct"][pos],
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
        side-by-side 3-engine Lift comparison, and Upcoming `PENDING` Games Decision Desk in tip-off order.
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
        elif req_pdate and req_pdate in pending_dates_unique:
            selected_pdate = req_pdate
            filtered_pending_pos = [p for p in pending_pos_all if idx_ds.dates[p] == req_pdate]
        elif next_slate_date is not None:
            selected_pdate = next_slate_date
            # Include tonight's full slate + preview of upcoming games up to `pending_limit` if requested
            tonight_pos = [p for p in pending_pos_all if idx_ds.dates[p] == next_slate_date]
            later_pos = [p for p in pending_pos_all if idx_ds.dates[p] > next_slate_date]
            cap = max(len(tonight_pos), min(120, int(pending_limit)))
            filtered_pending_pos = (tonight_pos + later_pos)[:cap]
        else:
            selected_pdate = None
            filtered_pending_pos = []

        pending_cards = [
            self.format_game_decision(bundle, p, eng_mode)
            for p in filtered_pending_pos
        ]
        tonight_cards = [c for c in pending_cards if c["date"] == next_slate_date] if next_slate_date else []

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
