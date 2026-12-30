"""
Leak-Free Intra-Season Pre-Game Team Strength (`PreGame_WinPct_Diff`), Configurable Smart `NO_TRADE` &
`MISMATCH_VETO` Gates, and 4-Pattern 5-Season Loss Autopsy Engine for `NBA-FILTER-PRIORITY`.

Strict Guarantees:
- Zero modification to the 94-column (`A..CP`) schema (`s01..s94`, `nXX`).
- Strict Zero-Leakage (`Game_Date_ET < Target_Game_Date_ET` within the same NBA season) for pre-game team Win%.
- Zero Kalshi coupling.
"""
from __future__ import annotations

import copy
import datetime
from collections import defaultdict
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .schema import DIFFERENTIAL_SIGNED_COL_KEYS

TEAM_MATCHUP_AR_AZ_ALL_COLS: frozenset[str] = frozenset(
    {
        "Channel_B_Score",
        "Channel_B_Sign",
        "Channel_C_Score",
        "Channel_C_Sign",
        "Channel_D_Score",
        "Channel_D_Sign",
        "BCD_Phase",
        "Net_BCD_Total",
        "Spread_C_vs_B",
        "Spread_Regime",
    }
)

TEAM_MATCHUP_REQUIRED_COLS: frozenset[str] = frozenset(
    {
        "Channel_B_Score",
        "Channel_C_Score",
        "Channel_D_Score",
        "BCD_Phase",
        "Net_BCD_Total",
        "Spread_C_vs_B",
        "Spread_Regime",
    }
)

# R2 Rule: Strictly signed differential player/team columns (`sign_range`) required for all 3 early steps (1..3)
# in differential modes (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`).
DIFFERENTIAL_EARLY_SIGN_RANGE_COLS: frozenset[str] = DIFFERENTIAL_SIGNED_COL_KEYS

# Team/Player differential columns (strictly excluding general sky/calendar columns and Spread_C_vs_B / Spread_Regime).
DIFFERENTIAL_TEAM_PLAYER_COLS: frozenset[str] = frozenset(
    set(DIFFERENTIAL_SIGNED_COL_KEYS)
    | {
        "Net_BCD_Total",
        "BCD_Phase",
        "Channel_B_Sign",
        "Channel_C_Sign",
        "Channel_D_Sign",
        "Polarity_Lock",
        "Interaction_Regime",
        "Hard_Soft_Regime",
        "Fast5_Polarity",
        "Outer5_Polarity",
        "Fast_Outer_Sync",
    }
)

ARENA_POLARITY_REQUIRED_COLS: frozenset[str] = frozenset(
    {
        "Ruler_Sync",
        "Polarity_Lock",
    }
)

DEFAULT_SIGNAL_GATES_CONFIG: Dict[str, Any] = {
    "no_trade_enabled": False,
    "quality_gate_enabled": False,
    "require_3of3": False,
    "min_purity_pct": 62.0,
    "mismatch_veto_enabled": False,
    "mismatch_min_team_games": 5,
    "mismatch_threshold_pct": 20.0,
}


