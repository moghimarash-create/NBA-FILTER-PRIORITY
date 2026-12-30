"""
100% Database-Driven Single-Game Smart Narrowing Engine, 94-Column Excel AutoFilter Facets,
3-Formula Reference Consensus (`ens_ref3_aligned`), and Leak-Free Walk-Forward Optimizer for NBA-FILTER-PRIORITY.

Key Architectural Guarantees:
  1. Zero Kalshi coupling, zero yfinance coupling, zero external API calls during narrowing.
  2. Dual Gematria Modes (`FULL_NAME` vs `TRICODE`), both operating as pure Single-Game Funnels (`min_samples = 5`)
     with independent 94-column Parquet tables (`nba_fullname.parquet` & `nba_tricode.parquet`) and independent
     Priority Chain slots (`پایه ۱..۵`, `کشف ۱`, `کشف ۲`, and 6 ensembles including `ens_ref3_aligned`).
  3. Multi-Game Unique Key (`game_id`) & Strict Zero-Leakage Guard:
     Every game row is uniquely indexed by `game_id`. In all Walk-Forward backtests, single-game narrowing,
     consensus evaluations, and priority optimizations, ONLY settled games (`Actual_Dir in ('UP', 'DOWN')`)
     strictly prior to the target game's ET date (`Game_Date_ET < Target_Game_Date_ET`) enter the candidate pool
     (`N = N_UP + N_DOWN`), guaranteeing zero leakage across same-night NBA games.
"""
from __future__ import annotations

import bisect
import copy
import datetime
import math
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import duckdb

from .asset_config import (
    DATASET_MODE_SPECS,
    DATASET_MODES,
    DEFAULT_DATASET_MODE,
    PRICE_DECIMALS,
    TRAIN_CUTOFF_DATE,
    DatasetMode,
    is_differential_mode,
    normalize_dataset_mode,
)
from .nba_autopsy_gates import (
    ARENA_POLARITY_REQUIRED_COLS,
    DIFFERENTIAL_TEAM_PLAYER_COLS,
    TEAM_MATCHUP_REQUIRED_COLS,
    compute_intra_season_pregame_records,
    evaluate_signal_gates,
    normalize_signal_gates_config,
)
from .schema import (
    BY_INDEX,
    COLUMNS_94,
    CORE_3X3_COLUMNS,
    DERIVED_COLUMNS,
    DIFFERENTIAL_EARLY_BANNED_SKY_COLS,
    DIFFERENTIAL_EXCLUDED_COL_KEYS,
    DIFFERENTIAL_SIGNED_COL_KEYS,
    EXCLUDED_DISCOVERY_COLUMNS,
    KEY_GRID_COLUMNS,
    NET_BCD_TOTAL_SPEC,
    ColumnSpec,
    resolve_column,
)

# Predictive column indices eligible for Walk-Forward Priority Optimization in Single-Game NBA Funnel:
# Excludes raw dates, row IDs, blank separators (D, I, N), Is_Same_Weekday, post-hoc Step 4 columns
# (`Astro_Power_Pct` col 86, `Astro_Power_Tier` col 87), and Group 7 outcome/score columns (88..94).
# Column 85 (`Astro_Power_Raw`) and Column 95 (`Net_BCD_Total`) remain active first-class predictors!
NON_PREDICTIVE_INDICES = {2, 3, 4, 9, 14, 20, 21, 23, 86, 87} | set(range(88, 95))

PERSIAN_WEEKDAY_LABELS: Dict[str, str] = {
    "MONDAY": "دوشنبه (Mon)",
    "TUESDAY": "سه‌شنبه (Tue)",
    "WEDNESDAY": "چهارشنبه (Wed)",
    "THURSDAY": "پنجشنبه (Thu)",
    "FRIDAY": "جمعه (Fri)",
    "SATURDAY": "شنبه (Sat)",
    "SUNDAY": "یکشنبه (Sun)",
}

PRIORITY_CHAINS_SCHEMA_VERSION = 10


def classify_sign_bin_5(val: Optional[float], q50: float) -> str:
    """
    Symmetric zero-centered 5-bin partition (`sign_range`) using Train-locked `q50` on `|x| > 0`:
      - `STRONG_NEG`: `x < -q50`
      - `MILD_NEG`:   `-q50 <= x < 0`
      - `ZERO`:       `x == 0`
      - `MILD_POS`:   `0 < x <= +q50`
      - `STRONG_POS`: `x > +q50`
    Strictly guarantees negative (`< 0`, Away) and positive (`> 0`, Home) values NEVER share a bin.
    """
    if val is None:
        return ""
    if abs(val) <= 1e-9:
        return "ZERO"
    if val < 0.0:
        return "STRONG_NEG" if val < (-q50 - 1e-9) else "MILD_NEG"
    return "STRONG_POS" if val > (q50 + 1e-9) else "MILD_POS"


def classify_sign_bin_7(val: Optional[float], q33: float, q67: float) -> str:
    """
    Symmetric zero-centered 7-bin partition (`sign_range` `q33/q67`) locked strictly on Train `< 2026-10-01`:
    Negative (`< 0`), zero (`== 0`), and positive (`> 0`) values NEVER share a bin.
    """
    if val is None:
        return ""
    if abs(val) <= 1e-9:
        return "ZERO"
    if val < 0.0:
        if val < (-q67 - 1e-9):
            return "STRONG_NEG"
        if val < (-q33 - 1e-9):
            return "MOD_NEG"
        return "MILD_NEG"
    if val > (q67 + 1e-9):
        return "STRONG_POS"
    if val > (q33 + 1e-9):
        return "MOD_POS"
    return "MILD_POS"


