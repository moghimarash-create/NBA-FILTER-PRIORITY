"""
Central Asset Configuration for NBA-FILTER-PRIORITY (NBA / بسکتبال NBA / NBA Basketball).

Production 5-Mode Isolated Architecture:
- Zero Kalshi network calls, zero Kalshi credentials, zero yfinance dependencies.
- Official NBA schedule & results feed: `cdn.nba.com` (`todaysScoreboard_00.json` & `scheduleLeagueV2_1.json`).
- 5 Official Read-Only Google Sheets DatasetModes (`PLAYER_J1` ★ default, `SCENARIO_C`, `SCENARIO_B`,
  `FULL_NAME`, `TRICODE`), each with isolated Parquet & formula slots under `/app/data/`.
- 3 Decision Engine Modes (`HYBRID_ASTRO_FORM` ★ default, `PURE_ASTRO_94`, `CONTROL_FORM_ONLY`) with
  100.0% game coverage (`NO_TRADE = 0`) and Train-locked (`< 2026-10-01`) 3-Tier classification.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Literal, Optional, Tuple

ASSET_CODE: str = "NBA"
ASSET_NAME_FA: str = "بسکتبال NBA"
ASSET_NAME_EN: str = "NBA Basketball"

SERVICE_CODE: str = "NBA-FILTER-PRIORITY"
SERVICE_TITLE: str = "NBA Filter Priority"
SERVICE_SLUG: str = "nba-filter-priority"

DatasetMode = Literal["PLAYER_J1", "SCENARIO_C", "SCENARIO_B", "FULL_NAME", "TRICODE"]
GematriaMode = DatasetMode

DATASET_MODES: Tuple[DatasetMode, ...] = (
    "PLAYER_J1",
    "SCENARIO_C",
    "SCENARIO_B",
    "FULL_NAME",
    "TRICODE",
)
GEMATRIA_MODES: Tuple[DatasetMode, ...] = DATASET_MODES

DEFAULT_DATASET_MODE: DatasetMode = "PLAYER_J1"
DEFAULT_GEMATRIA_MODE: DatasetMode = DEFAULT_DATASET_MODE

DIFFERENTIAL_DATASET_MODES: Tuple[DatasetMode, ...] = (
    "PLAYER_J1",
    "SCENARIO_C",
    "SCENARIO_B",
)

DecisionEngineMode = Literal["HYBRID_ASTRO_FORM", "PURE_ASTRO_94", "CONTROL_FORM_ONLY"]
DECISION_ENGINE_MODES: Tuple[DecisionEngineMode, ...] = (
    "HYBRID_ASTRO_FORM",
    "PURE_ASTRO_94",
    "CONTROL_FORM_ONLY",
)
DEFAULT_DECISION_ENGINE_MODE: DecisionEngineMode = "HYBRID_ASTRO_FORM"

# Strict 4-Season Train / Blind OOS Cutoff (`2022-23..2025-26` < 2026-10-01; `2026-27` >= 2026-10-01)
TRAIN_CUTOFF_DATE: str = "2026-10-01"

PLAYER_J1_PROFILE_ID: str = "nba_player_j1"
SCENARIO_C_PROFILE_ID: str = "nba_scenario_c"
SCENARIO_B_PROFILE_ID: str = "nba_scenario_b"
FULLNAME_PROFILE_ID: str = "nba_fullname"
TRICODE_PROFILE_ID: str = "nba_tricode"

CORE_PROFILE_IDS: Tuple[str, ...] = (
    PLAYER_J1_PROFILE_ID,
    SCENARIO_C_PROFILE_ID,
    SCENARIO_B_PROFILE_ID,
    FULLNAME_PROFILE_ID,
    TRICODE_PROFILE_ID,
)

DEFAULT_PROFILE_ID: str = PLAYER_J1_PROFILE_ID

PLAYER_J1_PROFILE_NAME: str = "NBA · PLAYER_J1 ★ (معماری ۱۲+۱ بازیکن با فرمول J1)"
SCENARIO_C_PROFILE_NAME: str = "NBA · SCENARIO_C (تیم + استادیوم + قطب افق ASC/DSC)"
SCENARIO_B_PROFILE_NAME: str = "NBA · SCENARIO_B (تیم + استادیوم بدون افق)"
FULLNAME_PROFILE_NAME: str = "NBA · FULL_NAME (نام کامل ۳۰ تیم · تک‌لایه)"
TRICODE_PROFILE_NAME: str = "NBA · TRICODE (کد ۳حرفی ۳۰ تیم · تک‌لایه)"
DEFAULT_PROFILE_NAME: str = PLAYER_J1_PROFILE_NAME

DEFAULT_GOOGLE_SHEET_URL: str = ""
DEFAULT_SHEET_TAB: str = ""
AUTO_SYNC_SHEETS_DEFAULT: bool = False

DEFAULT_PLAYER_J1_SHEET_TAB: str = "NBA_113COL_UPLOADER_PLAYER_J1"
DEFAULT_SCENARIO_C_SHEET_TAB: str = "NBA_113COL_UPLOADER_SCENARIO_C"
DEFAULT_SCENARIO_B_SHEET_TAB: str = "NBA_113COL_UPLOADER_SCENARIO_B"
DEFAULT_FULLNAME_SHEET_TAB: str = "NBA_113COL_UPLOADER_FULLNAME"
DEFAULT_TRICODE_SHEET_TAB: str = "NBA_113COL_UPLOADER_TRICODE"

DATASET_MODE_SPECS: Dict[DatasetMode, Dict[str, Any]] = {
    "PLAYER_J1": {
        "mode": "PLAYER_J1",
        "profile_id": PLAYER_J1_PROFILE_ID,
        "slug": "player_j1",
        "chain_prefix": "player_j1",
        "base1_id": "nba-player-j1-base-1",
        "disc1_id": "player_j1_discovery_1",
        "disc2_id": "player_j1_discovery_2",
        "default_ensemble_id": "player_j1_ens_ref3_aligned",
        "name": PLAYER_J1_PROFILE_NAME,
        "short_label_fa": "PLAYER_J1 ★ (۱۲+۱ بازیکن)",
        "primary_tab": DEFAULT_PLAYER_J1_SHEET_TAB,
        "primary_gid": "109815515",
        "fallback_tab": "NBA_94COL_PLAYER_J1",
        "fallback_gid": "1478390513",
        "is_differential": True,
        "is_default": True,
    },
    "SCENARIO_C": {
        "mode": "SCENARIO_C",
        "profile_id": SCENARIO_C_PROFILE_ID,
        "slug": "scenario_c",
        "chain_prefix": "scenario_c",
        "base1_id": "nba-scenario-c-base-1",
        "disc1_id": "scenario_c_discovery_1",
        "disc2_id": "scenario_c_discovery_2",
        "default_ensemble_id": "scenario_c_ens_ref3_aligned",
        "name": SCENARIO_C_PROFILE_NAME,
        "short_label_fa": "SCENARIO_C (تیم+استادیوم+ASC/DSC)",
        "primary_tab": DEFAULT_SCENARIO_C_SHEET_TAB,
        "primary_gid": "1805754354",
        "fallback_tab": "NBA_94COL_SCENARIO_C",
        "fallback_gid": "2093316092",
        "is_differential": True,
        "is_default": False,
    },
    "SCENARIO_B": {
        "mode": "SCENARIO_B",
        "profile_id": SCENARIO_B_PROFILE_ID,
        "slug": "scenario_b",
        "chain_prefix": "scenario_b",
        "base1_id": "nba-scenario-b-base-1",
        "disc1_id": "scenario_b_discovery_1",
        "disc2_id": "scenario_b_discovery_2",
        "default_ensemble_id": "scenario_b_ens_ref3_aligned",
        "name": SCENARIO_B_PROFILE_NAME,
        "short_label_fa": "SCENARIO_B (تیم+استادیوم)",
        "primary_tab": DEFAULT_SCENARIO_B_SHEET_TAB,
        "primary_gid": "1264888025",
        "fallback_tab": "NBA_94COL_SCENARIO_B",
        "fallback_gid": "896784772",
        "is_differential": True,
        "is_default": False,
    },
    "FULL_NAME": {
        "mode": "FULL_NAME",
        "profile_id": FULLNAME_PROFILE_ID,
        "slug": "fullname",
        "chain_prefix": "fullname",
        "base1_id": "nba-fullname-base-1",
        "disc1_id": "fullname_discovery_1",
        "disc2_id": "fullname_discovery_2",
        "default_ensemble_id": "ens_ref3_aligned",
        "name": FULLNAME_PROFILE_NAME,
        "short_label_fa": "FULL_NAME (نام کامل تیم)",
        "primary_tab": DEFAULT_FULLNAME_SHEET_TAB,
        "primary_gid": "444882450",
        "fallback_tab": "NBA_94COL_FULLNAME",
        "fallback_gid": "388447829",
        "is_differential": False,
        "is_default": False,
    },
    "TRICODE": {
        "mode": "TRICODE",
        "profile_id": TRICODE_PROFILE_ID,
        "slug": "tricode",
        "chain_prefix": "tricode",
        "base1_id": "nba-tricode-base-1",
        "disc1_id": "tricode_discovery_1",
        "disc2_id": "tricode_discovery_2",
        "default_ensemble_id": "tricode_ens_ref3_aligned",
        "name": TRICODE_PROFILE_NAME,
        "short_label_fa": "TRICODE (کد ۳حرفی تیم)",
        "primary_tab": DEFAULT_TRICODE_SHEET_TAB,
        "primary_gid": "1450022684",
        "fallback_tab": "NBA_94COL_TRICODE",
        "fallback_gid": "1568101737",
        "is_differential": False,
        "is_default": False,
    },
}

DECISION_ENGINE_SPECS: Dict[DecisionEngineMode, Dict[str, str]] = {
    "HYBRID_ASTRO_FORM": {
        "mode": "HYBRID_ASTRO_FORM",
        "title_fa": "HYBRID_ASTRO_FORM ★ (ترکیب IDX_5_FORM + نجوم ۹۴ ستون)",
        "short_fa": "ترکیبی فرم + نجوم ★",
        "description_fa": "طبقه‌بندی فرم-محور با IDX_5_FORM و گره‌گشایی بازی‌های نزدیک با برآیند همزادهای نجومی و احتمال کالیبره‌شده",
    },
    "PURE_ASTRO_94": {
        "mode": "PURE_ASTRO_94",
        "title_fa": "PURE_ASTRO_94 (نجوم خالص ۹۴ ستونی بدون فرم تیمی)",
        "short_fa": "نجوم خالص ۹۴ ستون",
        "description_fa": "عملکرد خالص قیف اولویت و همزادهای نجومی تب انتخابی بدون دخالت فرم فنی تیم‌ها",
    },
    "CONTROL_FORM_ONLY": {
        "mode": "CONTROL_FORM_ONLY",
        "title_fa": "CONTROL_FORM_ONLY (خط پایه فرم فنی خالص بدون نجوم)",
        "short_fa": "کنترل فرم فنی خالص",
        "description_fa": "خط پایه شاخص قدرت فنی قبل از بازی (IDX_5_FORM) بدون نجوم جهت سنجش شفاف ارزش افزوده (Lift)",
    },
}

# Kalshi API calls completely disabled (internal Fair Prob% & Fair Cents computed locally only)
KALSHI_ENABLED: bool = False

# NBA Score Precision & Sanity Bounds (50 .. 250 points per team, integer scores)
PRICE_DECIMALS: int = 0
STRIKE_STEP_USD: float = 1.0
WEEKLY_STRIKE_STEP_USD: float = 1.0

MIN_VALID_PRICE_USD: float = 50.0
MAX_VALID_PRICE_USD: float = 250.0

# Official NBA CDN Endpoints
NBA_SCOREBOARD_URL: str = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"
NBA_SCHEDULE_URL: str = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json"

# Export filenames and HMAC Auth Cookie namespace
EXPORT_XLSX_FILENAME: str = "nba_filter_priority_export.xlsx"
ANALYTICS_REPORTS_XLSX_PREFIX: str = "nba_5mode_analytics_report"
AUTH_COOKIE_NAME: str = "nba_fp_auth"


def normalize_dataset_mode(
    raw_mode: Optional[str],
    default: DatasetMode = DEFAULT_DATASET_MODE,
) -> DatasetMode:
    """Normalize any mode/profile/timeframe alias into one of the 5 canonical DatasetModes."""
    s = str(raw_mode or "").strip().upper().replace("-", "_")
    if not s:
        return default
    if s in ("PLAYER_J1", "NBA_PLAYER_J1", "PLAYERJ1", "J1", "PLAYER", "12_1", "12+1"):
        return "PLAYER_J1"
    if s in ("SCENARIO_C", "NBA_SCENARIO_C", "SCEN_C", "SCENARIOC", "ASC_DSC"):
        return "SCENARIO_C"
    if s in ("SCENARIO_B", "NBA_SCENARIO_B", "SCEN_B", "SCENARIOB"):
        return "SCENARIO_B"
    if s in ("TRICODE", "TRI", "NBA_TRICODE", "CODE", "3LETTER", "WEEKLY"):
        return "TRICODE"
    if s in ("FULL_NAME", "FULLNAME", "NBA_FULLNAME", "DAILY", "FULL"):
        return "FULL_NAME"
    if "player_j1" in s.lower() or "j1" == s.lower():
        return "PLAYER_J1"
    if "scenario_c" in s.lower() or "scen_c" in s.lower():
        return "SCENARIO_C"
    if "scenario_b" in s.lower() or "scen_b" in s.lower():
        return "SCENARIO_B"
    if "tricode" in s.lower():
        return "TRICODE"
    if "fullname" in s.lower() or "full_name" in s.lower():
        return "FULL_NAME"
    return default


def normalize_gematria_mode(raw_mode: Optional[str]) -> DatasetMode:
    """Backward-compatible alias normalizing into the 5 canonical DatasetModes."""
    return normalize_dataset_mode(raw_mode, default=DEFAULT_DATASET_MODE)


def is_differential_mode(raw_mode: Optional[str]) -> bool:
    """Return True for the 3 differential modes (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`)."""
    return normalize_dataset_mode(raw_mode) in DIFFERENTIAL_DATASET_MODES


def normalize_decision_engine_mode(raw_engine: Optional[str]) -> DecisionEngineMode:
    """Normalize decision engine mode into `HYBRID_ASTRO_FORM`, `PURE_ASTRO_94`, or `CONTROL_FORM_ONLY`."""
    s = str(raw_engine or "").strip().upper().replace("-", "_")
    if s in ("PURE_ASTRO_94", "PURE_ASTRO", "ASTRO_ONLY", "ASTRO", "ASTRO_94"):
        return "PURE_ASTRO_94"
    if s in ("CONTROL_FORM_ONLY", "FORM_ONLY", "CONTROL_FORM", "FORM", "IDX_5_FORM"):
        return "CONTROL_FORM_ONLY"
    return "HYBRID_ASTRO_FORM"


def mode_to_profile_id(raw_mode: Optional[str]) -> str:
    """Map any of the 5 DatasetModes to its isolated Parquet dataset profile ID."""
    mode = normalize_dataset_mode(raw_mode)
    return str(DATASET_MODE_SPECS[mode]["profile_id"])


def profile_id_to_mode(profile_id: Optional[str]) -> DatasetMode:
    """Infer canonical DatasetMode from a profile ID."""
    pid = str(profile_id or "").strip().lower().replace("-", "_")
    if "player_j1" in pid or pid == "j1":
        return "PLAYER_J1"
    if "scenario_c" in pid or "scen_c" in pid:
        return "SCENARIO_C"
    if "scenario_b" in pid or "scen_b" in pid:
        return "SCENARIO_B"
    if "tricode" in pid or pid == "tri":
        return "TRICODE"
    if "fullname" in pid or "full_name" in pid:
        return "FULL_NAME"
    return DEFAULT_DATASET_MODE


def round_asset_price(value: float) -> int | float:
    """Round NBA score/margin according to `PRICE_DECIMALS = 0`."""
    rv = round(float(value), PRICE_DECIMALS)
    return int(rv) if PRICE_DECIMALS == 0 else rv


def validate_nba_score(value: Optional[float]) -> Optional[float]:
    """
    Validate that an NBA team final score is finite and lies within
    `[MIN_VALID_PRICE_USD, MAX_VALID_PRICE_USD]` (`50..250`), rounded to integer (`PRICE_DECIMALS = 0`).
    Returns `None` when absent or outside valid bounds.
    """
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    if v < MIN_VALID_PRICE_USD or v > MAX_VALID_PRICE_USD:
        return None
    return float(round(v, PRICE_DECIMALS))


# Backward-compatible alias for shared ingestion/schema helpers
validate_silver_price = validate_nba_score