def normalize_signal_gates_config(raw: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """
    Normalize signal gates config while strictly enforcing the global mandatory rule:
    `NO_TRADE = 0` (`100.0%` game coverage across all settled and PENDING games).
    """
    cfg = copy.deepcopy(DEFAULT_SIGNAL_GATES_CONFIG)
    if raw:
        if "min_purity_pct" in raw and raw["min_purity_pct"] is not None:
            cfg["min_purity_pct"] = round(max(50.0, min(95.0, float(raw["min_purity_pct"]))), 2)
        if "mismatch_min_team_games" in raw and raw["mismatch_min_team_games"] is not None:
            cfg["mismatch_min_team_games"] = max(1, min(30, int(raw["mismatch_min_team_games"])))
        if "mismatch_threshold_pct" in raw and raw["mismatch_threshold_pct"] is not None:
            cfg["mismatch_threshold_pct"] = round(max(5.0, min(60.0, float(raw["mismatch_threshold_pct"]))), 2)
    # Lock NO_TRADE = 0 (100% coverage mandatory)
    cfg["no_trade_enabled"] = False
    cfg["quality_gate_enabled"] = False
    cfg["require_3of3"] = False
    cfg["mismatch_veto_enabled"] = False
    return cfg


def nba_season_key_for_date(iso_dt: str) -> str:
    """Map an NBA `Game_Date_ET` (`YYYY-MM-DD`) to its canonical season key (`2022-23` .. `2026-27`)."""
    try:
        d = datetime.date.fromisoformat(str(iso_dt)[:10])
    except Exception:
        return "UNKNOWN"
    start_year = d.year if d.month >= 9 else d.year - 1
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def compute_intra_season_pregame_records(idx_ds: Any) -> List[Dict[str, Any]]:
    """
    Compute strictly leak-free (`Game_Date_ET < Target_Game_Date_ET` within the SAME NBA season)
    pre-game team Win/Loss records and `PreGame_WinPct_Diff = Home_WinPct - Away_WinPct`
    for every row position `0..total_daily-1` in `idx_ds` (including upcoming `PENDING` games).
    """
    n_total = int(idx_ds.total_daily)
    out: List[Dict[str, Any]] = [{} for _ in range(n_total)]
    team_rec: Dict[Tuple[str, str], List[int]] = defaultdict(lambda: [0, 0])

    for d_iso in idx_ds.unique_dates:
        positions = idx_ds.date_to_positions.get(d_iso, [])
        sk = nba_season_key_for_date(d_iso)

        # Phase 1: Snapshot strictly prior (< d_iso) intra-season records BEFORE settling any game on d_iso
        for pos in positions:
            gm = idx_ds.game_meta[pos]
            h_tri = str(gm.get("home_tricode") or "").upper()
            a_tri = str(gm.get("away_tricode") or "").upper()
            hw, hl = team_rec[(sk, h_tri)]
            aw, al = team_rec[(sk, a_tri)]
            hg = hw + hl
            ag = aw + al
            h_pct = round(hw / hg * 100.0, 2) if hg > 0 else None
            a_pct = round(aw / ag * 100.0, 2) if ag > 0 else None
            diff = round(h_pct - a_pct, 2) if (h_pct is not None and a_pct is not None) else None
            out[pos] = {
                "season": sk,
                "home_tricode": h_tri,
                "away_tricode": a_tri,
                "home_wins": hw,
                "home_losses": hl,
                "home_games": hg,
                "home_record": f"{hw}-{hl}",
                "home_win_pct": h_pct,
                "away_wins": aw,
                "away_losses": al,
                "away_games": ag,
                "away_record": f"{aw}-{al}",
                "away_win_pct": a_pct,
                "win_pct_diff": diff,  # Home_WinPct - Away_WinPct
                "both_min5_games": bool(hg >= 5 and ag >= 5),
            }

        # Phase 2: Settle finished games of d_iso into intra-season records for strictly future dates (> d_iso)
        for pos in positions:
            act = idx_ds.actual_dirs[pos]
            if act in ("UP", "DOWN"):
                gm = idx_ds.game_meta[pos]
                h_tri = str(gm.get("home_tricode") or "").upper()
                a_tri = str(gm.get("away_tricode") or "").upper()
                if h_tri and a_tri:
                    if act == "UP":
                        team_rec[(sk, h_tri)][0] += 1
                        team_rec[(sk, a_tri)][1] += 1
                    else:
                        team_rec[(sk, a_tri)][0] += 1
                        team_rec[(sk, h_tri)][1] += 1

    return out


def evaluate_signal_gates(
    predicted_dir: str,
    is_3of3: bool,
    confidence_pct: float,
    pregame_info: Optional[Mapping[str, Any]],
    gates_cfg: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    100.0% Coverage Signal Evaluator (`NO_TRADE = 0`):
    Every settled and PENDING game is strictly `ACTIONABLE` (`is_actionable = True`, `signal_status = "ACTIONABLE"`).
    Retains `3/3 vs 2/3` and pre-game intra-season mismatch purely as non-blocking analytical metadata.
    """
    cfg = normalize_signal_gates_config(gates_cfg)
    analytical_notes: List[str] = []
    is_mismatch_note = False
    is_weak_2of3 = not bool(is_3of3)
    is_low_purity = float(confidence_pct) < float(cfg["min_purity_pct"])

    pg = dict(pregame_info or {})
    diff = pg.get("win_pct_diff")
    hg = int(pg.get("home_games") or 0)
    ag = int(pg.get("away_games") or 0)
    min_g = int(cfg["mismatch_min_team_games"])
    m_th = float(cfg["mismatch_threshold_pct"])

    if diff is not None and hg >= min_g and ag >= min_g:
        d_val = float(diff)
        if (d_val >= m_th and predicted_dir == "DOWN") or (d_val <= -m_th and predicted_dir == "UP"):
            is_mismatch_note = True
            analytical_notes.append("CONTRA_SEASON_RECORD_NOTE")
    if is_weak_2of3:
        analytical_notes.append("VOTE_2OF3_METADATA")

    badge_fa = (
        "✅ پوشش ۱۰۰٪ (NO_TRADE = 0) · توافق کامل ۳/۳ ★"
        if is_3of3
        else "✅ پوشش ۱۰۰٪ (NO_TRADE = 0) · توافق اکثریت ۲/۳"
    )

    return {
        "signal_status": "ACTIONABLE",
        "is_actionable": True,
        "no_trade": False,
        "is_mismatch_veto": False,
        "is_mismatch_note": is_mismatch_note,
        "is_weak_2of3": is_weak_2of3,
        "is_low_purity": is_low_purity,
        "primary_reason": None,
        "reasons": [],
        "analytical_notes": analytical_notes,
        "badge_fa": badge_fa,
        "pregame_win_pct_diff": diff,
        "home_pre_record": pg.get("home_record", "0-0"),
        "away_pre_record": pg.get("away_record", "0-0"),
        "home_pre_win_pct": pg.get("home_win_pct"),
        "away_pre_win_pct": pg.get("away_win_pct"),
        "home_pre_games": hg,
        "away_pre_games": ag,
        "mismatch_eligible": bool(diff is not None and hg >= min_g and ag >= min_g),
    }


def _pct(num: int, den: int) -> float:
    return round(num / den * 100.0, 2) if den > 0 else 0.0


def build_loss_autopsy_payload(
    evaluated_records: Sequence[Mapping[str, Any]],
    total_settled_in_db: int,
    tr_member_meta: Sequence[Tuple[str, bool, List[str]]],
    fn_member_meta: Sequence[Tuple[str, bool, List[str]]],
) -> Dict[str, Any]:
    """
    Build the complete 4-Pattern 5-Season Loss Autopsy summary across `TRICODE`, `FULL_NAME`, and `DUAL`
    for Tab 5 UI and API reporting.
    """
    d_season = "2026-10-01"
    if evaluated_records:
        last_dt = str(evaluated_records[-1]["date"])
        try:
            ld = datetime.date.fromisoformat(last_dt[:10])
            sy = ld.year if ld.month >= 10 else ld.year - 1
            d_season = f"{sy:04d}-10-01"
        except Exception:
            d_season = "2026-10-01"

    recs_all = list(evaluated_records)
    recs_cur = [r for r in recs_all if str(r["date"]) >= d_season]

    def _pattern1(sub: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        out_p1: Dict[str, Any] = {}
        for mode in ("TRICODE", "FULL_NAME", "DUAL"):
            tot = wins = losses = 0
            loss_2of3 = 0
            g_3of3 = w_3of3 = g_2of3 = w_2of3 = 0
            loss_lt = {60: 0, 62: 0, 65: 0}
            loss_weak_or = {60: 0, 62: 0, 65: 0}
            for r in sub:
                if mode == "TRICODE":
                    is_3 = bool(r["tr_is_3of3"])
                    conf = float(r["tr_conf"])
                    is_win = bool(r["tr_win"])
                elif mode == "FULL_NAME":
                    is_3 = bool(r["fn_is_3of3"])
                    conf = float(r["fn_conf"])
                    is_win = bool(r["fn_win"])
                else:
                    if r["tr_dir"] != r["fn_dir"]:
                        continue
                    is_3 = bool(r["tr_is_3of3"] and r["fn_is_3of3"])
                    conf = (float(r["tr_conf"]) + float(r["fn_conf"])) / 2.0
                    is_win = bool(r["tr_win"])

                tot += 1
                if is_3:
                    g_3of3 += 1
                    if is_win:
                        w_3of3 += 1
                else:
                    g_2of3 += 1
                    if is_win:
                        w_2of3 += 1

                if is_win:
                    wins += 1
                else:
                    losses += 1
                    if not is_3:
                        loss_2of3 += 1

                for th in (60, 62, 65):
                    if (not is_win) and conf < th:
                        loss_lt[th] += 1
                    if (not is_win) and ((not is_3) or conf < th):
                        loss_weak_or[th] += 1

            out_p1[mode] = {
                "games": tot,
                "wins": wins,
                "losses": losses,
                "win_rate_pct": _pct(wins, tot),
                "tier_3of3_win_rate_pct": _pct(w_3of3, g_3of3),
                "tier_2of3_win_rate_pct": _pct(w_2of3, g_2of3),
                "losses_2of3": loss_2of3,
                "loss_share_2of3_pct": _pct(loss_2of3, losses),
                "losses_lt_60": loss_lt[60],
                "loss_share_lt_60_pct": _pct(loss_lt[60], losses),
                "losses_lt_62": loss_lt[62],
                "loss_share_lt_62_pct": _pct(loss_lt[62], losses),
                "losses_lt_65": loss_lt[65],
                "loss_share_lt_65_pct": _pct(loss_lt[65], losses),
                "losses_2of3_or_lt_62": loss_weak_or[62],
                "loss_share_2of3_or_lt_62_pct": _pct(loss_weak_or[62], losses),
            }
        return out_p1

    # Pattern 2: Same-Night Clone Trap across multi-game nights
    by_date: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for r in recs_all:
        by_date[str(r["date"])].append(r)
    multi_nights = {d: arr for d, arr in by_date.items() if len(arr) >= 2}
    mixed_nights = {d: arr for d, arr in multi_nights.items() if len({x["actual_dir"] for x in arr}) == 2}

    def _clone_metrics(pred_getter, mask_getter=None) -> Dict[str, Any]:
        unidir_multi = unidir_mixed = dup_multi = dup_mixed = unidir_mixed_losses = tot_losses = 0
        elig_multi = elig_mixed = 0
        for r in recs_all:
            pd = pred_getter(r)
            if pd is not None and pd != r["actual_dir"]:
                tot_losses += 1
        for d, arr in multi_nights.items():
            preds = [pred_getter(x) for x in arr if pred_getter(x) is not None]
            if len(preds) < 2:
                continue
            elig_multi += 1
            is_mixed = d in mixed_nights
            if is_mixed:
                elig_mixed += 1
            if len(set(preds)) == 1:
                unidir_multi += 1
                if is_mixed:
                    unidir_mixed += 1
                    unidir_mixed_losses += sum(
                        1 for x in arr if pred_getter(x) is not None and pred_getter(x) != x["actual_dir"]
                    )
            if mask_getter is not None:
                masks = [mask_getter(x) for x in arr if mask_getter(x) is not None]
                if len(masks) >= 2 and len(set(masks)) < len(masks):
                    dup_multi += 1
                    if is_mixed:
                        dup_mixed += 1
        return {
            "multi_game_nights": elig_multi,
            "mixed_actual_nights": elig_mixed,
            "mixed_share_of_multi_nights_pct": _pct(elig_mixed, elig_multi),
            "unidirectional_multi_nights": unidir_multi,
            "unidirectional_multi_pct": _pct(unidir_multi, elig_multi),
            "unidirectional_on_mixed_nights": unidir_mixed,
            "unidirectional_on_mixed_pct": _pct(unidir_mixed, elig_mixed),
            "duplicate_pool_multi_nights": dup_multi,
            "duplicate_pool_multi_pct": _pct(dup_multi, elig_multi),
            "duplicate_pool_mixed_nights": dup_mixed,
            "duplicate_pool_mixed_pct": _pct(dup_mixed, elig_mixed),
            "losses_in_unidirectional_mixed_nights": unidir_mixed_losses,
            "share_of_total_losses_pct": _pct(unidir_mixed_losses, tot_losses),
        }

    tr_has_ar_az_all = all(m[1] for m in tr_member_meta) if tr_member_meta else False
    fn_has_ar_az_all = all(m[1] for m in fn_member_meta) if fn_member_meta else False

    pattern2 = {
        "multi_game_nights_total": len(multi_nights),
        "mixed_actual_nights_total": len(mixed_nights),
        "mixed_actual_nights_pct": _pct(len(mixed_nights), len(multi_nights)),
        "tricode_all_members_have_ar_az": tr_has_ar_az_all,
        "fullname_all_members_have_ar_az": fn_has_ar_az_all,
        "pure_sky_no_ar_az_benchmark": _clone_metrics(
            lambda r: r.get("sky_dir"),
            lambda r: r.get("sky_mask"),
        ),
        "tricode_active": _clone_metrics(lambda r: r["tr_dir"]),
        "fullname_active": _clone_metrics(lambda r: r["fn_dir"]),
        "dual_agree": _clone_metrics(lambda r: r["tr_dir"] if r["tr_dir"] == r["fn_dir"] else None),
        "members_ar_az_audit": [
            {"mode": "TRICODE", "chain_id": cid, "has_ar_az": has_m, "columns": cols}
            for cid, has_m, cols in tr_member_meta
        ]
        + [
            {"mode": "FULL_NAME", "chain_id": cid, "has_ar_az": has_m, "columns": cols}
            for cid, has_m, cols in fn_member_meta
        ],
    }

    # Pattern 3: Regime tables (Ruler_Sync, Spread_Regime, BCD_Phase, DAY)
    def _shared_regime_table(field_key: str) -> List[Dict[str, Any]]:
        bmap: Dict[str, Dict[str, int]] = defaultdict(
            lambda: {
                "games": 0,
                "up": 0,
                "dn": 0,
                "tr_w": 0,
                "tr_l": 0,
                "fn_w": 0,
                "fn_l": 0,
                "dual_g": 0,
                "dual_w": 0,
                "dual_l": 0,
            }
        )
        for r in recs_all:
            k = str(r.get(field_key) or "UNKNOWN")
            b = bmap[k]
            b["games"] += 1
            if r["actual_dir"] == "UP":
                b["up"] += 1
            else:
                b["dn"] += 1
            if r["tr_win"]:
                b["tr_w"] += 1
            else:
                b["tr_l"] += 1
            if r["fn_win"]:
                b["fn_w"] += 1
            else:
                b["fn_l"] += 1
            if r["tr_dir"] == r["fn_dir"]:
                b["dual_g"] += 1
                if r["tr_win"]:
                    b["dual_w"] += 1
                else:
                    b["dual_l"] += 1
        return [
            {
                "regime": k,
                "games": b["games"],
                "actual_up_wins": b["up"],
                "actual_up_pct": _pct(b["up"], b["games"]),
                "actual_down_wins": b["dn"],
                "actual_down_pct": _pct(b["dn"], b["games"]),
                "tricode_win_rate_pct": _pct(b["tr_w"], b["games"]),
                "tricode_loss_rate_pct": _pct(b["tr_l"], b["games"]),
                "tricode_losses": b["tr_l"],
                "fullname_win_rate_pct": _pct(b["fn_w"], b["games"]),
                "fullname_loss_rate_pct": _pct(b["fn_l"], b["games"]),
                "fullname_losses": b["fn_l"],
                "dual_games": b["dual_g"],
                "dual_win_rate_pct": _pct(b["dual_w"], b["dual_g"]),
                "dual_loss_rate_pct": _pct(b["dual_l"], b["dual_g"]),
            }
            for k, b in sorted(bmap.items(), key=lambda kv: -kv[1]["games"])
        ]

    def _mode_regime_table(tr_field: str, fn_field: str) -> Dict[str, List[Dict[str, Any]]]:
        res_m: Dict[str, List[Dict[str, Any]]] = {}
        for mode_k, f_key, win_key in (("TRICODE", tr_field, "tr_win"), ("FULL_NAME", fn_field, "fn_win")):
            bmap: Dict[str, Dict[str, int]] = defaultdict(
                lambda: {"games": 0, "up": 0, "dn": 0, "w": 0, "l": 0, "dg": 0, "dw": 0, "dl": 0}
            )
            for r in recs_all:
                k = str(r.get(f_key) or "UNKNOWN")
                b = bmap[k]
                b["games"] += 1
                if r["actual_dir"] == "UP":
                    b["up"] += 1
                else:
                    b["dn"] += 1
                if r[win_key]:
                    b["w"] += 1
                else:
                    b["l"] += 1
                if r["tr_dir"] == r["fn_dir"]:
                    b["dg"] += 1
                    if r[win_key]:
                        b["dw"] += 1
                    else:
                        b["dl"] += 1
            res_m[mode_k] = [
                {
                    "regime": k,
                    "games": b["games"],
                    "actual_up_wins": b["up"],
                    "actual_up_pct": _pct(b["up"], b["games"]),
                    "actual_down_wins": b["dn"],
                    "actual_down_pct": _pct(b["dn"], b["games"]),
                    "model_win_rate_pct": _pct(b["w"], b["games"]),
                    "model_loss_rate_pct": _pct(b["l"], b["games"]),
                    "model_losses": b["l"],
                    "dual_games": b["dg"],
                    "dual_win_rate_pct": _pct(b["dw"], b["dg"]),
                    "dual_loss_rate_pct": _pct(b["dl"], b["dg"]),
                }
                for k, b in sorted(bmap.items(), key=lambda kv: -kv[1]["games"])
            ]
        return res_m

    pattern3 = {
        "ruler_sync": _shared_regime_table("ruler_sync"),
        "spread_regime": _mode_regime_table("tr_spread_regime", "fn_spread_regime"),
        "bcd_phase": _mode_regime_table("tr_bcd_phase", "fn_bcd_phase"),
        "weekday": _shared_regime_table("day"),
    }

    # Pattern 4: Pre-Game Intra-Season Win% Mismatch Contra-Signals (>=20% and >=25%, min_games >= 5)
    def _pattern4(sub: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        out_p4: Dict[str, Any] = {}
        for mode in ("TRICODE", "FULL_NAME", "DUAL"):
            tot_g = tot_l = min5_g = min5_l = 0
            acc = {
                th: {"cg": 0, "cw": 0, "cl": 0, "pg": 0, "pw": 0}
                for th in (20, 25)
            }
            for r in sub:
                if mode == "TRICODE":
                    p_dir = r["tr_dir"]
                    is_win = bool(r["tr_win"])
                elif mode == "FULL_NAME":
                    p_dir = r["fn_dir"]
                    is_win = bool(r["fn_win"])
                else:
                    if r["tr_dir"] != r["fn_dir"]:
                        continue
                    p_dir = r["tr_dir"]
                    is_win = bool(r["tr_win"])

                tot_g += 1
                if not is_win:
                    tot_l += 1

                pg = r["pregame"]
                hg = int(pg.get("home_games") or 0)
                ag = int(pg.get("away_games") or 0)
                diff = pg.get("win_pct_diff")
                if hg >= 5 and ag >= 5 and diff is not None:
                    min5_g += 1
                    if not is_win:
                        min5_l += 1
                    d_val = float(diff)
                    for th in (20, 25):
                        if abs(d_val) >= th:
                            is_contra = (d_val >= th and p_dir == "DOWN") or (d_val <= -th and p_dir == "UP")
                            if is_contra:
                                acc[th]["cg"] += 1
                                if is_win:
                                    acc[th]["cw"] += 1
                                else:
                                    acc[th]["cl"] += 1
                            else:
                                acc[th]["pg"] += 1
                                if is_win:
                                    acc[th]["pw"] += 1

            m_dict: Dict[str, Any] = {
                "total_games": tot_g,
                "total_losses": tot_l,
                "min5_eligible_games": min5_g,
                "min5_eligible_losses": min5_l,
            }
            for th in (20, 25):
                a = acc[th]
                m_dict[f"diff_{th}"] = {
                    "contra_games": a["cg"],
                    "contra_wins": a["cw"],
                    "contra_losses": a["cl"],
                    "contra_win_rate_pct": _pct(a["cw"], a["cg"]),
                    "contra_loss_rate_pct": _pct(a["cl"], a["cg"]),
                    "share_of_all_losses_pct": _pct(a["cl"], tot_l),
                    "share_of_min5_losses_pct": _pct(a["cl"], min5_l),
                    "pro_stronger_games": a["pg"],
                    "pro_stronger_wins": a["pw"],
                    "pro_stronger_win_rate_pct": _pct(a["pw"], a["pg"]),
                }
            out_p4[mode] = m_dict
        return out_p4

    return {
        "meta": {
            "total_settled_in_db": total_settled_in_db,
            "opening_night_seed_games": max(0, total_settled_in_db - len(recs_all)),
            "evaluated_5season_games": len(recs_all),
            "evaluated_current_season_games": len(recs_cur),
            "evaluated_train_4season_games": len(recs_all) - len(recs_cur),
            "current_season_start": d_season,
        },
        "pattern1_all_5seasons": _pattern1(recs_all),
        "pattern1_current_season": _pattern1(recs_cur),
        "pattern2_same_night_clone_trap": pattern2,
        "pattern3_regimes_5seasons": pattern3,
        "pattern4_all_5seasons": _pattern4(recs_all),
        "pattern4_current_season": _pattern4(recs_cur),
    }