def _build_differential_default_chains(mode: DatasetMode) -> List[Dict[str, Any]]:
    """
    Build locked default Base 1..5 Priority Chains for differential modes (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`):
    - Zero `Spread_C_vs_B` and zero `Spread_Regime` (replaced by `Net_BCD_Total` + `BCD_Phase`).
    - R2 Rule: Steps 1..3 strictly signed differential predictors (`sign_range`), general sky columns only from Step 4+.
    """
    spec = DATASET_MODE_SPECS[mode]
    slug_dash = spec["slug"].replace("_", "-")
    badge_tag = mode.replace("_", "")
    return [
        {
            "id": spec["base1_id"],
            "timeframe": mode,
            "gematria_mode": mode,
            "locked_builtin": True,
            "is_base1_slot": True,
            "is_discovery_slot": False,
            "is_empty": False,
            "slot_type": "builtin",
            "name": f"فرمول پایه ۱ · تفاضل متقارن {mode} (Net_BCD_Total ← Channel_B ← Channel_C ← Net_Polarity ← BCD_Phase ← Ruler_Sync)",
            "method_badge": f"NBA-{badge_tag}-BASE1",
            "order_mode": "priority",
            "min_samples": 5,
            "max_cap": None,
            "steps": [
                {"col_key": "Net_BCD_Total", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Channel_B_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Channel_C_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Net_Polarity", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
                {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True},
            ],
        },
        {
            "id": f"nba-{slug_dash}-base-2",
            "timeframe": mode,
            "gematria_mode": mode,
            "locked_builtin": True,
            "is_discovery_slot": False,
            "is_empty": False,
            "slot_type": "builtin",
            "name": "فرمول پایه ۲ · تفاضل قطبیت و هارمونی متقارن (Net_Polarity ← Harmony_Ratio ← Astro_Power_Raw ← DAY ← Friend_Weight)",
            "method_badge": f"NBA-{badge_tag}-HARMONY",
            "order_mode": "priority",
            "min_samples": 5,
            "max_cap": None,
            "steps": [
                {"col_key": "Net_Polarity", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Harmony_Ratio", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Astro_Power_Raw", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
                {"col_key": "Friend_Weight", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Same_Weight", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
            ],
        },
        {
            "id": f"nba-{slug_dash}-base-3",
            "timeframe": mode,
            "gematria_mode": mode,
            "locked_builtin": True,
            "is_discovery_slot": False,
            "is_empty": False,
            "slot_type": "builtin",
            "name": "فرمول پایه ۳ · کانال‌های سه‌گانه B/C/D و زوایا (Channel_D_Score ← Net_BCD_Total ← Hard_Aspect_Pct ← Fast5_Net ← Outer5_Net)",
            "method_badge": f"NBA-{badge_tag}-BCD3",
            "order_mode": "priority",
            "min_samples": 5,
            "max_cap": None,
            "steps": [
                {"col_key": "Channel_D_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Net_BCD_Total", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Hard_Aspect_Pct", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Fast5_Net", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Outer5_Net", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Interaction_Regime", "mode": "exact", "tolerance": 0.0, "enabled": True},
            ],
        },
        {
            "id": f"nba-{slug_dash}-base-4",
            "timeframe": mode,
            "gematria_mode": mode,
            "locked_builtin": True,
            "is_discovery_slot": False,
            "is_empty": False,
            "slot_type": "builtin",
            "name": "فرمول پایه ۴ · عناصر تفاضلی و شکل رمل (Fire_Score ← Air_Score ← Water_Score ← Earth_Score ← GEO-FIG)",
            "method_badge": f"NBA-{badge_tag}-ELEM",
            "order_mode": "priority",
            "min_samples": 5,
            "max_cap": None,
            "steps": [
                {"col_key": "Fire_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Air_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Water_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Earth_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0.0, "enabled": True},
                {"col_key": "Dom_Elem_1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            ],
        },
        {
            "id": f"nba-{slug_dash}-base-5",
            "timeframe": mode,
            "gematria_mode": mode,
            "locked_builtin": True,
            "is_discovery_slot": False,
            "is_empty": False,
            "slot_type": "builtin",
            "name": "فرمول پایه ۵ · قدرت نجومی تفاضلی و فاز BCD (Astro_Power_Raw ← Net_BCD_Total ← Outer5_Net ← BCD_Phase ← Polarity_Lock ← DAY)",
            "method_badge": f"NBA-{badge_tag}-ASTRO",
            "order_mode": "priority",
            "min_samples": 5,
            "max_cap": None,
            "steps": [
                {"col_key": "Astro_Power_Raw", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Net_BCD_Total", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "Outer5_Net", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
                {"col_key": "Polarity_Lock", "mode": "exact", "tolerance": 0.0, "enabled": True},
                {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            ],
        },
    ]


# Locked Built-in Single-Game Priority Chains for FULL_NAME Gematria Mode (min_samples = 5)
DEFAULT_FULLNAME_PRIORITY_CHAINS: List[Dict[str, Any]] = [
    {
        "id": "nba-fullname-base-1",
        "timeframe": "FULL_NAME",
        "gematria_mode": "FULL_NAME",
        "locked_builtin": True,
        "is_base1_slot": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۱ · تقابل تیم‌ها و افق استادیوم (DAY ← BCD_Phase ← Spread_Regime ← Ruler_Sync ← Channel_B_Score ← Channel_C_Score)",
        "method_badge": "NBA-FULLNAME-BASE1",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Spread_Regime", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Channel_B_Score", "mode": "range", "tolerance": 10.5, "enabled": True},
            {"col_key": "Channel_C_Score", "mode": "range", "tolerance": 10.5, "enabled": True},
        ],
    },
    {
        "id": "nba-fullname-base-2",
        "timeframe": "FULL_NAME",
        "gematria_mode": "FULL_NAME",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۲ · روز و هارمونی زوایا (DAY ← Dom_Elem_2 ← Fire_Count ← Harmony ← Friend_W ← PRIM-3)",
        "method_badge": "NBA-FN-HARMONY",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Dom_Elem_2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Fire_Count", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "Harmony_Ratio", "mode": "range", "tolerance": 0.0285, "enabled": True},
            {"col_key": "Friend_Weight", "mode": "range", "tolerance": 2.24, "enabled": True},
            {"col_key": "ELE-PRIM-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Same_Weight", "mode": "range", "tolerance": 2.64, "enabled": True},
        ],
    },
    {
        "id": "nba-fullname-base-3",
        "timeframe": "FULL_NAME",
        "gematria_mode": "FULL_NAME",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۳ · کانال‌های جمتریای میزبان و میهمان (Dom_Elem_2 ← ELE-P-2 ← Spread_C_B ← Channel_B ← Channel_C)",
        "method_badge": "NBA-FN-CHANNELS",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "Dom_Elem_2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Spread_C_vs_B", "mode": "range", "tolerance": 14.56, "enabled": True},
            {"col_key": "Channel_B_Score", "mode": "range", "tolerance": 12.145, "enabled": True},
            {"col_key": "Opposite_Count", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Channel_C_Score", "mode": "range", "tolerance": 7.08, "enabled": True},
            {"col_key": "Soft_Aspect_Count", "mode": "range", "tolerance": 1.0, "enabled": True},
        ],
    },
    {
        "id": "nba-fullname-base-4",
        "timeframe": "FULL_NAME",
        "gematria_mode": "FULL_NAME",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۴ · گام‌به‌گام بیشترین تکرار همزادها (DAY ← GEO/PRIM/FINAL/ELE-P پنجره ۵ تا ۸)",
        "method_badge": "NBA-FN-STEP-5-8",
        "order_mode": "largest_freq",
        "min_samples": 5,
        "max_cap": 8,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-4", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-4", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-4", "mode": "exact", "tolerance": 0.0, "enabled": True},
        ],
    },
    {
        "id": "nba-fullname-base-5",
        "timeframe": "FULL_NAME",
        "gematria_mode": "FULL_NAME",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۵ · فاز BCD و قدرت نجومی خام استادیوم (DAY ← BCD_Phase ← Polarity_Lock ← Spread ← Astro_Power_Raw)",
        "method_badge": "NBA-FN-BCD-ASTRO",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Polarity_Lock", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Spread_C_vs_B", "mode": "range", "tolerance": 14.56, "enabled": True},
            {"col_key": "Harmony_Ratio", "mode": "range", "tolerance": 0.08, "enabled": True},
            {"col_key": "Astro_Power_Raw", "mode": "range", "tolerance": 6.68, "enabled": True},
        ],
    },
]

# Locked Built-in Single-Game Priority Chains for TRICODE Gematria Mode (min_samples = 5)
DEFAULT_TRICODE_PRIORITY_CHAINS: List[Dict[str, Any]] = [
    {
        "id": "nba-tricode-base-1",
        "timeframe": "TRICODE",
        "gematria_mode": "TRICODE",
        "locked_builtin": True,
        "is_base1_slot": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۱ · تقابل تیم‌ها و افق استادیوم (DAY ← BCD_Phase ← Spread_Regime ← Ruler_Sync ← Channel_B_Score ← Channel_C_Score)",
        "method_badge": "NBA-TRICODE-BASE1",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": copy.deepcopy(DEFAULT_FULLNAME_PRIORITY_CHAINS[0]["steps"]),
    },
    {
        "id": "nba-tricode-base-2",
        "timeframe": "TRICODE",
        "gematria_mode": "TRICODE",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۲ · روز و هارمونی زوایا (DAY ← Dom_Elem_2 ← Fire_Count ← Harmony ← Friend_W ← PRIM-3)",
        "method_badge": "NBA-TRI-HARMONY",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": copy.deepcopy(DEFAULT_FULLNAME_PRIORITY_CHAINS[1]["steps"]),
    },
    {
        "id": "nba-tricode-base-3",
        "timeframe": "TRICODE",
        "gematria_mode": "TRICODE",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۳ · کانال‌های جمتریای ۳حرفی (Dom_Elem_2 ← ELE-P-2 ← Spread_C_B ← Channel_B ← Channel_C)",
        "method_badge": "NBA-TRI-CHANNELS",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": copy.deepcopy(DEFAULT_FULLNAME_PRIORITY_CHAINS[2]["steps"]),
    },
    {
        "id": "nba-tricode-base-4",
        "timeframe": "TRICODE",
        "gematria_mode": "TRICODE",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۴ · گام‌به‌گام بیشترین تکرار همزادها (DAY ← GEO/PRIM/FINAL/ELE-P پنجره ۵ تا ۸)",
        "method_badge": "NBA-TRI-STEP-5-8",
        "order_mode": "largest_freq",
        "min_samples": 5,
        "max_cap": 8,
        "steps": copy.deepcopy(DEFAULT_FULLNAME_PRIORITY_CHAINS[3]["steps"]),
    },
    {
        "id": "nba-tricode-base-5",
        "timeframe": "TRICODE",
        "gematria_mode": "TRICODE",
        "locked_builtin": True,
        "is_discovery_slot": False,
        "is_empty": False,
        "slot_type": "builtin",
        "name": "فرمول پایه ۵ · فاز BCD و قدرت نجومی استادیوم (DAY ← BCD_Phase ← Polarity_Lock ← Spread ← Astro_Power)",
        "method_badge": "NBA-TRI-BCD-ASTRO",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": copy.deepcopy(DEFAULT_FULLNAME_PRIORITY_CHAINS[4]["steps"]),
    },
]

DEFAULT_PLAYER_J1_PRIORITY_CHAINS: List[Dict[str, Any]] = _build_differential_default_chains("PLAYER_J1")
DEFAULT_SCENARIO_C_PRIORITY_CHAINS: List[Dict[str, Any]] = _build_differential_default_chains("SCENARIO_C")
DEFAULT_SCENARIO_B_PRIORITY_CHAINS: List[Dict[str, Any]] = _build_differential_default_chains("SCENARIO_B")

DEFAULT_PRIORITY_CHAINS_BY_MODE: Dict[DatasetMode, List[Dict[str, Any]]] = {
    "PLAYER_J1": DEFAULT_PLAYER_J1_PRIORITY_CHAINS,
    "SCENARIO_C": DEFAULT_SCENARIO_C_PRIORITY_CHAINS,
    "SCENARIO_B": DEFAULT_SCENARIO_B_PRIORITY_CHAINS,
    "FULL_NAME": DEFAULT_FULLNAME_PRIORITY_CHAINS,
    "TRICODE": DEFAULT_TRICODE_PRIORITY_CHAINS,
}

# Backward-compatible module aliases
DEFAULT_PRIORITY_CHAINS = DEFAULT_FULLNAME_PRIORITY_CHAINS
DEFAULT_WEEKLY_PRIORITY_CHAINS = DEFAULT_TRICODE_PRIORITY_CHAINS

BUILTIN_FULLNAME_CHAIN_IDS: Tuple[str, ...] = tuple(c["id"] for c in DEFAULT_FULLNAME_PRIORITY_CHAINS)
BUILTIN_TRICODE_CHAIN_IDS: Tuple[str, ...] = tuple(c["id"] for c in DEFAULT_TRICODE_PRIORITY_CHAINS)
ALL_BUILTIN_CHAIN_IDS: set[str] = {
    c["id"]
    for ch_list in DEFAULT_PRIORITY_CHAINS_BY_MODE.values()
    for c in ch_list
}


def _build_ensemble_specs_for_mode(mode: DatasetMode) -> Tuple[Dict[str, Any], ...]:
    prefix = "" if mode == "FULL_NAME" else f"{DATASET_MODE_SPECS[mode]['chain_prefix']}_"
    b_tag = {
        "PLAYER_J1": "PJ1",
        "SCENARIO_C": "SCC",
        "SCENARIO_B": "SCB",
        "FULL_NAME": "FN",
        "TRICODE": "TRI",
    }[mode]
    return (
        {
            "id": f"{prefix}ens_base3_union",
            "name": "🔒 توافق ۳ پایه (۱+۲+۳) · استخر یکتای کل (Union)",
            "method_badge": f"{b_tag}-ENS-BASE3-UNION",
            "ensemble_group": "base3",
            "pool_mode": "union",
        },
        {
            "id": f"{prefix}ens_base3_aligned",
            "name": "🔒 توافق ۳ پایه (۱+۲+۳) · استخر هم‌جهت اکثریت (Aligned)",
            "method_badge": f"{b_tag}-ENS-BASE3-ALIGNED",
            "ensemble_group": "base3",
            "pool_mode": "aligned",
        },
        {
            "id": f"{prefix}ens_ref3_union",
            "name": "🔒 توافق مرجع (پایه ۱ + کشف ۱ و ۲) · استخر یکتای کل (Union)",
            "method_badge": f"{b_tag}-ENS-REF3-UNION",
            "ensemble_group": "ref3",
            "pool_mode": "union",
        },
        {
            "id": f"{prefix}ens_ref3_aligned",
            "name": "🔒 توافق مرجع ۳تایی (پایه ۱ + کشف ۱ و ۲) · استخر هم‌جهت اکثریت (Aligned)",
            "method_badge": f"{b_tag}-ENS-REF3-ALIGNED",
            "ensemble_group": "ref3",
            "pool_mode": "aligned",
        },
        {
            "id": f"{prefix}ens_base5_union",
            "name": "🔒 اَبَرتوافق ۵ پایه (۱ تا ۵) · استخر یکتای کل (Union)",
            "method_badge": f"{b_tag}-ENS-BASE5-UNION",
            "ensemble_group": "base5",
            "pool_mode": "union",
        },
        {
            "id": f"{prefix}ens_base5_aligned",
            "name": "🔒 اَبَرتوافق ۵ پایه (۱ تا ۵) · استخر هم‌جهت اکثریت (Aligned)",
            "method_badge": f"{b_tag}-ENS-BASE5-ALIGNED",
            "ensemble_group": "base5",
            "pool_mode": "aligned",
        },
    )


ENSEMBLE_CHAIN_SPECS: Dict[str, Tuple[Dict[str, Any], ...]] = {
    m: _build_ensemble_specs_for_mode(m) for m in DATASET_MODES
}

ENSEMBLE_SPECS_BY_ID: Dict[str, Dict[str, Any]] = {
    spec["id"]: {"timeframe": tf_k, "gematria_mode": tf_k, **spec}
    for tf_k, specs in ENSEMBLE_CHAIN_SPECS.items()
    for spec in specs
}
ALL_ENSEMBLE_CHAIN_IDS: set[str] = set(ENSEMBLE_SPECS_BY_ID.keys())


def _clean_mode(timeframe: Optional[str]) -> DatasetMode:
    return normalize_dataset_mode(timeframe, default=DEFAULT_DATASET_MODE)


def resolve_ensemble_id_for_mode(raw_id: Optional[str], timeframe: Optional[str]) -> Optional[str]:
    """Map an ensemble ID or cross-mode ensemble alias to the canonical ensemble ID of `timeframe`."""
    cid = str(raw_id or "").strip()
    if not cid:
        return None
    mode = _clean_mode(timeframe)
    base_suffixes = (
        "ens_base3_union",
        "ens_base3_aligned",
        "ens_ref3_union",
        "ens_ref3_aligned",
        "ens_base5_union",
        "ens_base5_aligned",
    )
    stripped = cid
    for pref in (
        "player_j1_",
        "scenario_c_",
        "scenario_b_",
        "tricode_",
        "weekly_",
        "fullname_",
        "daily_",
    ):
        if stripped.startswith(pref):
            stripped = stripped[len(pref) :]
            break
    if stripped in base_suffixes:
        return stripped if mode == "FULL_NAME" else f"{DATASET_MODE_SPECS[mode]['chain_prefix']}_{stripped}"
    if cid in ENSEMBLE_SPECS_BY_ID:
        return cid
    return None


def build_virtual_ensemble_chains(timeframe: str = DEFAULT_DATASET_MODE) -> List[Dict[str, Any]]:
    """Build the 6 read-only locked virtual ensemble chains for any of the 5 DatasetModes."""
    mode = _clean_mode(timeframe)
    out: List[Dict[str, Any]] = []
    for spec in ENSEMBLE_CHAIN_SPECS[mode]:
        out.append(
            {
                "id": spec["id"],
                "timeframe": mode,
                "gematria_mode": mode,
                "locked_builtin": True,
                "is_ensemble": True,
                "is_discovery_slot": False,
                "is_empty": False,
                "slot_type": "ensemble",
                "ensemble_group": spec["ensemble_group"],
                "pool_mode": spec["pool_mode"],
                "name": spec["name"],
                "method_badge": spec["method_badge"],
                "order_mode": "priority",
                "min_samples": 5,
                "max_cap": None,
                "steps": [],
            }
        )
    return out


DISCOVERY_SLOT_SPECS: Dict[str, Tuple[Tuple[str, int, str, str], ...]] = {
    "PLAYER_J1": (
        ("player_j1_discovery_1", 1, "🧪 فرمول کشف ۱", "PLAYERJ1-DISC-1"),
        ("player_j1_discovery_2", 2, "🧪 فرمول کشف ۲", "PLAYERJ1-DISC-2"),
    ),
    "SCENARIO_C": (
        ("scenario_c_discovery_1", 1, "🧪 فرمول کشف ۱", "SCENARIOC-DISC-1"),
        ("scenario_c_discovery_2", 2, "🧪 فرمول کشف ۲", "SCENARIOC-DISC-2"),
    ),
    "SCENARIO_B": (
        ("scenario_b_discovery_1", 1, "🧪 فرمول کشف ۱", "SCENARIOB-DISC-1"),
        ("scenario_b_discovery_2", 2, "🧪 فرمول کشف ۲", "SCENARIOB-DISC-2"),
    ),
    "FULL_NAME": (
        ("fullname_discovery_1", 1, "🧪 فرمول کشف ۱", "FULLNAME-DISC-1"),
        ("fullname_discovery_2", 2, "🧪 فرمول کشف ۲", "FULLNAME-DISC-2"),
    ),
    "TRICODE": (
        ("tricode_discovery_1", 1, "🧪 فرمول کشف ۱", "TRICODE-DISC-1"),
        ("tricode_discovery_2", 2, "🧪 فرمول کشف ۲", "TRICODE-DISC-2"),
    ),
}
ALL_DISCOVERY_SLOT_IDS: Dict[str, Tuple[str, int, str, str]] = {
    slot_id: (mode_key, slot_num, prefix_lbl, badge_code)
    for mode_key, items in DISCOVERY_SLOT_SPECS.items()
    for (slot_id, slot_num, prefix_lbl, badge_code) in items
}


def resolve_discovery_slot_for_mode(raw_id: Optional[str], timeframe: Optional[str]) -> Optional[str]:
    """Resolve discovery slot aliases (`discovery_1`, `daily_discovery_1`, etc.) to active mode."""
    cid = str(raw_id or "").strip().lower()
    if not cid:
        return None
    if cid in ALL_DISCOVERY_SLOT_IDS:
        return cid
    mode = _clean_mode(timeframe)
    if cid.endswith("discovery_1"):
        return str(DATASET_MODE_SPECS[mode]["disc1_id"])
    if cid.endswith("discovery_2"):
        return str(DATASET_MODE_SPECS[mode]["disc2_id"])
    return None


_DIFF_DISC_1_STEPS: List[Dict[str, Any]] = [
    {"col_key": "Channel_C_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Channel_C_Score (sign_range)"},
    {"col_key": "Net_Polarity", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Net_Polarity (sign_range)"},
    {"col_key": "Harmony_Ratio", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Harmony_Ratio (sign_range)"},
    {"col_key": "Polarity_Lock", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Polarity_Lock (دقیق)"},
    {"col_key": "Astro_Power_Raw", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Astro_Power_Raw (sign_range)"},
    {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Ruler_Sync (دقیق)"},
]

_DIFF_DISC_2_STEPS: List[Dict[str, Any]] = [
    {"col_key": "Channel_D_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Channel_D_Score (sign_range)"},
    {"col_key": "Fast5_Net", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Fast5_Net (sign_range)"},
    {"col_key": "Net_BCD_Total", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Net_BCD_Total (sign_range)"},
    {"col_key": "Hard_Aspect_Pct", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Hard_Aspect_Pct (sign_range)"},
    {"col_key": "Outer5_Net", "mode": "sign_range", "tolerance": 0.0, "enabled": True, "label": "Outer5_Net (sign_range)"},
    {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "BCD_Phase (دقیق)"},
]

DEFAULT_DISCOVERY_SLOT_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "player_j1_discovery_1": {"min_samples": 5, "steps": copy.deepcopy(_DIFF_DISC_1_STEPS)},
    "player_j1_discovery_2": {"min_samples": 5, "steps": copy.deepcopy(_DIFF_DISC_2_STEPS)},
    "scenario_c_discovery_1": {"min_samples": 5, "steps": copy.deepcopy(_DIFF_DISC_1_STEPS)},
    "scenario_c_discovery_2": {"min_samples": 5, "steps": copy.deepcopy(_DIFF_DISC_2_STEPS)},
    "scenario_b_discovery_1": {"min_samples": 5, "steps": copy.deepcopy(_DIFF_DISC_1_STEPS)},
    "scenario_b_discovery_2": {"min_samples": 5, "steps": copy.deepcopy(_DIFF_DISC_2_STEPS)},
    "fullname_discovery_1": {
        "min_samples": 5,
        "steps": [
            {"col_key": "Neutral_Weight", "mode": "range", "tolerance": 1.675, "enabled": True, "label": "Neutral_Weight (±1.675)"},
            {"col_key": "Channel_C_Score", "mode": "range", "tolerance": 2.7188, "enabled": True, "label": "Channel_C_Score (±2.7188)"},
            {"col_key": "Polarity_Lock", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Polarity_Lock (دقیق)"},
            {"col_key": "ELE-FINAL-2", "mode": "range", "tolerance": 1.0, "enabled": True, "label": "ELE-FINAL-2 (±1)"},
            {"col_key": "Astro_Power_Raw", "mode": "range", "tolerance": 6.68, "enabled": True, "label": "Astro_Power_Raw (±6.68)"},
            {"col_key": "Mercury_Pol", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Mercury_Pol (دقیق)"},
        ],
    },
    "fullname_discovery_2": {
        "min_samples": 5,
        "steps": [
            {"col_key": "Hard_Aspect_Count", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Hard_Aspect_Count (دقیق)"},
            {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Ruler_Sync (دقیق)"},
            {"col_key": "Channel_D_Score", "mode": "range", "tolerance": 4.9375, "enabled": True, "label": "Channel_D_Score (±4.9375)"},
            {"col_key": "Same_Pct", "mode": "range", "tolerance": 3.5, "enabled": True, "label": "Same_Pct (±3.5)"},
            {"col_key": "Water_Count", "mode": "range", "tolerance": 1.0, "enabled": True, "label": "Water_Count (±1)"},
            {"col_key": "Air_Count", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Air_Count (دقیق)"},
        ],
    },
    "tricode_discovery_1": {
        "min_samples": 5,
        "steps": [
            {"col_key": "Channel_B_Score", "mode": "range", "tolerance": 2.35, "enabled": True, "label": "Channel_B_Score (±2.35)"},
            {"col_key": "Opposite_Pct", "mode": "range", "tolerance": 1.4445, "enabled": True, "label": "Opposite_Pct (±1.4445)"},
            {"col_key": "Polarity_Lock", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Polarity_Lock (دقیق)"},
            {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Ruler_Sync (دقیق)"},
            {"col_key": "ELE-PRIM-2", "mode": "range", "tolerance": 1.0, "enabled": True, "label": "ELE-PRIM-2 (±1)"},
            {"col_key": "ELE-PRIM-4", "mode": "range", "tolerance": 1.0, "enabled": True, "label": "ELE-PRIM-4 (±1)"},
        ],
    },
    "tricode_discovery_2": {
        "min_samples": 5,
        "steps": [
            {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Ruler_Sync (دقیق)"},
            {"col_key": "Opposite_Pct", "mode": "range", "tolerance": 1.4445, "enabled": True, "label": "Opposite_Pct (±1.4445)"},
            {"col_key": "Spread_C_vs_B", "mode": "range", "tolerance": 3.45, "enabled": True, "label": "Spread_C_vs_B (±3.45)"},
            {"col_key": "Fast5_Yin", "mode": "range", "tolerance": 2.993, "enabled": True, "label": "Fast5_Yin (±2.993)"},
            {"col_key": "Same_Count", "mode": "range", "tolerance": 1.0, "enabled": True, "label": "Same_Count (±1)"},
            {"col_key": "Friend_Count", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": "Friend_Count (دقیق)"},
        ],
    },
}


def build_empty_discovery_slot(slot_id: str) -> Dict[str, Any]:
    mode_key, slot_num, prefix_lbl, badge_code = ALL_DISCOVERY_SLOT_IDS[slot_id]
    return {
        "id": slot_id,
        "timeframe": mode_key,
        "gematria_mode": mode_key,
        "locked_builtin": False,
        "is_discovery_slot": True,
        "discovery_slot": slot_num,
        "is_empty": True,
        "user_cleared": True,
        "slot_type": f"discovery_{slot_num}",
        "name": f"{prefix_lbl} (خالی — آماده ذخیره از بهینه‌ساز)",
        "method_badge": badge_code,
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [],
    }


def build_default_discovery_slot(slot_id: str) -> Dict[str, Any]:
    mode_key, slot_num, _, badge_code = ALL_DISCOVERY_SLOT_IDS[slot_id]
    spec = DEFAULT_DISCOVERY_SLOT_DEFAULTS.get(slot_id)
    if not spec or not spec.get("steps"):
        return build_empty_discovery_slot(slot_id)
    steps_copy = copy.deepcopy(spec["steps"])
    return {
        "id": slot_id,
        "timeframe": mode_key,
        "gematria_mode": mode_key,
        "locked_builtin": False,
        "is_discovery_slot": True,
        "discovery_slot": slot_num,
        "is_empty": False,
        "slot_type": f"discovery_{slot_num}",
        "name": build_discovery_slot_title(slot_id, steps_copy),
        "method_badge": badge_code,
        "order_mode": "priority",
        "min_samples": int(spec.get("min_samples") or 5),
        "max_cap": None,
        "steps": steps_copy,
    }


def build_discovery_slot_title(
    slot_id: str,
    steps: Sequence[Dict[str, Any]],
    custom_suffix: Optional[str] = None,
) -> str:
    _, _, prefix_lbl, _ = ALL_DISCOVERY_SLOT_IDS[slot_id]
    enabled_cols = [
        str(s.get("col_key") or "").replace("ELE-", "")
        for s in steps
        if s.get("col_key") and s.get("enabled", True)
    ]
    if not enabled_cols:
        enabled_cols = [str(s.get("col_key") or "").replace("ELE-", "") for s in steps if s.get("col_key")]
    if not enabled_cols:
        return f"{prefix_lbl} (خالی — آماده ذخیره از بهینه‌ساز)"
    chain_preview = " ← ".join(enabled_cols[:4])
    if len(enabled_cols) > 4:
        chain_preview += "…"
    if custom_suffix and custom_suffix.strip():
        clean = custom_suffix.strip()
        if clean.startswith(prefix_lbl):
            return clean
        return f"{prefix_lbl} · {clean}"
    return f"{prefix_lbl} · {chain_preview}"


BASE1_SLOT_SPECS: Dict[str, Tuple[str, str, str]] = {
    "PLAYER_J1": ("nba-player-j1-base-1", "🔒 فرمول پایه ۱", "NBA-PLAYERJ1-BASE1"),
    "SCENARIO_C": ("nba-scenario-c-base-1", "🔒 فرمول پایه ۱", "NBA-SCENARIOC-BASE1"),
    "SCENARIO_B": ("nba-scenario-b-base-1", "🔒 فرمول پایه ۱", "NBA-SCENARIOB-BASE1"),
    "FULL_NAME": ("nba-fullname-base-1", "🔒 فرمول پایه ۱", "NBA-FULLNAME-BASE1"),
    "TRICODE": ("nba-tricode-base-1", "🔒 فرمول پایه ۱", "NBA-TRICODE-BASE1"),
}
ALL_BASE1_SLOT_IDS: Dict[str, Tuple[str, str, str]] = {
    slot_id: (mode_key, prefix_lbl, badge_code)
    for mode_key, (slot_id, prefix_lbl, badge_code) in BASE1_SLOT_SPECS.items()
}


def resolve_base1_slot_for_mode(raw_id: Optional[str], timeframe: Optional[str]) -> Optional[str]:
    """Resolve Base 1 slot aliases (`base_1`, `player_j1_base_1`, etc.) to active mode."""
    cid = str(raw_id or "").strip().lower()
    if not cid:
        return None
    if cid in ALL_BASE1_SLOT_IDS:
        return cid
    mode = _clean_mode(timeframe)
    if cid in (
        "base_1",
        "base1",
        "nba_base_1",
        "nba-base-1",
        "player_j1_base_1",
        "scenario_c_base_1",
        "scenario_b_base_1",
        "fullname_base_1",
        "tricode_base_1",
        "daily_base_1",
        "weekly_base_1",
    ):
        return str(DATASET_MODE_SPECS[mode]["base1_id"])
    return None


def build_base1_slot_title(
    slot_id: str,
    steps: Sequence[Dict[str, Any]],
    custom_suffix: Optional[str] = None,
) -> str:
    _, prefix_lbl, _ = ALL_BASE1_SLOT_IDS[slot_id]
    enabled_cols = [
        str(s.get("col_key") or "").replace("ELE-", "")
        for s in steps
        if s.get("col_key") and s.get("enabled", True)
    ]
    if not enabled_cols:
        enabled_cols = [str(s.get("col_key") or "").replace("ELE-", "") for s in steps if s.get("col_key")]
    chain_preview = " ← ".join(enabled_cols[:5])
    if len(enabled_cols) > 5:
        chain_preview += "…"
    if custom_suffix and custom_suffix.strip():
        clean = custom_suffix.strip()
        if clean.startswith(prefix_lbl) or clean.startswith("فرمول پایه ۱"):
            return clean
        return f"{prefix_lbl} · {clean}"
    return f"{prefix_lbl} · مرجع قفل‌شده ({chain_preview})"


def resolve_current_nba_season_start(last_settled_date_iso: str) -> str:
    """Return ISO start date (`YYYY-10-01`) of the current NBA season based on `last_settled_date_iso`."""
    dt = datetime.date.fromisoformat(last_settled_date_iso)
    season_start_year = dt.year if dt.month >= 10 else dt.year - 1
    return f"{season_start_year:04d}-10-01"


def get_column_family_info(spec: ColumnSpec) -> Tuple[str, str]:
    """Return deterministic `(family_key, persian_family_label)` for any 94-col predictor."""
    if spec.index in (85, 86, 87):
        return "astro_power", "قدرت نجومی"
    if spec.group_id == 4:
        return "bcd_channel", "کانال جمتریا BCD"
    if spec.index == 19:
        return "geomancy", "شکل رمل GEO"
    if spec.group_id == 1 and spec.index >= 5:
        return "elements_prim_p", "عناصر PRIM/P"
    if spec.index in (1, 22, 23, 24, 25, 26, 27, 28):
        return "calendar_ruler", "روز و ساعات سیاره‌ای"
    if spec.index in (40, 41, 42, 43):
        return "polarity_5x5", "قطبیت ۵×۵"
    if spec.group_id == 3:
        return "dom_elements", "عناصر غالب"
    if spec.group_id == 5:
        return "interaction", "برهم‌کنش زوایا"
    if spec.group_id == 6:
        return "planets_fast_outer", "سیارات Fast/Outer"
    return f"group_{spec.group_id}", spec.group_title


def _iso_week_monday(iso_date: str) -> Tuple[str, str]:
    """Return (monday_iso, sunday_iso) of the NBA calendar week containing iso_date."""
    dt = datetime.date.fromisoformat(iso_date)
    mon = dt - datetime.timedelta(days=dt.weekday())
    sun = mon + datetime.timedelta(days=6)
    return mon.isoformat(), sun.isoformat()


_META_SQL_SPECS: Tuple[Tuple[str, str], ...] = (
    ("game_id", "CAST(row_order AS VARCHAR)"),
    ("matchup", "''"),
    ("away_tricode", "''"),
    ("home_tricode", "''"),
    ("away_full_name", "''"),
    ("home_full_name", "''"),
    ("arena_name", "''"),
    ("arena_city", "''"),
    ("arena_state", "''"),
    ("arena_tz", "'America/New_York'"),
    ("arena_lat", "0.0"),
    ("arena_lon", "0.0"),
    ("is_neutral", "FALSE"),
    ("start_time_utc", "''"),
    ("start_time_local", "''"),
    ("start_time_et", "''"),
    ("deg1", "0"),
    ("deg2", "0"),
    ("deg3", "0"),
    ("home_gem", "0"),
    ("away_gem", "0"),
    ("combined_gem", "0"),
    ("asc_deg", "0.0"),
    ("mc_deg", "0.0"),
    ("game_status", "1"),
    ("game_status_text", "''"),
)


class _IndexedDataset:
    """Fast in-memory multi-game representation of a 94-column NBA Parquet slice (`FULL_NAME` or `TRICODE`)."""

    def __init__(self, parquet_path: Path, timeframe: str = "FULL_NAME") -> None:
        self.timeframe = _clean_mode(timeframe)
        self.gematria_mode = self.timeframe
        str_cols = ", ".join(c.str_col for c in COLUMNS_94)
        num_specs = [c for c in COLUMNS_94 if c.has_numeric]
        num_cols = ", ".join(c.num_col for c in num_specs)
        escaped_pq = str(parquet_path).replace("'", "''")

        local_conn = duckdb.connect(database=":memory:")
        try:
            pq_cols = {
                str(r[0])
                for r in local_conn.execute(
                    f"DESCRIBE SELECT * FROM read_parquet('{escaped_pq}')"
                ).fetchall()
            }
            meta_selects = [
                col_n if col_n in pq_cols else f"{fb} AS {col_n}"
                for col_n, fb in _META_SQL_SPECS
            ]
            order_clause = (
                "norm_date ASC, start_time_utc ASC, row_order ASC"
                if "start_time_utc" in pq_cols
                else "norm_date ASC, row_order ASC"
            )
            rows = local_conn.execute(
                f"""
                SELECT row_order, norm_date, actual_dir_norm, {', '.join(meta_selects)}, {str_cols}, {num_cols}
                FROM read_parquet('{escaped_pq}')
                WHERE is_daily AND norm_date <> ''
                ORDER BY {order_clause}
                """
            ).fetchall()
        finally:
            local_conn.close()

        self.total_daily = len(rows)
        self.row_orders: List[int] = []
        self.dates: List[str] = []
        self.actual_dirs: List[str] = []
        self.game_ids: List[str] = []
        self.game_meta: List[Dict[str, Any]] = []
        all_specs = [*COLUMNS_94, *DERIVED_COLUMNS]
        self.str_by_col: Dict[int, List[str]] = {c.index: [] for c in all_specs}
        self.num_by_col: Dict[int, List[Optional[float]]] = {
            c.index: [] for c in all_specs if c.has_numeric
        }

        meta_offset = 3
        meta_len = len(_META_SQL_SPECS)  # 26
        str_offset = meta_offset + meta_len  # 29
        num_offset = str_offset + 94  # 123

        for pos_i, r in enumerate(rows):
            ro = int(r[0])
            nd = str(r[1] or "")
            adir = str(r[2] or "")
            self.row_orders.append(ro)
            self.dates.append(nd)
            self.actual_dirs.append(adir)

            ms = r[meta_offset:str_offset]
            gid = str(ms[0] or f"{nd}_G{pos_i + 1:04d}")
            self.game_ids.append(gid)
            self.game_meta.append(
                {
                    "game_id": gid,
                    "matchup": str(ms[1] or ""),
                    "away_tricode": str(ms[2] or ""),
                    "home_tricode": str(ms[3] or ""),
                    "away_full_name": str(ms[4] or ""),
                    "home_full_name": str(ms[5] or ""),
                    "arena_name": str(ms[6] or ""),
                    "arena_city": str(ms[7] or ""),
                    "arena_state": str(ms[8] or ""),
                    "arena_tz": str(ms[9] or "America/New_York"),
                    "arena_lat": float(ms[10] or 0.0),
                    "arena_lon": float(ms[11] or 0.0),
                    "is_neutral": bool(ms[12]),
                    "start_time_utc": str(ms[13] or ""),
                    "start_time_local": str(ms[14] or ""),
                    "start_time_et": str(ms[15] or ""),
                    "deg1": int(ms[16] or 0),
                    "deg2": int(ms[17] or 0),
                    "deg3": int(ms[18] or 0),
                    "home_gem": int(ms[19] or 0),
                    "away_gem": int(ms[20] or 0),
                    "combined_gem": int(ms[21] or 0),
                    "asc_deg": round(float(ms[22] or 0.0), 2),
                    "mc_deg": round(float(ms[23] or 0.0), 2),
                    "game_status": int(ms[24] or 1),
                    "game_status_text": str(ms[25] or ""),
                }
            )

            for idx_0, c in enumerate(COLUMNS_94):
                self.str_by_col[c.index].append(r[str_offset + idx_0] or "")
            for n_i, c in enumerate(num_specs):
                val = r[num_offset + n_i]
                self.num_by_col[c.index].append(float(val) if val is not None else None)

            # Derived Column 95: Net_BCD_Total = Channel_B_Score (44) + Channel_C_Score (46) + Channel_D_Score (48)
            b_val = self.num_by_col[44][pos_i]
            c_val = self.num_by_col[46][pos_i]
            d_val = self.num_by_col[48][pos_i]
            if b_val is None and c_val is None and d_val is None:
                self.num_by_col[NET_BCD_TOTAL_SPEC.index].append(None)
                self.str_by_col[NET_BCD_TOTAL_SPEC.index].append("")
            else:
                net_bcd = round(float(b_val or 0.0) + float(c_val or 0.0) + float(d_val or 0.0), 4)
                if abs(net_bcd) <= 1e-9:
                    net_bcd = 0.0
                    net_str = "0"
                else:
                    net_str = f"{net_bcd:+.4f}".rstrip("0").rstrip(".")
                self.num_by_col[NET_BCD_TOTAL_SPEC.index].append(net_bcd)
                self.str_by_col[NET_BCD_TOTAL_SPEC.index].append(net_str)

        self.game_id_to_pos: Dict[str, int] = {}
        self.date_to_positions: Dict[str, List[int]] = {}
        self.date_to_pos: Dict[str, int] = {}
        for i, (d, gid) in enumerate(zip(self.dates, self.game_ids)):
            self.game_id_to_pos[gid] = i
            self.date_to_positions.setdefault(d, []).append(i)
            if d not in self.date_to_pos:
                self.date_to_pos[d] = i
        self.unique_dates: List[str] = sorted(self.date_to_positions.keys())

        # Settled subset indices (STRICTLY Actual_Dir in ('UP', 'DOWN'))
        self.settled_positions: List[int] = [
            i for i, ad in enumerate(self.actual_dirs) if ad in ("UP", "DOWN")
        ]
        self.pending_positions: List[int] = [
            i for i, ad in enumerate(self.actual_dirs) if ad == "PENDING"
        ]
        self.num_settled = len(self.settled_positions)
        self.settled_dates: List[str] = [self.dates[p] for p in self.settled_positions]

        self.up_mask: int = 0
        self.valid_settled_mask: int = 0
        self.settled_opens: List[Optional[float]] = []
        self.settled_closes: List[Optional[float]] = []
        self.settled_price_changes: List[float] = []
        self.settled_returns: List[float] = []
        p_open_list = self.num_by_col.get(89, [None] * self.total_daily)
        p_close_list = self.num_by_col.get(90, [None] * self.total_daily)
        p_chg_list = self.num_by_col.get(91, [None] * self.total_daily)
        p_ret_list = self.num_by_col.get(92, [None] * self.total_daily)

        for s_bit, pos in enumerate(self.settled_positions):
            if self.actual_dirs[pos] == "UP":
                self.up_mask |= 1 << s_bit
            op_v = p_open_list[pos]
            cl_v = p_close_list[pos]
            ch_v = p_chg_list[pos]
            rt_v = p_ret_list[pos]
            self.settled_opens.append(op_v)
            self.settled_closes.append(cl_v)
            self.settled_price_changes.append(float(ch_v) if ch_v is not None else 0.0)
            self.settled_returns.append(float(rt_v) if rt_v is not None else 0.0)
            if (
                op_v is not None
                and op_v > 0
                and cl_v is not None
                and cl_v > 0
                and ch_v is not None
                and rt_v is not None
                and not (math.isnan(op_v) or math.isnan(cl_v) or math.isnan(ch_v) or math.isnan(rt_v))
                and not (math.isinf(op_v) or math.isinf(cl_v) or math.isinf(ch_v) or math.isinf(rt_v))
            ):
                self.valid_settled_mask |= 1 << s_bit
        self.down_mask: int = ((1 << self.num_settled) - 1) ^ self.up_mask

        self.cat_masks: Dict[int, Dict[str, int]] = {}
        self.col_bounds: Dict[int, Tuple[float, float]] = {}
        self.sorted_num_index: Dict[int, Tuple[List[float], List[int]]] = {}

        for c in all_specs:
            if c.kind == "blank":
                continue
            by_str: Dict[str, int] = {}
            c_strs = self.str_by_col[c.index]
            for s_bit, pos in enumerate(self.settled_positions):
                sv = c_strs[pos]
                if sv != "":
                    by_str[sv] = by_str.get(sv, 0) | (1 << s_bit)
            self.cat_masks[c.index] = by_str

            if c.has_numeric:
                c_nums = self.num_by_col[c.index]
                pairs: List[Tuple[float, int]] = []
                for s_bit, pos in enumerate(self.settled_positions):
                    nv = c_nums[pos]
                    if nv is not None:
                        pairs.append((nv, s_bit))
                if pairs:
                    pairs.sort(key=lambda x: x[0])
                    s_vals = [p[0] for p in pairs]
                    prefix_masks: List[int] = [0] * (len(pairs) + 1)
                    acc = 0
                    for idx_p, (_, bit_i) in enumerate(pairs):
                        acc |= 1 << bit_i
                        prefix_masks[idx_p + 1] = acc
                    self.col_bounds[c.index] = (s_vals[0], s_vals[-1])
                    self.sorted_num_index[c.index] = (s_vals, prefix_masks)

        # Auto-detect differential dataset mode (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`, or uploaded differential table)
        emp_diff = (
            self.col_bounds.get(29, (0.0, 0.0))[0] < -1e-6
            and self.col_bounds.get(40, (0.0, 0.0))[0] < -1e-6
        )
        self.is_differential: bool = bool(is_differential_mode(self.timeframe) or emp_diff)

        self.tie_feature_cols: List[int] = [
            c.index
            for c in COLUMNS_94
            if c.index not in NON_PREDICTIVE_INDICES
            and c.kind in ("categorical", "discrete_numeric")
            and not (self.is_differential and c.col_key in DIFFERENTIAL_EXCLUDED_COL_KEYS)
        ]

        # Symmetric Sign-Preserving Quantiles (`q33`, `q50`, `q67` on `|x| > 0`) locked EXCLUSIVELY on Train `< 2026-10-01`
        train_s_bits: List[int] = [
            sb for sb, dt in enumerate(self.settled_dates) if dt < TRAIN_CUTOFF_DATE
        ]
        if not train_s_bits and self.num_settled > 0:
            # Chronological fallback only for synthetic test fixtures that have 0 dates prior to 2026-10-01
            train_s_bits = list(range(max(1, int(self.num_settled * 0.75))))
        self.train_settled_count: int = len(train_s_bits)

        def _interp_q(sorted_abs: List[float], q_frac: float, default_v: float) -> float:
            if not sorted_abs:
                return default_v
            pf = q_frac * (len(sorted_abs) - 1)
            lo_i = int(math.floor(pf))
            hi_i = int(math.ceil(pf))
            return float(sorted_abs[lo_i] + (pf - lo_i) * (sorted_abs[hi_i] - sorted_abs[lo_i]))

        self.sign_quantiles: Dict[int, Dict[str, Any]] = {}
        self.row_sign_bins: Dict[int, List[str]] = {}
        self.sign_bin_masks: Dict[int, Dict[str, int]] = {}
        self.row_sign_bins_q33: Dict[int, List[str]] = {}
        self.sign_bin_masks_q33: Dict[int, Dict[str, int]] = {}

        for c in all_specs:
            if not c.has_numeric or c.col_key not in DIFFERENTIAL_SIGNED_COL_KEYS:
                continue
            c_nums = self.num_by_col[c.index]
            abs_nz = sorted(
                abs(v)
                for sb in train_s_bits
                if (v := c_nums[self.settled_positions[sb]]) is not None and abs(v) > 1e-9
            )
            q33 = round(_interp_q(abs_nz, 1.0 / 3.0, 0.5), 6)
            q50 = round(_interp_q(abs_nz, 0.50, 1.0), 6)
            q67 = round(_interp_q(abs_nz, 2.0 / 3.0, 1.5), 6)
            self.sign_quantiles[c.index] = {
                "q33": q33,
                "q50": q50,
                "q67": q67,
                "train_nonzero_n": len(abs_nz),
                "train_cutoff_date": TRAIN_CUTOFF_DATE,
            }
            bins5 = [classify_sign_bin_5(v, q50) for v in c_nums]
            bins7 = [classify_sign_bin_7(v, q33, q67) for v in c_nums]
            self.row_sign_bins[c.index] = bins5
            self.row_sign_bins_q33[c.index] = bins7

            m5: Dict[str, int] = {}
            m7: Dict[str, int] = {}
            for s_bit, pos in enumerate(self.settled_positions):
                b5 = bins5[pos]
                if b5:
                    m5[b5] = m5.get(b5, 0) | (1 << s_bit)
                b7 = bins7[pos]
                if b7:
                    m7[b7] = m7.get(b7, 0) | (1 << s_bit)
            self.sign_bin_masks[c.index] = m5
            self.sign_bin_masks_q33[c.index] = m7

        # Leak-free intra-season pre-game records (`Game_Date_ET < Target_Game_Date_ET` within same season)
        self.pregame_records: List[Dict[str, Any]] = compute_intra_season_pregame_records(self)

    def range_bitmask(self, col_index: int, lo: float, hi: float) -> int:
        """O(log N) exact bitmask of all settled rows where lo <= num_val <= hi."""
        entry = self.sorted_num_index.get(col_index)
        if not entry:
            return 0
        s_vals, prefix_masks = entry
        left = bisect.bisect_left(s_vals, lo - 1e-9)
        right = bisect.bisect_right(s_vals, hi + 1e-9)
        if right <= left:
            return 0
        return prefix_masks[right] ^ prefix_masks[left]

    def walk_forward_pool_mask(self, target_date: str, include_today: bool = False) -> int:
        """
        Strict Zero-Leakage Bitmask:
        When `include_today=False`, uses `bisect_left(self.settled_dates, target_date)` so ONLY settled games
        (`Actual_Dir in ('UP', 'DOWN')`) whose `Game_Date_ET < Target_Game_Date_ET` are included.
        Every game played on `target_date` (same-night games) and every future game is 100% excluded.
        """
        if include_today:
            return (1 << self.num_settled) - 1
        cutoff = bisect.bisect_left(self.settled_dates, target_date)
        if cutoff <= 0:
            return 0
        return (1 << cutoff) - 1

    def resolve_nearest_date(self, requested_date: Optional[str]) -> str:
        t_date = (requested_date or "").strip()
        if t_date in self.date_to_positions:
            return t_date
        if t_date and self.unique_dates:
            idx = bisect.bisect_left(self.unique_dates, t_date)
            if idx < len(self.unique_dates):
                return self.unique_dates[idx]
            return self.unique_dates[-1]
        return self.settled_dates[-1] if self.settled_dates else (self.dates[-1] if self.dates else "")

    def resolve_target_pos(
        self,
        requested_date: Optional[str] = None,
        target_game_id: Optional[str] = None,
    ) -> Tuple[str, str, int]:
        """
        Resolve `(target_date, target_game_id, pos)` accurately across multi-game NBA slates:
        - If `target_game_id` exists in `game_id_to_pos` and (`requested_date` is empty or matches that game's date),
          selects that exact game.
        - Otherwise resolves `requested_date` to a valid slate date and selects the first game of that slate.
        """
        req_gid = (target_game_id or "").strip()
        req_dt = (requested_date or "").strip()
        if req_gid and req_gid in self.game_id_to_pos:
            pos = self.game_id_to_pos[req_gid]
            g_dt = self.dates[pos]
            if not req_dt or req_dt == g_dt or req_dt not in self.date_to_positions:
                return g_dt, req_gid, pos
        t_date = self.resolve_nearest_date(req_dt)
        pos = self.date_to_positions[t_date][0]
        return t_date, self.game_ids[pos], pos

    def games_on_date_summary(self, iso_date: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for pos in self.date_to_positions.get(iso_date, []):
            gm = self.game_meta[pos]
            op_v = self.num_by_col[89][pos]
            cl_v = self.num_by_col[90][pos]
            ch_v = self.num_by_col[91][pos]
            rt_v = self.num_by_col[92][pos]
            out.append(
                {
                    "row_order": self.row_orders[pos],
                    "game_id": gm["game_id"],
                    "date": self.dates[pos],
                    "matchup": gm["matchup"] or f"Game #{self.row_orders[pos]}",
                    "away_tricode": gm["away_tricode"],
                    "home_tricode": gm["home_tricode"],
                    "away_full_name": gm["away_full_name"],
                    "home_full_name": gm["home_full_name"],
                    "arena_name": gm["arena_name"],
                    "arena_city": gm["arena_city"],
                    "arena_tz": gm["arena_tz"],
                    "is_neutral": gm["is_neutral"],
                    "start_time_et": gm["start_time_et"],
                    "start_time_local": gm["start_time_local"],
                    "deg1": gm["deg1"],
                    "deg2": gm["deg2"],
                    "deg3": gm["deg3"],
                    "asc_deg": gm["asc_deg"],
                    "mc_deg": gm["mc_deg"],
                    "actual_dir": self.actual_dirs[pos],
                    "away_score": int(round(op_v)) if op_v is not None else None,
                    "home_score": int(round(cl_v)) if cl_v is not None else None,
                    "margin": int(round(ch_v)) if ch_v is not None else None,
                    "total_points": int(round(rt_v)) if rt_v is not None else None,
                    "pregame": self.pregame_records[pos],
                }
            )
        return out

    def format_row_summary(
        self,
        daily_pos: int,
        compact: bool = True,
        extra_keys: Sequence[str] = (),
    ) -> Dict[str, Any]:
        """Format a single NBA game row into UI-friendly dictionary with full stadium & gematria metadata."""
        close_p = self.num_by_col[90][daily_pos]
        open_p = self.num_by_col[89][daily_pos]
        chg_p = self.num_by_col[91][daily_pos]
        ret_p = self.num_by_col[92][daily_pos]
        gm = self.game_meta[daily_pos]

        if compact:
            wanted = set(KEY_GRID_COLUMNS) | set(CORE_3X3_COLUMNS) | set(extra_keys) | {"Ruler_Sync", "Net_BCD_Total"}
            cells = {
                c.col_key: self.str_by_col[c.index][daily_pos]
                for c in (*COLUMNS_94, *DERIVED_COLUMNS)
                if c.col_key in wanted
            }
        else:
            cells = {c.col_key: self.str_by_col[c.index][daily_pos] for c in (*COLUMNS_94, *DERIVED_COLUMNS)}

        away_sc = int(round(open_p)) if open_p is not None else None
        home_sc = int(round(close_p)) if close_p is not None else None
        margin_sc = int(round(chg_p)) if chg_p is not None else None
        total_pts = int(round(ret_p)) if ret_p is not None else None

        return {
            "row_order": self.row_orders[daily_pos],
            "timeframe": self.timeframe,
            "gematria_mode": self.gematria_mode,
            "is_differential": self.is_differential,
            "date": self.dates[daily_pos],
            "date_raw": self.str_by_col[2][daily_pos] or self.dates[daily_pos],
            "day": self.str_by_col[1][daily_pos],
            "weekday": self.str_by_col[22][daily_pos],
            **gm,
            "away_score": away_sc,
            "home_score": home_sc,
            "margin": margin_sc,
            "total_points": total_pts,
            "price": home_sc if home_sc is not None else away_sc,
            "open_price": away_sc,
            "close_price": home_sc,
            "price_change": margin_sc,
            "return_pct": total_pts,
            "actual_dir": self.actual_dirs[daily_pos],
            "net_bcd_total": self.num_by_col[NET_BCD_TOTAL_SPEC.index][daily_pos],
            "prim": [
                self.str_by_col[15][daily_pos],
                self.str_by_col[16][daily_pos],
                self.str_by_col[17][daily_pos],
                self.str_by_col[18][daily_pos],
            ],
            "final": [
                self.str_by_col[10][daily_pos],
                self.str_by_col[11][daily_pos],
                self.str_by_col[12][daily_pos],
                self.str_by_col[13][daily_pos],
            ],
            "ele_p": [
                self.str_by_col[5][daily_pos],
                self.str_by_col[6][daily_pos],
                self.str_by_col[7][daily_pos],
                self.str_by_col[8][daily_pos],
            ],
            "geo_fig": self.str_by_col[19][daily_pos],
            "pregame": self.pregame_records[daily_pos],
            "cells": cells,
        }


class SmartNarrowingEngine:
    """High-speed 100% database-driven Multi-Game NBA Smart Narrowing, 94-Col AutoFilter & Walk-Forward Optimizer."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cache: Dict[Tuple[str, str], Tuple[int, _IndexedDataset]] = {}
        self._member_eval_cache: Dict[Tuple[Any, ...], Dict[int, Dict[str, Any]]] = {}
        self._ensemble_window_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
        self._optimizer_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def _get_indexed(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: Optional[duckdb.DuckDBPyConnection] = None,
        tbl: str = "",
        timeframe: str = DEFAULT_DATASET_MODE,
    ) -> _IndexedDataset:
        tf = _clean_mode(timeframe)
        mtime = parquet_path.stat().st_mtime_ns
        cache_key = (profile_id, tf)
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached and cached[0] == mtime:
                return cached[1]
            indexed = _IndexedDataset(parquet_path, timeframe=tf)
            self._cache[cache_key] = (mtime, indexed)
            return indexed

    def invalidate(self, profile_id: str) -> None:
        with self._lock:
            for k in list(self._cache.keys()):
                if k[0] == profile_id:
                    self._cache.pop(k, None)
            for mk in list(self._member_eval_cache.keys()):
                if mk[0] == profile_id:
                    self._member_eval_cache.pop(mk, None)
            for ek in list(self._ensemble_window_cache.keys()):
                if ek[0] == profile_id:
                    self._ensemble_window_cache.pop(ek, None)
            for ok in list(self._optimizer_cache.keys()):
                if ok[0] == profile_id:
                    self._optimizer_cache.pop(ok, None)

    def get_column_default_tolerances(
        self,
        profile_id: str,
        parquet_path: Path,
        timeframe: str = DEFAULT_DATASET_MODE,
    ) -> Dict[str, Dict[str, Any]]:
        tf = _clean_mode(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, timeframe=tf)
        out: Dict[str, Dict[str, Any]] = {}
        for c in (*COLUMNS_94, *DERIVED_COLUMNS):
            if c.kind == "blank" or c.is_outcome:
                continue
            fam_key, fam_lbl = get_column_family_info(c)
            eligible = (
                c.index not in NON_PREDICTIVE_INDICES
                and c.col_key not in EXCLUDED_DISCOVERY_COLUMNS
            )
            if idx_ds.is_differential and c.col_key in DIFFERENTIAL_EXCLUDED_COL_KEYS:
                eligible = False

            if idx_ds.is_differential and c.has_numeric and c.col_key in DIFFERENTIAL_SIGNED_COL_KEYS:
                mn, mx = idx_ds.col_bounds.get(c.index, (0.0, 0.0))
                out[c.col_key] = {
                    "col_key": c.col_key,
                    "eligible": eligible,
                    "mode": "sign_range",
                    "tolerance": 0.0,
                    "has_numeric_bounds": c.index in idx_ds.col_bounds,
                    "excel_min": round(float(mn), 4),
                    "excel_max": round(float(mx), 4),
                    "sign_quantiles": idx_ds.sign_quantiles.get(c.index),
                    "family_key": fam_key,
                    "family_label": fam_lbl,
                }
            elif c.has_numeric and c.index in idx_ds.col_bounds:
                mn, mx = idx_ds.col_bounds[c.index]
                span = mx - mn if mx > mn else 0.0
                if c.kind == "discrete_numeric":
                    tol = 1.0 if span <= 35.0 else float(max(1.0, round(span * 0.08)))
                else:
                    tol = round(span * 0.08, 4)
                mode = "range" if tol > 0 else "exact"
                out[c.col_key] = {
                    "col_key": c.col_key,
                    "eligible": eligible,
                    "mode": mode,
                    "tolerance": tol,
                    "has_numeric_bounds": True,
                    "excel_min": round(float(mn), 4),
                    "excel_max": round(float(mx), 4),
                    "family_key": fam_key,
                    "family_label": fam_lbl,
                }
            else:
                out[c.col_key] = {
                    "col_key": c.col_key,
                    "eligible": eligible,
                    "mode": "exact",
                    "tolerance": 0.0,
                    "has_numeric_bounds": False,
                    "excel_min": None,
                    "excel_max": None,
                    "family_key": fam_key,
                    "family_label": fam_lbl,
                }
        return out

    def compute_formula_consensus(
        self,
        profile_id: str,
        parquet_path: Path,
        chains_for_tf: Sequence[Dict[str, Any]],
        target_date: Optional[str] = None,
        timeframe: str = DEFAULT_DATASET_MODE,
        target_game_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Evaluate leak-free Walk-Forward (`Game_Date_ET < Target_Game_Date_ET`) 3-formula reference consensus:
          1. Base Formula 1 (`پایه ۱`)
          2. Discovery Slot 1 (`🧪 فرمول کشف ۱`)
          3. Discovery Slot 2 (`🧪 فرمول کشف ۲`)
        """
        t0 = time.perf_counter()
        tf = _clean_mode(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, timeframe=tf)
        if idx_ds.total_daily == 0:
            raise ValueError("دیتابیس خالی است.")

        t_date, resolved_gid, t_pos = idx_ds.resolve_target_pos(target_date, target_game_id)
        strict_pool = idx_ds.walk_forward_pool_mask(t_date, include_today=False)

        spec_m = DATASET_MODE_SPECS[tf]
        base_id = str(spec_m["base1_id"])
        disc1_id = str(spec_m["disc1_id"])
        disc2_id = str(spec_m["disc2_id"])

        by_id = {str(ch.get("id") or ""): ch for ch in chains_for_tf}
        base_chain = by_id.get(base_id) or next(
            (ch for ch in chains_for_tf if ch.get("locked_builtin") and not ch.get("is_ensemble")),
            DEFAULT_PRIORITY_CHAINS_BY_MODE[tf][0],
        )

        ref_specs: List[Tuple[str, str, Dict[str, Any]]] = [("builtin_1", "پایه ۱", base_chain)]
        for slot_type, short_lbl, sid in (
            ("discovery_1", "کشف ۱", disc1_id),
            ("discovery_2", "کشف ۲", disc2_id),
        ):
            ch_obj = by_id.get(sid)
            if ch_obj and not ch_obj.get("is_empty", False) and (ch_obj.get("steps") or []):
                ref_specs.append((slot_type, short_lbl, ch_obj))

        formulas_out: List[Dict[str, Any]] = []
        up_votes = 0
        down_votes = 0

        for slot_type, short_lbl, ch_obj in ref_specs:
            resolved = self._resolve_chain_steps(ch_obj.get("steps") or [], is_differential=idx_ds.is_differential)
            safe_min = max(1, int(ch_obj.get("min_samples") or 5))
            max_cap = ch_obj.get("max_cap")
            ord_mode = str(ch_obj.get("order_mode") or "priority")

            ev = self._evaluate_day_narrowing(
                idx_ds=idx_ds,
                target_pos=t_pos,
                initial_pool_mask=strict_pool,
                resolved_chain=resolved,
                safe_min=safe_min,
                max_cap=max_cap,
                order_mode=ord_mode,
                record_trace=False,
            )
            p_mask = ev["pool_mask"] & strict_pool
            up_c = (p_mask & idx_ds.up_mask).bit_count()
            fin_n = p_mask.bit_count()
            dn_c = fin_n - up_c
            p_dir = ev["predicted_dir"]
            conf_pct = round(max(up_c, dn_c) / fin_n * 100.0, 1) if fin_n > 0 else 50.0

            max_twin_dt: Optional[str] = None
            if strict_pool != 0 and p_mask != 0:
                msb = p_mask.bit_length() - 1
                if 0 <= msb < len(idx_ds.settled_dates):
                    max_twin_dt = idx_ds.settled_dates[msb]

            if p_dir == "UP":
                up_votes += 1
            else:
                down_votes += 1

            formulas_out.append(
                {
                    "chain_id": str(ch_obj.get("id") or ""),
                    "slot_type": slot_type,
                    "short_label": short_lbl,
                    "name": str(ch_obj.get("name") or short_lbl),
                    "predicted_dir": p_dir,
                    "confidence_pct": conf_pct,
                    "up_count": up_c,
                    "down_count": dn_c,
                    "final_count": fin_n,
                    "max_twin_date": max_twin_dt,
                }
            )

        total_eval = len(formulas_out)
        if up_votes > down_votes:
            consensus_dir = "UP"
            agree_cnt = up_votes
        elif down_votes > up_votes:
            consensus_dir = "DOWN"
            agree_cnt = down_votes
        else:
            best_f = max(formulas_out, key=lambda x: x["confidence_pct"]) if formulas_out else None
            consensus_dir = best_f["predicted_dir"] if best_f else "UP"
            agree_cnt = 1

        is_unanimous = agree_cnt == total_eval
        dir_fa = "برد میزبان (UP)" if consensus_dir == "UP" else "برد میهمان (DOWN)"
        badge_text = (
            f"توافق {agree_cnt} از {total_eval}: {dir_fa} ★"
            if is_unanimous
            else f"توافق {agree_cnt} از {total_eval}: {dir_fa} ⚠️"
        )

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "gematria_mode": tf,
            "target_date": t_date,
            "target_game_id": resolved_gid,
            "matchup": idx_ds.game_meta[t_pos]["matchup"],
            "strict_walk_forward": True,
            "consensus_dir": consensus_dir,
            "agree_count": agree_cnt,
            "total_evaluated": total_eval,
            "vote_ratio_label": f"{agree_cnt}/{total_eval}",
            "up_votes": up_votes,
            "down_votes": down_votes,
            "is_unanimous": is_unanimous,
            "has_discovery": total_eval >= 2,
            "badge_text": badge_text,
            "formulas": formulas_out,
        }

    @staticmethod
    def build_consensus_sizing_meta(
        predicted_dir: str,
        is_ensemble: bool = False,
        ensemble_meta: Optional[Dict[str, Any]] = None,
        formula_consensus: Optional[Dict[str, Any]] = None,
        consensus_sizing_enabled: bool = True,
    ) -> Dict[str, Any]:
        """Consensus tier classification (`3/3` FULL combo candidate vs `2/3` CAUTIOUS vs CONTRARIAN) for NBA games."""
        fa_digits = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

        def _fa(num: int) -> str:
            return str(int(num)).translate(fa_digits)

        pred = "DOWN" if str(predicted_dir or "UP").strip().upper() == "DOWN" else "UP"
        enabled = bool(consensus_sizing_enabled)

        if is_ensemble and isinstance(ensemble_meta, dict):
            source = "ensemble"
            total_members = max(1, int(ensemble_meta.get("total_members") or 1))
            agree_count = max(1, min(total_members, int(ensemble_meta.get("agree_count") or 1)))
            aligned_votes = agree_count
            ref_agree_count = agree_count
            cons_dir = pred
            is_aligned = True
            if agree_count >= total_members:
                tier = "FULL"
                raw_mult = 1.00
                badge_text = f"توافق کامل {_fa(agree_count)} از {_fa(total_members)} ★ · کاندیدای کمبوی شب"
            elif total_members == 5 and agree_count == 4:
                tier = "STRONG"
                raw_mult = 0.80
                badge_text = f"توافق قوی {_fa(agree_count)} از {_fa(total_members)} · سیگنال تک‌بازی قوی"
            else:
                tier = "CAUTIOUS"
                raw_mult = 0.50
                badge_text = f"توافق اکثریت {_fa(agree_count)} از {_fa(total_members)} ⚠️ · فقط تک‌بازی"
        elif isinstance(formula_consensus, dict) and int(formula_consensus.get("total_evaluated") or 0) > 0:
            source = "reference_consensus"
            total_members = max(1, int(formula_consensus.get("total_evaluated") or 1))
            cons_dir = (
                "DOWN"
                if str(formula_consensus.get("consensus_dir") or pred).strip().upper() == "DOWN"
                else "UP"
            )
            up_v = int(formula_consensus.get("up_votes") or 0)
            dn_v = int(formula_consensus.get("down_votes") or 0)
            aligned_votes = up_v if pred == "UP" else dn_v
            ref_agree_count = max(1, int(formula_consensus.get("agree_count") or max(up_v, dn_v, 1)))
            agree_count = aligned_votes
            is_aligned = pred == cons_dir
            if not is_aligned:
                tier = "CONTRARIAN"
                raw_mult = 0.25
                badge_text = f"خلاف اجماع مرجع ({_fa(aligned_votes)} از {_fa(total_members)}) ⛔"
            elif aligned_votes >= total_members:
                tier = "FULL"
                raw_mult = 1.00
                badge_text = f"توافق کامل {_fa(aligned_votes)} از {_fa(total_members)} ★ · کاندیدای کمبوی شب"
            else:
                tier = "CAUTIOUS"
                raw_mult = 0.50
                badge_text = f"توافق اکثریت {_fa(aligned_votes)} از {_fa(total_members)} ⚠️ · فقط تک‌بازی"
        else:
            source = "reference_consensus"
            total_members = 1
            agree_count = 1
            aligned_votes = 1
            ref_agree_count = 1
            cons_dir = pred
            is_aligned = True
            tier = "FULL"
            raw_mult = 1.00
            badge_text = "توافق ۱ از ۱ ★"

        eff_mult = round(float(raw_mult if enabled else 1.00), 2)
        return {
            "enabled": enabled,
            "consensus_sizing_enabled": enabled,
            "source": source,
            "tier": tier,
            "is_combo_eligible": tier == "FULL",
            "predicted_dir": pred,
            "consensus_dir": cons_dir,
            "is_aligned_with_consensus": is_aligned,
            "agree_count": agree_count,
            "aligned_votes": aligned_votes,
            "reference_agree_count": ref_agree_count,
            "total_members": total_members,
            "vote_ratio_label": f"{aligned_votes}/{total_members}",
            "raw_multiplier": round(float(raw_mult), 2),
            "effective_multiplier": eff_mult,
            "multiplier": eff_mult,
            "badge_text": badge_text,
            "effective_badge_text": badge_text,
        }

    # ---- Virtual Locked Ensemble Engine (6 Read-Only Multi-Base & Reference Ensembles per Mode) ----
    def _compile_member_chain(
        self,
        ch_obj: Dict[str, Any],
        slot_type: str,
        short_label: str,
        tf: str,
    ) -> Dict[str, Any]:
        resolved = self._resolve_chain_steps(ch_obj.get("steps") or [], is_differential=is_differential_mode(tf))
        safe_min = max(1, int(ch_obj.get("min_samples") or 5))
        raw_cap = ch_obj.get("max_cap")
        max_cap = int(raw_cap) if (raw_cap is not None and int(raw_cap) > 0) else None
        ord_mode = str(ch_obj.get("order_mode") or "priority")
        cid = str(ch_obj.get("id") or short_label)
        sig = (
            cid,
            ord_mode,
            safe_min,
            max_cap,
            tuple((sp.col_key, md, round(tl, 6)) for sp, md, tl in resolved),
        )
        return {
            "chain_id": cid,
            "slot_type": slot_type,
            "short_label": short_label,
            "name": str(ch_obj.get("name") or short_label),
            "method_badge": str(ch_obj.get("method_badge") or cid.upper()),
            "order_mode": ord_mode,
            "min_samples": safe_min,
            "max_cap": max_cap,
            "resolved_chain": resolved,
            "member_sig": sig,
        }

    def _resolve_ensemble_members(
        self,
        ensemble_id: str,
        tf: str,
        chains_for_tf: Optional[Sequence[Dict[str, Any]]] = None,
    ) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]]:
        norm_ens_id = resolve_ensemble_id_for_mode(ensemble_id, tf) or str(ensemble_id or "").strip()
        ens_spec = ENSEMBLE_SPECS_BY_ID.get(norm_ens_id)
        if ens_spec is None:
            raise KeyError(f"فرمول توافقی '{ensemble_id}' یافت نشد.")
        mode = _clean_mode(tf)
        base_list = DEFAULT_PRIORITY_CHAINS_BY_MODE[mode]
        by_id = {str(ch.get("id") or ""): ch for ch in (chains_for_tf or [])}
        persian_nums = ("۱", "۲", "۳", "۴", "۵")

        group = ens_spec["ensemble_group"]
        compiled: List[Dict[str, Any]] = []
        empty_slots: List[str] = []

        if group == "base3":
            for idx_b in range(min(3, len(base_list))):
                b_obj = by_id.get(base_list[idx_b]["id"]) or base_list[idx_b]
                compiled.append(
                    self._compile_member_chain(
                        b_obj,
                        f"builtin_{idx_b + 1}",
                        f"پایه {persian_nums[idx_b]}",
                        mode,
                    )
                )
        elif group == "base5":
            for idx_b in range(min(5, len(base_list))):
                b_obj = by_id.get(base_list[idx_b]["id"]) or base_list[idx_b]
                compiled.append(
                    self._compile_member_chain(
                        b_obj,
                        f"builtin_{idx_b + 1}",
                        f"پایه {persian_nums[idx_b]}",
                        mode,
                    )
                )
        else:
            b1_obj = by_id.get(base_list[0]["id"]) or base_list[0]
            compiled.append(self._compile_member_chain(b1_obj, "builtin_1", "پایه ۱", mode))
            spec_m = DATASET_MODE_SPECS[mode]
            disc1_id = str(spec_m["disc1_id"])
            disc2_id = str(spec_m["disc2_id"])
            for slot_type, short_lbl, sid in (
                ("discovery_1", "کشف ۱", disc1_id),
                ("discovery_2", "کشف ۲", disc2_id),
            ):
                ch_obj = by_id.get(sid)
                if ch_obj and not ch_obj.get("is_empty", False) and (ch_obj.get("steps") or []):
                    compiled.append(self._compile_member_chain(ch_obj, slot_type, short_lbl, mode))
                else:
                    empty_slots.append(short_lbl)

        return ens_spec, compiled, empty_slots

    def _get_cached_member_eval(
        self,
        profile_id: str,
        pq_mtime: int,
        idx_ds: _IndexedDataset,
        member: Dict[str, Any],
        target_pos: int,
        initial_pool_mask: int,
        use_cache: bool = True,
    ) -> Dict[str, Any]:
        cache_key = (profile_id, idx_ds.timeframe, pq_mtime, member["member_sig"])
        if use_cache:
            with self._lock:
                by_pos = self._member_eval_cache.get(cache_key)
                if by_pos is not None and target_pos in by_pos:
                    return by_pos[target_pos]

        ev = self._evaluate_day_narrowing(
            idx_ds=idx_ds,
            target_pos=target_pos,
            initial_pool_mask=initial_pool_mask,
            resolved_chain=member["resolved_chain"],
            safe_min=member["min_samples"],
            max_cap=member["max_cap"],
            order_mode=member["order_mode"],
            record_trace=False,
        )
        p_mask = ev["pool_mask"] & initial_pool_mask
        up_c = (p_mask & idx_ds.up_mask).bit_count()
        fin_n = p_mask.bit_count()
        dn_c = fin_n - up_c
        p_dir = ev["predicted_dir"]
        conf_pct = round(max(up_c, dn_c) / fin_n * 100.0, 1) if fin_n > 0 else 50.0
        max_twin_dt: Optional[str] = None
        if initial_pool_mask != 0 and p_mask != 0:
            msb = p_mask.bit_length() - 1
            if 0 <= msb < len(idx_ds.settled_dates):
                max_twin_dt = idx_ds.settled_dates[msb]

        compact_ev = {
            "pool_mask": p_mask,
            "up_count": up_c,
            "down_count": dn_c,
            "final_count": fin_n,
            "predicted_dir": p_dir,
            "confidence_pct": conf_pct,
            "tie_broken_by": ev["tie_broken_by"],
            "applied_steps": ev["applied_steps"],
            "skipped_steps": ev["skipped_steps"],
            "applied_summary": ev["applied_summary"],
            "max_twin_date": max_twin_dt,
        }
        if use_cache:
            with self._lock:
                bucket = self._member_eval_cache.setdefault(cache_key, {})
                if len(bucket) > 8000:
                    bucket.clear()
                bucket[target_pos] = compact_ev
        return compact_ev

    def _evaluate_ensemble_at_pos(
        self,
        profile_id: str,
        pq_mtime: int,
        idx_ds: _IndexedDataset,
        target_pos: int,
        initial_pool_mask: int,
        ens_spec: Dict[str, Any],
        compiled_members: Sequence[Dict[str, Any]],
        empty_slots: Sequence[str] = (),
        use_cache: bool = True,
        build_details: bool = False,
    ) -> Dict[str, Any]:
        raw_evals: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        up_votes = 0
        down_votes = 0

        for m_def in compiled_members:
            m_ev = self._get_cached_member_eval(
                profile_id=profile_id,
                pq_mtime=pq_mtime,
                idx_ds=idx_ds,
                member=m_def,
                target_pos=target_pos,
                initial_pool_mask=initial_pool_mask,
                use_cache=use_cache,
            )
            if m_ev["predicted_dir"] == "UP":
                up_votes += 1
            else:
                down_votes += 1
            raw_evals.append((m_def, m_ev))

        tie_broken_by: Optional[str] = None
        if up_votes > down_votes:
            pred_dir = "UP"
        elif down_votes > up_votes:
            pred_dir = "DOWN"
        else:
            best_pair = max(raw_evals, key=lambda pair: pair[1]["confidence_pct"])
            pred_dir = best_pair[1]["predicted_dir"]
            tie_broken_by = (
                f"تساوی ۱-۱ مرجع ← خلوص بالاتر {best_pair[0]['short_label']} ({best_pair[1]['confidence_pct']}%)"
            )

        pool_mode = ens_spec["pool_mode"]
        union_mask = 0
        aligned_mask = 0
        raw_included_sum = 0
        included_pairs: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []

        for m_def, m_ev in raw_evals:
            pm = m_ev["pool_mask"]
            union_mask |= pm
            is_al = m_ev["predicted_dir"] == pred_dir
            if is_al:
                aligned_mask |= pm
            if pool_mode == "union" or is_al:
                raw_included_sum += m_ev["final_count"]
                included_pairs.append((m_def, m_ev))

        final_pool_mask = union_mask if pool_mode == "union" else (aligned_mask if aligned_mask != 0 else union_mask)
        final_pool_mask &= initial_pool_mask
        union_bounded_mask = union_mask & initial_pool_mask

        final_n = final_pool_mask.bit_count()
        up_c = (final_pool_mask & idx_ds.up_mask).bit_count()
        dn_c = final_n - up_c
        union_fin_n = union_bounded_mask.bit_count()
        union_up_c = (union_bounded_mask & idx_ds.up_mask).bit_count()
        union_dn_c = union_fin_n - union_up_c
        dedup_removed = max(0, raw_included_sum - final_n)
        total_members = len(raw_evals)
        agree_cnt = up_votes if pred_dir == "UP" else down_votes
        is_unanimous = agree_cnt == total_members

        if not build_details:
            return {
                "pool_mask": final_pool_mask,
                "up_count": up_c,
                "down_count": dn_c,
                "final_count": final_n,
                "union_up_count": union_up_c,
                "union_down_count": union_dn_c,
                "union_final_count": union_fin_n,
                "predicted_dir": pred_dir,
                "tie_broken_by": tie_broken_by,
                "up_votes": up_votes,
                "down_votes": down_votes,
                "agree_count": agree_cnt,
                "total_members": total_members,
                "is_unanimous": is_unanimous,
                "raw_twins_sum": raw_included_sum,
                "deduplicated_overlap_removed": dedup_removed,
                "applied_steps": agree_cnt,
                "skipped_steps": total_members - agree_cnt,
                "applied_summary": [
                    f"توافق {agree_cnt}/{total_members} ({pool_mode.upper()})",
                    f"N={final_n} همزاد یکتا",
                ],
                "steps_trace": [],
            }

        members_out: List[Dict[str, Any]] = []
        steps_trace: List[Dict[str, Any]] = []
        for step_idx, (m_def, m_ev) in enumerate(raw_evals, start=1):
            is_al = m_ev["predicted_dir"] == pred_dir
            p_status = "INCLUDED" if (pool_mode == "union" or is_al) else "EXCLUDED_MINORITY"
            preview_str = " ➔ ".join(m_ev["applied_summary"][:4]) or "پایه کل تاریخچه (< تاریخ بازی هدف)"
            members_out.append(
                {
                    "member_index": step_idx,
                    "chain_id": m_def["chain_id"],
                    "slot_type": m_def["slot_type"],
                    "short_label": m_def["short_label"],
                    "name": m_def["name"],
                    "method_badge": m_def["method_badge"],
                    "order_mode": m_def["order_mode"],
                    "min_samples": m_def["min_samples"],
                    "max_cap": m_def["max_cap"],
                    "predicted_dir": m_ev["predicted_dir"],
                    "confidence_pct": m_ev["confidence_pct"],
                    "up_count": m_ev["up_count"],
                    "down_count": m_ev["down_count"],
                    "final_count": m_ev["final_count"],
                    "applied_steps": m_ev["applied_steps"],
                    "skipped_steps": m_ev["skipped_steps"],
                    "applied_preview": preview_str,
                    "is_aligned": is_al,
                    "pool_status": p_status,
                    "max_twin_date": m_ev["max_twin_date"],
                }
            )
            steps_trace.append(
                {
                    "step": step_idx,
                    "col_key": m_def["chain_id"],
                    "excel_letter": f"M{step_idx}",
                    "name": m_def["short_label"],
                    "persian_label": m_def["name"],
                    "mode": m_def["order_mode"],
                    "tolerance": 0.0,
                    "applied_value": f"{m_ev['predicted_dir']} ({m_ev['confidence_pct']}%) · {preview_str}",
                    "clamped_bounds": None,
                    "before_count": m_ev["final_count"],
                    "after_count": final_n if p_status == "INCLUDED" else 0,
                    "raw_candidate_count": m_ev["final_count"],
                    "status": "APPLIED" if p_status == "INCLUDED" else "SKIPPED",
                    "status_label": (
                        "✓ INCLUDED (هم‌سو با اکثریت)"
                        if is_al
                        else (
                            "✓ INCLUDED (استخر Union)"
                            if p_status == "INCLUDED"
                            else "✕ EXCLUDED_MINORITY (حذف اقلیت)"
                        )
                    ),
                }
            )

        overlap_by_pos: Dict[int, Dict[str, Any]] = {}
        overlap_by_game_id: Dict[str, Dict[str, Any]] = {}
        overlap_dist: Dict[str, int] = {}
        m_iter = final_pool_mask
        while m_iter:
            lsb = m_iter & -m_iter
            sb = lsb.bit_length() - 1
            r_pos = idx_ds.settled_positions[sb]
            r_gid = idx_ds.game_ids[r_pos]
            inc_labels = [
                m_def["short_label"]
                for m_def, m_ev in included_pairs
                if (m_ev["pool_mask"] >> sb) & 1
            ]
            all_ov = sum(1 for _, m_ev in raw_evals if (m_ev["pool_mask"] >> sb) & 1)
            ov_cnt = max(1, len(inc_labels))
            ov_key = str(ov_cnt)
            overlap_dist[ov_key] = overlap_dist.get(ov_key, 0) + 1
            meta_row = {
                "overlap_count": ov_cnt,
                "total_member_overlap_count": max(ov_cnt, all_ov),
                "matched_members": inc_labels,
            }
            overlap_by_pos[r_pos] = meta_row
            overlap_by_game_id[r_gid] = meta_row
            m_iter ^= lsb

        dir_fa = "برد میزبان (UP)" if pred_dir == "UP" else "برد میهمان (DOWN)"
        vote_badge = (
            f"توافق {agree_cnt} از {total_members}: {dir_fa} ★"
            if is_unanimous
            else f"توافق {agree_cnt} از {total_members}: {dir_fa} ⚠️"
        )
        ensemble_meta = {
            "ensemble_id": ens_spec["id"],
            "name": ens_spec["name"],
            "method_badge": ens_spec["method_badge"],
            "ensemble_group": ens_spec["ensemble_group"],
            "pool_mode": pool_mode,
            "predicted_dir": pred_dir,
            "up_votes": up_votes,
            "down_votes": down_votes,
            "agree_count": agree_cnt,
            "total_members": total_members,
            "included_members_count": len(included_pairs),
            "excluded_members_count": total_members - len(included_pairs),
            "is_unanimous": is_unanimous,
            "vote_badge": vote_badge,
            "raw_twins_sum": raw_included_sum,
            "unique_twins_count": final_n,
            "deduplicated_overlap_removed": dedup_removed,
            "empty_discovery_slots": list(empty_slots),
            "overlap_distribution": overlap_dist,
            "members": members_out,
        }

        return {
            "pool_mask": final_pool_mask,
            "up_count": up_c,
            "down_count": dn_c,
            "final_count": final_n,
            "union_up_count": union_up_c,
            "union_down_count": union_dn_c,
            "union_final_count": union_fin_n,
            "predicted_dir": pred_dir,
            "tie_broken_by": tie_broken_by,
            "up_votes": up_votes,
            "down_votes": down_votes,
            "agree_count": agree_cnt,
            "total_members": total_members,
            "is_unanimous": is_unanimous,
            "raw_twins_sum": raw_included_sum,
            "deduplicated_overlap_removed": dedup_removed,
            "applied_steps": agree_cnt,
            "skipped_steps": total_members - agree_cnt,
            "applied_summary": [
                f"توافق {agree_cnt}/{total_members} ({pool_mode.upper()})",
                f"N={final_n} همزاد یکتا",
            ],
            "steps_trace": steps_trace,
            "ensemble_meta": ensemble_meta,
            "overlap_by_pos": overlap_by_pos,
            "overlap_by_game_id": overlap_by_game_id,
        }

    def compute_ensemble_leaderboard(
        self,
        profile_id: str,
        parquet_path: Path,
        chains_for_tf: Sequence[Dict[str, Any]],
        timeframe: str = "FULL_NAME",
        target_date: Optional[str] = None,
        include_self: bool = False,
        target_game_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Evaluate & cache the up-to-7 unique member formulas (`پایه ۱..۵` + `کشف ۱ و ۲`) ONCE in strict
        Walk-Forward (`Game_Date_ET < Target_Game_Date_ET`) across all 6 virtual ensembles for `FULL_NAME` or `TRICODE`.
        """
        t0 = time.perf_counter()
        tf = _clean_mode(timeframe)
        pq_mtime = parquet_path.stat().st_mtime_ns
        idx_ds = self._get_indexed(profile_id, parquet_path, timeframe=tf)
        if idx_ds.num_settled < 5:
            raise ValueError("تعداد بازی‌های تسویه‌شده دیتابیس کافی نیست.")

        t_date, resolved_gid, t_pos = idx_ds.resolve_target_pos(target_date, target_game_id)
        preview_pool_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=bool(include_self))

        win_keys = ("30d", "90d", "season_2026_27", "all")
        win_labels = (
            "۳۰ روز اخیر",
            "۹۰ روز اخیر",
            "فصل جاری ۲۰۲۶-۲۷",
            "کل ۵ فصل",
        )
        last_dt = datetime.date.fromisoformat(idx_ds.settled_dates[-1])
        d_30 = (last_dt - datetime.timedelta(days=30)).isoformat()
        d_90 = (last_dt - datetime.timedelta(days=90)).isoformat()
        d_season = resolve_current_nba_season_start(idx_ds.settled_dates[-1])

        # First settled index that has at least 1 prior settled date (< Game_Date_ET)
        first_valid_sb = 0
        while first_valid_sb < idx_ds.num_settled and idx_ds.settled_dates[first_valid_sb] == idx_ds.settled_dates[0]:
            first_valid_sb += 1
        if first_valid_sb >= idx_ds.num_settled:
            first_valid_sb = max(0, idx_ds.num_settled - 1)

        start_w1 = max(first_valid_sb, bisect.bisect_left(idx_ds.settled_dates, d_30))
        start_w2 = max(first_valid_sb, bisect.bisect_left(idx_ds.settled_dates, d_90))
        start_w3 = max(first_valid_sb, bisect.bisect_left(idx_ds.settled_dates, d_season))
        start_w4 = first_valid_sb

        eval_s_bits = list(range(start_w4, idx_ds.num_settled))
        off_w1 = bisect.bisect_left(eval_s_bits, start_w1)
        off_w2 = bisect.bisect_left(eval_s_bits, start_w2)
        off_w3 = bisect.bisect_left(eval_s_bits, start_w3)

        ens_resolved: List[Tuple[Dict[str, Any], List[Dict[str, Any]], List[str]]] = []
        unique_members: Dict[Tuple[Any, ...], Dict[str, Any]] = {}
        for spec in ENSEMBLE_CHAIN_SPECS[tf]:
            e_spec, c_members, emp_slots = self._resolve_ensemble_members(spec["id"], tf, chains_for_tf)
            ens_resolved.append((e_spec, c_members, emp_slots))
            for cm in c_members:
                unique_members[cm["member_sig"]] = cm

        wf_init_masks = [
            idx_ds.walk_forward_pool_mask(idx_ds.settled_dates[sb], include_today=False)
            for sb in eval_s_bits
        ]
        eval_positions = [idx_ds.settled_positions[sb] for sb in eval_s_bits]

        dense_member_evals: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = {}
        for m_sig, cm in unique_members.items():
            cache_key = (profile_id, tf, pq_mtime, m_sig)
            with self._lock:
                bucket = self._member_eval_cache.setdefault(cache_key, {})
            arr: List[Dict[str, Any]] = []
            for k_i, pos in enumerate(eval_positions):
                cached_ev = bucket.get(pos)
                if cached_ev is None:
                    cached_ev = self._get_cached_member_eval(
                        profile_id=profile_id,
                        pq_mtime=pq_mtime,
                        idx_ds=idx_ds,
                        member=cm,
                        target_pos=pos,
                        initial_pool_mask=wf_init_masks[k_i],
                        use_cache=True,
                    )
                arr.append(cached_ev)
            dense_member_evals[m_sig] = arr

        spec_m = DATASET_MODE_SPECS[tf]
        disc1_id = str(spec_m["disc1_id"])
        disc2_id = str(spec_m["disc2_id"])
        by_id = {str(ch.get("id") or ""): ch for ch in (chains_for_tf or [])}
        has_disc1 = bool(
            by_id.get(disc1_id)
            and not by_id[disc1_id].get("is_empty", False)
            and (by_id[disc1_id].get("steps") or [])
        )
        has_disc2 = bool(
            by_id.get(disc2_id)
            and not by_id[disc2_id].get("is_empty", False)
            and (by_id[disc2_id].get("steps") or [])
        )

        up_mask_global = idx_ds.up_mask
        actual_dirs_eval = [idx_ds.actual_dirs[pos] for pos in eval_positions]
        pchg_eval = [float(idx_ds.num_by_col[91][pos] or 0.0) for pos in eval_positions]

        ensembles_out: List[Dict[str, Any]] = []
        for e_spec, c_members, emp_slots in ens_resolved:
            pool_mode = e_spec["pool_mode"]
            m_count = len(c_members)
            win_cache_key = (
                profile_id,
                tf,
                pq_mtime,
                pool_mode,
                tuple(cm["member_sig"] for cm in c_members),
            )
            with self._lock:
                cached_win_bundle = self._ensemble_window_cache.get(win_cache_key)

            if cached_win_bundle is not None:
                s1 = cached_win_bundle["s1"]
                s2 = cached_win_bundle["s2"]
                s3 = cached_win_bundle["s3"]
                s4 = cached_win_bundle["s4"]
                unanimous_wr_val = cached_win_bundle["unanimous_wr_val"]
                avg_conf_val = cached_win_bundle["avg_conf_val"]
                avg_twins_val = cached_win_bundle["avg_twins_val"]
                pnl_1y_val = cached_win_bundle["pnl_1y_val"]
                comp_score = cached_win_bundle["comp_score"]
            else:
                m_arrays = [dense_member_evals[cm["member_sig"]] for cm in c_members]
                # Tuple: (is_win, dir_margin_pts, is_unanimous, unanimous_win, conf_pct, unique_twins)
                per_k: List[Tuple[int, float, int, int, float, int]] = []
                for k_i in range(len(eval_s_bits)):
                    u_votes = 0
                    d_votes = 0
                    u_mask = 0
                    best_conf = -1.0
                    best_dir = "UP"
                    for m_arr in m_arrays:
                        mev = m_arr[k_i]
                        mdir = mev["predicted_dir"]
                        if mdir == "UP":
                            u_votes += 1
                        else:
                            d_votes += 1
                        u_mask |= mev["pool_mask"]
                        if mev["confidence_pct"] > best_conf:
                            best_conf = mev["confidence_pct"]
                            best_dir = mdir

                    if u_votes > d_votes:
                        p_dir = "UP"
                    elif d_votes > u_votes:
                        p_dir = "DOWN"
                    else:
                        p_dir = best_dir

                    agree_v = u_votes if p_dir == "UP" else d_votes
                    is_unan = 1 if agree_v == m_count else 0

                    if pool_mode == "union":
                        fin_mask = u_mask
                    else:
                        al_mask = 0
                        for m_arr in m_arrays:
                            mev = m_arr[k_i]
                            if mev["predicted_dir"] == p_dir:
                                al_mask |= mev["pool_mask"]
                        fin_mask = al_mask if al_mask != 0 else u_mask

                    fin_mask &= wf_init_masks[k_i]
                    fin_n = fin_mask.bit_count()
                    up_c = (fin_mask & up_mask_global).bit_count()
                    dn_c = fin_n - up_c
                    aligned_c = up_c if p_dir == "UP" else dn_c
                    conf_v = (aligned_c / fin_n * 100.0) if fin_n > 0 else 50.0

                    is_win = 1 if p_dir == actual_dirs_eval[k_i] else 0
                    chg = pchg_eval[k_i]
                    d_margin = chg if p_dir == "UP" else -chg
                    per_k.append((is_win, d_margin, is_unan, is_win if is_unan else 0, conf_v, fin_n))

                def _agg_window(start_off: int, w_key: str, w_lbl: str) -> Dict[str, Any]:
                    sub = per_k[start_off:]
                    cnt = len(sub)
                    if cnt == 0:
                        return {
                            "key": w_key,
                            "label": w_lbl,
                            "wins": 0,
                            "losses": 0,
                            "days": 0,
                            "dropped": 0,
                            "win_rate_pct": 0.0,
                            "pnl_usd": 0.0,
                            "unanimous_games": 0,
                            "unanimous_win_rate_pct": 0.0,
                            "avg_confidence_pct": 50.0,
                            "avg_unique_twins": 0.0,
                        }
                    wins = sum(x[0] for x in sub)
                    losses = cnt - wins
                    margin_sum = round(sum(x[1] for x in sub), 1)
                    unan_g = sum(x[2] for x in sub)
                    unan_w = sum(x[3] for x in sub)
                    avg_c = round(sum(x[4] for x in sub) / cnt, 1)
                    avg_tw = round(sum(x[5] for x in sub) / cnt, 1)
                    return {
                        "key": w_key,
                        "label": w_lbl,
                        "wins": wins,
                        "losses": losses,
                        "days": cnt,
                        "dropped": 0,
                        "win_rate_pct": round(wins / cnt * 100.0, 2),
                        "pnl_usd": margin_sum,
                        "unanimous_games": unan_g,
                        "unanimous_win_rate_pct": round(unan_w / unan_g * 100.0, 1) if unan_g > 0 else 0.0,
                        "avg_confidence_pct": avg_c,
                        "avg_unique_twins": avg_tw,
                    }

                s1 = _agg_window(off_w1, win_keys[0], win_labels[0])
                s2 = _agg_window(off_w2, win_keys[1], win_labels[1])
                s3 = _agg_window(off_w3, win_keys[2], win_labels[2])
                s4 = _agg_window(0, win_keys[3], win_labels[3])

                unanimous_wr_val = s4["unanimous_win_rate_pct"]
                avg_conf_val = s4["avg_confidence_pct"]
                avg_twins_val = s4["avg_unique_twins"]
                pnl_1y_val = s4["pnl_usd"]
                comp_score = round(
                    s1["win_rate_pct"] * 0.25
                    + s2["win_rate_pct"] * 0.25
                    + s3["win_rate_pct"] * 0.25
                    + s4["win_rate_pct"] * 0.25
                    + (avg_conf_val - 50.0) * 0.03,
                    2,
                )

                with self._lock:
                    self._ensemble_window_cache[win_cache_key] = {
                        "s1": s1,
                        "s2": s2,
                        "s3": s3,
                        "s4": s4,
                        "unanimous_wr_val": unanimous_wr_val,
                        "avg_conf_val": avg_conf_val,
                        "avg_twins_val": avg_twins_val,
                        "pnl_1y_val": pnl_1y_val,
                        "comp_score": comp_score,
                    }

            t_ev = self._evaluate_ensemble_at_pos(
                profile_id=profile_id,
                pq_mtime=pq_mtime,
                idx_ds=idx_ds,
                target_pos=t_pos,
                initial_pool_mask=preview_pool_mask,
                ens_spec=e_spec,
                compiled_members=c_members,
                empty_slots=emp_slots,
                use_cache=not include_self,
                build_details=False,
            )
            t_act = idx_ds.actual_dirs[t_pos]
            if t_act == "PENDING":
                t_outcome = "PENDING"
            elif t_act in ("UP", "DOWN"):
                t_outcome = "WIN" if t_ev["predicted_dir"] == t_act else "LOSS"
            else:
                t_outcome = "UNKNOWN"

            t_fin = t_ev["final_count"]
            t_aligned_c = t_ev["up_count"] if t_ev["predicted_dir"] == "UP" else t_ev["down_count"]
            t_conf = round(t_aligned_c / t_fin * 100.0, 1) if t_fin > 0 else 50.0

            target_preview = {
                "target_date": t_date,
                "target_game_id": resolved_gid,
                "matchup": idx_ds.game_meta[t_pos]["matchup"],
                "actual_dir": t_act,
                "outcome": t_outcome,
                "predicted_dir": t_ev["predicted_dir"],
                "up_votes": t_ev["up_votes"],
                "down_votes": t_ev["down_votes"],
                "agree_count": t_ev["agree_count"],
                "total_members": m_count,
                "is_unanimous": t_ev["is_unanimous"],
                "vote_badge": f"{t_ev['agree_count']} از {m_count}",
                "unique_twins": t_fin,
                "raw_twins_sum": t_ev["raw_twins_sum"],
                "deduplicated_overlap_removed": t_ev["deduplicated_overlap_removed"],
                "up_twins": t_ev["up_count"],
                "down_twins": t_ev["down_count"],
                "confidence_pct": t_conf,
            }

            ensembles_out.append(
                {
                    "rank": 0,
                    "chain_id": e_spec["id"],
                    "name": e_spec["name"],
                    "method_badge": e_spec["method_badge"],
                    "timeframe": tf,
                    "gematria_mode": tf,
                    "is_ensemble": True,
                    "locked_builtin": True,
                    "ensemble_group": e_spec["ensemble_group"],
                    "pool_mode": pool_mode,
                    "members_count": m_count,
                    "member_labels": [cm["short_label"] for cm in c_members],
                    "empty_discovery_slots": list(emp_slots),
                    "dropped": 0,
                    "coverage_pct": 100.0,
                    "windows": {
                        win_keys[0]: s1,
                        win_keys[1]: s2,
                        win_keys[2]: s3,
                        win_keys[3]: s4,
                    },
                    "w1_key": win_keys[0],
                    "w2_key": win_keys[1],
                    "w3_key": win_keys[2],
                    "w4_key": win_keys[3],
                    "w1_label": win_labels[0],
                    "w2_label": win_labels[1],
                    "w3_label": win_labels[2],
                    "w4_label": win_labels[3],
                    "w1_win_rate": s1["win_rate_pct"],
                    "w1_wins": s1["wins"],
                    "w1_days": s1["days"],
                    "w1_dropped": 0,
                    "w1_pnl_usd": s1["pnl_usd"],
                    "w2_win_rate": s2["win_rate_pct"],
                    "w2_wins": s2["wins"],
                    "w2_days": s2["days"],
                    "w2_dropped": 0,
                    "w2_pnl_usd": s2["pnl_usd"],
                    "w3_win_rate": s3["win_rate_pct"],
                    "w3_wins": s3["wins"],
                    "w3_days": s3["days"],
                    "w3_dropped": 0,
                    "w3_pnl_usd": s3["pnl_usd"],
                    "w4_win_rate": s4["win_rate_pct"],
                    "w4_wins": s4["wins"],
                    "w4_days": s4["days"],
                    "w4_dropped": 0,
                    "w4_pnl_usd": s4["pnl_usd"],
                    "tp1_hit_pct": unanimous_wr_val,
                    "tp2_hit_pct": unanimous_wr_val,
                    "unanimous_win_rate_pct": unanimous_wr_val,
                    "avg_confidence_pct": avg_conf_val,
                    "avg_unique_twins": avg_twins_val,
                    "pnl_1y_usd": pnl_1y_val,
                    "composite_score": comp_score,
                    "target_preview": target_preview,
                }
            )

        ensembles_out.sort(
            key=lambda item: (
                -item["composite_score"],
                -item["w4_win_rate"],
                -item["unanimous_win_rate_pct"],
                -item["avg_confidence_pct"],
            )
        )
        for idx_r, item in enumerate(ensembles_out, start=1):
            item["rank"] = idx_r

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "gematria_mode": tf,
            "target_date": t_date,
            "target_game_id": resolved_gid,
            "include_self": bool(include_self),
            "strict_walk_forward": True,
            "dropped": 0,
            "window_keys": list(win_keys),
            "window_labels": list(win_labels),
            "evaluated_members_count": len(unique_members),
            "has_discovery_1": has_disc1,
            "has_discovery_2": has_disc2,
            "count": len(ensembles_out),
            "ensembles": ensembles_out,
        }

    @staticmethod
    def _decode_pool_stats(idx_ds: _IndexedDataset, pool_mask: int) -> Tuple[int, int, float, float, float, List[int]]:
        settled_bits: List[int] = []
        m = pool_mask
        sum_up = 0.0
        cnt_up = 0
        sum_dn = 0.0
        cnt_dn = 0
        while m:
            lsb = m & -m
            s_bit = lsb.bit_length() - 1
            settled_bits.append(s_bit)
            chg = idx_ds.settled_price_changes[s_bit]
            if (idx_ds.up_mask >> s_bit) & 1:
                cnt_up += 1
                sum_up += chg
            else:
                cnt_dn += 1
                sum_dn += chg
            m ^= lsb

        avg_up = round(sum_up / cnt_up, 1) if cnt_up > 0 else 0.0
        avg_dn = round(sum_dn / cnt_dn, 1) if cnt_dn > 0 else 0.0
        daily_positions = [idx_ds.settled_positions[sb] for sb in reversed(settled_bits)]
        return cnt_up, cnt_dn, avg_up, avg_dn, round(sum_up + sum_dn, PRICE_DECIMALS), daily_positions

    def _step_match_mask_for_day(
        self,
        idx_ds: _IndexedDataset,
        spec: ColumnSpec,
        target_pos: int,
        mode: str,
        tolerance: float,
    ) -> Tuple[int, str, Optional[Tuple[float, float]]]:
        t_str = idx_ds.str_by_col[spec.index][target_pos]
        is_signed_diff_col = idx_ds.is_differential and spec.col_key in DIFFERENTIAL_SIGNED_COL_KEYS

        # Symmetric Sign-Preserving Binning (`sign_range`) locked strictly on Train `< 2026-10-01`:
        # Negative (< 0), Zero (== 0), and Positive (> 0) values NEVER share a bin.
        if mode in ("sign_range", "sign_q50", "sign_q33_67") or (is_signed_diff_col and mode == "range" and float(tolerance) == 0.0):
            if not spec.has_numeric or spec.index not in idx_ds.num_by_col:
                return 0, "N/A", None
            t_num = idx_ds.num_by_col[spec.index][target_pos]
            if t_num is None:
                return 0, "N/A", None
            tol_f = float(tolerance or 0.0)
            q_info = idx_ds.sign_quantiles.get(spec.index)

            if mode == "sign_q33_67" or (mode == "sign_range" and abs(tol_f - 0.33) < 1e-3):
                if q_info is not None and spec.index in idx_ds.row_sign_bins_q33:
                    bin_name = idx_ds.row_sign_bins_q33[spec.index][target_pos]
                    mask = idx_ds.sign_bin_masks_q33[spec.index].get(bin_name, 0)
                    return mask, f"{t_str} [{bin_name}]", None

            if abs(tol_f) <= 1e-9 and q_info is not None and spec.index in idx_ds.row_sign_bins:
                bin_name = idx_ds.row_sign_bins[spec.index][target_pos]
                mask = idx_ds.sign_bin_masks[spec.index].get(bin_name, 0)
                q50 = float(q_info["q50"])
                ex_min, ex_max = idx_ds.col_bounds.get(spec.index, (-q50, q50))
                if bin_name == "STRONG_NEG":
                    bounds: Optional[Tuple[float, float]] = (round(min(ex_min, -q50), 4), round(-q50, 4))
                elif bin_name == "MILD_NEG":
                    bounds = (round(-q50, 4), -0.0001)
                elif bin_name == "ZERO":
                    bounds = (0.0, 0.0)
                elif bin_name == "MILD_POS":
                    bounds = (0.0001, round(q50, 4))
                else:
                    bounds = (round(q50, 4), round(max(ex_max, q50), 4))
                return mask, f"{t_str} [{bin_name}]", bounds

            # Sign-clamped tolerance range (`tol_f > 0`): strictly locked inside `< 0`, `== 0`, or `> 0`
            if spec.index not in idx_ds.col_bounds:
                return 0, "N/A", None
            ex_min, ex_max = idx_ds.col_bounds[spec.index]
            if abs(t_num) <= 1e-9:
                mask = idx_ds.sign_bin_masks.get(spec.index, {}).get(
                    "ZERO", idx_ds.range_bitmask(spec.index, -1e-9, 1e-9)
                )
                return mask, f"{t_str} [ZERO]", (0.0, 0.0)
            if t_num < 0.0:
                lo = round(max(ex_min, t_num - tol_f), 4)
                hi = min(-1e-7, round(t_num + tol_f, 4))
                if lo > hi:
                    lo = hi
                mask = idx_ds.range_bitmask(spec.index, lo, hi)
                return mask, f"{t_str} [{lo:g} .. <0]", (lo, round(hi, 7))
            lo = max(1e-7, round(t_num - tol_f, 4))
            hi = round(min(ex_max, t_num + tol_f), 4)
            if lo > hi:
                hi = lo
            mask = idx_ds.range_bitmask(spec.index, lo, hi)
            return mask, f"{t_str} [>0 .. {hi:g}]", (round(lo, 7), hi)

        use_range = (mode == "range" or tolerance > 0) and spec.has_numeric and spec.index in idx_ds.col_bounds

        if use_range:
            t_num = idx_ds.num_by_col[spec.index][target_pos]
            if t_num is None:
                return 0, "N/A", None
            ex_min, ex_max = idx_ds.col_bounds[spec.index]
            tol_f = float(tolerance)
            if is_signed_diff_col:
                # Even if legacy `mode == "range"` is invoked on a signed differential column, enforce strict sign boundary!
                if abs(t_num) <= 1e-9:
                    mask = idx_ds.sign_bin_masks.get(spec.index, {}).get(
                        "ZERO", idx_ds.range_bitmask(spec.index, -1e-9, 1e-9)
                    )
                    return mask, f"{t_str} [ZERO]", (0.0, 0.0)
                if t_num < 0.0:
                    lo = round(max(ex_min, t_num - tol_f), 4)
                    hi = min(-1e-7, round(t_num + tol_f, 4))
                    if lo > hi:
                        lo = hi
                    mask = idx_ds.range_bitmask(spec.index, lo, hi)
                    return mask, f"{t_str} [{lo:g} .. <0]", (lo, round(hi, 7))
                lo = max(1e-7, round(t_num - tol_f, 4))
                hi = round(min(ex_max, t_num + tol_f), 4)
                if lo > hi:
                    hi = lo
                mask = idx_ds.range_bitmask(spec.index, lo, hi)
                return mask, f"{t_str} [>0 .. {hi:g}]", (round(lo, 7), hi)

            lo = round(max(ex_min, t_num - tol_f), 4)
            hi = round(min(ex_max, t_num + tol_f), 4)
            mask = idx_ds.range_bitmask(spec.index, lo, hi)
            if tol_f == 0.0:
                lbl = t_str
            elif spec.index in range(5, 19):
                elem_part = t_str.split(" ")[-1] if " " in t_str else ""
                lbl = f"{t_str} [{int(round(lo))}..{int(round(hi))} {elem_part}]".strip()
            else:
                lbl = f"{t_str} [{lo:g} .. {hi:g}]"
            return mask, lbl, (lo, hi)

        if not t_str or t_str == "N/A":
            return 0, t_str or "—", None
        mask = idx_ds.cat_masks.get(spec.index, {}).get(t_str, 0)
        return mask, t_str, None

    def _break_tie_in_excel_subset(
        self,
        idx_ds: _IndexedDataset,
        target_pos: int,
        pool_mask: int,
        skipped_candidates: Sequence[Tuple[ColumnSpec, int, str]],
    ) -> Tuple[str, str]:
        if pool_mask == 0:
            return "UP", "شب افتتاحیه فصل (بدون بازی قبلی < تاریخ هدف)"

        for sp, step_m, lbl in skipped_candidates:
            sub_m = pool_mask & step_m
            sub_n = sub_m.bit_count()
            if sub_n >= 1:
                sub_u = (sub_m & idx_ds.up_mask).bit_count()
                sub_d = sub_n - sub_u
                if sub_u != sub_d:
                    winner = "UP" if sub_u > sub_d else "DOWN"
                    return winner, f"گره‌گشایی با ستون اولویت {sp.name}={lbl} ({sub_u}U/{sub_d}D)"

        best_score = -1
        best_s_bit = -1
        sum_chg = 0.0
        m = pool_mask
        while m:
            lsb = m & -m
            s_bit = lsb.bit_length() - 1
            c_pos = idx_ds.settled_positions[s_bit]
            sum_chg += idx_ds.settled_price_changes[s_bit]
            sim = 0
            for f_col in idx_ds.tie_feature_cols:
                tv = idx_ds.str_by_col[f_col][target_pos]
                if tv and tv == idx_ds.str_by_col[f_col][c_pos]:
                    sim += 1
            if sim > best_score or (sim == best_score and s_bit > best_s_bit):
                best_score = sim
                best_s_bit = s_bit
            m ^= lsb

        if best_s_bit >= 0 and best_score > 0:
            closest_dir = "UP" if ((idx_ds.up_mask >> best_s_bit) & 1) else "DOWN"
            closest_dt = idx_ds.settled_dates[best_s_bit]
            return closest_dir, f"نزدیک‌ترین بازی همزاد ({closest_dt} · {best_score} ستون مشترک)"

        return ("UP" if sum_chg >= 0 else "DOWN"), "تفاضل امتیاز کل زیرمجموعه همزادها"

    def _evaluate_day_narrowing(
        self,
        idx_ds: _IndexedDataset,
        target_pos: int,
        initial_pool_mask: int,
        resolved_chain: Sequence[Tuple[ColumnSpec, str, float]],
        safe_min: int,
        max_cap: Optional[int] = None,
        order_mode: str = "priority",
        record_trace: bool = False,
    ) -> Dict[str, Any]:
        """
        Single authoritative progressive Single-Game narrowing routine.
        Strictly respects `initial_pool_mask` — NEVER leaks future or same-night games when `initial_pool_mask == 0`.
        """
        pool_mask = initial_pool_mask
        if pool_mask == 0:
            return {
                "pool_mask": 0,
                "up_count": 0,
                "down_count": 0,
                "final_count": 0,
                "predicted_dir": "UP",
                "tie_broken_by": "شب افتتاحیه فصل (بدون سابقه قبلی < تاریخ هدف)",
                "applied_steps": 0,
                "skipped_steps": len(resolved_chain),
                "applied_summary": [],
                "steps_trace": [],
            }

        steps_trace: List[Dict[str, Any]] = []
        applied_summary: List[str] = []
        skipped_for_tiebreak: List[Tuple[ColumnSpec, int, str]] = []
        applied_cnt = 0
        skipped_cnt = 0

        if order_mode == "largest_freq":
            remaining_indices = list(range(len(resolved_chain)))
            step_num = 0
            if remaining_indices and resolved_chain[remaining_indices[0]][0].col_key == "DAY":
                i0 = remaining_indices.pop(0)
                sp, mode, tol = resolved_chain[i0]
                step_num += 1
                before_cnt = pool_mask.bit_count()
                step_m, lbl, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)
                cand_m = pool_mask & step_m
                after_cnt = cand_m.bit_count()
                if step_m and after_cnt >= safe_min:
                    pool_mask = cand_m
                    applied_cnt += 1
                    applied_summary.append(f"{sp.name.replace('ELE-', '')}={lbl}")
                    st_status, st_reason = "APPLIED", "✓ اعمال شد (پایه روز)"
                else:
                    skipped_cnt += 1
                    if step_m:
                        skipped_for_tiebreak.append((sp, step_m, lbl))
                    st_status, st_reason = "SKIPPED", f"Skip (< {safe_min} نمونه)"
                if record_trace:
                    steps_trace.append(
                        {
                            "step": step_num,
                            "col_key": sp.col_key,
                            "excel_letter": sp.excel_letter,
                            "name": sp.name,
                            "persian_label": sp.persian_label,
                            "mode": mode,
                            "tolerance": tol,
                            "applied_value": lbl,
                            "clamped_bounds": bounds,
                            "before_count": before_cnt,
                            "after_count": after_cnt if st_status == "APPLIED" else before_cnt,
                            "raw_candidate_count": after_cnt,
                            "status": st_status,
                            "status_label": st_reason,
                        }
                    )

            cap_stop = int(max_cap) if max_cap else max(safe_min + 3, 8)
            while remaining_indices and pool_mask.bit_count() > cap_stop:
                cur_cnt = pool_mask.bit_count()
                best_pos_in_rem = -1
                best_after_cnt = -1
                best_pack: Optional[Tuple[ColumnSpec, str, float, int, int, str, Optional[Tuple[float, float]]]] = None

                zero_drop_indices: List[int] = []
                for r_idx, chain_i in enumerate(remaining_indices):
                    sp, mode, tol = resolved_chain[chain_i]
                    step_m, lbl, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)
                    if step_m == 0:
                        continue
                    cand_m = pool_mask & step_m
                    c_cnt = cand_m.bit_count()
                    if c_cnt == cur_cnt:
                        zero_drop_indices.append(chain_i)
                        continue
                    if c_cnt >= safe_min:
                        cur_u = (pool_mask & idx_ds.up_mask).bit_count()
                        sub_u = (cand_m & idx_ds.up_mask).bit_count()
                        if cur_cnt <= 18 and (cur_u * 2 != cur_cnt) and (sub_u * 2 == c_cnt):
                            continue
                        if c_cnt > best_after_cnt:
                            best_after_cnt = c_cnt
                            best_pos_in_rem = r_idx
                            best_pack = (sp, mode, tol, step_m, cand_m, lbl, bounds)

                for z_i in zero_drop_indices:
                    if z_i in remaining_indices:
                        remaining_indices.remove(z_i)

                if best_pack is None:
                    for chain_i in remaining_indices:
                        sp, mode, tol = resolved_chain[chain_i]
                        step_m, lbl, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)
                        skipped_cnt += 1
                        if step_m:
                            skipped_for_tiebreak.append((sp, step_m, lbl))
                        if record_trace:
                            step_num += 1
                            raw_c = (pool_mask & step_m).bit_count() if step_m else 0
                            steps_trace.append(
                                {
                                    "step": step_num,
                                    "col_key": sp.col_key,
                                    "excel_letter": sp.excel_letter,
                                    "name": sp.name,
                                    "persian_label": sp.persian_label,
                                    "mode": mode,
                                    "tolerance": tol,
                                    "applied_value": lbl,
                                    "clamped_bounds": bounds,
                                    "before_count": pool_mask.bit_count(),
                                    "after_count": pool_mask.bit_count(),
                                    "raw_candidate_count": raw_c,
                                    "status": "SKIPPED",
                                    "status_label": f"Skip (< {safe_min} نمونه)" if step_m else "مقدار خالی",
                                }
                            )
                    break

                sp, mode, tol, step_m, cand_m, lbl, bounds = best_pack
                before_cnt = pool_mask.bit_count()
                pool_mask = cand_m
                applied_cnt += 1
                applied_summary.append(f"{sp.name.replace('ELE-', '')}={lbl}")
                if best_pos_in_rem < len(remaining_indices):
                    chosen_ci = remaining_indices[best_pos_in_rem]
                    remaining_indices.remove(chosen_ci)
                if record_trace:
                    step_num += 1
                    steps_trace.append(
                        {
                            "step": step_num,
                            "col_key": sp.col_key,
                            "excel_letter": sp.excel_letter,
                            "name": sp.name,
                            "persian_label": sp.persian_label,
                            "mode": mode,
                            "tolerance": tol,
                            "applied_value": lbl,
                            "clamped_bounds": bounds,
                            "before_count": before_cnt,
                            "after_count": best_after_cnt,
                            "raw_candidate_count": best_after_cnt,
                            "status": "APPLIED",
                            "status_label": "✓ اعمال شد (بیشترین تکرار)",
                        }
                    )
        else:
            step_num = 0
            stopped_by_cap = False
            for sp, mode, tol in resolved_chain:
                step_num += 1
                before_cnt = pool_mask.bit_count()
                step_mask, val_label, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)

                if stopped_by_cap:
                    if step_mask:
                        skipped_for_tiebreak.append((sp, step_mask, val_label))
                    continue

                cand_mask = pool_mask & step_mask
                after_cnt = cand_mask.bit_count()

                if step_mask == 0:
                    status = "SKIPPED"
                    reason = "مقدار خالی"
                    skipped_cnt += 1
                elif after_cnt >= safe_min:
                    pool_mask = cand_mask
                    status = "APPLIED"
                    reason = "✓ اعمال شد"
                    applied_cnt += 1
                    applied_summary.append(f"{sp.name.replace('ELE-', '')}={val_label}")
                else:
                    status = "SKIPPED"
                    reason = f"Skip (< {safe_min} نمونه)"
                    skipped_cnt += 1
                    skipped_for_tiebreak.append((sp, step_mask, val_label))

                if record_trace:
                    steps_trace.append(
                        {
                            "step": step_num,
                            "col_key": sp.col_key,
                            "excel_letter": sp.excel_letter,
                            "name": sp.name,
                            "persian_label": sp.persian_label,
                            "mode": mode,
                            "tolerance": tol,
                            "applied_value": val_label,
                            "clamped_bounds": bounds,
                            "before_count": before_cnt,
                            "after_count": after_cnt if status == "APPLIED" else before_cnt,
                            "raw_candidate_count": after_cnt,
                            "status": status,
                            "status_label": reason,
                        }
                    )
                if status == "APPLIED" and max_cap and pool_mask.bit_count() <= int(max_cap):
                    stopped_by_cap = True

        up_c = (pool_mask & idx_ds.up_mask).bit_count()
        final_n = pool_mask.bit_count()
        dn_c = final_n - up_c
        tie_broken_by: Optional[str] = None

        if up_c > dn_c:
            pred_dir = "UP"
        elif dn_c > up_c:
            pred_dir = "DOWN"
        else:
            pred_dir, tie_broken_by = self._break_tie_in_excel_subset(
                idx_ds, target_pos, pool_mask, skipped_for_tiebreak
            )

        return {
            "pool_mask": pool_mask,
            "up_count": up_c,
            "down_count": dn_c,
            "final_count": final_n,
            "predicted_dir": pred_dir,
            "tie_broken_by": tie_broken_by,
            "applied_steps": applied_cnt,
            "skipped_steps": skipped_cnt,
            "applied_summary": applied_summary,
            "steps_trace": steps_trace,
        }

    @staticmethod
    def _resolve_chain_steps(
        chain_steps: Sequence[Dict[str, Any]],
        *,
        is_differential: bool = False,
    ) -> List[Tuple[ColumnSpec, str, float]]:
        resolved: List[Tuple[ColumnSpec, str, float]] = []
        for raw_st in chain_steps:
            if not raw_st.get("enabled", True):
                continue
            try:
                sp = resolve_column(raw_st["col_key"])
            except KeyError:
                continue
            if sp.kind == "blank" or sp.col_key in EXCLUDED_DISCOVERY_COLUMNS:
                continue
            if is_differential and sp.col_key in DIFFERENTIAL_EXCLUDED_COL_KEYS:
                # Never allow difference-of-differences Spread_C_vs_B / Spread_Regime in differential modes
                continue
            tol = float(raw_st.get("tolerance") or 0.0)
            mode = str(raw_st.get("mode") or ("range" if tol > 0 else "exact"))
            if is_differential and sp.col_key in DIFFERENTIAL_SIGNED_COL_KEYS and mode == "range":
                mode = "sign_range"
            resolved.append((sp, mode, tol))
        return resolved

    def _compute_nba_score_projections(
        self,
        idx_ds: _IndexedDataset,
        target_pos: int,
        pool_mask: int,
        predicted_dir: str,
        include_twins: bool = True,
    ) -> Dict[str, Any]:
        """
        Pure 100% database-driven leak-free NBA twin game score & margin distribution (`Game_Date_ET < Target`).
        Zero Kalshi coupling, zero strike ladders.
        """
        t_date = idx_ds.dates[target_pos]
        gm = idx_ds.game_meta[target_pos]
        wf_strict_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=False)
        safe_mask = pool_mask & wf_strict_mask & idx_ds.valid_settled_mask

        s_bits_asc: List[int] = []
        m_iter = safe_mask
        while m_iter:
            lsb = m_iter & -m_iter
            sb = lsb.bit_length() - 1
            s_bits_asc.append(sb)
            m_iter ^= lsb

        total_twins = len(s_bits_asc)
        up_twins = (safe_mask & idx_ds.up_mask).bit_count()
        down_twins = total_twins - up_twins
        max_twin_date = idx_ds.settled_dates[s_bits_asc[-1]] if s_bits_asc else None

        eff_dir = predicted_dir if predicted_dir in ("UP", "DOWN") else ("UP" if up_twins >= down_twins else "DOWN")
        aligned_count = up_twins if eff_dir == "UP" else down_twins
        adverse_count = total_twins - aligned_count

        away_scores: List[float] = []
        home_scores: List[float] = []
        margins: List[float] = []
        totals: List[float] = []
        twins_list: List[Dict[str, Any]] = []

        for sb in reversed(s_bits_asc):
            pos = idx_ds.settled_positions[sb]
            t_gm = idx_ds.game_meta[pos]
            op_v = float(idx_ds.settled_opens[sb] or 0.0)
            cl_v = float(idx_ds.settled_closes[sb] or 0.0)
            ch_v = float(idx_ds.settled_price_changes[sb] or 0.0)
            rt_v = float(idx_ds.settled_returns[sb] or 0.0)
            away_scores.append(op_v)
            home_scores.append(cl_v)
            margins.append(ch_v)
            totals.append(rt_v)
            if include_twins:
                twins_list.append(
                    {
                        "game_id": t_gm["game_id"],
                        "date": idx_ds.settled_dates[sb],
                        "matchup": t_gm["matchup"],
                        "arena_name": t_gm["arena_name"],
                        "actual_dir": "UP" if ((idx_ds.up_mask >> sb) & 1) else "DOWN",
                        "open_price": int(round(op_v)),
                        "close_price": int(round(cl_v)),
                        "price_change": int(round(ch_v)),
                        "return_pct": int(round(rt_v)),
                        "away_score": int(round(op_v)),
                        "home_score": int(round(cl_v)),
                        "margin": int(round(ch_v)),
                        "total_points": int(round(rt_v)),
                    }
                )

        def _quantile(vals: List[float], q: float) -> Optional[int]:
            if not vals:
                return None
            sv = sorted(vals)
            pf = q * (len(sv) - 1)
            lo_i = int(math.floor(pf))
            hi_i = int(math.ceil(pf))
            return int(round(sv[lo_i] + (pf - lo_i) * (sv[hi_i] - sv[lo_i])))

        return {
            "timeframe": idx_ds.timeframe,
            "gematria_mode": idx_ds.gematria_mode,
            "target_date": t_date,
            "target_game_id": gm["game_id"],
            "matchup": gm["matchup"],
            "arena_name": gm["arena_name"],
            "deg1": gm["deg1"],
            "deg2": gm["deg2"],
            "deg3": gm["deg3"],
            "strict_walk_forward": True,
            "max_twin_date": max_twin_date,
            "predicted_dir": eff_dir,
            "actual_dir": idx_ds.actual_dirs[target_pos],
            "total_twins": total_twins,
            "up_twins": up_twins,
            "down_twins": down_twins,
            "aligned_count": aligned_count,
            "adverse_count": adverse_count,
            "median_away_score": _quantile(away_scores, 0.50),
            "median_home_score": _quantile(home_scores, 0.50),
            "median_margin": _quantile(margins, 0.50),
            "p25_margin": _quantile(margins, 0.25),
            "p75_margin": _quantile(margins, 0.75),
            "median_total_points": _quantile(totals, 0.50),
            "twins": twins_list,
        }

    # ---- 1. Single-Game Auto Narrowing (Powers Tab 2 Selected Game Trace & Sticky Target Bar) ----
    def run_auto_for_target(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: Optional[duckdb.DuckDBPyConnection],
        tbl: str,
        target_date: Optional[str],
        chain_steps: Sequence[Dict[str, Any]],
        min_samples: int = 5,
        max_cap: Optional[int] = None,
        include_today: bool = False,
        method_badge: str = "NBA-FULLNAME-BASE1",
        order_mode: str = "priority",
        timeframe: str = "FULL_NAME",
        reference_chains: Optional[Sequence[Dict[str, Any]]] = None,
        ensemble_id: Optional[str] = None,
        consensus_sizing_enabled: bool = True,
        target_game_id: Optional[str] = None,
        gates_config: Optional[Dict[str, Any]] = None,
        **_unused_kwargs: Any,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tf = _clean_mode(timeframe)
        pq_mtime = parquet_path.stat().st_mtime_ns
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.total_daily == 0:
            raise ValueError("دیتابیس خالی است.")

        t_date, resolved_gid, t_pos = idx_ds.resolve_target_pos(target_date, target_game_id)
        norm_ens_id = resolve_ensemble_id_for_mode(ensemble_id, tf) if ensemble_id else None
        is_ens = bool(norm_ens_id and norm_ens_id in ALL_ENSEMBLE_CHAIN_IDS)
        safe_min = max(1, int(min_samples))

        if is_ens and norm_ens_id:
            ens_spec, compiled_members, empty_slots = self._resolve_ensemble_members(
                norm_ens_id, tf, reference_chains
            )
            init_pool = idx_ds.walk_forward_pool_mask(t_date, include_today=False)
            ev = self._evaluate_ensemble_at_pos(
                profile_id=profile_id,
                pq_mtime=pq_mtime,
                idx_ds=idx_ds,
                target_pos=t_pos,
                initial_pool_mask=init_pool,
                ens_spec=ens_spec,
                compiled_members=compiled_members,
                empty_slots=empty_slots,
                use_cache=True,
                build_details=True,
            )
            method_badge = ens_spec["method_badge"]
            chain_col_keys: List[str] = []
        else:
            init_pool = idx_ds.walk_forward_pool_mask(t_date, include_today=include_today)
            resolved_chain = self._resolve_chain_steps(chain_steps, is_differential=idx_ds.is_differential)
            ev = self._evaluate_day_narrowing(
                idx_ds=idx_ds,
                target_pos=t_pos,
                initial_pool_mask=init_pool,
                resolved_chain=resolved_chain,
                safe_min=safe_min,
                max_cap=max_cap,
                order_mode=order_mode,
                record_trace=True,
            )
            chain_col_keys = [sp.col_key for sp, _, _ in resolved_chain]

        pool_mask = ev["pool_mask"]
        up_c, dn_c, avg_up, avg_dn, sum_chg, matched_positions = self._decode_pool_stats(idx_ds, pool_mask)
        final_n = up_c + dn_c
        pred_dir = ev["predicted_dir"]
        aligned_c = up_c if pred_dir == "UP" else dn_c
        win_rate = round(aligned_c / final_n * 100.0, 2) if final_n > 0 else 50.0

        actual_dir = idx_ds.actual_dirs[t_pos]
        if actual_dir == "PENDING":
            outcome = "PENDING"
        elif actual_dir in ("UP", "DOWN"):
            outcome = "WIN" if pred_dir == actual_dir else "LOSS"
        else:
            outcome = "UNKNOWN"

        consensus = (
            self.compute_formula_consensus(
                profile_id=profile_id,
                parquet_path=parquet_path,
                chains_for_tf=reference_chains,
                target_date=t_date,
                timeframe=tf,
                target_game_id=resolved_gid,
            )
            if reference_chains is not None
            else None
        )
        consensus_sizing = self.build_consensus_sizing_meta(
            predicted_dir=pred_dir,
            is_ensemble=is_ens,
            ensemble_meta=ev.get("ensemble_meta") if is_ens else None,
            formula_consensus=consensus,
            consensus_sizing_enabled=consensus_sizing_enabled,
        )

        if is_ens:
            is_3of3_auto = bool(ev.get("is_unanimous"))
        elif consensus is not None:
            is_3of3_auto = bool(consensus.get("is_unanimous") and consensus.get("consensus_dir") == pred_dir)
        else:
            is_3of3_auto = True

        norm_gates_cfg = normalize_signal_gates_config(gates_config)
        pregame_meta = idx_ds.pregame_records[t_pos]
        signal_gate = evaluate_signal_gates(
            predicted_dir=pred_dir,
            is_3of3=is_3of3_auto,
            confidence_pct=win_rate,
            pregame_info=pregame_meta,
            gates_cfg=norm_gates_cfg,
        )

        score_projections = self._compute_nba_score_projections(
            idx_ds=idx_ds,
            target_pos=t_pos,
            pool_mask=pool_mask,
            predicted_dir=pred_dir,
            include_twins=True,
        )

        overlap_by_pos: Dict[int, Dict[str, Any]] = ev.get("overlap_by_pos") or {}
        overlap_by_game_id: Dict[str, Dict[str, Any]] = ev.get("overlap_by_game_id") or {}
        if is_ens and overlap_by_game_id:
            for tw_item in score_projections.get("twins") or []:
                ov_meta = overlap_by_game_id.get(tw_item["game_id"])
                if ov_meta:
                    tw_item["overlap_count"] = ov_meta["overlap_count"]
                    tw_item["matched_members"] = ov_meta["matched_members"]

        row_cap = 350 if is_ens else 200
        final_rows = []
        for pos in matched_positions[:row_cap]:
            r_sum = idx_ds.format_row_summary(pos, compact=True, extra_keys=chain_col_keys)
            if is_ens:
                ov_info = overlap_by_pos.get(pos)
                if ov_info:
                    r_sum["overlap_count"] = ov_info["overlap_count"]
                    r_sum["total_member_overlap_count"] = ov_info["total_member_overlap_count"]
                    r_sum["matched_members"] = ov_info["matched_members"]
            final_rows.append(r_sum)

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "gematria_mode": tf,
            "target_date": t_date,
            "target_game_id": resolved_gid,
            "games_on_date": idx_ds.games_on_date_summary(t_date),
            "include_today": False if is_ens else include_today,
            "is_ensemble": is_ens,
            "chain_id": norm_ens_id if is_ens else None,
            "pool_mode": ev["ensemble_meta"]["pool_mode"] if is_ens else None,
            "ensemble": ev.get("ensemble_meta") if is_ens else None,
            "matched_row_orders": [idx_ds.row_orders[p] for p in matched_positions] if is_ens else None,
            "min_samples": safe_min,
            "max_cap": max_cap,
            "order_mode": order_mode,
            "method_badge": method_badge,
            "target_row": idx_ds.format_row_summary(t_pos, compact=False),
            "predicted_dir": pred_dir,
            "tie_broken_by": ev["tie_broken_by"],
            "actual_dir": actual_dir,
            "outcome": outcome,
            "up_count": up_c,
            "down_count": dn_c,
            "final_count": final_n,
            "win_rate_pct": win_rate,
            "avg_up": avg_up,
            "avg_down": avg_dn,
            "avg_price_change": round(sum_chg / final_n, 1) if final_n > 0 else 0.0,
            "steps": ev["steps_trace"],
            "final_rows": final_rows,
            "score_projections": score_projections,
            "formula_consensus": consensus,
            "consensus_sizing": consensus_sizing,
            "signal_gate": signal_gate,
            "pregame_team_strength": pregame_meta,
            "gates_config": norm_gates_cfg,
        }

    # ---- Helper: Compile a single Manual/Excel AutoFilter rule into a bitmask ----
    def _compile_single_manual_filter_mask(
        self,
        idx_ds: _IndexedDataset,
        sp: ColumnSpec,
        f_st: Dict[str, Any],
        t_pos: int,
    ) -> Tuple[Optional[int], Optional[Tuple[float, float]], List[str]]:
        lock_target = bool(f_st.get("lock_target", False))
        vals = [str(v).strip() for v in (f_st.get("values") or []) if str(v).strip()]
        tol = f_st.get("tolerance")
        min_v = f_st.get("min")
        max_v = f_st.get("max")
        f_mode = str(f_st.get("mode") or "").strip().lower()

        col_m: Optional[int] = None
        clamped_range: Optional[Tuple[float, float]] = None

        if f_mode in ("sign_range", "sign_q50", "sign_q33_67"):
            col_m, _, clamped_range = self._step_match_mask_for_day(
                idx_ds, sp, t_pos, f_mode, float(tol or 0.0)
            )
        elif tol is not None and str(tol).strip() != "" and sp.has_numeric and sp.index in idx_ds.col_bounds:
            t_num = idx_ds.num_by_col[sp.index][t_pos]
            if t_num is not None:
                if idx_ds.is_differential and sp.col_key in DIFFERENTIAL_SIGNED_COL_KEYS:
                    col_m, _, clamped_range = self._step_match_mask_for_day(
                        idx_ds, sp, t_pos, "sign_range", float(tol)
                    )
                else:
                    ex_min, ex_max = idx_ds.col_bounds[sp.index]
                    lo = round(max(ex_min, t_num - float(tol)), 4)
                    hi = round(min(ex_max, t_num + float(tol)), 4)
                    col_m = idx_ds.range_bitmask(sp.index, lo, hi)
                    clamped_range = (lo, hi)
        elif (min_v is not None and str(min_v).strip() != "") or (max_v is not None and str(max_v).strip() != ""):
            if sp.has_numeric and sp.index in idx_ds.col_bounds:
                ex_min, ex_max = idx_ds.col_bounds[sp.index]
                lo = max(ex_min, float(min_v)) if (min_v is not None and str(min_v).strip() != "") else ex_min
                hi = min(ex_max, float(max_v)) if (max_v is not None and str(max_v).strip() != "") else ex_max
                if lo > hi:
                    lo, hi = hi, lo
                col_m = idx_ds.range_bitmask(sp.index, lo, hi)
                clamped_range = (round(lo, 4), round(hi, 4))
        elif lock_target:
            t_val = idx_ds.str_by_col[sp.index][t_pos]
            if t_val:
                vals = [t_val]
                col_m = idx_ds.cat_masks.get(sp.index, {}).get(t_val, 0)
        elif vals:
            m_union = 0
            by_v = idx_ds.cat_masks.get(sp.index, {})
            for v_item in vals:
                m_union |= by_v.get(v_item, 0)
            col_m = m_union

        if col_m is not None and f_st.get("negate"):
            all_settled = (1 << idx_ds.num_settled) - 1
            col_m = all_settled ^ col_m

        return col_m, clamped_range, vals

    def _build_column_facet_options(
        self,
        idx_ds: _IndexedDataset,
        sp: ColumnSpec,
        context_mask: int,
        t_pos: int,
        search_q: str = "",
        max_options: int = 250,
    ) -> Dict[str, Any]:
        t_val = idx_ds.str_by_col[sp.index][t_pos] if sp.kind != "blank" else ""
        t_num = idx_ds.num_by_col[sp.index][t_pos] if sp.has_numeric else None
        ex_bounds = idx_ds.col_bounds.get(sp.index)
        by_val = idx_ds.cat_masks.get(sp.index, {})

        q_low = (search_q or "").strip().lower()
        opts: List[Dict[str, Any]] = []
        target_opt_count = 0
        target_opt_up = 0
        target_opt_down = 0

        for val_str, v_mask in by_val.items():
            sub_m = context_mask & v_mask
            cnt = sub_m.bit_count()
            is_tgt = val_str == t_val and t_val != ""
            if is_tgt:
                target_opt_count = cnt
                target_opt_up = (sub_m & idx_ds.up_mask).bit_count()
                target_opt_down = cnt - target_opt_up
            if q_low and q_low not in val_str.lower():
                continue
            if cnt > 0 or is_tgt:
                u_cnt = (sub_m & idx_ds.up_mask).bit_count() if cnt > 0 else 0
                d_cnt = cnt - u_cnt
                wr = round(max(u_cnt, d_cnt) / cnt * 100.0, 1) if cnt > 0 else 0.0
                dom = "UP" if u_cnt > d_cnt else ("DOWN" if d_cnt > u_cnt else "TIE")
                opts.append(
                    {
                        "value": val_str,
                        "count": cnt,
                        "up_count": u_cnt,
                        "down_count": d_cnt,
                        "win_rate_pct": wr,
                        "dominant_dir": dom,
                        "is_target": is_tgt,
                    }
                )

        total_matching_distinct = len(opts)
        opts.sort(key=lambda o: (0 if o["is_target"] else 1, -o["count"], o["value"]))
        if len(opts) > max_options:
            opts = opts[:max_options]

        short_label = (
            sp.name.replace("ELE-", "")
            if sp.col_key in CORE_3X3_COLUMNS
            else f"{sp.excel_letter}:{sp.name}"
        )
        return {
            "col_key": sp.col_key,
            "index": sp.index,
            "excel_letter": sp.excel_letter,
            "name": sp.name,
            "short_label": short_label,
            "persian_label": sp.persian_label,
            "group_id": sp.group_id,
            "group_title": sp.group_title,
            "kind": sp.kind,
            "has_numeric": sp.has_numeric,
            "is_outcome": sp.is_outcome,
            "excel_min": ex_bounds[0] if ex_bounds else None,
            "excel_max": ex_bounds[1] if ex_bounds else None,
            "target_value": t_val,
            "target_num": t_num,
            "target_count": target_opt_count,
            "target_up_count": target_opt_up,
            "target_down_count": target_opt_down,
            "total_distinct": len(by_val),
            "matching_distinct": total_matching_distinct,
            "options": opts,
        }

    # ---- 2a. Universal 94-Column Excel AutoFilter Header Popover Facet Endpoint ----
    def get_autofilter_column_facet(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: Optional[duckdb.DuckDBPyConnection],
        tbl: str,
        col_key: str,
        target_date: Optional[str] = None,
        day_filter: str = "TARGET_DAY",
        include_today: bool = False,
        filters: Sequence[Dict[str, Any]] = (),
        search: str = "",
        limit: int = 250,
        timeframe: str = DEFAULT_DATASET_MODE,
        target_game_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tf = _clean_mode(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.total_daily == 0:
            raise ValueError("دیتابیس خالی است.")

        sp_target = resolve_column(col_key)
        t_date, resolved_gid, t_pos = idx_ds.resolve_target_pos(target_date, target_game_id)
        target_day_name = idx_ds.str_by_col[1][t_pos]

        base_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=include_today)
        if day_filter == "TARGET_DAY" and target_day_name in PERSIAN_WEEKDAY_LABELS:
            base_mask &= idx_ds.cat_masks.get(1, {}).get(target_day_name, 0)
        elif day_filter in PERSIAN_WEEKDAY_LABELS:
            base_mask &= idx_ds.cat_masks.get(1, {}).get(day_filter, 0)

        context_mask = base_mask
        for f_st in filters:
            if not f_st.get("enabled", True):
                continue
            try:
                sp_other = resolve_column(f_st["col_key"])
            except KeyError:
                continue
            if sp_other.index == sp_target.index:
                continue
            col_m, _, _ = self._compile_single_manual_filter_mask(idx_ds, sp_other, f_st, t_pos)
            if col_m is not None:
                context_mask &= col_m

        facet = self._build_column_facet_options(
            idx_ds=idx_ds,
            sp=sp_target,
            context_mask=context_mask,
            t_pos=t_pos,
            search_q=search,
            max_options=max(20, min(500, int(limit))),
        )
        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "gematria_mode": tf,
            "target_date": t_date,
            "target_game_id": resolved_gid,
            "context_pool_rows": context_mask.bit_count(),
            "facet": facet,
        }

    # ---- 2b. Manual Game Tab Query (Powers Tab 1: فیلتر دستی + 94-Column Excel AutoFilter) ----
    def query_manual_day(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: Optional[duckdb.DuckDBPyConnection],
        tbl: str,
        target_date: Optional[str] = None,
        day_filter: str = "TARGET_DAY",
        include_today: bool = False,
        filters: Sequence[Dict[str, Any]] = (),
        date_search: str = "",
        page: int = 1,
        page_size: int = 20,
        full_columns: bool = False,
        extra_dropdown_cols: Sequence[str] = (),
        timeframe: str = DEFAULT_DATASET_MODE,
        reference_chains: Optional[Sequence[Dict[str, Any]]] = None,
        consensus_sizing_enabled: bool = True,
        target_game_id: Optional[str] = None,
        gates_config: Optional[Dict[str, Any]] = None,
        **_unused_kwargs: Any,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tf = _clean_mode(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.total_daily == 0:
            raise ValueError("دیتابیس خالی است.")

        t_date, resolved_gid, t_pos = idx_ds.resolve_target_pos(target_date, target_game_id)
        target_row = idx_ds.format_row_summary(t_pos, compact=False)
        target_day_name = target_row["day"]

        base_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=include_today)
        wf_strict_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=False)

        resolved_day_name = ""
        if day_filter == "TARGET_DAY" and target_day_name in PERSIAN_WEEKDAY_LABELS:
            resolved_day_name = target_day_name
        elif day_filter in PERSIAN_WEEKDAY_LABELS:
            resolved_day_name = day_filter

        if resolved_day_name:
            day_mask = idx_ds.cat_masks.get(1, {}).get(resolved_day_name, 0)
            day_pool_mask = base_mask & day_mask
            proj_pool_mask = wf_strict_mask & day_mask
        else:
            day_pool_mask = base_mask
            proj_pool_mask = wf_strict_mask

        compiled_filters: List[Tuple[ColumnSpec, int, Dict[str, Any]]] = []
        applied_filters_out: List[Dict[str, Any]] = []
        filtered_mask = day_pool_mask

        for f_st in filters:
            if not f_st.get("enabled", True):
                continue
            try:
                sp = resolve_column(f_st["col_key"])
            except KeyError:
                continue
            if sp.kind == "blank":
                continue
            col_m, clamped_range, eff_vals = self._compile_single_manual_filter_mask(idx_ds, sp, f_st, t_pos)
            if col_m is not None:
                compiled_filters.append((sp, col_m, f_st))
                filtered_mask &= col_m
                if not sp.is_outcome:
                    proj_pool_mask &= col_m
                sub_u = (filtered_mask & idx_ds.up_mask).bit_count()
                sub_tot = filtered_mask.bit_count()
                applied_filters_out.append(
                    {
                        "col_key": sp.col_key,
                        "name": sp.name,
                        "persian_label": sp.persian_label,
                        "excel_letter": sp.excel_letter,
                        "clamped_range": clamped_range,
                        "values": eff_vals,
                        "tolerance": f_st.get("tolerance"),
                        "min": f_st.get("min"),
                        "max": f_st.get("max"),
                        "lock_target": bool(f_st.get("lock_target", False)),
                        "negate": bool(f_st.get("negate", False)),
                        "after_count": sub_tot,
                        "after_up": sub_u,
                        "after_down": sub_tot - sub_u,
                    }
                )

        dropdown_keys: List[str] = list(CORE_3X3_COLUMNS)
        for ek in extra_dropdown_cols:
            try:
                sp = resolve_column(ek)
                if sp.col_key not in dropdown_keys and sp.kind != "blank":
                    dropdown_keys.append(sp.col_key)
            except KeyError:
                continue
        for sp, _, _ in compiled_filters:
            if sp.col_key not in dropdown_keys and sp.kind != "blank":
                dropdown_keys.append(sp.col_key)

        dropdowns_meta: List[Dict[str, Any]] = []
        for dk in dropdown_keys:
            sp = resolve_column(dk)
            ctx_m = day_pool_mask
            for sp_o, m_o, _ in compiled_filters:
                if sp_o.index != sp.index:
                    ctx_m &= m_o
            dropdowns_meta.append(
                self._build_column_facet_options(
                    idx_ds=idx_ds,
                    sp=sp,
                    context_mask=ctx_m,
                    t_pos=t_pos,
                    max_options=80,
                )
            )

        q_date = (date_search or "").strip().lower()
        if q_date:
            date_m = 0
            m_tmp = filtered_mask | proj_pool_mask
            while m_tmp:
                lsb = m_tmp & -m_tmp
                sb = lsb.bit_length() - 1
                d_pos = idx_ds.settled_positions[sb]
                raw_b = idx_ds.str_by_col[2][d_pos].lower()
                iso_u = idx_ds.dates[d_pos].lower()
                mu_u = idx_ds.game_meta[d_pos]["matchup"].lower()
                if q_date in raw_b or q_date in iso_u or q_date in mu_u:
                    date_m |= lsb
                m_tmp ^= lsb
            filtered_mask &= date_m
            proj_pool_mask &= date_m

        active_col_indices = {sp.index for sp, _, _ in compiled_filters}
        if resolved_day_name:
            active_col_indices.add(1)
        cur_pool_cnt = filtered_mask.bit_count()
        next_recommendation: Optional[Dict[str, Any]] = None
        if cur_pool_cnt > 5:
            best_rec_cnt = -1
            priority_rec_cols = [19, 15, 16, 17, 18, 10, 11, 12, 13, 5, 6, 7, 8, 37, 38, 43, 50, 52, 65, 69, 73, 87, 28]
            for c_idx in priority_rec_cols:
                if c_idx in active_col_indices:
                    continue
                if idx_ds.is_differential and c_idx == 52:
                    continue
                sp_c = BY_INDEX[c_idx]
                tv = idx_ds.str_by_col[c_idx][t_pos]
                if not tv or tv == "N/A":
                    continue
                vm = idx_ds.cat_masks.get(c_idx, {}).get(tv, 0)
                sub_m = filtered_mask & vm
                cnt = sub_m.bit_count()
                if 3 <= cnt < cur_pool_cnt and cnt > best_rec_cnt:
                    best_rec_cnt = cnt
                    u_c = (sub_m & idx_ds.up_mask).bit_count()
                    d_c = cnt - u_c
                    next_recommendation = {
                        "col_key": sp_c.col_key,
                        "excel_letter": sp_c.excel_letter,
                        "name": sp_c.name,
                        "short_label": sp_c.name.replace("ELE-", ""),
                        "persian_label": sp_c.persian_label,
                        "value": tv,
                        "count": cnt,
                        "up_count": u_c,
                        "down_count": d_c,
                        "win_rate_pct": round(max(u_c, d_c) / cnt * 100.0, 1),
                    }

        up_c, dn_c, avg_up, avg_dn, sum_chg, matched_positions = self._decode_pool_stats(idx_ds, filtered_mask)
        total_matched = len(matched_positions)

        k_up = (proj_pool_mask & idx_ds.up_mask).bit_count()
        k_tot = proj_pool_mask.bit_count()
        k_dn = k_tot - k_up
        k_pred_dir = "UP" if k_up > k_dn else ("DOWN" if k_dn > k_up else "NEUTRAL")
        score_projections = self._compute_nba_score_projections(
            idx_ds=idx_ds,
            target_pos=t_pos,
            pool_mask=proj_pool_mask,
            predicted_dir=k_pred_dir,
            include_twins=True,
        )
        consensus = (
            self.compute_formula_consensus(
                profile_id=profile_id,
                parquet_path=parquet_path,
                chains_for_tf=reference_chains,
                target_date=t_date,
                timeframe=tf,
                target_game_id=resolved_gid,
            )
            if reference_chains is not None
            else None
        )
        consensus_sizing = self.build_consensus_sizing_meta(
            predicted_dir=score_projections["predicted_dir"],
            is_ensemble=False,
            ensemble_meta=None,
            formula_consensus=consensus,
            consensus_sizing_enabled=consensus_sizing_enabled,
        )
        norm_gates_cfg = normalize_signal_gates_config(gates_config)
        pregame_meta = idx_ds.pregame_records[t_pos]
        man_pred_dir = score_projections["predicted_dir"]
        man_is_3of3 = bool(
            consensus is not None and consensus.get("is_unanimous") and consensus.get("consensus_dir") == man_pred_dir
        )
        man_conf = (
            round(score_projections["aligned_count"] / score_projections["total_twins"] * 100.0, 2)
            if score_projections["total_twins"] > 0
            else 50.0
        )
        signal_gate = (
            evaluate_signal_gates(
                predicted_dir=man_pred_dir,
                is_3of3=man_is_3of3,
                confidence_pct=man_conf,
                pregame_info=pregame_meta,
                gates_cfg=norm_gates_cfg,
            )
            if man_pred_dir in ("UP", "DOWN")
            else None
        )

        safe_page = max(1, int(page))
        safe_size = max(10, min(200, int(page_size)))
        start_i = (safe_page - 1) * safe_size
        page_positions = matched_positions[start_i : start_i + safe_size]

        extra_keys = [d["col_key"] for d in dropdowns_meta]
        rows_out = []
        for rank_offset, d_pos in enumerate(page_positions):
            row_dict = idx_ds.format_row_summary(d_pos, compact=not full_columns, extra_keys=extra_keys)
            row_dict["display_rank"] = start_i + rank_offset + 1
            rows_out.append(row_dict)

        t_day_persian = PERSIAN_WEEKDAY_LABELS.get(target_day_name, target_day_name)

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "gematria_mode": tf,
            "target_date": t_date,
            "target_game_id": resolved_gid,
            "games_on_date": idx_ds.games_on_date_summary(t_date),
            "target_day": target_day_name,
            "target_day_persian": t_day_persian,
            "day_filter": day_filter,
            "resolved_day_name": resolved_day_name,
            "include_today": include_today,
            "base_pool_rows": day_pool_mask.bit_count(),
            "target_row": target_row,
            "next_recommendation": next_recommendation,
            "stats": {
                "total_rows": total_matched,
                "up_count": up_c,
                "down_count": dn_c,
                "avg_up": avg_up,
                "avg_down": avg_dn,
                "sum_price_change": sum_chg,
                "avg_price_change": round(sum_chg / total_matched, 1) if total_matched > 0 else 0.0,
                "win_rate_pct": round(max(up_c, dn_c) / total_matched * 100.0, 2) if total_matched > 0 else 0.0,
                "dominant_dir": "UP" if up_c > dn_c else ("DOWN" if dn_c > up_c else "NEUTRAL"),
            },
            "dropdowns": dropdowns_meta,
            "applied_filters": applied_filters_out,
            "pagination": {
                "page": safe_page,
                "page_size": safe_size,
                "total_rows": total_matched,
                "total_pages": max(1, (total_matched + safe_size - 1) // safe_size),
                "from_row": (start_i + 1) if total_matched > 0 else 0,
                "to_row": min(total_matched, start_i + safe_size),
            },
            "rows": rows_out,
            "score_projections": score_projections,
            "formula_consensus": consensus,
            "consensus_sizing": consensus_sizing,
            "signal_gate": signal_gate,
            "pregame_team_strength": pregame_meta,
            "gates_config": norm_gates_cfg,
        }

    # ---- 3. Tab 3: Historical Scorecard Broken Down by `3/3` and `2/3` Consensus (100% Coverage, NO_TRADE = 0) ----
    def run_weekly_schedule(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: Optional[duckdb.DuckDBPyConnection],
        tbl: str,
        chain_steps: Sequence[Dict[str, Any]],
        window: str = "1m",  # '14d' | '1m' | '3m' | 'train_2022_26' | 'season_2026_27' | 'all'
        min_samples: int = 5,
        max_cap: Optional[int] = None,
        order_mode: str = "priority",
        include_pending_52: bool = True,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        timeframe: str = DEFAULT_DATASET_MODE,
        ensemble_id: Optional[str] = None,
        reference_chains: Optional[Sequence[Dict[str, Any]]] = None,
        gates_config: Optional[Dict[str, Any]] = None,
        **_unused_kwargs: Any,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tf = _clean_mode(timeframe)
        pq_mtime = parquet_path.stat().st_mtime_ns
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if not idx_ds.settled_dates and not idx_ds.pending_positions:
            return {"timeframe": tf, "gematria_mode": tf, "weeks": [], "monthly_breakdown": [], "summary": {}, "query_ms": 0.0}

        norm_gates_cfg = normalize_signal_gates_config(gates_config)
        first_settled_dt = idx_ds.settled_dates[0] if idx_ds.settled_dates else ""
        second_dt = (
            next((d for d in idx_ds.settled_dates if d > first_settled_dt), first_settled_dt)
            if first_settled_dt
            else ""
        )
        last_settled_date = idx_ds.settled_dates[-1] if idx_ds.settled_dates else idx_ds.dates[-1]
        last_dt = datetime.date.fromisoformat(last_settled_date)
        w_norm = str(window or "season_2026_27").strip().lower()
        end_iso = (end_date or "").strip()

        if start_date and start_date.strip():
            start_monday = start_date.strip()
        elif w_norm in ("all", "5seasons", "all_5_seasons"):
            # Start after Opening Night so every evaluated game has prior settled games (< Game_Date_ET)
            start_monday = second_dt
        elif w_norm in ("train_2022_26", "train_4seasons", "2022_26", "train"):
            start_monday = second_dt
            season_start = TRAIN_CUTOFF_DATE
            if not end_iso:
                end_iso = (datetime.date.fromisoformat(season_start) - datetime.timedelta(days=1)).isoformat()
        elif w_norm in ("season_2026_27", "season", "current_season", "2026-27", "2026_27"):
            season_start = resolve_current_nba_season_start(last_settled_date)
            start_monday = max(second_dt, season_start) if second_dt else season_start
        else:
            days_back_map = {
                "14d": 14,
                "30d": 30,
                "1m": 30,
                "60d": 60,
                "90d": 90,
                "3m": 90,
                "6m": 183,
                "1y": 365,
                "2y": 730,
            }
            days_back = days_back_map.get(w_norm, 30)
            raw_start = (last_dt - datetime.timedelta(days=days_back)).isoformat()
            start_monday = max(second_dt, raw_start) if second_dt else raw_start

        norm_ens_id = resolve_ensemble_id_for_mode(ensemble_id, tf) if ensemble_id else None
        is_ens = bool(norm_ens_id and norm_ens_id in ALL_ENSEMBLE_CHAIN_IDS)
        ens_spec: Optional[Dict[str, Any]] = None
        compiled_members: List[Dict[str, Any]] = []
        empty_slots: List[str] = []
        if is_ens and norm_ens_id:
            ens_spec, compiled_members, empty_slots = self._resolve_ensemble_members(
                norm_ens_id, tf, reference_chains
            )
            resolved_chain: List[Tuple[ColumnSpec, str, float]] = []
        else:
            resolved_chain = self._resolve_chain_steps(chain_steps, is_differential=idx_ds.is_differential)

        # Always compile the 3 reference formulas (`پایه ۱ + کشف ۱ + کشف ۲`) so EVERY game gets exact 3/3 vs 2/3 classification!
        ref3_ens_id = str(DATASET_MODE_SPECS[tf]["default_ensemble_id"])
        ref3_spec, ref3_members, ref3_empty = self._resolve_ensemble_members(ref3_ens_id, tf, reference_chains)

        safe_min = max(1, int(min_samples))

        eval_positions: List[int] = []
        for pos in idx_ds.settled_positions:
            d_val = idx_ds.dates[pos]
            if d_val >= start_monday and (not end_iso or d_val <= end_iso):
                eval_positions.append(pos)
        if include_pending_52 and not end_iso:
            eval_positions.extend(idx_ds.pending_positions)

        weeks_dict: Dict[str, Dict[str, Any]] = {}
        months_dict: Dict[str, Dict[str, Any]] = {}

        settled_wins = 0
        settled_total = 0
        up_wins = 0
        up_losses = 0
        down_wins = 0
        down_losses = 0
        total_pnl = 0.0
        pending_up = 0
        pending_dn = 0
        pending_total = 0

        # Dedicated `3/3` vs `2/3` Consensus Scorecards
        t3_games = 0
        t3_wins = 0
        t3_pending = 0
        t3_pending_up = 0
        t3_pending_dn = 0

        t2_games = 0
        t2_wins = 0
        t2_pending = 0
        t2_pending_up = 0
        t2_pending_dn = 0

        # Actionable Signals vs Smart NO_TRADE / MISMATCH_VETO Scorecards
        act_games = 0
        act_wins = 0
        act_pending = 0
        nt_games = 0
        nt_counterfactual_wins = 0
        nt_avoided_losses = 0
        nt_mismatch_games = 0
        nt_mismatch_avoided_losses = 0
        nt_weak_or_purity_games = 0
        nt_pending = 0
        nt_pending_mismatch = 0

        for pos in eval_positions:
            d_iso = idx_ds.dates[pos]
            gm = idx_ds.game_meta[pos]
            pg_info = idx_ds.pregame_records[pos]
            init_pool = idx_ds.walk_forward_pool_mask(d_iso, include_today=False)

            ref3_ev = self._evaluate_ensemble_at_pos(
                profile_id=profile_id,
                pq_mtime=pq_mtime,
                idx_ds=idx_ds,
                target_pos=pos,
                initial_pool_mask=init_pool,
                ens_spec=ref3_spec,
                compiled_members=ref3_members,
                empty_slots=ref3_empty,
                use_cache=True,
                build_details=False,
            )

            if is_ens and ens_spec is not None:
                if ens_spec["id"] == ref3_spec["id"]:
                    ev = ref3_ev
                else:
                    ev = self._evaluate_ensemble_at_pos(
                        profile_id=profile_id,
                        pq_mtime=pq_mtime,
                        idx_ds=idx_ds,
                        target_pos=pos,
                        initial_pool_mask=init_pool,
                        ens_spec=ens_spec,
                        compiled_members=compiled_members,
                        empty_slots=empty_slots,
                        use_cache=True,
                        build_details=False,
                    )
                agree_cnt = ev["agree_count"]
                tot_mem = ev["total_members"]
                is_unanimous = ev["is_unanimous"]
            else:
                ev = self._evaluate_day_narrowing(
                    idx_ds=idx_ds,
                    target_pos=pos,
                    initial_pool_mask=init_pool,
                    resolved_chain=resolved_chain,
                    safe_min=safe_min,
                    max_cap=max_cap,
                    order_mode=order_mode,
                    record_trace=False,
                )
                agree_cnt = ref3_ev["agree_count"]
                tot_mem = ref3_ev["total_members"]
                is_unanimous = bool(ref3_ev["is_unanimous"] and ev["predicted_dir"] == ref3_ev["predicted_dir"])

            consensus_tier = "3/3" if is_unanimous else "2/3"
            vote_label = f"{agree_cnt}/{tot_mem}"

            up_c = ev["up_count"]
            dn_c = ev["down_count"]
            final_n = ev["final_count"]
            pred_dir = ev["predicted_dir"]
            aligned_c = up_c if pred_dir == "UP" else dn_c
            conf_pct = round(aligned_c / final_n * 100.0, 1) if final_n > 0 else 50.0
            gate = evaluate_signal_gates(
                predicted_dir=pred_dir,
                is_3of3=(consensus_tier == "3/3"),
                confidence_pct=conf_pct,
                pregame_info=pg_info,
                gates_cfg=norm_gates_cfg,
            )

            act_dir = idx_ds.actual_dirs[pos]
            away_sc = idx_ds.num_by_col[89][pos]
            home_sc = idx_ds.num_by_col[90][pos]
            pchg = float(idx_ds.num_by_col[91][pos] or 0.0)
            tot_pts = idx_ds.num_by_col[92][pos]
            day_pnl = 0.0

            if act_dir in ("UP", "DOWN"):
                is_win = pred_dir == act_dir
                outcome = "WIN" if is_win else "LOSS"
                settled_total += 1
                if is_win:
                    settled_wins += 1
                    if pred_dir == "UP":
                        up_wins += 1
                    else:
                        down_wins += 1
                else:
                    if pred_dir == "UP":
                        up_losses += 1
                    else:
                        down_losses += 1

                if gate["is_actionable"]:
                    act_games += 1
                    if is_win:
                        act_wins += 1
                else:
                    nt_games += 1
                    if is_win:
                        nt_counterfactual_wins += 1
                    else:
                        nt_avoided_losses += 1
                    if gate["is_mismatch_veto"]:
                        nt_mismatch_games += 1
                        if not is_win:
                            nt_mismatch_avoided_losses += 1
                    else:
                        nt_weak_or_purity_games += 1

                if consensus_tier == "3/3":
                    t3_games += 1
                    if is_win:
                        t3_wins += 1
                else:
                    t2_games += 1
                    if is_win:
                        t2_wins += 1

                day_pnl = pchg if pred_dir == "UP" else -pchg
                total_pnl += day_pnl

                ym = d_iso[:7]
                if ym not in months_dict:
                    months_dict[ym] = {
                        "month": ym,
                        "days": 0,
                        "wins": 0,
                        "losses": 0,
                        "pnl_usd": 0.0,
                        "games_3of3": 0,
                        "wins_3of3": 0,
                        "games_2of3": 0,
                        "wins_2of3": 0,
                        "actionable_games": 0,
                        "actionable_wins": 0,
                        "no_trade_games": 0,
                    }
                months_dict[ym]["days"] += 1
                months_dict[ym]["wins"] += 1 if is_win else 0
                months_dict[ym]["losses"] += 0 if is_win else 1
                months_dict[ym]["pnl_usd"] = round(months_dict[ym]["pnl_usd"] + day_pnl, 1)
                if gate["is_actionable"]:
                    months_dict[ym]["actionable_games"] += 1
                    months_dict[ym]["actionable_wins"] += 1 if is_win else 0
                else:
                    months_dict[ym]["no_trade_games"] += 1
                if consensus_tier == "3/3":
                    months_dict[ym]["games_3of3"] += 1
                    months_dict[ym]["wins_3of3"] += 1 if is_win else 0
                else:
                    months_dict[ym]["games_2of3"] += 1
                    months_dict[ym]["wins_2of3"] += 1 if is_win else 0
            else:
                outcome = "PENDING"
                pending_total += 1
                if gate["is_actionable"]:
                    act_pending += 1
                else:
                    nt_pending += 1
                    if gate["is_mismatch_veto"]:
                        nt_pending_mismatch += 1
                if pred_dir == "UP":
                    pending_up += 1
                else:
                    pending_dn += 1
                if consensus_tier == "3/3":
                    t3_pending += 1
                    if pred_dir == "UP":
                        t3_pending_up += 1
                    else:
                        t3_pending_dn += 1
                else:
                    t2_pending += 1
                    if pred_dir == "UP":
                        t2_pending_up += 1
                    else:
                        t2_pending_dn += 1

            mon_iso, sun_iso = _iso_week_monday(d_iso)
            day_persian_lbl = PERSIAN_WEEKDAY_LABELS.get(idx_ds.str_by_col[1][pos], idx_ds.str_by_col[1][pos])

            if mon_iso not in weeks_dict:
                weeks_dict[mon_iso] = {
                    "week_monday": mon_iso,
                    "week_friday": sun_iso,
                    "total_days": 0,
                    "settled_days": 0,
                    "pending_days": 0,
                    "dropped_days": 0,
                    "wins": 0,
                    "losses": 0,
                    "games_3of3": 0,
                    "wins_3of3": 0,
                    "games_2of3": 0,
                    "wins_2of3": 0,
                    "actionable_days": 0,
                    "actionable_wins": 0,
                    "no_trade_days": 0,
                    "mismatch_veto_days": 0,
                    "win_rate_pct": None,
                    "win_rate_3of3_pct": None,
                    "win_rate_2of3_pct": None,
                    "actionable_win_rate_pct": None,
                    "pnl_usd": 0.0,
                    "days": [],
                }
            wk = weeks_dict[mon_iso]
            wk["total_days"] += 1
            if outcome in ("WIN", "LOSS"):
                wk["settled_days"] += 1
                if outcome == "WIN":
                    wk["wins"] += 1
                else:
                    wk["losses"] += 1
                if gate["is_actionable"]:
                    wk["actionable_days"] += 1
                    if outcome == "WIN":
                        wk["actionable_wins"] += 1
                else:
                    wk["no_trade_days"] += 1
                    if gate["is_mismatch_veto"]:
                        wk["mismatch_veto_days"] += 1
                if consensus_tier == "3/3":
                    wk["games_3of3"] += 1
                    if outcome == "WIN":
                        wk["wins_3of3"] += 1
                else:
                    wk["games_2of3"] += 1
                    if outcome == "WIN":
                        wk["wins_2of3"] += 1
                wk["pnl_usd"] = round(wk["pnl_usd"] + day_pnl, 1)
            else:
                wk["pending_days"] += 1

            wk["days"].append(
                {
                    "timeframe": tf,
                    "gematria_mode": tf,
                    "game_id": gm["game_id"],
                    "matchup": gm["matchup"],
                    "away_tricode": gm["away_tricode"],
                    "home_tricode": gm["home_tricode"],
                    "away_full_name": gm["away_full_name"],
                    "home_full_name": gm["home_full_name"],
                    "arena_name": gm["arena_name"],
                    "arena_city": gm["arena_city"],
                    "arena_tz": gm["arena_tz"],
                    "start_time_et": gm["start_time_et"],
                    "start_time_local": gm["start_time_local"],
                    "deg1": gm["deg1"],
                    "deg2": gm["deg2"],
                    "deg3": gm["deg3"],
                    "asc_deg": gm["asc_deg"],
                    "mc_deg": gm["mc_deg"],
                    "date": d_iso,
                    "date_raw": idx_ds.str_by_col[2][pos] or d_iso,
                    "week_start_date": mon_iso,
                    "week_end_date": sun_iso,
                    "day": idx_ds.str_by_col[1][pos],
                    "day_persian": day_persian_lbl,
                    "weekday": idx_ds.str_by_col[22][pos],
                    "away_score": int(round(away_sc)) if away_sc is not None else None,
                    "home_score": int(round(home_sc)) if home_sc is not None else None,
                    "open_price": int(round(away_sc)) if away_sc is not None else None,
                    "close_price": int(round(home_sc)) if home_sc is not None else None,
                    "price_change": int(round(pchg)) if act_dir in ("UP", "DOWN") else None,
                    "total_points": int(round(tot_pts)) if tot_pts is not None else None,
                    "actual_dir": act_dir,
                    "predicted_dir": pred_dir,
                    "predicted_team_tricode": gm["home_tricode"] if pred_dir == "UP" else gm["away_tricode"],
                    "predicted_team_full_name": gm["home_full_name"] if pred_dir == "UP" else gm["away_full_name"],
                    "consensus_tier": consensus_tier,
                    "is_unanimous_3of3": consensus_tier == "3/3",
                    "agree_count": agree_cnt,
                    "total_members": tot_mem,
                    "vote_label": vote_label,
                    "tie_broken_by": ev["tie_broken_by"],
                    "outcome": outcome,
                    "pnl_usd": round(day_pnl, 1) if act_dir in ("UP", "DOWN") else None,
                    "final_count": final_n,
                    "up_count": up_c,
                    "down_count": dn_c,
                    "confidence_pct": conf_pct,
                    "applied_steps": ev["applied_steps"],
                    "skipped_steps": ev["skipped_steps"],
                    "applied_preview": " ➔ ".join(ev["applied_summary"][:5]),
                    "geo_fig": idx_ds.str_by_col[19][pos],
                    "bcd_phase": idx_ds.str_by_col[50][pos],
                    "signal_gate": gate,
                    "pregame": pg_info,
                }
            )

        weeks_list = sorted(weeks_dict.values(), key=lambda w: w["week_monday"], reverse=True)
        settled_weeks_80_plus = 0
        settled_weeks_90_plus = 0
        settled_weeks_count = 0
        for idx_w, wk in enumerate(reversed(weeks_list), start=1):
            wk["week_number"] = idx_w
            if wk["settled_days"] > 0:
                wr = round(wk["wins"] / wk["settled_days"] * 100.0, 1)
                wk["win_rate_pct"] = wr
                wk["win_rate_3of3_pct"] = (
                    round(wk["wins_3of3"] / wk["games_3of3"] * 100.0, 1) if wk["games_3of3"] > 0 else None
                )
                wk["win_rate_2of3_pct"] = (
                    round(wk["wins_2of3"] / wk["games_2of3"] * 100.0, 1) if wk["games_2of3"] > 0 else None
                )
                wk["actionable_win_rate_pct"] = (
                    round(wk["actionable_wins"] / wk["actionable_days"] * 100.0, 1)
                    if wk["actionable_days"] > 0
                    else None
                )
                settled_weeks_count += 1
                if wr >= 80.0:
                    settled_weeks_80_plus += 1
                if wr >= 90.0:
                    settled_weeks_90_plus += 1

        monthly_list = []
        for ym_key in sorted(months_dict.keys(), reverse=True):
            m_item = months_dict[ym_key]
            m_item["win_rate_pct"] = round(m_item["wins"] / m_item["days"] * 100.0, 2) if m_item["days"] > 0 else 0.0
            m_item["net_wins"] = m_item["wins"] - m_item["losses"]
            m_item["win_rate_3of3_pct"] = (
                round(m_item["wins_3of3"] / m_item["games_3of3"] * 100.0, 1) if m_item["games_3of3"] > 0 else 0.0
            )
            m_item["win_rate_2of3_pct"] = (
                round(m_item["wins_2of3"] / m_item["games_2of3"] * 100.0, 1) if m_item["games_2of3"] > 0 else 0.0
            )
            m_item["actionable_win_rate_pct"] = (
                round(m_item["actionable_wins"] / m_item["actionable_games"] * 100.0, 2)
                if m_item["actionable_games"] > 0
                else 0.0
            )
            monthly_list.append(m_item)

        settled_losses = settled_total - settled_wins
        t3_losses = t3_games - t3_wins
        t2_losses = t2_games - t2_wins
        act_losses = act_games - act_wins

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "gematria_mode": tf,
            "window": window,
            "order_mode": order_mode,
            "min_samples": safe_min,
            "coverage_pct": 100.0,
            "dropped_days": 0,
            "start_date": start_monday,
            "last_settled_date": last_settled_date,
            "gates_config": norm_gates_cfg,
            "summary": {
                "timeframe": tf,
                "gematria_mode": tf,
                "settled_days": settled_total,
                "settled_games": settled_total,
                "settled_wins": settled_wins,
                "settled_losses": settled_losses,
                "net_wins": settled_wins - settled_losses,
                "dropped_days": 0,
                "coverage_pct": 100.0,
                "overall_win_rate_pct": round(settled_wins / settled_total * 100.0, 2) if settled_total > 0 else 0.0,
                "actionable_signals": {
                    "games": act_games,
                    "wins": act_wins,
                    "losses": act_losses,
                    "win_rate_pct": round(act_wins / act_games * 100.0, 2) if act_games > 0 else 0.0,
                    "coverage_pct": round(act_games / settled_total * 100.0, 1) if settled_total > 0 else 0.0,
                    "pending_games": act_pending,
                },
                "no_trade_signals": {
                    "games": nt_games,
                    "would_have_won": nt_counterfactual_wins,
                    "avoided_losses": nt_avoided_losses,
                    "counterfactual_win_rate_pct": round(nt_counterfactual_wins / nt_games * 100.0, 2) if nt_games > 0 else 0.0,
                    "share_pct": round(nt_games / settled_total * 100.0, 1) if settled_total > 0 else 0.0,
                    "mismatch_veto_games": nt_mismatch_games,
                    "mismatch_avoided_losses": nt_mismatch_avoided_losses,
                    "weak_or_low_purity_games": nt_weak_or_purity_games,
                    "pending_games": nt_pending,
                    "pending_mismatch_veto": nt_pending_mismatch,
                },
                "tier_3of3": {
                    "games": t3_games,
                    "wins": t3_wins,
                    "losses": t3_losses,
                    "win_rate_pct": round(t3_wins / t3_games * 100.0, 2) if t3_games > 0 else 0.0,
                    "share_pct": round(t3_games / settled_total * 100.0, 1) if settled_total > 0 else 0.0,
                    "pending_games": t3_pending,
                    "pending_up": t3_pending_up,
                    "pending_down": t3_pending_dn,
                },
                "tier_2of3": {
                    "games": t2_games,
                    "wins": t2_wins,
                    "losses": t2_losses,
                    "win_rate_pct": round(t2_wins / t2_games * 100.0, 2) if t2_games > 0 else 0.0,
                    "share_pct": round(t2_games / settled_total * 100.0, 1) if settled_total > 0 else 0.0,
                    "pending_games": t2_pending,
                    "pending_up": t2_pending_up,
                    "pending_down": t2_pending_dn,
                },
                "up_signals": {
                    "wins": up_wins,
                    "losses": up_losses,
                    "total": up_wins + up_losses,
                    "win_rate_pct": round(up_wins / (up_wins + up_losses) * 100.0, 1) if (up_wins + up_losses) > 0 else 0.0,
                },
                "down_signals": {
                    "wins": down_wins,
                    "losses": down_losses,
                    "total": down_wins + down_losses,
                    "win_rate_pct": round(down_wins / (down_wins + down_losses) * 100.0, 1) if (down_wins + down_losses) > 0 else 0.0,
                },
                "total_pnl_usd": round(total_pnl, 1),
                "settled_weeks_count": settled_weeks_count,
                "weeks_80_plus": settled_weeks_80_plus,
                "weeks_90_plus": settled_weeks_90_plus,
                "pending_days": pending_total,
                "pending_games": pending_total,
                "pending_up": pending_up,
                "pending_down": pending_dn,
            },
            "monthly_breakdown": monthly_list,
            "weeks": weeks_list,
        }

    # ---- 4. Walk-Forward 94-Column + Net_BCD_Total Priority Optimizer (`optimize_priority_columns`) ----
    def optimize_priority_columns(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: Optional[duckdb.DuckDBPyConnection],
        tbl: str,
        min_samples: int = 5,
        max_steps: int = 6,
        require_day_first: bool = False,
        target_window: str = "train_2022_26",
        timeframe: str = DEFAULT_DATASET_MODE,
        enforce_matchup_early: bool = True,
    ) -> Dict[str, Any]:
        """
        Leak-Free Multi-Game Beam-Search Walk-Forward (`Game_Date_ET < Target_Game_Date_ET`) Priority Optimizer
        across all 5 NBA DatasetModes (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`, `FULL_NAME`, `TRICODE`).

        Strict Zero-Leakage & Differential Guarantees:
          - In differential modes (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`), `Spread_C_vs_B` and `Spread_Regime`
            are strictly excluded, `Net_BCD_Total = Channel_B + Channel_C + Channel_D` is included as a first-class
            feature, all signed differential features use symmetric `sign_range` locked on Train `< 2026-10-01`,
            and `enforce_matchup_early=True` requires at least 2 team/player differential columns in `steps[:3]`.
          - `target_window="train_2022_26"`: computes quantiles, bounds, beam search, and candidate ranking
            100% exclusively on Train (`Game_Date_ET < "2026-10-01"`) so `2026-27`, `30d`, and `14d` are pure
            Blind Out-of-Sample (`Selection Bias = 0`) windows.
        """
        t0 = time.perf_counter()
        tf = _clean_mode(timeframe)
        pq_mtime = parquet_path.stat().st_mtime_ns
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.num_settled < 10:
            raise ValueError("تعداد بازی‌های تسویه‌شده برای بهینه‌سازی Walk-Forward کافی نیست (حداقل ۱۰ بازی لازم است).")

        safe_min = max(1, int(min_samples))
        safe_depth = max(2, min(8, int(max_steps)))
        tw_norm = str(target_window or "train_2022_26").strip().lower()
        is_oos_train = tw_norm in ("train_2022_26", "train_oos", "oos_train", "train_4seasons")

        cache_key = (
            profile_id,
            tf,
            pq_mtime,
            safe_min,
            safe_depth,
            bool(require_day_first),
            bool(enforce_matchup_early),
            tw_norm,
        )
        with self._lock:
            cached_opt = self._optimizer_cache.get(cache_key)
        if cached_opt is not None:
            out_cached = copy.deepcopy(cached_opt)
            out_cached["query_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            out_cached["cached"] = True
            return out_cached

        if is_oos_train:
            win_keys = ("30d", "train_2022_26", "season_2026_27", "all")
            win_labels = (
                "۳۰ روز اخیر (OOS)",
                "آموزش ۴ فصل ۲۲-۲۶ (Train)",
                "تست کور ۲۰۲۶-۲۷ (OOS)",
                "برد کل ۵ فصل",
            )
        else:
            win_keys = ("30d", "90d", "season_2026_27", "all")
            win_labels = (
                "برد ۳۰ روز اخیر",
                "برد ۹۰ روز اخیر",
                "برد فصل ۲۰۲۶-۲۷",
                "برد کل ۵ فصل",
            )

        last_dt = datetime.date.fromisoformat(idx_ds.settled_dates[-1])
        d_30 = (last_dt - datetime.timedelta(days=30)).isoformat()
        d_90 = (last_dt - datetime.timedelta(days=90)).isoformat()
        d_season = (
            TRAIN_CUTOFF_DATE
            if is_oos_train
            else resolve_current_nba_season_start(idx_ds.settled_dates[-1])
        )

        # Start strictly after the first settled date so every evaluated game has prior settled games (< Game_Date_ET)
        first_valid_sb = 0
        while first_valid_sb < idx_ds.num_settled and idx_ds.settled_dates[first_valid_sb] == idx_ds.settled_dates[0]:
            first_valid_sb += 1
        if first_valid_sb >= idx_ds.num_settled:
            first_valid_sb = 1

        start_w1 = max(first_valid_sb, bisect.bisect_left(idx_ds.settled_dates, d_30))
        start_w2 = max(first_valid_sb, bisect.bisect_left(idx_ds.settled_dates, d_90))
        start_w3 = max(first_valid_sb, bisect.bisect_left(idx_ds.settled_dates, d_season))
        start_w4 = first_valid_sb

        eval_s_bits = list(range(start_w4, idx_ds.num_settled))
        n_eval = len(eval_s_bits)
        off_w1 = bisect.bisect_left(eval_s_bits, start_w1)
        off_w2 = bisect.bisect_left(eval_s_bits, start_w2)
        off_w3 = bisect.bisect_left(eval_s_bits, start_w3)

        # Chronological Train/OOS boundary (`< 2026-10-01` on multi-season datasets, or 75%/25% fallback on 1-season test fixtures)
        if is_oos_train:
            if off_w3 >= 6 and off_w3 <= n_eval:
                train_end_off = off_w3
            else:
                train_end_off = max(4, min(n_eval - 1, int(n_eval * 0.75)))
        else:
            train_end_off = n_eval

        train_bound_sb = eval_s_bits[train_end_off - 1] + 1 if train_end_off > 0 else idx_ds.num_settled
        n_search = train_end_off if is_oos_train else n_eval
        half_train_off = max(1, n_search // 2)

        grp_map: Dict[str, List[int]] = {}
        for k_idx in range(off_w1, n_eval):
            sb = eval_s_bits[k_idx]
            g_key = _iso_week_monday(idx_ds.settled_dates[sb])[0]
            grp_map.setdefault(g_key, []).append(k_idx)
        group_offsets_w1 = [v for v in grp_map.values() if v]
        total_groups_w1 = max(1, len(group_offsets_w1))

        candidates: List[Tuple[str, str, float, str, str, List[int]]] = []
        search_specs = [*COLUMNS_94, *DERIVED_COLUMNS] if idx_ds.is_differential else list(COLUMNS_94)
        col_spec_by_key: Dict[str, ColumnSpec] = {c.col_key: c for c in (*COLUMNS_94, *DERIVED_COLUMNS)}

        for c in search_specs:
            if (
                c.index in NON_PREDICTIVE_INDICES
                or c.kind == "blank"
                or c.col_key in EXCLUDED_DISCOVERY_COLUMNS
            ):
                continue
            if idx_ds.is_differential and c.col_key in DIFFERENTIAL_EXCLUDED_COL_KEYS:
                # Strictly exclude Spread_C_vs_B and Spread_Regime in differential modes
                continue
            fam_key, _ = get_column_family_info(c)
            if c.kind == "categorical" or not c.has_numeric:
                by_v = idx_ds.cat_masks.get(c.index, {})
                c_strs = idx_ds.str_by_col[c.index]
                t_masks = [by_v.get(c_strs[idx_ds.settled_positions[sb]], 0) for sb in eval_s_bits[:n_search]]
                candidates.append((c.col_key, "exact", 0.0, f"{c.name} (دقیق)", fam_key, t_masks))
            elif idx_ds.is_differential and c.col_key in DIFFERENTIAL_SIGNED_COL_KEYS:
                # Symmetric Sign-Preserving (`sign_range`) candidates locked strictly on Train `< 2026-10-01`
                b5_rows = idx_ds.row_sign_bins.get(c.index)
                b5_masks = idx_ds.sign_bin_masks.get(c.index, {})
                if b5_rows:
                    t_masks_5 = [b5_masks.get(b5_rows[idx_ds.settled_positions[sb]], 0) for sb in eval_s_bits[:n_search]]
                    candidates.append((c.col_key, "sign_range", 0.0, f"{c.name} (sign_range q50)", fam_key, t_masks_5))

                b7_rows = idx_ds.row_sign_bins_q33.get(c.index)
                b7_masks = idx_ds.sign_bin_masks_q33.get(c.index, {})
                if b7_rows:
                    t_masks_7 = [b7_masks.get(b7_rows[idx_ds.settled_positions[sb]], 0) for sb in eval_s_bits[:n_search]]
                    candidates.append((c.col_key, "sign_range", 0.33, f"{c.name} (sign_range q33/67)", fam_key, t_masks_7))

                q_info = idx_ds.sign_quantiles.get(c.index)
                c_nums = idx_ds.num_by_col[c.index]
                if q_info and float(q_info.get("q50") or 0.0) > 1e-6 and c.index in idx_ds.col_bounds:
                    tol_s = round(float(q_info["q50"]) * 0.65, 4)
                    if tol_s > 0:
                        ex_min, ex_max = idx_ds.col_bounds[c.index]
                        t_masks_sr: List[int] = []
                        val_mask_cache_sr: Dict[float, int] = {}
                        zero_m = b5_masks.get("ZERO", 0)
                        for sb in eval_s_bits[:n_search]:
                            nv = c_nums[idx_ds.settled_positions[sb]]
                            if nv is None:
                                t_masks_sr.append(0)
                            elif abs(nv) <= 1e-9:
                                t_masks_sr.append(zero_m)
                            else:
                                cached_m = val_mask_cache_sr.get(nv)
                                if cached_m is None:
                                    if nv < 0.0:
                                        lo = round(max(ex_min, nv - tol_s), 4)
                                        hi = min(-1e-7, round(nv + tol_s, 4))
                                        if lo > hi:
                                            lo = hi
                                    else:
                                        lo = max(1e-7, round(nv - tol_s, 4))
                                        hi = round(min(ex_max, nv + tol_s), 4)
                                        if lo > hi:
                                            hi = lo
                                    cached_m = idx_ds.range_bitmask(c.index, lo, hi)
                                    val_mask_cache_sr[nv] = cached_m
                                t_masks_sr.append(cached_m)
                        candidates.append((c.col_key, "sign_range", tol_s, f"{c.name} (sign ±{tol_s:g})", fam_key, t_masks_sr))
            else:
                c_nums = idx_ds.num_by_col[c.index]
                if is_oos_train:
                    tr_vals = [
                        c_nums[idx_ds.settled_positions[sb]]
                        for sb in range(train_bound_sb)
                        if c_nums[idx_ds.settled_positions[sb]] is not None
                    ]
                    if not tr_vals:
                        continue
                    mn, mx = min(tr_vals), max(tr_vals)
                else:
                    bounds = idx_ds.col_bounds.get(c.index)
                    if not bounds:
                        continue
                    mn, mx = bounds
                span = mx - mn if mx > mn else 1.0
                if c.kind == "discrete_numeric" and span <= 30:
                    by_v = idx_ds.cat_masks.get(c.index, {})
                    c_strs = idx_ds.str_by_col[c.index]
                    t_masks_exact = [by_v.get(c_strs[idx_ds.settled_positions[sb]], 0) for sb in eval_s_bits[:n_search]]
                    candidates.append((c.col_key, "exact", 0.0, f"{c.name} (دقیق)", fam_key, t_masks_exact))
                    tols = ([1.0] if span > 5 else []) if is_oos_train else [1.0, 2.0]
                else:
                    fracs = (0.025, 0.05) if is_oos_train else (0.05, 0.10)
                    tols = [round(span * f, 4) for f in fracs if round(span * f, 4) > 0]
                for tol in tols:
                    t_masks_r: List[int] = []
                    val_mask_cache: Dict[float, int] = {}
                    for sb in eval_s_bits[:n_search]:
                        nv = c_nums[idx_ds.settled_positions[sb]]
                        if nv is None:
                            t_masks_r.append(0)
                        else:
                            cached_m = val_mask_cache.get(nv)
                            if cached_m is None:
                                lo = round(nv - tol, 4)
                                hi = round(nv + tol, 4)
                                cached_m = idx_ds.range_bitmask(c.index, lo, hi)
                                val_mask_cache[nv] = cached_m
                            t_masks_r.append(cached_m)
                    tol_lbl = "دقیق" if tol == 0 else f"±{tol:g}"
                    candidates.append((c.col_key, "range", tol, f"{c.name} ({tol_lbl})", fam_key, t_masks_r))

        actual_is_up_eval = [((idx_ds.up_mask >> sb) & 1) for sb in eval_s_bits]
        pchg_eval = [idx_ds.settled_price_changes[sb] for sb in eval_s_bits]
        up_mask_global = idx_ds.up_mask
        train_tot_up = max(1, sum(actual_is_up_eval[:n_search]))
        train_tot_dn = max(1, n_search - sum(actual_is_up_eval[:n_search]))

        def _lead_col_and_family(ch_idxs: Sequence[int]) -> Tuple[str, str]:
            if not ch_idxs:
                return "", ""
            first_ci = ch_idxs[0]
            if candidates[first_ci][0] == "DAY" and len(ch_idxs) >= 2:
                first_ci = ch_idxs[1]
            return candidates[first_ci][0], candidates[first_ci][4]

        def _diversity_bucket(ch_idxs: Sequence[int]) -> str:
            early_cols = [candidates[i][0] for i in ch_idxs[:3]]
            if idx_ds.is_differential:
                d_cols = [c for c in early_cols if c in DIFFERENTIAL_TEAM_PLAYER_COLS]
                lead_ck, fk = _lead_col_and_family(ch_idxs)
                return f"{d_cols[0] if d_cols else lead_ck}|{fk}"
            m_c = next((c for c in early_cols if c in TEAM_MATCHUP_REQUIRED_COLS), "")
            a_c = next((c for c in early_cols if c in ARENA_POLARITY_REQUIRED_COLS), "")
            _, fk = _lead_col_and_family(ch_idxs)
            if m_c or a_c:
                return f"{m_c}|{a_c}|{fk}"
            return fk

        def _extend_and_score(
            prev_pools: List[int],
            prev_skipped: List[Tuple[int, ...]],
            ci: int,
            prev_preds: Optional[List[int]] = None,
            prev_confs: Optional[List[float]] = None,
        ) -> Tuple[float, float, float, float, float, float, float, List[int], List[Tuple[int, ...]], List[int], List[float]]:
            c_tmasks = candidates[ci][5]
            new_pools: List[int] = [0] * n_search
            new_skipped: List[Tuple[int, ...]] = prev_skipped.copy()
            new_preds: List[int] = [0] * n_search
            new_confs: List[float] = [50.0] * n_search

            up_m = up_mask_global
            smin = safe_min
            act_arr = actual_is_up_eval
            pchg_arr = pchg_eval
            has_parent = prev_preds is not None and prev_confs is not None

            if is_oos_train:
                w_tr = w_h1 = w_h2 = tp_u = tn_d = pred_dn = 0
                pnl_tr = 0.0
                conf_sum_tr = 0.0

                for k_i in range(n_search):
                    p_cur = prev_pools[k_i]
                    sk_cur = prev_skipped[k_i]
                    tm = c_tmasks[k_i]
                    unchanged = False
                    if tm:
                        nxt = p_cur & tm
                        if nxt == p_cur and has_parent:
                            unchanged = True
                        elif nxt.bit_count() >= smin:
                            p_cur = nxt
                        else:
                            sk_cur = sk_cur + (tm,)
                            new_skipped[k_i] = sk_cur
                    elif has_parent:
                        unchanged = True
                    new_pools[k_i] = p_cur

                    if unchanged and prev_preds is not None and prev_confs is not None:
                        pred = prev_preds[k_i]
                        conf_k = prev_confs[k_i]
                    else:
                        tot_c = p_cur.bit_count()
                        up_c = (p_cur & up_m).bit_count()
                        dn_c = tot_c - up_c
                        if up_c > dn_c:
                            pred = 1
                        elif dn_c > up_c:
                            pred = 0
                        else:
                            pred = -1
                            for sm in sk_cur:
                                sub_m = p_cur & sm
                                sn = sub_m.bit_count()
                                if sn >= 1:
                                    su = (sub_m & up_m).bit_count()
                                    sd = sn - su
                                    if su != sd:
                                        pred = 1 if su > sd else 0
                                        break
                            if pred == -1:
                                msb = p_cur.bit_length() - 1
                                pred = ((up_m >> msb) & 1) if msb >= 0 else 1
                        conf_k = (max(up_c, dn_c) / tot_c * 100.0) if tot_c > 0 else 50.0

                    new_preds[k_i] = pred
                    new_confs[k_i] = conf_k
                    if pred == 0:
                        pred_dn += 1
                    act_v = act_arr[k_i]
                    if pred == act_v:
                        w_tr += 1
                        if k_i < half_train_off:
                            w_h1 += 1
                        else:
                            w_h2 += 1
                        if act_v == 1:
                            tp_u += 1
                        else:
                            tn_d += 1
                    chg = pchg_arr[k_i]
                    pnl_tr += chg if pred == 1 else -chg
                    conf_sum_tr += conf_k

                wr_tr = w_tr / max(1, n_search) * 100.0
                wr_h1 = w_h1 / max(1, half_train_off) * 100.0
                wr_h2 = w_h2 / max(1, n_search - half_train_off) * 100.0
                bal_acc = 0.5 * (tp_u / train_tot_up + tn_d / train_tot_dn) * 100.0
                avg_conf = conf_sum_tr / max(1, n_search)
                dn_share = pred_dn / max(1, n_search) * 100.0
                degen_pen = max(0.0, 20.0 - min(dn_share, 100.0 - dn_share)) * 0.25
                conf_bonus = (avg_conf - 50.0) * 0.06
                blend = wr_tr * 0.45 + bal_acc * 0.40 + min(wr_h1, wr_h2) * 0.15 + conf_bonus - degen_pen
                return blend, wr_h2, wr_tr, bal_acc, wr_tr, pnl_tr, avg_conf, new_pools, new_skipped, new_preds, new_confs

            w1 = w2 = w3 = w4 = 0
            pnl_w4 = 0.0
            conf_sum_w4 = 0.0
            hits_eval = [0] * n_search
            ow1 = off_w1
            ow2 = off_w2
            ow3 = off_w3

            for k_i in range(n_search):
                p_cur = prev_pools[k_i]
                sk_cur = prev_skipped[k_i]
                tm = c_tmasks[k_i]
                unchanged = False
                if tm:
                    nxt = p_cur & tm
                    if nxt == p_cur and has_parent:
                        unchanged = True
                    elif nxt.bit_count() >= smin:
                        p_cur = nxt
                    else:
                        sk_cur = sk_cur + (tm,)
                        new_skipped[k_i] = sk_cur
                elif has_parent:
                    unchanged = True
                new_pools[k_i] = p_cur

                if unchanged and prev_preds is not None and prev_confs is not None:
                    pred = prev_preds[k_i]
                    conf_k = prev_confs[k_i]
                else:
                    tot_c = p_cur.bit_count()
                    up_c = (p_cur & up_m).bit_count()
                    dn_c = tot_c - up_c
                    if up_c > dn_c:
                        pred = 1
                    elif dn_c > up_c:
                        pred = 0
                    else:
                        pred = -1
                        for sm in sk_cur:
                            sub_m = p_cur & sm
                            sn = sub_m.bit_count()
                            if sn >= 1:
                                su = (sub_m & up_m).bit_count()
                                sd = sn - su
                                if su != sd:
                                    pred = 1 if su > sd else 0
                                    break
                        if pred == -1:
                            msb = p_cur.bit_length() - 1
                            pred = ((up_m >> msb) & 1) if msb >= 0 else 1
                    conf_k = (max(up_c, dn_c) / tot_c * 100.0) if tot_c > 0 else 50.0

                new_preds[k_i] = pred
                new_confs[k_i] = conf_k

                ok = 1 if pred == act_arr[k_i] else 0
                hits_eval[k_i] = ok
                w4 += ok
                chg = pchg_arr[k_i]
                pnl_w4 += chg if pred == 1 else -chg
                conf_sum_w4 += conf_k
                if k_i >= ow3:
                    w3 += ok
                    if k_i >= ow2:
                        w2 += ok
                        if k_i >= ow1:
                            w1 += ok

            n1 = max(1, n_search - ow1)
            n2 = max(1, n_search - ow2)
            n3 = max(1, n_search - ow3)
            n4 = max(1, n_search)

            a1 = w1 / n1 * 100.0
            a2 = w2 / n2 * 100.0
            a3 = w3 / n3 * 100.0
            a4 = w4 / n4 * 100.0
            avg_conf = conf_sum_w4 / n4

            w80 = 0
            for g_offs in group_offsets_w1:
                if (sum(hits_eval[o] for o in g_offs) / len(g_offs) * 100.0) >= 80.0:
                    w80 += 1
            wk_bonus = (w80 / total_groups_w1) * 4.0
            conf_bonus = (avg_conf - 50.0) * 0.04

            if tw_norm in ("14d", "30d", "1m"):
                blend = a1 * 0.55 + a2 * 0.20 + a4 * 0.25 + wk_bonus
            elif tw_norm in ("90d", "3m"):
                blend = a2 * 0.55 + a3 * 0.20 + a4 * 0.25 + conf_bonus
            elif tw_norm in ("season_2026_27", "current_season"):
                blend = a3 * 0.55 + a4 * 0.30 + a2 * 0.15 + conf_bonus
            elif tw_norm in ("all", "5seasons", "season", "1y"):
                blend = a4 * 0.65 + a3 * 0.20 + a2 * 0.15 + conf_bonus
            else:
                blend = a1 * 0.20 + a2 * 0.20 + a3 * 0.25 + a4 * 0.35 + wk_bonus + conf_bonus

            return blend, a1, a2, a3, a4, pnl_w4, avg_conf, new_pools, new_skipped, new_preds, new_confs

        # STRICT ZERO-LEAKAGE INITIAL POOLS: strictly `< Game_Date_ET` (never `(1 << sb) - 1` which leaks same-night games!)
        init_pools_all = [
            idx_ds.walk_forward_pool_mask(idx_ds.settled_dates[sb], include_today=False)
            for sb in eval_s_bits
        ]
        init_pools = init_pools_all[:n_search]
        init_skipped: List[Tuple[int, ...]] = [() for _ in range(n_search)]
        init_preds: Optional[List[int]] = None
        init_confs: Optional[List[float]] = None
        initial_chain: List[int] = []
        if require_day_first and not (idx_ds.is_differential and enforce_matchup_early):
            day_ci = next((i for i, c in enumerate(candidates) if c[0] == "DAY"), None)
            if day_ci is not None:
                initial_chain = [day_ci]
                _, _, _, _, _, _, _, init_pools, init_skipped, init_preds, init_confs = _extend_and_score(
                    init_pools, init_skipped, day_ci
                )

        req_top_k = min(3, safe_depth)
        allow_one_missing_when_short = 1 if (require_day_first and req_top_k < 3) else 0
        min_harvest_depth = req_top_k if enforce_matchup_early else 2
        req_diff_early_count = (
            req_top_k
            if (idx_ds.is_differential and enforce_matchup_early)
            else min(2, max(1, req_top_k - (1 if require_day_first and req_top_k < 3 else 0)))
        )

        beam: List[
            Tuple[List[int], float, List[int], List[Tuple[int, ...]], Optional[List[int]], Optional[List[float]]]
        ] = [(initial_chain, 0.0, init_pools, init_skipped, init_preds, init_confs)]
        harvested: List[Tuple[float, float, float, float, float, float, float, List[int]]] = []

        start_d = len(initial_chain) + 1
        active_cands: List[int] = list(range(len(candidates)))
        late_sky_cands: set[int] = (
            {i for i, ct in enumerate(candidates) if ct[0] not in DIFFERENTIAL_SIGNED_COL_KEYS}
            if idx_ds.is_differential
            else set()
        )
        beam_width = 6 if n_search > 2000 else 10

        for _depth in range(start_d, safe_depth + 1):
            iter_cands: List[int] = (
                sorted(set(active_cands) | late_sky_cands)
                if (idx_ds.is_differential and enforce_matchup_early and _depth > req_top_k)
                else active_cands
            )
            nxt_all: List[
                Tuple[
                    float,
                    float,
                    float,
                    float,
                    float,
                    float,
                    float,
                    List[int],
                    List[int],
                    List[Tuple[int, ...]],
                    List[int],
                    List[float],
                ]
            ] = []
            for ch, _, b_pools, b_skipped, b_preds, b_confs in beam:
                used_cols = {candidates[ci][0] for ci in ch}
                if "DAY" in used_cols or "Weekday" in used_cols or "Day_Ruler" in used_cols:
                    used_cols |= {"DAY", "Weekday", "Day_Ruler"}
                for ci in iter_cands:
                    if candidates[ci][0] in used_cols:
                        continue
                    c_ch = ch + [ci]
                    if enforce_matchup_early:
                        early_set = {candidates[idx_c][0] for idx_c in c_ch[:req_top_k]}
                        rem_early_slots = max(0, req_top_k - len(c_ch))
                        if idx_ds.is_differential:
                            # R2 Rule: Ban all general sky/calendar columns in steps 1..3; require 100% signed
                            # player/team differential predictors (`DIFFERENTIAL_SIGNED_COL_KEYS` with `sign_range`)
                            # in steps 1..3 (general sky columns allowed only from step 4+).
                            if len(c_ch) <= req_top_k:
                                ck_cand, cm_cand = candidates[ci][0], candidates[ci][1]
                                if (
                                    ck_cand in DIFFERENTIAL_EARLY_BANNED_SKY_COLS
                                    or ck_cand not in DIFFERENTIAL_SIGNED_COL_KEYS
                                    or cm_cand != "sign_range"
                                ):
                                    continue
                        else:
                            has_m = bool(early_set & TEAM_MATCHUP_REQUIRED_COLS)
                            has_a = bool(early_set & ARENA_POLARITY_REQUIRED_COLS)
                            missing_req = (0 if has_m else 1) + (0 if has_a else 1)
                            if missing_req > rem_early_slots + allow_one_missing_when_short:
                                continue
                    sc, a1, a2, a3, a4, pnl4, aconf, n_pools, n_skipped, n_preds, n_confs = _extend_and_score(
                        b_pools, b_skipped, ci, b_preds, b_confs
                    )
                    nxt_all.append((sc, a1, a2, a3, a4, pnl4, aconf, c_ch, n_pools, n_skipped, n_preds, n_confs))
            if not nxt_all:
                break

            nxt_all.sort(key=lambda x: (-x[0], -x[4], -x[3], -x[2], -x[5], -x[6]))

            # Retain top 64 single-step performers + 100% of BCD/differential/Arena Polarity & family leaders
            if _depth == start_d and n_search > 2000 and len(candidates) > 70:
                keep_cis: set[int] = {
                    i
                    for i, c_tup in enumerate(candidates)
                    if c_tup[0] in TEAM_MATCHUP_REQUIRED_COLS
                    or c_tup[0] in ARENA_POLARITY_REQUIRED_COLS
                    or c_tup[0] == "DAY"
                    or c_tup[0] == "Net_BCD_Total"
                }
                fam_kept: Dict[str, int] = {}
                for x in nxt_all:
                    last_ci = x[7][-1]
                    fk_c = candidates[last_ci][4]
                    if len(keep_cis) < 68 or fam_kept.get(fk_c, 0) < 4:
                        keep_cis.add(last_ci)
                        fam_kept[fk_c] = fam_kept.get(fk_c, 0) + 1
                active_cands = sorted(keep_cis)

            if _depth >= min_harvest_depth:
                harvested.extend((x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7]) for x in nxt_all[:5])
                seen_fam_d: set[str] = set()
                for x in nxt_all:
                    b_key = _diversity_bucket(x[7])
                    if b_key and b_key not in seen_fam_d:
                        seen_fam_d.add(b_key)
                        harvested.append((x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7]))
                        if len(seen_fam_d) >= 7:
                            break

            next_beam: List[
                Tuple[List[int], float, List[int], List[Tuple[int, ...]], Optional[List[int]], Optional[List[float]]]
            ] = []
            seen_beam_sigs: set[Tuple[int, ...]] = set()
            fam_counts: Dict[str, int] = {}
            for x in nxt_all[:4]:
                sig_b = tuple(x[7])
                seen_beam_sigs.add(sig_b)
                b_key = _diversity_bucket(x[7])
                fam_counts[b_key] = fam_counts.get(b_key, 0) + 1
                next_beam.append((x[7], x[0], x[8], x[9], x[10], x[11]))

            for x in nxt_all:
                if len(next_beam) >= beam_width:
                    break
                sig_b = tuple(x[7])
                if sig_b in seen_beam_sigs:
                    continue
                b_key = _diversity_bucket(x[7])
                if fam_counts.get(b_key, 0) < 1:
                    seen_beam_sigs.add(sig_b)
                    fam_counts[b_key] = fam_counts.get(b_key, 0) + 1
                    next_beam.append((x[7], x[0], x[8], x[9], x[10], x[11]))

            beam = next_beam

        harvested.sort(key=lambda x: (-x[0], -x[4], -x[3], -x[2], -x[5], -x[6], len(x[7])))

        finalists: List[Tuple[List[int], float, float]] = []
        seen_sets: set[Tuple[Tuple[str, str, float], ...]] = set()
        fam_final_cnt: Dict[str, int] = {}
        for item in harvested:
            ch = item[7]
            sig = tuple((candidates[ci][0], candidates[ci][1], candidates[ci][2]) for ci in ch)
            if sig in seen_sets:
                continue
            seen_sets.add(sig)
            bk = _diversity_bucket(ch)
            fam_final_cnt[bk] = fam_final_cnt.get(bk, 0) + 1
            finalists.append((ch, item[0], item[6]))
            if len(finalists) >= 8:
                break
        for item in harvested:
            if len(finalists) >= 16:
                break
            ch = item[7]
            sig = tuple((candidates[ci][0], candidates[ci][1], candidates[ci][2]) for ci in ch)
            if sig in seen_sets:
                continue
            bk = _diversity_bucket(ch)
            if fam_final_cnt.get(bk, 0) < 2:
                seen_sets.add(sig)
                fam_final_cnt[bk] = fam_final_cnt.get(bk, 0) + 1
                finalists.append((ch, item[0], item[6]))

        def _exact_verify_4windows(steps_out: List[Dict[str, Any]]) -> Dict[str, Any]:
            resolved_ch = self._resolve_chain_steps(steps_out, is_differential=idx_ds.is_differential)
            per_k: List[Tuple[int, float, float, str]] = []
            for k_i, sb in enumerate(eval_s_bits):
                pos = idx_ds.settled_positions[sb]
                init_p = init_pools_all[k_i]
                ev = self._evaluate_day_narrowing(
                    idx_ds=idx_ds,
                    target_pos=pos,
                    initial_pool_mask=init_p,
                    resolved_chain=resolved_ch,
                    safe_min=safe_min,
                    record_trace=False,
                )
                up_c = ev["up_count"]
                dn_c = ev["down_count"]
                fin_n = ev["final_count"]
                p_dir = ev["predicted_dir"]
                conf = (max(up_c, dn_c) / fin_n * 100.0) if fin_n > 0 else 50.0
                act_dir = idx_ds.actual_dirs[pos]
                is_win = 1 if p_dir == act_dir else 0
                pchg = float(idx_ds.num_by_col[91][pos] or 0.0)
                d_pnl = pchg if p_dir == "UP" else -pchg
                wk_key = _iso_week_monday(idx_ds.dates[pos])[0]
                per_k.append((is_win, d_pnl, conf, wk_key))

            def _agg_slice(start_off: int, end_off: Optional[int] = None) -> Dict[str, Any]:
                sub = per_k[start_off:end_off]
                cnt = len(sub)
                if cnt == 0:
                    return {
                        "wins": 0,
                        "days": 0,
                        "win_rate_pct": 0.0,
                        "pnl_usd": 0.0,
                        "avg_confidence_pct": 50.0,
                        "weeks_80_plus": 0,
                        "weeks_90_plus": 0,
                        "total_weeks": 0,
                    }
                wins = sum(x[0] for x in sub)
                pnl = round(sum(x[1] for x in sub), 1)
                avg_c = round(sum(x[2] for x in sub) / cnt, 1)
                by_wk: Dict[str, List[int]] = {}
                for x in sub:
                    by_wk.setdefault(x[3], []).append(x[0])
                w80 = w90 = 0
                for arr in by_wk.values():
                    wr_w = round(sum(arr) / len(arr) * 100.0, 1)
                    if wr_w >= 80.0:
                        w80 += 1
                    if wr_w >= 90.0:
                        w90 += 1
                return {
                    "wins": wins,
                    "days": cnt,
                    "win_rate_pct": round(wins / cnt * 100.0, 2),
                    "pnl_usd": pnl,
                    "avg_confidence_pct": avg_c,
                    "weeks_80_plus": w80,
                    "weeks_90_plus": w90,
                    "total_weeks": len(by_wk),
                }

            return {
                "w1": _agg_slice(off_w1),
                "w2": _agg_slice(0, train_end_off) if is_oos_train else _agg_slice(off_w2),
                "w3": _agg_slice(train_end_off, n_eval) if is_oos_train else _agg_slice(off_w3),
                "w4": _agg_slice(0),
            }

        verified_candidates: List[Dict[str, Any]] = []
        for ch, train_obj_score, train_avg_conf in finalists:
            steps_out = [
                {
                    "col_key": candidates[ci][0],
                    "mode": candidates[ci][1],
                    "tolerance": candidates[ci][2],
                    "label": candidates[ci][3],
                    "enabled": True,
                }
                for ci in ch
            ]
            early_col_keys = [s["col_key"] for s in steps_out[:req_top_k]]
            matchup_cols_early = [ck for ck in early_col_keys if ck in TEAM_MATCHUP_REQUIRED_COLS]
            arena_cols_early = [ck for ck in early_col_keys if ck in ARENA_POLARITY_REQUIRED_COLS]
            diff_cols_early = [ck for ck in early_col_keys if ck in DIFFERENTIAL_TEAM_PLAYER_COLS]

            lead_ck, _ = _lead_col_and_family(ch)
            lead_spec = col_spec_by_key.get(lead_ck) or col_spec_by_key[steps_out[0]["col_key"]]
            fam_key, fam_lbl = get_column_family_info(lead_spec)

            m4 = _exact_verify_4windows(steps_out)
            s1, s2, s3, s4 = m4["w1"], m4["w2"], m4["w3"], m4["w4"]

            verified_candidates.append(
                {
                    "rank": 0,
                    "timeframe": tf,
                    "gematria_mode": tf,
                    "is_differential": idx_ds.is_differential,
                    "steps_count": len(steps_out),
                    "lead_col_key": lead_spec.col_key,
                    "lead_col_name": lead_spec.name,
                    "lead_excel_letter": lead_spec.excel_letter,
                    "lead_family_key": fam_key,
                    "lead_family_label": fam_lbl,
                    "has_early_matchup_and_arena": (
                        len(diff_cols_early) >= req_diff_early_count
                        if idx_ds.is_differential
                        else bool(matchup_cols_early and arena_cols_early)
                    ),
                    "early_matchup_cols": diff_cols_early if idx_ds.is_differential else matchup_cols_early,
                    "early_arena_cols": arena_cols_early,
                    "early_differential_cols": diff_cols_early,
                    "train_objective_score": round(train_obj_score, 4),
                    "train_avg_confidence_pct": round(train_avg_conf, 2),
                    "is_oos_discovery": is_oos_train,
                    "w1_key": win_keys[0],
                    "w2_key": win_keys[1],
                    "w3_key": win_keys[2],
                    "w4_key": win_keys[3],
                    "w1_label": win_labels[0],
                    "w2_label": win_labels[1],
                    "w3_label": win_labels[2],
                    "w4_label": win_labels[3],
                    "w1_win_rate": s1["win_rate_pct"],
                    "w1_wins": s1["wins"],
                    "w1_days": s1["days"],
                    "w1_pnl_usd": s1["pnl_usd"],
                    "w2_win_rate": s2["win_rate_pct"],
                    "w2_wins": s2["wins"],
                    "w2_days": s2["days"],
                    "w2_pnl_usd": s2["pnl_usd"],
                    "w3_win_rate": s3["win_rate_pct"],
                    "w3_wins": s3["wins"],
                    "w3_days": s3["days"],
                    "w3_pnl_usd": s3["pnl_usd"],
                    "w4_win_rate": s4["win_rate_pct"],
                    "w4_wins": s4["wins"],
                    "w4_days": s4["days"],
                    "w4_pnl_usd": s4["pnl_usd"],
                    "win_rate_1m": s1["win_rate_pct"],
                    "wins_1m": s1["wins"],
                    "days_1m": s1["days"],
                    "win_rate_3m": s2["win_rate_pct"],
                    "wins_3m": s2["wins"],
                    "days_3m": s2["days"],
                    "win_rate_6m": s3["win_rate_pct"],
                    "wins_6m": s3["wins"],
                    "days_6m": s3["days"],
                    "win_rate_1y": s4["win_rate_pct"],
                    "wins_1y": s4["wins"],
                    "days_1y": s4["days"],
                    "pnl_1y_usd": s4["pnl_usd"],
                    "tp1_hit_pct": s4["win_rate_pct"],
                    "avg_confidence_pct": s2["avg_confidence_pct"] if is_oos_train else s4["avg_confidence_pct"],
                    "coverage_pct": 100.0,
                    "chain_title": " ← ".join(s["label"] for s in steps_out),
                    "steps": steps_out,
                }
            )

        def _nba_sort_key(c_item: Dict[str, Any]) -> Tuple[Any, ...]:
            if is_oos_train:
                # Zero Selection Bias on OOS `2026-27` (`w3`) or `30d` (`w1`): rank 100% by Train `2022-26` metrics ONLY!
                return (
                    -round(c_item["train_objective_score"], 4),
                    -round(c_item["w2_win_rate"], 4),
                    -round(c_item["train_avg_confidence_pct"], 4),
                    c_item["steps_count"],
                )
            r1, r2, r3, r4 = (
                c_item["w1_win_rate"],
                c_item["w2_win_rate"],
                c_item["w3_win_rate"],
                c_item["w4_win_rate"],
            )
            if tw_norm in ("14d", "30d", "1m"):
                prim = round(r1, 4)
            elif tw_norm in ("90d", "3m"):
                prim = round(r2, 4)
            elif tw_norm in ("season_2026_27", "current_season"):
                prim = round(r3, 4)
            elif tw_norm in ("all", "5seasons", "season", "1y"):
                prim = round(r4, 4)
            else:
                prim = round(r1 * 0.20 + r2 * 0.20 + r3 * 0.25 + r4 * 0.35, 4)
            return (
                -prim,
                -round(r4, 4),
                -round(r3, 4),
                -round(r2, 4),
                -round(r1, 4),
                -round(c_item["avg_confidence_pct"], 4),
                c_item["steps_count"],
            )

        verified_candidates.sort(key=_nba_sort_key)
        top_chains_out = verified_candidates[:14]
        for r_idx, item in enumerate(top_chains_out, start=1):
            item["rank"] = r_idx

        result_payload = {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "cached": False,
            "timeframe": tf,
            "gematria_mode": tf,
            "is_differential": idx_ds.is_differential,
            "target_window": target_window,
            "is_oos_discovery": is_oos_train,
            "enforce_matchup_early": bool(enforce_matchup_early),
            "train_games_count": n_search if is_oos_train else n_eval,
            "oos_test_games_count": max(0, n_eval - train_end_off) if is_oos_train else 0,
            "train_cutoff_date": d_season if is_oos_train else None,
            "window_keys": list(win_keys),
            "window_labels": list(win_labels),
            "short_window_key": win_keys[0],
            "long_window_key": win_keys[1],
            "short_window_label": win_labels[0],
            "long_window_label": win_labels[1],
            "evaluated_candidates": len(candidates),
            "min_samples": safe_min,
            "max_steps": safe_depth,
            "require_day_first": bool(require_day_first),
            "chains": top_chains_out,
        }
        with self._lock:
            self._optimizer_cache[cache_key] = copy.deepcopy(result_payload)
        return result_payload

    def discover_and_lock_mode_chains(
        self,
        storage: Any,
        mode: str,
        *,
        min_samples: int = 5,
        max_steps: int = 6,
    ) -> Dict[str, Any]:
        """
        Run strictly Out-of-Sample (`Train < 2026-10-01`, `Selection Bias = 0`) chain discovery for `mode`,
        select top 3 diverse chains ranked 100% by Train objective score, lock them into isolated
        `پایه ۱`, `کشف ۱`, `کشف ۲` slots for `mode`, and activate `<prefix>_ens_ref3_aligned`.
        """
        m = _clean_mode(mode)
        spec_m = DATASET_MODE_SPECS[m]
        pid = str(spec_m["profile_id"])
        pq_path = storage.parquet_path(pid)
        if not pq_path.exists():
            raise ValueError(f"فایل داده حالت '{m}' هنوز همگام‌سازی یا بارگذاری نشده است.")

        opt = self.optimize_priority_columns(
            profile_id=pid,
            parquet_path=pq_path,
            conn=None,
            tbl="",
            min_samples=min_samples,
            max_steps=max_steps,
            require_day_first=False,
            target_window="train_2022_26",
            timeframe=m,
            enforce_matchup_early=True,
        )
        chains_found = list(opt.get("chains") or [])
        if not chains_found:
            raise ValueError(f"هیچ زنجیره معتبری برای حالت '{m}' در بازه آموزش یافت نشد.")

        chosen: List[Dict[str, Any]] = []
        used_lead_cols: set[str] = set()
        for c_item in chains_found:
            lck = str(c_item.get("lead_col_key") or "")
            if lck not in used_lead_cols:
                chosen.append(c_item)
                used_lead_cols.add(lck)
                if len(chosen) >= 3:
                    break
        if len(chosen) < 3:
            for c_item in chains_found:
                if c_item not in chosen:
                    chosen.append(c_item)
                    if len(chosen) >= 3:
                        break
        while len(chosen) < 3:
            chosen.append(chosen[-1])

        slot_targets = [
            ("base1", str(spec_m["base1_id"])),
            ("discovery_1", str(spec_m["disc1_id"])),
            ("discovery_2", str(spec_m["disc2_id"])),
        ]
        locked_summary: Dict[str, Any] = {}
        for (slot_key, slot_id), c_item in zip(slot_targets, chosen[:3]):
            storage.save_chain_or_activate(
                chain_id=slot_id,
                min_samples=min_samples,
                steps=c_item["steps"],
                timeframe=m,
            )
            locked_summary[slot_key] = {
                "slot_id": slot_id,
                "lead_col_key": c_item["lead_col_key"],
                "lead_family_key": c_item["lead_family_key"],
                "train_objective_score": c_item["train_objective_score"],
                "train_win_rate_pct": c_item["w2_win_rate"],
                "oos_2026_27_win_rate_pct": c_item["w3_win_rate"],
                "oos_30d_win_rate_pct": c_item["w1_win_rate"],
                "chain_title": c_item["chain_title"],
                "steps": c_item["steps"],
            }

        default_ens_id = str(spec_m["default_ensemble_id"])
        storage.save_chain_or_activate(chain_id=default_ens_id, timeframe=m)
        self.invalidate(pid)

        return {
            "ok": True,
            "dataset_mode": m,
            "profile_id": pid,
            "is_differential": bool(opt.get("is_differential")),
            "train_cutoff_date": opt.get("train_cutoff_date"),
            "train_games_count": opt.get("train_games_count"),
            "oos_test_games_count": opt.get("oos_test_games_count"),
            "active_ensemble_id": default_ens_id,
            "locked_slots": locked_summary,
        }

