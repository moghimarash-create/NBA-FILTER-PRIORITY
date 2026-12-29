"""
NBA Nightly Signal & Combo Candidate Board (Tab 2) and Direct Statistical Head-to-Head
`FULL_NAME` vs `TRICODE` + 2-Leg/3-Leg `3/3` Combo Simulator & 30-Team Audit Report (Tab 5).

100% Database-Driven, Zero Kalshi Coupling, Strict Zero-Leakage (`Game_Date_ET < Target_Game_Date_ET`).
"""
from __future__ import annotations

import datetime
import io
import itertools
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from .asset_config import FULLNAME_PROFILE_ID, SERVICE_CODE, TRICODE_PROFILE_ID
from .nba_arenas_config import list_all_30_teams_audit
from .nba_autopsy_gates import (
    TEAM_MATCHUP_AR_AZ_ALL_COLS,
    build_loss_autopsy_payload,
    evaluate_signal_gates,
    normalize_signal_gates_config,
)
from .smart_narrowing import ALL_ENSEMBLE_CHAIN_IDS, SmartNarrowingEngine, _IndexedDataset, resolve_ensemble_id_for_mode
from .storage import StorageManager

_LOSS_AUTOPSY_CACHE: Dict[Tuple[Any, ...], Dict[str, Any]] = {}


