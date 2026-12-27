"""
Central Asset Configuration for NBA-FILTER-PRIORITY (NBA / بسکتبال NBA / NBA Basketball).

Phase 1 Isolated Research Architecture:
- Zero Kalshi network calls, zero Kalshi credentials, zero yfinance dependencies.
- Official NBA schedule & results feed: `cdn.nba.com` (`todaysScoreboard_00.json` & `scheduleLeagueV2_1.json`).
- Dual Gematria Modes (`FULL_NAME` vs `TRICODE`) stored as independent 94-column Parquet datasets
  (`/app/data/nba_fullname.parquet` and `/app/data/nba_tricode.parquet`) with independent Priority Chains
  in `/app/data/priority_chains.json` (Locked Base 1, Discovery 1, Discovery 2, and `ens_ref3_aligned`).
"""
from __future__ import annotations

import math
from typing import Literal, Optional, Tuple

ASSET_CODE: str = "NBA"
ASSET_NAME_FA: str = "بسکتبال NBA"
ASSET_NAME_EN: str = "NBA Basketball"

SERVICE_CODE: str = "NBA-FILTER-PRIORITY"
SERVICE_TITLE: str = "NBA Filter Priority"
SERVICE_SLUG: str = "nba-filter-priority"

GematriaMode = Literal["FULL_NAME", "TRICODE"]
GEMATRIA_MODES: Tuple[GematriaMode, GematriaMode] = ("FULL_NAME", "TRICODE")
DEFAULT_GEMATRIA_MODE: GematriaMode = "FULL_NAME"

FULLNAME_PROFILE_ID: str = "nba_fullname"
TRICODE_PROFILE_ID: str = "nba_tricode"
DEFAULT_PROFILE_ID: str = FULLNAME_PROFILE_ID
DEFAULT_PROFILE_NAME: str = "NBA · FULL_NAME (نام کامل ۳۰ تیم · ۹۴ ستون)"
TRICODE_PROFILE_NAME: str = "NBA · TRICODE (کد ۳حرفی ۳۰ تیم · ۹۴ ستون)"

# Phase 1: Kalshi completely disabled and stripped from execution loop
KALSHI_ENABLED: bool = False

# NBA Score Precision & Sanity Bounds (50 .. 250 points per team, integer scores)
PRICE_DECIMALS: int = 0
STRIKE_STEP_USD: float = 1.0
WEEKLY_STRIKE_STEP_USD: float = 1.0

MIN_VALID_PRICE_USD: float = 50.0
MAX_VALID_PRICE_USD: float = 250.0

# Clean boot defaults: empty Google Sheet URL and auto_sync_sheets = False
DEFAULT_GOOGLE_SHEET_URL: str = ""
DEFAULT_SHEET_TAB: str = ""
DEFAULT_FULLNAME_SHEET_TAB: str = "NBA_113COL_UPLOADER_FULLNAME"
DEFAULT_TRICODE_SHEET_TAB: str = "NBA_113COL_UPLOADER_TRICODE"
AUTO_SYNC_SHEETS_DEFAULT: bool = False

# Official NBA CDN Endpoints
NBA_SCOREBOARD_URL: str = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"
NBA_SCHEDULE_URL: str = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json"

# Export filenames and HMAC Auth Cookie namespace
EXPORT_XLSX_FILENAME: str = "nba_filter_priority_export.xlsx"
ANALYTICS_REPORTS_XLSX_PREFIX: str = "nba_gematria_comparison_report"
AUTH_COOKIE_NAME: str = "nba_fp_auth"


def normalize_gematria_mode(raw_mode: Optional[str]) -> GematriaMode:
    """Normalize any mode/timeframe alias into canonical `'FULL_NAME'` or `'TRICODE'`."""
    s = str(raw_mode or "").strip().upper().replace("-", "_")
    if s in ("TRICODE", "TRI", "NBA_TRICODE", "CODE", "3LETTER", "WEEKLY"):
        return "TRICODE"
    return "FULL_NAME"


def mode_to_profile_id(raw_mode: Optional[str]) -> str:
    """Map gematria mode (`FULL_NAME` | `TRICODE`) to its dedicated Parquet dataset ID."""
    mode = normalize_gematria_mode(raw_mode)
    return TRICODE_PROFILE_ID if mode == "TRICODE" else FULLNAME_PROFILE_ID


def profile_id_to_mode(profile_id: Optional[str]) -> GematriaMode:
    """Infer canonical gematria mode from a profile ID."""
    pid = str(profile_id or "").strip().lower()
    if "tricode" in pid or pid == "tri":
        return "TRICODE"
    return "FULL_NAME"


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