def _eval_mode_game(
    smart_engine: SmartNarrowingEngine,
    profile_id: str,
    pq_mtime: int,
    idx_ds: _IndexedDataset,
    pos: int,
    init_pool: int,
    active_chain: Dict[str, Any],
    chains_for_mode: Sequence[Dict[str, Any]],
    ref3_pack: Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]],
    gates_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate a single game position `pos` in a given gematria mode (`FULL_NAME` or `TRICODE`) leak-free."""
    gm = idx_ds.game_meta[pos]
    mode = idx_ds.gematria_mode
    ref3_spec, ref3_members, ref3_empty = ref3_pack

    # Evaluate the 3 reference formulas (پایه ۱ + کشف ۱ + کشف ۲) for exact 3/3 vs 2/3 consensus
    ref3_detail = smart_engine._evaluate_ensemble_at_pos(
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
    member_votes = [
        {
            "short_label": m["short_label"],
            "predicted_dir": m["predicted_dir"],
            "confidence_pct": m["confidence_pct"],
            "final_count": m["final_count"],
        }
        for m in ref3_detail["ensemble_meta"]["members"]
    ]

    cid = str(active_chain.get("id") or "")
    norm_ens = resolve_ensemble_id_for_mode(cid, mode) if active_chain.get("is_ensemble") else None
    if norm_ens and norm_ens in ALL_ENSEMBLE_CHAIN_IDS:
        if norm_ens == ref3_spec["id"]:
            ev = ref3_detail
        else:
            e_spec, e_members, e_empty = smart_engine._resolve_ensemble_members(norm_ens, mode, chains_for_mode)
            ev = smart_engine._evaluate_ensemble_at_pos(
                profile_id=profile_id,
                pq_mtime=pq_mtime,
                idx_ds=idx_ds,
                target_pos=pos,
                initial_pool_mask=init_pool,
                ens_spec=e_spec,
                compiled_members=e_members,
                empty_slots=e_empty,
                use_cache=True,
                build_details=False,
            )
        agree_cnt = int(ev["agree_count"])
        tot_mem = int(ev["total_members"])
        is_3of3 = bool(ev["is_unanimous"])
    else:
        resolved_steps = smart_engine._resolve_chain_steps(
            active_chain.get("steps") or [],
            is_differential=idx_ds.is_differential,
        )
        safe_min = max(1, int(active_chain.get("min_samples") or 5))
        ev = smart_engine._evaluate_day_narrowing(
            idx_ds=idx_ds,
            target_pos=pos,
            initial_pool_mask=init_pool,
            resolved_chain=resolved_steps,
            safe_min=safe_min,
            max_cap=active_chain.get("max_cap"),
            order_mode=str(active_chain.get("order_mode") or "priority"),
            record_trace=False,
        )
        agree_cnt = int(ref3_detail["agree_count"])
        tot_mem = int(ref3_detail["total_members"])
        is_3of3 = bool(ref3_detail["is_unanimous"] and ev["predicted_dir"] == ref3_detail["predicted_dir"])

    pred_dir = ev["predicted_dir"]
    up_c = int(ev["up_count"])
    dn_c = int(ev["down_count"])
    fin_n = int(ev["final_count"])
    aligned_c = up_c if pred_dir == "UP" else dn_c
    conf_pct = round(aligned_c / fin_n * 100.0, 1) if fin_n > 0 else 50.0

    pg_info = idx_ds.pregame_records[pos]
    signal_gate = evaluate_signal_gates(
        predicted_dir=pred_dir,
        is_3of3=is_3of3,
        confidence_pct=conf_pct,
        pregame_info=pg_info,
        gates_cfg=gates_cfg,
    )

    act_dir = idx_ds.actual_dirs[pos]
    if act_dir in ("UP", "DOWN"):
        outcome = "WIN" if pred_dir == act_dir else "LOSS"
    else:
        outcome = "PENDING"

    return {
        "gematria_mode": mode,
        "chain_id": cid,
        "chain_name": str(active_chain.get("name") or cid),
        "deg1": gm["deg1"],
        "deg2": gm["deg2"],
        "deg3": gm["deg3"],
        "home_gem": gm["home_gem"],
        "away_gem": gm["away_gem"],
        "combined_gem": gm["combined_gem"],
        "predicted_dir": pred_dir,
        "predicted_team_tricode": gm["home_tricode"] if pred_dir == "UP" else gm["away_tricode"],
        "predicted_team_full_name": gm["home_full_name"] if pred_dir == "UP" else gm["away_full_name"],
        "predicted_label_fa": (
            f"برد میزبان ({gm['home_tricode']})" if pred_dir == "UP" else f"برد میهمان ({gm['away_tricode']})"
        ),
        "confidence_pct": conf_pct,
        "up_count": up_c,
        "down_count": dn_c,
        "final_count": fin_n,
        "agree_count": agree_cnt,
        "total_members": tot_mem,
        "vote_label": f"{agree_cnt}/{tot_mem}",
        "consensus_tier": "3/3" if is_3of3 else "2/3",
        "is_3of3": is_3of3,
        "outcome": outcome,
        "member_votes": member_votes,
        "signal_gate": signal_gate,
        "pregame": pg_info,
    }


def _build_combo_ticket(legs: Sequence[Dict[str, Any]], leg_count: int) -> Optional[Dict[str, Any]]:
    if len(legs) < leg_count:
        return None
    chosen = list(legs[:leg_count])
    prob = 1.0
    outcomes: List[str] = []
    for lg in chosen:
        c = max(0.01, min(0.99, float(lg.get("confidence_pct") or 50.0) / 100.0))
        prob *= c
        outcomes.append(str(lg.get("outcome") or "PENDING"))

    comb_prob_pct = round(prob * 100.0, 2)
    breakeven_odds = round(100.0 / comb_prob_pct, 2) if comb_prob_pct > 0 else None

    if all(o == "WIN" for o in outcomes):
        combo_outcome = "WIN"
    elif any(o == "LOSS" for o in outcomes):
        combo_outcome = "LOSS"
    else:
        combo_outcome = "PENDING"

    return {
        "leg_count": leg_count,
        "title": f"سبد کمبوی {leg_count}تایی پیشنهادی شب (سیگنال خالص ۳/۳ ★)",
        "legs": chosen,
        "combined_empirical_prob_pct": comb_prob_pct,
        "breakeven_decimal_odds": breakeven_odds,
        "outcome": combo_outcome,
    }


def build_nightly_signal_board(
    storage: StorageManager,
    smart_engine: SmartNarrowingEngine,
    target_date: Optional[str] = None,
    fullname_chain_id: Optional[str] = None,
    tricode_chain_id: Optional[str] = None,
    gates_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Tab 2 Nightly Signal Board & Combo Candidates:
    Evaluates ALL NBA games of `target_date` side-by-side in `FULL_NAME` and `TRICODE`,
    exposing stadium, `ASC/MC`, `DEG1/DEG2/DEG3`, predicted winner (`UP`=Home, `DOWN`=Away),
    `3/3` vs `2/3` consensus, Smart `NO_TRADE` / `MISMATCH_VETO` gates, and highlighted nightly
    combo baskets built exclusively from Actionable `3/3` games.
    """
    t0 = time.perf_counter()
    gates_cfg = normalize_signal_gates_config(gates_config or storage.load_signal_gates_config())
    fn_pq = storage.parquet_path(FULLNAME_PROFILE_ID)
    tr_pq = storage.parquet_path(TRICODE_PROFILE_ID)

    has_fn = fn_pq.exists()
    has_tr = tr_pq.exists()
    if not has_fn and not has_tr:
        return {
            "ok": True,
            "has_data": False,
            "target_date": target_date or "",
            "gates_config": gates_cfg,
            "games": [],
            "combo_baskets": {},
            "summary": {"total_games": 0},
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    fn_ds = smart_engine._get_indexed(FULLNAME_PROFILE_ID, fn_pq, timeframe="FULL_NAME") if has_fn else None
    tr_ds = smart_engine._get_indexed(TRICODE_PROFILE_ID, tr_pq, timeframe="TRICODE") if has_tr else None
    primary_ds = fn_ds or tr_ds
    assert primary_ds is not None

    if target_date and target_date.strip():
        resolved_date = primary_ds.resolve_nearest_date(target_date.strip())
    elif primary_ds.pending_positions:
        resolved_date = primary_ds.dates[primary_ds.pending_positions[0]]
    else:
        resolved_date = primary_ds.resolve_nearest_date(None)

    fn_state = storage.load_chains_state("FULL_NAME")
    tr_state = storage.load_chains_state("TRICODE")
    fn_chain = (
        next((c for c in fn_state["chains"] if c["id"] == fullname_chain_id), fn_state["active_chain"])
        if fullname_chain_id
        else fn_state["active_chain"]
    )
    tr_chain = (
        next((c for c in tr_state["chains"] if c["id"] == tricode_chain_id), tr_state["active_chain"])
        if tricode_chain_id
        else tr_state["active_chain"]
    )

    fn_mtime = fn_pq.stat().st_mtime_ns if has_fn else 0
    tr_mtime = tr_pq.stat().st_mtime_ns if has_tr else 0

    fn_ref3 = (
        smart_engine._resolve_ensemble_members("ens_ref3_aligned", "FULL_NAME", fn_state["chains"])
        if fn_ds
        else None
    )
    tr_ref3 = (
        smart_engine._resolve_ensemble_members("tricode_ens_ref3_aligned", "TRICODE", tr_state["chains"])
        if tr_ds
        else None
    )

    fn_init_pool = fn_ds.walk_forward_pool_mask(resolved_date, include_today=False) if fn_ds else 0
    tr_init_pool = tr_ds.walk_forward_pool_mask(resolved_date, include_today=False) if tr_ds else 0

    fn_positions = fn_ds.date_to_positions.get(resolved_date, []) if fn_ds else []
    tr_positions = tr_ds.date_to_positions.get(resolved_date, []) if tr_ds else []

    # Collect union of game_ids on resolved_date preserving tip-off order
    ordered_gids: List[str] = []
    seen_gids: set[str] = set()
    for ds_cur, pos_list in ((fn_ds, fn_positions), (tr_ds, tr_positions)):
        if ds_cur is None:
            continue
        for p in pos_list:
            gid = ds_cur.game_ids[p]
            if gid not in seen_gids:
                seen_gids.add(gid)
                ordered_gids.append(gid)

    games_out: List[Dict[str, Any]] = []
    fn_3of3_legs: List[Dict[str, Any]] = []
    tr_3of3_legs: List[Dict[str, Any]] = []
    dual_3of3_legs: List[Dict[str, Any]] = []

    fn_settled_total = 0
    fn_settled_wins = 0
    fn_act_count = 0
    fn_nt_count = 0
    fn_veto_count = 0
    fn_act_settled = 0
    fn_act_wins = 0

    tr_settled_total = 0
    tr_settled_wins = 0
    tr_act_count = 0
    tr_nt_count = 0
    tr_veto_count = 0
    tr_act_settled = 0
    tr_act_wins = 0

    dual_agree_count = 0
    dual_3of3_count = 0
    dual_actionable_count = 0

    for gid in ordered_gids:
        fn_pos = fn_ds.game_id_to_pos.get(gid) if fn_ds else None
        tr_pos = tr_ds.game_id_to_pos.get(gid) if tr_ds else None

        ref_ds = fn_ds if fn_pos is not None else tr_ds
        ref_pos = fn_pos if fn_pos is not None else tr_pos
        assert ref_ds is not None and ref_pos is not None

        gm = ref_ds.game_meta[ref_pos]
        pg_info = ref_ds.pregame_records[ref_pos]
        act_dir = ref_ds.actual_dirs[ref_pos]
        away_sc = ref_ds.num_by_col[89][ref_pos]
        home_sc = ref_ds.num_by_col[90][ref_pos]
        margin_sc = ref_ds.num_by_col[91][ref_pos]
        tot_pts = ref_ds.num_by_col[92][ref_pos]

        fn_ev = (
            _eval_mode_game(
                smart_engine,
                FULLNAME_PROFILE_ID,
                fn_mtime,
                fn_ds,
                fn_pos,
                fn_init_pool,
                fn_chain,
                fn_state["chains"],
                fn_ref3,
                gates_cfg=gates_cfg,
            )
            if (fn_ds is not None and fn_pos is not None and fn_ref3 is not None)
            else None
        )
        tr_ev = (
            _eval_mode_game(
                smart_engine,
                TRICODE_PROFILE_ID,
                tr_mtime,
                tr_ds,
                tr_pos,
                tr_init_pool,
                tr_chain,
                tr_state["chains"],
                tr_ref3,
                gates_cfg=gates_cfg,
            )
            if (tr_ds is not None and tr_pos is not None and tr_ref3 is not None)
            else None
        )

        modes_agree = bool(fn_ev and tr_ev and fn_ev["predicted_dir"] == tr_ev["predicted_dir"])
        dual_lock = bool(modes_agree and fn_ev and tr_ev and fn_ev["is_3of3"] and tr_ev["is_3of3"])
        dual_actionable = bool(
            modes_agree
            and fn_ev
            and tr_ev
            and fn_ev["signal_gate"]["is_actionable"]
            and tr_ev["signal_gate"]["is_actionable"]
        )
        if modes_agree:
            dual_agree_count += 1
        if dual_lock:
            dual_3of3_count += 1
        if dual_actionable:
            dual_actionable_count += 1

        if fn_ev:
            if fn_ev["signal_gate"]["is_actionable"]:
                fn_act_count += 1
            else:
                fn_nt_count += 1
                if fn_ev["signal_gate"]["is_mismatch_veto"]:
                    fn_veto_count += 1
            if fn_ev["outcome"] in ("WIN", "LOSS"):
                fn_settled_total += 1
                if fn_ev["outcome"] == "WIN":
                    fn_settled_wins += 1
                if fn_ev["signal_gate"]["is_actionable"]:
                    fn_act_settled += 1
                    if fn_ev["outcome"] == "WIN":
                        fn_act_wins += 1

        if tr_ev:
            if tr_ev["signal_gate"]["is_actionable"]:
                tr_act_count += 1
            else:
                tr_nt_count += 1
                if tr_ev["signal_gate"]["is_mismatch_veto"]:
                    tr_veto_count += 1
            if tr_ev["outcome"] in ("WIN", "LOSS"):
                tr_settled_total += 1
                if tr_ev["outcome"] == "WIN":
                    tr_settled_wins += 1
                if tr_ev["signal_gate"]["is_actionable"]:
                    tr_act_settled += 1
                    if tr_ev["outcome"] == "WIN":
                        tr_act_wins += 1

        away_sc_int = int(round(away_sc)) if away_sc is not None else None
        home_sc_int = int(round(home_sc)) if home_sc is not None else None
        margin_int = int(round(margin_sc)) if margin_sc is not None else None
        tot_pts_int = int(round(tot_pts)) if tot_pts is not None else None

        game_item = {
            "game_id": gid,
            "date": resolved_date,
            "matchup": gm["matchup"],
            "away_tricode": gm["away_tricode"],
            "home_tricode": gm["home_tricode"],
            "away_full_name": gm["away_full_name"],
            "home_full_name": gm["home_full_name"],
            "arena_name": gm["arena_name"],
            "arena_city": gm["arena_city"],
            "arena_state": gm["arena_state"],
            "arena_tz": gm["arena_tz"],
            "is_neutral": gm["is_neutral"],
            "start_time_et": gm["start_time_et"],
            "start_time_local": gm["start_time_local"],
            "asc_deg": gm["asc_deg"],
            "mc_deg": gm["mc_deg"],
            "actual_dir": act_dir,
            "away_score": away_sc_int,
            "home_score": home_sc_int,
            "margin": margin_int,
            "total_points": tot_pts_int,
            "game_status": gm["game_status"],
            "game_status_text": gm["game_status_text"],
            "pregame": pg_info,
            "full_name": fn_ev,
            "tricode": tr_ev,
            "modes_agree": modes_agree,
            "dual_3of3_lock": dual_lock,
            "dual_actionable": dual_actionable,
        }
        games_out.append(game_item)

        if fn_ev and fn_ev["is_3of3"] and fn_ev["signal_gate"]["is_actionable"]:
            fn_3of3_legs.append(
                {
                    "game_id": gid,
                    "matchup": gm["matchup"],
                    "arena_name": gm["arena_name"],
                    "start_time_et": gm["start_time_et"],
                    "predicted_dir": fn_ev["predicted_dir"],
                    "predicted_team_tricode": fn_ev["predicted_team_tricode"],
                    "predicted_team_full_name": fn_ev["predicted_team_full_name"],
                    "predicted_label_fa": fn_ev["predicted_label_fa"],
                    "confidence_pct": fn_ev["confidence_pct"],
                    "final_count": fn_ev["final_count"],
                    "vote_label": fn_ev["vote_label"],
                    "outcome": fn_ev["outcome"],
                    "away_score": away_sc_int,
                    "home_score": home_sc_int,
                    "dual_3of3_lock": dual_lock,
                    "signal_gate": fn_ev["signal_gate"],
                    "pregame": pg_info,
                }
            )
        if tr_ev and tr_ev["is_3of3"] and tr_ev["signal_gate"]["is_actionable"]:
            tr_3of3_legs.append(
                {
                    "game_id": gid,
                    "matchup": gm["matchup"],
                    "arena_name": gm["arena_name"],
                    "start_time_et": gm["start_time_et"],
                    "predicted_dir": tr_ev["predicted_dir"],
                    "predicted_team_tricode": tr_ev["predicted_team_tricode"],
                    "predicted_team_full_name": tr_ev["predicted_team_full_name"],
                    "predicted_label_fa": tr_ev["predicted_label_fa"],
                    "confidence_pct": tr_ev["confidence_pct"],
                    "final_count": tr_ev["final_count"],
                    "vote_label": tr_ev["vote_label"],
                    "outcome": tr_ev["outcome"],
                    "away_score": away_sc_int,
                    "home_score": home_sc_int,
                    "dual_3of3_lock": dual_lock,
                    "signal_gate": tr_ev["signal_gate"],
                    "pregame": pg_info,
                }
            )
        if dual_lock and dual_actionable and fn_ev and tr_ev:
            avg_conf = round((fn_ev["confidence_pct"] + tr_ev["confidence_pct"]) / 2.0, 1)
            dual_3of3_legs.append(
                {
                    "game_id": gid,
                    "matchup": gm["matchup"],
                    "arena_name": gm["arena_name"],
                    "start_time_et": gm["start_time_et"],
                    "predicted_dir": fn_ev["predicted_dir"],
                    "predicted_team_tricode": fn_ev["predicted_team_tricode"],
                    "predicted_team_full_name": fn_ev["predicted_team_full_name"],
                    "predicted_label_fa": fn_ev["predicted_label_fa"],
                    "confidence_pct": avg_conf,
                    "final_count": fn_ev["final_count"] + tr_ev["final_count"],
                    "vote_label": "3/3 + 3/3",
                    "outcome": fn_ev["outcome"],
                    "away_score": away_sc_int,
                    "home_score": home_sc_int,
                    "dual_3of3_lock": True,
                    "signal_gate": fn_ev["signal_gate"],
                    "pregame": pg_info,
                }
            )

    fn_3of3_legs.sort(key=lambda x: (-x["confidence_pct"], -x["final_count"], x["game_id"]))
    tr_3of3_legs.sort(key=lambda x: (-x["confidence_pct"], -x["final_count"], x["game_id"]))
    dual_3of3_legs.sort(key=lambda x: (-x["confidence_pct"], -x["final_count"], x["game_id"]))

    return {
        "ok": True,
        "has_data": True,
        "target_date": resolved_date,
        "strict_walk_forward": True,
        "gates_config": gates_cfg,
        "fullname_chain": {"id": fn_chain["id"], "name": fn_chain["name"]},
        "tricode_chain": {"id": tr_chain["id"], "name": tr_chain["name"]},
        "summary": {
            "total_games": len(games_out),
            "fullname_3of3_count": len(fn_3of3_legs),
            "tricode_3of3_count": len(tr_3of3_legs),
            "fullname_actionable_count": fn_act_count,
            "fullname_no_trade_count": fn_nt_count,
            "fullname_mismatch_veto_count": fn_veto_count,
            "fullname_actionable_settled": fn_act_settled,
            "fullname_actionable_wins": fn_act_wins,
            "fullname_actionable_win_rate_pct": (
                round(fn_act_wins / fn_act_settled * 100.0, 1) if fn_act_settled > 0 else None
            ),
            "tricode_actionable_count": tr_act_count,
            "tricode_no_trade_count": tr_nt_count,
            "tricode_mismatch_veto_count": tr_veto_count,
            "tricode_actionable_settled": tr_act_settled,
            "tricode_actionable_wins": tr_act_wins,
            "tricode_actionable_win_rate_pct": (
                round(tr_act_wins / tr_act_settled * 100.0, 1) if tr_act_settled > 0 else None
            ),
            "dual_agree_count": dual_agree_count,
            "dual_3of3_lock_count": dual_3of3_count,
            "dual_actionable_count": dual_actionable_count,
            "fullname_settled_games": fn_settled_total,
            "fullname_settled_wins": fn_settled_wins,
            "fullname_win_rate_pct": (
                round(fn_settled_wins / fn_settled_total * 100.0, 1) if fn_settled_total > 0 else None
            ),
            "tricode_settled_games": tr_settled_total,
            "tricode_settled_wins": tr_settled_wins,
            "tricode_win_rate_pct": (
                round(tr_settled_wins / tr_settled_total * 100.0, 1) if tr_settled_total > 0 else None
            ),
        },
        "combo_baskets": {
            "FULL_NAME": {
                "candidates_3of3": fn_3of3_legs,
                "combo_2leg": _build_combo_ticket(fn_3of3_legs, 2),
                "combo_3leg": _build_combo_ticket(fn_3of3_legs, 3),
            },
            "TRICODE": {
                "candidates_3of3": tr_3of3_legs,
                "combo_2leg": _build_combo_ticket(tr_3of3_legs, 2),
                "combo_3leg": _build_combo_ticket(tr_3of3_legs, 3),
            },
            "DUAL_3OF3": {
                "candidates_3of3": dual_3of3_legs,
                "combo_2leg": _build_combo_ticket(dual_3of3_legs, 2),
                "combo_3leg": _build_combo_ticket(dual_3of3_legs, 3),
            },
        },
        "games": games_out,
        "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _simulate_nightly_combos(
    by_night_3of3: Dict[str, List[Dict[str, Any]]],
    mode_label: str,
) -> Dict[str, Any]:
    """
    Simulate 2-leg and 3-leg nightly combos built exclusively from `3/3` unanimous games of each settled night:
      - `top_2leg` / `top_3leg`: selects the #1 highest-confidence 2-leg or 3-leg combo per eligible night.
      - `all_pairs_2leg` / `all_triples_3leg`: evaluates ALL `C(k, 2)` and `C(k, 3)` `3/3` combos across all nights.
    """
    top2_nights = 0
    top2_wins = 0
    top2_cur_streak = 0
    top2_max_streak = 0

    top3_nights = 0
    top3_wins = 0
    top3_cur_streak = 0
    top3_max_streak = 0

    all2_nights = 0
    all2_total = 0
    all2_wins = 0

    all3_nights = 0
    all3_total = 0
    all3_wins = 0

    nightly_log: List[Dict[str, Any]] = []

    for dt in sorted(by_night_3of3.keys()):
        legs = sorted(
            by_night_3of3[dt],
            key=lambda x: (-x["confidence_pct"], -x["final_count"], x["game_id"]),
        )
        k = len(legs)
        if k < 2:
            continue

        # Top 2-Leg Combo of the Night
        top2_nights += 1
        top2_legs = legs[:2]
        is_top2_win = all(lg["outcome"] == "WIN" for lg in top2_legs)
        if is_top2_win:
            top2_wins += 1
            top2_cur_streak += 1
            top2_max_streak = max(top2_max_streak, top2_cur_streak)
        else:
            top2_cur_streak = 0

        # All C(k, 2) Pairs on that Night
        all2_nights += 1
        for pair in itertools.combinations(legs, 2):
            all2_total += 1
            if all(lg["outcome"] == "WIN" for lg in pair):
                all2_wins += 1

        is_top3_win: Optional[bool] = None
        top3_legs: List[Dict[str, Any]] = []
        if k >= 3:
            top3_nights += 1
            top3_legs = legs[:3]
            is_top3_win = all(lg["outcome"] == "WIN" for lg in top3_legs)
            if is_top3_win:
                top3_wins += 1
                top3_cur_streak += 1
                top3_max_streak = max(top3_max_streak, top3_cur_streak)
            else:
                top3_cur_streak = 0

            all3_nights += 1
            for triple in itertools.combinations(legs, 3):
                all3_total += 1
                if all(lg["outcome"] == "WIN" for lg in triple):
                    all3_wins += 1

        nightly_log.append(
            {
                "date": dt,
                "mode": mode_label,
                "count_3of3": k,
                "wins_3of3": sum(1 for lg in legs if lg["outcome"] == "WIN"),
                "top_2leg_outcome": "WIN" if is_top2_win else "LOSS",
                "top_2leg_summary": " + ".join(
                    f"{lg['matchup']}→{lg['predicted_team_tricode']}({lg['outcome'][0]})" for lg in top2_legs
                ),
                "top_3leg_outcome": ("WIN" if is_top3_win else "LOSS") if is_top3_win is not None else "N/A",
                "top_3leg_summary": (
                    " + ".join(
                        f"{lg['matchup']}→{lg['predicted_team_tricode']}({lg['outcome'][0]})" for lg in top3_legs
                    )
                    if top3_legs
                    else "—"
                ),
            }
        )

    top2_wr = round(top2_wins / top2_nights * 100.0, 2) if top2_nights > 0 else 0.0
    top3_wr = round(top3_wins / top3_nights * 100.0, 2) if top3_nights > 0 else 0.0
    all2_wr = round(all2_wins / all2_total * 100.0, 2) if all2_total > 0 else 0.0
    all3_wr = round(all3_wins / all3_total * 100.0, 2) if all3_total > 0 else 0.0

    return {
        "mode": mode_label,
        "top_2leg": {
            "eligible_nights": top2_nights,
            "wins": top2_wins,
            "losses": top2_nights - top2_wins,
            "win_rate_pct": top2_wr,
            "breakeven_decimal_odds": round(100.0 / top2_wr, 2) if top2_wr > 0 else None,
            "max_win_streak": top2_max_streak,
        },
        "top_3leg": {
            "eligible_nights": top3_nights,
            "wins": top3_wins,
            "losses": top3_nights - top3_wins,
            "win_rate_pct": top3_wr,
            "breakeven_decimal_odds": round(100.0 / top3_wr, 2) if top3_wr > 0 else None,
            "max_win_streak": top3_max_streak,
        },
        "all_pairs_2leg": {
            "eligible_nights": all2_nights,
            "total_combos": all2_total,
            "wins": all2_wins,
            "losses": all2_total - all2_wins,
            "win_rate_pct": all2_wr,
            "breakeven_decimal_odds": round(100.0 / all2_wr, 2) if all2_wr > 0 else None,
        },
        "all_triples_3leg": {
            "eligible_nights": all3_nights,
            "total_combos": all3_total,
            "wins": all3_wins,
            "losses": all3_total - all3_wins,
            "win_rate_pct": all3_wr,
            "breakeven_decimal_odds": round(100.0 / all3_wr, 2) if all3_wr > 0 else None,
        },
        "recent_nightly_combos": list(reversed(nightly_log[-50:])),
    }


def _compute_cached_5season_loss_autopsy(
    smart_engine: SmartNarrowingEngine,
    fn_ds: _IndexedDataset,
    tr_ds: _IndexedDataset,
    fn_mtime: int,
    tr_mtime: int,
    fn_chain: Dict[str, Any],
    tr_chain: Dict[str, Any],
    fn_chains_all: Sequence[Dict[str, Any]],
    tr_chains_all: Sequence[Dict[str, Any]],
    fn_ref3: Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]],
    tr_ref3: Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]],
    second_dt: str,
    gates_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    tr_member_meta: List[Tuple[str, bool, List[str]]] = [
        (
            str(m["chain_id"]),
            any(sp.col_key in TEAM_MATCHUP_AR_AZ_ALL_COLS for sp, _, _ in m["resolved_chain"]),
            [sp.col_key for sp, _, _ in m["resolved_chain"]],
        )
        for m in tr_ref3[1]
    ]
    fn_member_meta: List[Tuple[str, bool, List[str]]] = [
        (
            str(m["chain_id"]),
            any(sp.col_key in TEAM_MATCHUP_AR_AZ_ALL_COLS for sp, _, _ in m["resolved_chain"]),
            [sp.col_key for sp, _, _ in m["resolved_chain"]],
        )
        for m in fn_ref3[1]
    ]
    cache_key = (
        fn_mtime,
        tr_mtime,
        fn_chain["id"],
        tr_chain["id"],
        tuple((cid, tuple(cols)) for cid, _, cols in tr_member_meta),
        tuple((cid, tuple(cols)) for cid, _, cols in fn_member_meta),
        tuple((s.get("col_key"), s.get("mode"), s.get("tolerance")) for s in (fn_chain.get("steps") or [])),
        tuple((s.get("col_key"), s.get("mode"), s.get("tolerance")) for s in (tr_chain.get("steps") or [])),
    )
    cached = _LOSS_AUTOPSY_CACHE.get(cache_key)
    if cached is not None:
        return cached

    pure_sky_steps = smart_engine._resolve_chain_steps(
        [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Fast5_Polarity", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Outer5_Polarity", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Sun_Pol", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Moon_Pol", "mode": "exact", "tolerance": 0.0, "enabled": True},
        ]
    )

    fn_pool_map: Dict[str, int] = {}
    tr_pool_map: Dict[str, int] = {}
    sky_by_date: Dict[str, Tuple[str, int]] = {}
    autopsy_recs: List[Dict[str, Any]] = []

    for fn_pos in fn_ds.settled_positions:
        dt = fn_ds.dates[fn_pos]
        if dt < second_dt:
            continue
        gid = fn_ds.game_ids[fn_pos]
        tr_pos = tr_ds.game_id_to_pos.get(gid)
        if tr_pos is None or tr_ds.actual_dirs[tr_pos] not in ("UP", "DOWN"):
            continue

        if dt not in fn_pool_map:
            fn_pool_map[dt] = fn_ds.walk_forward_pool_mask(dt, include_today=False)
            tr_pool_map[dt] = tr_ds.walk_forward_pool_mask(dt, include_today=False)

        fn_ev = _eval_mode_game(
            smart_engine,
            FULLNAME_PROFILE_ID,
            fn_mtime,
            fn_ds,
            fn_pos,
            fn_pool_map[dt],
            fn_chain,
            fn_chains_all,
            fn_ref3,
            gates_cfg=gates_cfg,
        )
        tr_ev = _eval_mode_game(
            smart_engine,
            TRICODE_PROFILE_ID,
            tr_mtime,
            tr_ds,
            tr_pos,
            tr_pool_map[dt],
            tr_chain,
            tr_chains_all,
            tr_ref3,
            gates_cfg=gates_cfg,
        )

        # Pure non-AR..AZ sky benchmark depends strictly on sky/calendar state (shared across same-night games)
        sky_key = f"{dt}|{fn_ds.str_by_col[73][fn_pos]}|{fn_ds.str_by_col[76][fn_pos]}|{fn_ds.str_by_col[78][fn_pos]}|{fn_ds.str_by_col[79][fn_pos]}"
        if sky_key not in sky_by_date:
            sky_ev = smart_engine._evaluate_day_narrowing(
                idx_ds=fn_ds,
                target_pos=fn_pos,
                initial_pool_mask=fn_pool_map[dt],
                resolved_chain=pure_sky_steps,
                safe_min=5,
                record_trace=False,
            )
            sky_by_date[sky_key] = (sky_ev["predicted_dir"], int(sky_ev["pool_mask"]))
        sky_dir, sky_mask = sky_by_date[sky_key]

        act_dir = fn_ds.actual_dirs[fn_pos]
        autopsy_recs.append(
            {
                "date": dt,
                "game_id": gid,
                "actual_dir": act_dir,
                "tr_dir": tr_ev["predicted_dir"],
                "tr_is_3of3": tr_ev["is_3of3"],
                "tr_conf": tr_ev["confidence_pct"],
                "tr_win": tr_ev["outcome"] == "WIN",
                "fn_dir": fn_ev["predicted_dir"],
                "fn_is_3of3": fn_ev["is_3of3"],
                "fn_conf": fn_ev["confidence_pct"],
                "fn_win": fn_ev["outcome"] == "WIN",
                "sky_dir": sky_dir,
                "sky_mask": sky_mask,
                "ruler_sync": fn_ds.str_by_col[28][fn_pos],
                "day": fn_ds.str_by_col[1][fn_pos],
                "tr_spread_regime": tr_ds.str_by_col[52][tr_pos],
                "fn_spread_regime": fn_ds.str_by_col[52][fn_pos],
                "tr_bcd_phase": tr_ds.str_by_col[50][tr_pos],
                "fn_bcd_phase": fn_ds.str_by_col[50][fn_pos],
                "pregame": fn_ds.pregame_records[fn_pos],
            }
        )

    payload = build_loss_autopsy_payload(
        evaluated_records=autopsy_recs,
        total_settled_in_db=fn_ds.num_settled,
        tr_member_meta=tr_member_meta,
        fn_member_meta=fn_member_meta,
    )
    if len(_LOSS_AUTOPSY_CACHE) >= 8:
        _LOSS_AUTOPSY_CACHE.clear()
    _LOSS_AUTOPSY_CACHE[cache_key] = payload
    return payload


def build_gematria_analytics_report(
    storage: StorageManager,
    smart_engine: SmartNarrowingEngine,
    window: str = "all",
    fullname_chain_id: Optional[str] = None,
    tricode_chain_id: Optional[str] = None,
    gates_config: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Tab 5 Direct Statistical Comparison Report (`FULL_NAME` vs `TRICODE`),
    Actionable Signals vs Smart `NO_TRADE` / `MISMATCH_VETO` Breakdown,
    4-Pattern 5-Season Loss Autopsy, 2-Leg & 3-Leg Nightly Actionable `3/3` Combo Simulator,
    and 30-Team Reference Audit Table.
    """
    t0 = time.perf_counter()
    gates_cfg = normalize_signal_gates_config(gates_config or storage.load_signal_gates_config())
    fn_pq = storage.parquet_path(FULLNAME_PROFILE_ID)
    tr_pq = storage.parquet_path(TRICODE_PROFILE_ID)
    teams_ref = list_all_30_teams_audit()

    if not fn_pq.exists() or not tr_pq.exists():
        return {
            "ok": True,
            "has_both_modes": False,
            "window": window,
            "gates_config": gates_cfg,
            "teams_audit": teams_ref,
            "head_to_head": None,
            "combo_simulator": None,
            "loss_autopsy": None,
            "monthly_comparison": [],
            "games_comparison": [],
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    fn_ds = smart_engine._get_indexed(FULLNAME_PROFILE_ID, fn_pq, timeframe="FULL_NAME")
    tr_ds = smart_engine._get_indexed(TRICODE_PROFILE_ID, tr_pq, timeframe="TRICODE")
    fn_mtime = fn_pq.stat().st_mtime_ns
    tr_mtime = tr_pq.stat().st_mtime_ns

    fn_state = storage.load_chains_state("FULL_NAME")
    tr_state = storage.load_chains_state("TRICODE")
    fn_chain = (
        next((c for c in fn_state["chains"] if c["id"] == fullname_chain_id), fn_state["active_chain"])
        if fullname_chain_id
        else fn_state["active_chain"]
    )
    tr_chain = (
        next((c for c in tr_state["chains"] if c["id"] == tricode_chain_id), tr_state["active_chain"])
        if tricode_chain_id
        else tr_state["active_chain"]
    )
    fn_ref3 = smart_engine._resolve_ensemble_members("ens_ref3_aligned", "FULL_NAME", fn_state["chains"])
    tr_ref3 = smart_engine._resolve_ensemble_members("tricode_ens_ref3_aligned", "TRICODE", tr_state["chains"])

    if not fn_ds.settled_dates or not tr_ds.settled_dates:
        return {
            "ok": True,
            "has_both_modes": False,
            "window": window,
            "gates_config": gates_cfg,
            "teams_audit": teams_ref,
            "head_to_head": None,
            "combo_simulator": None,
            "loss_autopsy": None,
            "monthly_comparison": [],
            "games_comparison": [],
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    first_dt = fn_ds.settled_dates[0]
    second_dt = next((d for d in fn_ds.settled_dates if d > first_dt), first_dt)
    last_settled_dt = fn_ds.settled_dates[-1]
    last_date_obj = datetime.date.fromisoformat(last_settled_dt)
    season_start_year = last_date_obj.year if last_date_obj.month >= 10 else last_date_obj.year - 1

    w_norm = str(window or "all").strip().lower()
    max_eval_dt: Optional[str] = None
    if w_norm in ("14d", "30d", "1m", "60d", "90d", "3m"):
        days_back = {"14d": 14, "30d": 30, "1m": 30, "60d": 60, "90d": 90, "3m": 90}[w_norm]
        min_eval_dt = max(second_dt, (last_date_obj - datetime.timedelta(days=days_back)).isoformat())
    elif w_norm in ("train_2022_26", "train_4seasons", "2022_26", "train"):
        min_eval_dt = second_dt
        max_eval_dt = f"{season_start_year:04d}-09-30"
    elif w_norm in ("season_2026_27", "season", "current_season", "2026-27", "2026_27"):
        min_eval_dt = max(second_dt, f"{season_start_year:04d}-10-01")
    else:
        min_eval_dt = second_dt

    d_14 = (last_date_obj - datetime.timedelta(days=14)).isoformat()
    d_30 = (last_date_obj - datetime.timedelta(days=30)).isoformat()
    d_60 = (last_date_obj - datetime.timedelta(days=60)).isoformat()

    def _empty_bucket() -> Dict[str, int]:
        return {
            "games": 0,
            "wins": 0,
            "g_3of3": 0,
            "w_3of3": 0,
            "g_2of3": 0,
            "w_2of3": 0,
            "g_up": 0,
            "w_up": 0,
            "g_dn": 0,
            "w_dn": 0,
            "g_14d": 0,
            "w_14d": 0,
            "g_30d": 0,
            "w_30d": 0,
            "g_60d": 0,
            "w_60d": 0,
            "act_g": 0,
            "act_w": 0,
            "nt_g": 0,
            "nt_w": 0,
            "nt_veto_g": 0,
            "nt_veto_avoided_l": 0,
            "nt_weak_g": 0,
        }

    fn_b = _empty_bucket()
    tr_b = _empty_bucket()
    agree_games = 0
    agree_wins = 0
    dual3_games = 0
    dual3_wins = 0
    dual_act_games = 0
    dual_act_wins = 0
    dual_nt_games = 0
    dual_nt_wins = 0
    dual_veto_games = 0
    dual_veto_avoided_l = 0
    disagree_games = 0
    disagree_fn_wins = 0
    disagree_tr_wins = 0

    fn_night_3of3: Dict[str, List[Dict[str, Any]]] = {}
    tr_night_3of3: Dict[str, List[Dict[str, Any]]] = {}
    dual_night_3of3: Dict[str, List[Dict[str, Any]]] = {}

    monthly_map: Dict[str, Dict[str, int]] = {}
    team_acc: Dict[str, Dict[str, int]] = {
        t["tricode"]: {"games": 0, "fn_wins": 0, "tr_wins": 0, "fn_3of3_g": 0, "fn_3of3_w": 0, "tr_3of3_g": 0, "tr_3of3_w": 0}
        for t in teams_ref
    }
    games_comparison: List[Dict[str, Any]] = []

    fn_pool_by_date: Dict[str, int] = {}
    tr_pool_by_date: Dict[str, int] = {}
    eval_last_dt = min_eval_dt

    for fn_pos in fn_ds.settled_positions:
        dt = fn_ds.dates[fn_pos]
        if dt < min_eval_dt:
            continue
        if max_eval_dt and dt > max_eval_dt:
            continue
        gid = fn_ds.game_ids[fn_pos]
        tr_pos = tr_ds.game_id_to_pos.get(gid)
        if tr_pos is None or tr_ds.actual_dirs[tr_pos] not in ("UP", "DOWN"):
            continue
        eval_last_dt = dt

        if dt not in fn_pool_by_date:
            fn_pool_by_date[dt] = fn_ds.walk_forward_pool_mask(dt, include_today=False)
            tr_pool_by_date[dt] = tr_ds.walk_forward_pool_mask(dt, include_today=False)

        fn_ev = _eval_mode_game(
            smart_engine,
            FULLNAME_PROFILE_ID,
            fn_mtime,
            fn_ds,
            fn_pos,
            fn_pool_by_date[dt],
            fn_chain,
            fn_state["chains"],
            fn_ref3,
            gates_cfg=gates_cfg,
        )
        tr_ev = _eval_mode_game(
            smart_engine,
            TRICODE_PROFILE_ID,
            tr_mtime,
            tr_ds,
            tr_pos,
            tr_pool_by_date[dt],
            tr_chain,
            tr_state["chains"],
            tr_ref3,
            gates_cfg=gates_cfg,
        )

        gm = fn_ds.game_meta[fn_pos]
        pg_info = fn_ds.pregame_records[fn_pos]
        act_dir = fn_ds.actual_dirs[fn_pos]
        fn_win = 1 if fn_ev["outcome"] == "WIN" else 0
        tr_win = 1 if tr_ev["outcome"] == "WIN" else 0

        for b_cur, ev_cur, win_cur in ((fn_b, fn_ev, fn_win), (tr_b, tr_ev, tr_win)):
            b_cur["games"] += 1
            b_cur["wins"] += win_cur
            gt = ev_cur["signal_gate"]
            if gt["is_actionable"]:
                b_cur["act_g"] += 1
                b_cur["act_w"] += win_cur
            else:
                b_cur["nt_g"] += 1
                b_cur["nt_w"] += win_cur
                if gt["is_mismatch_veto"]:
                    b_cur["nt_veto_g"] += 1
                    if win_cur == 0:
                        b_cur["nt_veto_avoided_l"] += 1
                else:
                    b_cur["nt_weak_g"] += 1
            if ev_cur["is_3of3"]:
                b_cur["g_3of3"] += 1
                b_cur["w_3of3"] += win_cur
            else:
                b_cur["g_2of3"] += 1
                b_cur["w_2of3"] += win_cur
            if ev_cur["predicted_dir"] == "UP":
                b_cur["g_up"] += 1
                b_cur["w_up"] += win_cur
            else:
                b_cur["g_dn"] += 1
                b_cur["w_dn"] += win_cur
            if dt >= d_60:
                b_cur["g_60d"] += 1
                b_cur["w_60d"] += win_cur
                if dt >= d_30:
                    b_cur["g_30d"] += 1
                    b_cur["w_30d"] += win_cur
                    if dt >= d_14:
                        b_cur["g_14d"] += 1
                        b_cur["w_14d"] += win_cur

        same_dir = fn_ev["predicted_dir"] == tr_ev["predicted_dir"]
        is_dual3 = bool(same_dir and fn_ev["is_3of3"] and tr_ev["is_3of3"])
        dual_gate: Optional[Dict[str, Any]] = None
        if same_dir:
            agree_games += 1
            agree_wins += fn_win
            if is_dual3:
                dual3_games += 1
                dual3_wins += fn_win
            dual_conf = (fn_ev["confidence_pct"] + tr_ev["confidence_pct"]) / 2.0
            dual_gate = evaluate_signal_gates(
                predicted_dir=fn_ev["predicted_dir"],
                is_3of3=is_dual3,
                confidence_pct=dual_conf,
                pregame_info=pg_info,
                gates_cfg=gates_cfg,
            )
            if dual_gate["is_actionable"]:
                dual_act_games += 1
                dual_act_wins += fn_win
            else:
                dual_nt_games += 1
                dual_nt_wins += fn_win
                if dual_gate["is_mismatch_veto"]:
                    dual_veto_games += 1
                    if fn_win == 0:
                        dual_veto_avoided_l += 1
        else:
            disagree_games += 1
            disagree_fn_wins += fn_win
            disagree_tr_wins += tr_win

        # Actionable `3/3` legs enter the nightly 2-Leg & 3-Leg Combo Simulator
        if fn_ev["is_3of3"] and fn_ev["signal_gate"]["is_actionable"]:
            fn_night_3of3.setdefault(dt, []).append(
                {
                    "game_id": gid,
                    "matchup": gm["matchup"],
                    "predicted_team_tricode": fn_ev["predicted_team_tricode"],
                    "confidence_pct": fn_ev["confidence_pct"],
                    "final_count": fn_ev["final_count"],
                    "outcome": fn_ev["outcome"],
                }
            )
        if tr_ev["is_3of3"] and tr_ev["signal_gate"]["is_actionable"]:
            tr_night_3of3.setdefault(dt, []).append(
                {
                    "game_id": gid,
                    "matchup": gm["matchup"],
                    "predicted_team_tricode": tr_ev["predicted_team_tricode"],
                    "confidence_pct": tr_ev["confidence_pct"],
                    "final_count": tr_ev["final_count"],
                    "outcome": tr_ev["outcome"],
                }
            )
        if is_dual3 and dual_gate and dual_gate["is_actionable"]:
            dual_night_3of3.setdefault(dt, []).append(
                {
                    "game_id": gid,
                    "matchup": gm["matchup"],
                    "predicted_team_tricode": fn_ev["predicted_team_tricode"],
                    "confidence_pct": round((fn_ev["confidence_pct"] + tr_ev["confidence_pct"]) / 2.0, 1),
                    "final_count": fn_ev["final_count"] + tr_ev["final_count"],
                    "outcome": fn_ev["outcome"],
                }
            )

        ym = dt[:7]
        m_row = monthly_map.setdefault(
            ym,
            {"games": 0, "fn_wins": 0, "tr_wins": 0, "fn_3of3_g": 0, "fn_3of3_w": 0, "tr_3of3_g": 0, "tr_3of3_w": 0, "dual3_g": 0, "dual3_w": 0},
        )
        m_row["games"] += 1
        m_row["fn_wins"] += fn_win
        m_row["tr_wins"] += tr_win
        if fn_ev["is_3of3"]:
            m_row["fn_3of3_g"] += 1
            m_row["fn_3of3_w"] += fn_win
        if tr_ev["is_3of3"]:
            m_row["tr_3of3_g"] += 1
            m_row["tr_3of3_w"] += tr_win
        if is_dual3:
            m_row["dual3_g"] += 1
            m_row["dual3_w"] += fn_win

        for tri_code in (gm["home_tricode"], gm["away_tricode"]):
            if tri_code in team_acc:
                ta = team_acc[tri_code]
                ta["games"] += 1
                ta["fn_wins"] += fn_win
                ta["tr_wins"] += tr_win
                if fn_ev["is_3of3"]:
                    ta["fn_3of3_g"] += 1
                    ta["fn_3of3_w"] += fn_win
                if tr_ev["is_3of3"]:
                    ta["tr_3of3_g"] += 1
                    ta["tr_3of3_w"] += tr_win

        away_sc = fn_ds.num_by_col[89][fn_pos]
        home_sc = fn_ds.num_by_col[90][fn_pos]
        games_comparison.append(
            {
                "date": dt,
                "game_id": gid,
                "matchup": gm["matchup"],
                "arena_name": gm["arena_name"],
                "away_score": int(round(away_sc)) if away_sc is not None else None,
                "home_score": int(round(home_sc)) if home_sc is not None else None,
                "actual_dir": act_dir,
                "pregame": pg_info,
                "fn_dir": fn_ev["predicted_dir"],
                "fn_vote": fn_ev["vote_label"],
                "fn_is_3of3": fn_ev["is_3of3"],
                "fn_conf": fn_ev["confidence_pct"],
                "fn_outcome": fn_ev["outcome"],
                "fn_gate": fn_ev["signal_gate"],
                "fn_deg1": fn_ev["deg1"],
                "fn_deg2": fn_ev["deg2"],
                "fn_deg3": fn_ev["deg3"],
                "tr_dir": tr_ev["predicted_dir"],
                "tr_vote": tr_ev["vote_label"],
                "tr_is_3of3": tr_ev["is_3of3"],
                "tr_conf": tr_ev["confidence_pct"],
                "tr_outcome": tr_ev["outcome"],
                "tr_gate": tr_ev["signal_gate"],
                "tr_deg1": tr_ev["deg1"],
                "tr_deg2": tr_ev["deg2"],
                "tr_deg3": tr_ev["deg3"],
                "modes_agree": same_dir,
                "dual_3of3": is_dual3,
                "dual_actionable": bool(dual_gate and dual_gate["is_actionable"]),
            }
        )

    def _pct(w: int, g: int) -> float:
        return round(w / g * 100.0, 2) if g > 0 else 0.0

    def _format_mode_summary(b: Dict[str, int], mode_key: str, ch: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "gematria_mode": mode_key,
            "chain_id": ch["id"],
            "chain_name": ch["name"],
            "games": b["games"],
            "wins": b["wins"],
            "losses": b["games"] - b["wins"],
            "win_rate_pct": _pct(b["wins"], b["games"]),
            "actionable": {
                "games": b["act_g"],
                "wins": b["act_w"],
                "losses": b["act_g"] - b["act_w"],
                "win_rate_pct": _pct(b["act_w"], b["act_g"]),
                "coverage_pct": _pct(b["act_g"], b["games"]),
            },
            "no_trade": {
                "games": b["nt_g"],
                "would_have_won": b["nt_w"],
                "avoided_losses": b["nt_g"] - b["nt_w"],
                "counterfactual_win_rate_pct": _pct(b["nt_w"], b["nt_g"]),
                "share_pct": _pct(b["nt_g"], b["games"]),
                "mismatch_veto_games": b["nt_veto_g"],
                "mismatch_avoided_losses": b["nt_veto_avoided_l"],
                "weak_or_low_purity_games": b["nt_weak_g"],
            },
            "tier_3of3": {
                "games": b["g_3of3"],
                "wins": b["w_3of3"],
                "losses": b["g_3of3"] - b["w_3of3"],
                "win_rate_pct": _pct(b["w_3of3"], b["g_3of3"]),
                "share_pct": _pct(b["g_3of3"], b["games"]),
            },
            "tier_2of3": {
                "games": b["g_2of3"],
                "wins": b["w_2of3"],
                "losses": b["g_2of3"] - b["w_2of3"],
                "win_rate_pct": _pct(b["w_2of3"], b["g_2of3"]),
                "share_pct": _pct(b["g_2of3"], b["games"]),
            },
            "home_up": {
                "games": b["g_up"],
                "wins": b["w_up"],
                "losses": b["g_up"] - b["w_up"],
                "win_rate_pct": _pct(b["w_up"], b["g_up"]),
            },
            "away_down": {
                "games": b["g_dn"],
                "wins": b["w_dn"],
                "losses": b["g_dn"] - b["w_dn"],
                "win_rate_pct": _pct(b["w_dn"], b["g_dn"]),
            },
            "last_14d_win_rate_pct": _pct(b["w_14d"], b["g_14d"]),
            "last_14d_games": b["g_14d"],
            "last_30d_win_rate_pct": _pct(b["w_30d"], b["g_30d"]),
            "last_30d_games": b["g_30d"],
            "last_60d_win_rate_pct": _pct(b["w_60d"], b["g_60d"]),
            "last_60d_games": b["g_60d"],
        }

    fn_sum = _format_mode_summary(fn_b, "FULL_NAME", fn_chain)
    tr_sum = _format_mode_summary(tr_b, "TRICODE", tr_chain)
    tot_eval = fn_b["games"]

    overall_delta = round(fn_sum["win_rate_pct"] - tr_sum["win_rate_pct"], 2)
    t3_delta = round(fn_sum["tier_3of3"]["win_rate_pct"] - tr_sum["tier_3of3"]["win_rate_pct"], 2)
    act_delta = round(fn_sum["actionable"]["win_rate_pct"] - tr_sum["actionable"]["win_rate_pct"], 2)

    head_to_head = {
        "evaluated_settled_games": tot_eval,
        "date_from": min_eval_dt,
        "date_to": eval_last_dt if tot_eval > 0 else (max_eval_dt or last_settled_dt),
        "full_name": fn_sum,
        "tricode": tr_sum,
        "leader_overall": "FULL_NAME" if overall_delta > 0 else ("TRICODE" if overall_delta < 0 else "TIE"),
        "delta_overall_pct": overall_delta,
        "leader_3of3": "FULL_NAME" if t3_delta > 0 else ("TRICODE" if t3_delta < 0 else "TIE"),
        "delta_3of3_pct": t3_delta,
        "leader_actionable": "FULL_NAME" if act_delta > 0 else ("TRICODE" if act_delta < 0 else "TIE"),
        "delta_actionable_pct": act_delta,
        "dual_agree": {
            "games": agree_games,
            "wins": agree_wins,
            "losses": agree_games - agree_wins,
            "win_rate_pct": _pct(agree_wins, agree_games),
            "share_pct": _pct(agree_games, tot_eval),
            "actionable": {
                "games": dual_act_games,
                "wins": dual_act_wins,
                "losses": dual_act_games - dual_act_wins,
                "win_rate_pct": _pct(dual_act_wins, dual_act_games),
                "coverage_pct": _pct(dual_act_games, tot_eval),
            },
            "no_trade": {
                "games": dual_nt_games,
                "would_have_won": dual_nt_wins,
                "avoided_losses": dual_nt_games - dual_nt_wins,
                "counterfactual_win_rate_pct": _pct(dual_nt_wins, dual_nt_games),
                "mismatch_veto_games": dual_veto_games,
                "mismatch_avoided_losses": dual_veto_avoided_l,
            },
        },
        "dual_3of3": {
            "games": dual3_games,
            "wins": dual3_wins,
            "losses": dual3_games - dual3_wins,
            "win_rate_pct": _pct(dual3_wins, dual3_games),
            "share_pct": _pct(dual3_games, tot_eval),
        },
        "disagree": {
            "games": disagree_games,
            "full_name_wins": disagree_fn_wins,
            "tricode_wins": disagree_tr_wins,
            "full_name_win_rate_pct": _pct(disagree_fn_wins, disagree_games),
            "tricode_win_rate_pct": _pct(disagree_tr_wins, disagree_games),
        },
    }

    combo_simulator = {
        "FULL_NAME": _simulate_nightly_combos(fn_night_3of3, "FULL_NAME"),
        "TRICODE": _simulate_nightly_combos(tr_night_3of3, "TRICODE"),
        "DUAL_3OF3": _simulate_nightly_combos(dual_night_3of3, "DUAL_3OF3"),
    }

    loss_autopsy = _compute_cached_5season_loss_autopsy(
        smart_engine=smart_engine,
        fn_ds=fn_ds,
        tr_ds=tr_ds,
        fn_mtime=fn_mtime,
        tr_mtime=tr_mtime,
        fn_chain=fn_chain,
        tr_chain=tr_chain,
        fn_chains_all=fn_state["chains"],
        tr_chains_all=tr_state["chains"],
        fn_ref3=fn_ref3,
        tr_ref3=tr_ref3,
        second_dt=second_dt,
        gates_cfg=gates_cfg,
    )

    monthly_comparison = []
    for ym in sorted(monthly_map.keys(), reverse=True):
        mr = monthly_map[ym]
        monthly_comparison.append(
            {
                "month": ym,
                "games": mr["games"],
                "full_name_wins": mr["fn_wins"],
                "full_name_win_rate_pct": _pct(mr["fn_wins"], mr["games"]),
                "tricode_wins": mr["tr_wins"],
                "tricode_win_rate_pct": _pct(mr["tr_wins"], mr["games"]),
                "full_name_3of3_games": mr["fn_3of3_g"],
                "full_name_3of3_win_rate_pct": _pct(mr["fn_3of3_w"], mr["fn_3of3_g"]),
                "tricode_3of3_games": mr["tr_3of3_g"],
                "tricode_3of3_win_rate_pct": _pct(mr["tr_3of3_w"], mr["tr_3of3_g"]),
                "dual_3of3_games": mr["dual3_g"],
                "dual_3of3_win_rate_pct": _pct(mr["dual3_w"], mr["dual3_g"]),
            }
        )

    enriched_teams: List[Dict[str, Any]] = []
    for t_info in teams_ref:
        ta = team_acc.get(t_info["tricode"], {})
        tg = int(ta.get("games", 0))
        fn_w = int(ta.get("fn_wins", 0))
        tr_w = int(ta.get("tr_wins", 0))
        enriched_teams.append(
            {
                **t_info,
                "settled_games": tg,
                "full_name_wins": fn_w,
                "full_name_win_rate_pct": _pct(fn_w, tg),
                "tricode_wins": tr_w,
                "tricode_win_rate_pct": _pct(tr_w, tg),
                "full_name_3of3_win_rate_pct": _pct(int(ta.get("fn_3of3_w", 0)), int(ta.get("fn_3of3_g", 0))),
                "tricode_3of3_win_rate_pct": _pct(int(ta.get("tr_3of3_w", 0)), int(ta.get("tr_3of3_g", 0))),
            }
        )

    return {
        "ok": True,
        "has_both_modes": True,
        "strict_walk_forward": True,
        "window": window,
        "gates_config": gates_cfg,
        "head_to_head": head_to_head,
        "combo_simulator": combo_simulator,
        "loss_autopsy": loss_autopsy,
        "monthly_comparison": monthly_comparison,
        "teams_audit": enriched_teams,
        "games_comparison": list(reversed(games_comparison[-200:])),
        "all_games_for_export": list(reversed(games_comparison)),
        "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def export_analytics_report_xlsx(report: Dict[str, Any]) -> bytes:
    """Export Tab 5 `FULL_NAME` vs `TRICODE` Head-to-Head, Combo Simulator, 30-Team Audit, and 5-Season Loss Autopsy to `.xlsx`."""
    wb = openpyxl.Workbook()
    header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
    green_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
    gold_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
    header_font = Font(bold=True, color="F8FAFC")

    ws1 = wb.active
    ws1.title = "HeadToHead_Summary"
    ws1.append([f"{SERVICE_CODE} — گزارش مقایسه آماری مستقیم جمتریا: FULL_NAME در برابر TRICODE"])
    ws1["A1"].font = Font(bold=True, size=13)

    h2h = report.get("head_to_head")
    if h2h:
        ws1.append(
            [
                "بازه ارزیابی بدون نشت",
                f"{h2h['date_from']} تا {h2h['date_to']}",
                "تعداد بازی‌های تسویه‌شده",
                h2h["evaluated_settled_games"],
                "پیشتاز کلی",
                h2h["leader_overall"],
                "پیشتاز سیگنال خالص (Actionable)",
                h2h.get("leader_actionable", h2h["leader_3of3"]),
            ]
        )
        ws1.append([])
        ws1.append(
            [
                "حالت جمتریا",
                "کل بازی‌ها",
                "برد خام",
                "نرخ برد کل (%)",
                "سیگنال‌های خالص Actionable",
                "برد Actionable",
                "نرخ برد Actionable (%)",
                "بازی‌های NO_TRADE",
                "باخت‌های دفع‌شده NO_TRADE",
                "وتوی MISMATCH_VETO",
                "نرخ برد ۳/۳ (%)",
                "نرخ برد ۲/۳ (%)",
            ]
        )
        for cell in ws1[ws1.max_row]:
            cell.fill = header_fill
            cell.font = header_font

        for m_obj in (h2h["full_name"], h2h["tricode"]):
            act_o = m_obj.get("actionable") or {}
            nt_o = m_obj.get("no_trade") or {}
            ws1.append(
                [
                    m_obj["gematria_mode"],
                    m_obj["games"],
                    m_obj["wins"],
                    m_obj["win_rate_pct"],
                    act_o.get("games", 0),
                    act_o.get("wins", 0),
                    act_o.get("win_rate_pct", 0.0),
                    nt_o.get("games", 0),
                    nt_o.get("avoided_losses", 0),
                    nt_o.get("mismatch_veto_games", 0),
                    m_obj["tier_3of3"]["win_rate_pct"],
                    m_obj["tier_2of3"]["win_rate_pct"],
                ]
            )
        da = h2h["dual_agree"]
        d3 = h2h["dual_3of3"]
        da_act = da.get("actionable") or {}
        da_nt = da.get("no_trade") or {}
        ws1.append(
            [
                "DUAL_AGREE (توافق هر دو حالت)",
                da["games"],
                da["wins"],
                da["win_rate_pct"],
                da_act.get("games", 0),
                da_act.get("wins", 0),
                da_act.get("win_rate_pct", 0.0),
                da_nt.get("games", 0),
                da_nt.get("avoided_losses", 0),
                da_nt.get("mismatch_veto_games", 0),
                d3["win_rate_pct"],
                "",
            ]
        )
        for cell in ws1[ws1.max_row]:
            cell.fill = gold_fill

    # Sheet 2: Combo_Simulator_2Leg_3Leg
    ws2 = wb.create_sheet(title="Combo_Simulator_2Leg_3Leg")
    ws2.append(["شبیه‌ساز کمبوی ۲تایی و ۳تایی شبانه از سیگنال‌های خالص Actionable دارای توافق ۳/۳"])
    ws2["A1"].font = Font(bold=True, size=12)
    ws2.append(
        [
            "حالت جمتریا",
            "نوع سبد کمبو",
            "شب‌های واجد شرایط",
            "تعداد کل کمبوها",
            "برد کمبو",
            "باخت کمبو",
            "نرخ برد کمبو (%)",
            "ضریب سر‌به‌سر (Decimal Odds)",
        ]
    )
    for cell in ws2[ws2.max_row]:
        cell.fill = header_fill
        cell.font = header_font

    cs = report.get("combo_simulator") or {}
    for m_key in ("FULL_NAME", "TRICODE", "DUAL_3OF3"):
        m_sim = cs.get(m_key)
        if not m_sim:
            continue
        t2 = m_sim["top_2leg"]
        t3 = m_sim["top_3leg"]
        a2 = m_sim["all_pairs_2leg"]
        a3 = m_sim["all_triples_3leg"]
        ws2.append([m_key, "Top-2 (بهترین کمبوی ۲تایی هر شب)", t2["eligible_nights"], t2["eligible_nights"], t2["wins"], t2["losses"], t2["win_rate_pct"], t2["breakeven_decimal_odds"]])
        ws2.append([m_key, "Top-3 (بهترین کمبوی ۳تایی هر شب)", t3["eligible_nights"], t3["eligible_nights"], t3["wins"], t3["losses"], t3["win_rate_pct"], t3["breakeven_decimal_odds"]])
        ws2.append([m_key, "All C(k,2) Pairs (همه ترکیب‌های ۲تایی ۳/۳)", a2["eligible_nights"], a2["total_combos"], a2["wins"], a2["losses"], a2["win_rate_pct"], a2["breakeven_decimal_odds"]])
        ws2.append([m_key, "All C(k,3) Triples (همه ترکیب‌های ۳تایی ۳/۳)", a3["eligible_nights"], a3["total_combos"], a3["wins"], a3["losses"], a3["win_rate_pct"], a3["breakeven_decimal_odds"]])

    ws2.append([])
    ws2.append(["Date", "Mode", "3/3_Games_Count", "3/3_Single_Wins", "Top_2Leg_Outcome", "Top_2Leg_Legs", "Top_3Leg_Outcome", "Top_3Leg_Legs"])
    for cell in ws2[ws2.max_row]:
        cell.fill = header_fill
        cell.font = header_font
    for m_key in ("FULL_NAME", "TRICODE", "DUAL_3OF3"):
        for row_log in (cs.get(m_key) or {}).get("recent_nightly_combos", []):
            ws2.append(
                [
                    row_log["date"],
                    row_log["mode"],
                    row_log["count_3of3"],
                    row_log["wins_3of3"],
                    row_log["top_2leg_outcome"],
                    row_log["top_2leg_summary"],
                    row_log["top_3leg_outcome"],
                    row_log["top_3leg_summary"],
                ]
            )

    # Sheet 3: NBA_30_Teams_Audit
    ws3 = wb.create_sheet(title="NBA_30_Teams_Audit")
    ws3.append(
        [
            "Tricode",
            "Full_Name",
            "Conference",
            "Division",
            "Home_Arena",
            "City",
            "State",
            "Lat",
            "Lon",
            "IANA_Timezone",
            "FullName_Gem",
            "FullName_DEG_Mod360",
            "Tricode_Gem",
            "Tricode_DEG_Mod360",
            "Settled_Games",
            "FULL_NAME_WinRate_%",
            "TRICODE_WinRate_%",
        ]
    )
    for cell in ws3[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
    ws3.freeze_panes = "A2"
    for tm in report.get("teams_audit") or []:
        ws3.append(
            [
                tm["tricode"],
                tm["full_name"],
                tm["conference"],
                tm["division"],
                tm["arena_name"],
                tm["arena_city"],
                tm["arena_state"],
                tm["lat"],
                tm["lon"],
                tm["tz"],
                tm["full_name_gem"],
                tm["full_name_deg"],
                tm["tricode_gem"],
                tm["tricode_deg"],
                tm.get("settled_games", 0),
                tm.get("full_name_win_rate_pct", 0.0),
                tm.get("tricode_win_rate_pct", 0.0),
            ]
        )

    # Sheet 4: All_Games_Comparison
    ws4 = wb.create_sheet(title="All_Games_Comparison")
    ws4.append(
        [
            "Date",
            "Game_ID",
            "Matchup",
            "Arena",
            "Away_Score",
            "Home_Score",
            "Actual_Dir",
            "PreGame_WinPct_Diff",
            "FN_Pred",
            "FN_Vote",
            "FN_Conf_%",
            "FN_Status",
            "FN_Outcome",
            "TR_Pred",
            "TR_Vote",
            "TR_Conf_%",
            "TR_Status",
            "TR_Outcome",
            "Modes_Agree",
            "Dual_3of3_Lock",
        ]
    )
    for cell in ws4[1]:
        cell.fill = header_fill
        cell.font = header_font
    ws4.freeze_panes = "A2"
    for gr in report.get("all_games_for_export") or report.get("games_comparison") or []:
        pg = gr.get("pregame") or {}
        fn_gt = gr.get("fn_gate") or {}
        tr_gt = gr.get("tr_gate") or {}
        ws4.append(
            [
                gr["date"],
                gr["game_id"],
                gr["matchup"],
                gr["arena_name"],
                gr["away_score"],
                gr["home_score"],
                gr["actual_dir"],
                pg.get("win_pct_diff"),
                gr["fn_dir"],
                gr["fn_vote"],
                gr["fn_conf"],
                fn_gt.get("primary_reason") or fn_gt.get("signal_status") or "ACTIONABLE",
                gr["fn_outcome"],
                gr["tr_dir"],
                gr["tr_vote"],
                gr["tr_conf"],
                tr_gt.get("primary_reason") or tr_gt.get("signal_status") or "ACTIONABLE",
                gr["tr_outcome"],
                "YES" if gr["modes_agree"] else "NO",
                "YES" if gr["dual_3of3"] else "NO",
            ]
        )
        if gr.get("dual_actionable") and gr["fn_outcome"] == "WIN":
            for cell in ws4[ws4.max_row]:
                cell.fill = green_fill

    # Sheet 5: Loss_Autopsy_5Season
    autopsy = report.get("loss_autopsy")
    if autopsy:
        ws5 = wb.create_sheet(title="Loss_Autopsy_5Season")
        ws5.append(["کالبدشکافی کامل ۴ پترن باخت ۵ فصل (۵,۳۸۶ مسابقه Walk-Forward بدون نشت)"])
        ws5["A1"].font = Font(bold=True, size=12)
        ws5.append(["Pattern 1 — سهم توافق ضعیف ۲/۳ و خلوص همزاد پایین از کل باخت‌های ۵ فصل"])
        ws5.append(["Mode", "Games", "Losses", "2/3_Losses", "2/3_Loss_Share_%", "<60%_Share_%", "<62%_Share_%", "<65%_Share_%", "2/3_OR_<62%_Share_%"])
        for cell in ws5[ws5.max_row]:
            cell.fill = header_fill
            cell.font = header_font
        for mk, mv in (autopsy.get("pattern1_all_5seasons") or {}).items():
            ws5.append([mk, mv["games"], mv["losses"], mv["losses_2of3"], mv["loss_share_2of3_pct"], mv["loss_share_lt_60_pct"], mv["loss_share_lt_62_pct"], mv["loss_share_lt_65_pct"], mv["loss_share_2of3_or_lt_62_pct"]])

        ws5.append([])
        ws5.append(["Pattern 4 — باخت در بازی‌های یک‌طرفه فنی (PreGame_WinPct_Diff >= 20% و >= 25% پس از حداقل ۵ بازی فصل)"])
        ws5.append(["Mode", "Contra_>=20%_Games", "Contra_>=20%_Losses", "Contra_>=20%_LossRate_%", "Share_All_Losses_>=20%_%", "Contra_>=25%_Games", "Contra_>=25%_Losses", "Contra_>=25%_LossRate_%", "Share_All_Losses_>=25%_%"])
        for cell in ws5[ws5.max_row]:
            cell.fill = header_fill
            cell.font = header_font
        for mk, mv in (autopsy.get("pattern4_all_5seasons") or {}).items():
            d20 = mv["diff_20"]
            d25 = mv["diff_25"]
            ws5.append([mk, d20["contra_games"], d20["contra_losses"], d20["contra_loss_rate_pct"], d20["share_of_all_losses_pct"], d25["contra_games"], d25["contra_losses"], d25["contra_loss_rate_pct"], d25["share_of_all_losses_pct"]])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
