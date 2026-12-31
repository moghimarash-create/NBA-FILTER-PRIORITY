"""
Comprehensive Automated Verification Suite for NBA-FILTER-PRIORITY (Phase 1 · Zero Kalshi).

Covers:
1. Exact EnglishGem 26-letter mapping + case-insensitivity + non-letters=0 + DEG1/DEG2/DEG3 mod 360.
2. Locked 30-team NBA reference table, host stadium coordinates, IANA timezones (LAC Intuit Dome,
   LAL Crypto.com Arena, PHX America/Phoenix, IND America/Indiana/Indianapolis, TOR America/Toronto),
   and neutral-site venue overrides.
3. 94-column Swiss Ephemeris (`pyswisseph`) builder: host-arena ASC/MC, local planetary hours,
   4-digit leading-zero `GEO-FIG` (e.g. "0100"), pure astronomical/outcome parity across modes, and
   `FULL_NAME` vs `TRICODE` divergence across Gematria-driven columns (`DEG1..3`, aspects, `GEO-FIG`, `BCD`).
4. Multi-game unique `game_id` (multiple games on the same night never overwrite) and strict
   zero same-night leakage (`Game_Date_ET < Target_Game_Date_ET`, `N == up_count + down_count`)
   across Manual Workbench, Single-Game Priority Funnel, Formula Consensus, Weekly Scorecard,
   and 94-Column Beam-Search Optimizer.
5. Official NBA Results Updater (`gameStatus == 3` Final + OT only; `gameStatus in (1, 2)` untouched
   `PENDING`) with surgical 7-cell mutation (`s03` + `s89..s94`) and bit-for-bit zero change on all
   87 non-price columns.
6. Clean empty boot (`DEFAULT_GOOGLE_SHEET_URL == ""`, `auto_sync_sheets == False`), direct 94-col
   `.xlsx` export & upload roundtrip, independent `FULL_NAME` vs `TRICODE` discovery slots,
   Tab 2 `/api/nba/nightly-board` (`3/3` combo baskets), Tab 5 `/api/nba/analytics-report` &
   `/api/reports/export.xlsx`, `APP_PASSWORD` HMAC cookie gate, and zero Kalshi endpoints.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
from pathlib import Path
from typing import Dict, List

import openpyxl
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient

from backend.asset_config import (
    ASSET_CODE,
    ASSET_NAME_EN,
    ASSET_NAME_FA,
    DEFAULT_GOOGLE_SHEET_URL,
    FULLNAME_PROFILE_ID,
    KALSHI_ENABLED,
    MAX_VALID_PRICE_USD,
    MIN_VALID_PRICE_USD,
    PRICE_DECIMALS,
    TRICODE_PROFILE_ID,
)
from backend.engine import DuckDBEngine
from backend.ingestion import rows_to_parquet
from backend.main import create_app
from backend.nba_arenas_config import (
    list_all_30_teams_audit,
    resolve_game_venue,
    resolve_nba_team,
)
from backend.nba_astro_builder import (
    NBAScheduledGameInput,
    build_94col_dataset_for_games,
)
from backend.nba_gematria import (
    ENGLISH_GEM_TABLE,
    compute_game_degrees,
    english_gem,
    normalize_zodiac_deg,
)
from backend.nba_results_updater import NBAResultsUpdater
from backend.schema import COLUMNS_94
from backend.smart_narrowing import DEFAULT_FULLNAME_PRIORITY_CHAINS, SmartNarrowingEngine
from backend.storage import StorageManager


# ---------------------------------------------------------------------------
# 1. EnglishGem Formula & DEG1 / DEG2 / DEG3 Verification
# ---------------------------------------------------------------------------
def test_english_gem_exact_26_letter_table_and_non_alpha_zero() -> None:
    expected = {
        "A": 1,
        "B": 2,
        "G": 3,
        "D": 4,
        "E": 5,
        "U": 6,
        "V": 6,
        "W": 6,
        "Z": 7,
        "H": 8,
        "I": 10,
        "J": 10,
        "Y": 10,
        "C": 20,
        "K": 20,
        "L": 30,
        "M": 40,
        "N": 50,
        "S": 60,
        "O": 70,
        "X": 70,
        "F": 80,
        "P": 80,
        "Q": 100,
        "R": 200,
        "T": 400,
    }
    assert set(expected.keys()) == set("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
    assert ENGLISH_GEM_TABLE == expected

    for ch, val in expected.items():
        assert english_gem(ch) == val
        assert english_gem(ch.lower()) == val

    # Spaces, digits, punctuation, hyphens, periods must contribute 0
    assert english_gem(" 0123456789!@#$%^&*()-_=+.,/;:'\"[]{} ") == 0
    assert english_gem(None) == 0
    assert english_gem("") == 0

    # Philadelphia 76ers -> digits '76' = 0, case-insensitive
    assert english_gem("Philadelphia 76ers") == english_gem("PHILADELPHIA ERS")
    assert english_gem("76ers") == 5 + 200 + 60  # E(5) + R(200) + S(60) = 265


def test_compute_game_degrees_fullname_vs_tricode() -> None:
    # TRICODE: Home=LAL (30+1+30=61), Away=BOS (2+70+60=132), Combined=193
    tri = compute_game_degrees("LAL", "BOS", mode="TRICODE")
    assert tri.home_gem == 61
    assert tri.away_gem == 132
    assert tri.combined_gem == 193
    assert (tri.deg1, tri.deg2, tri.deg3) == (61, 132, 193)

    # FULL_NAME: Home="Los Angeles Lakers" (630 % 360 = 270), Away="Boston Celtics" (1197 % 360 = 117)
    # Combined = 1827 % 360 = 27
    fn = compute_game_degrees("Los Angeles Lakers", "Boston Celtics", mode="FULL_NAME")
    assert fn.home_gem == 630
    assert fn.away_gem == 1197
    assert fn.combined_gem == 1827
    assert (fn.deg1, fn.deg2, fn.deg3) == (270, 117, 27)
    assert normalize_zodiac_deg(360) == 0


# ---------------------------------------------------------------------------
# 2. Locked 30-Team Reference, Arenas, Coordinates, Timezones & Neutral Override
# ---------------------------------------------------------------------------
def test_locked_30_teams_arenas_and_neutral_override() -> None:
    expected_tricodes = {
        "ATL", "BOS", "BKN", "CHA", "CHI", "CLE", "DAL", "DEN", "DET", "GSW",
        "HOU", "IND", "LAC", "LAL", "MEM", "MIA", "MIL", "MIN", "NOP", "NYK",
        "OKC", "ORL", "PHI", "PHX", "POR", "SAC", "SAS", "TOR", "UTA", "WAS",
    }
    teams = list_all_30_teams_audit()
    assert len(teams) == 30
    assert {t["tricode"] for t in teams} == expected_tricodes

    lac = resolve_nba_team("LAC")
    assert lac.full_name == "LA Clippers"
    assert "Intuit Dome" in lac.arena_name
    assert pytest.approx(lac.lat, abs=1e-4) == 33.9451
    assert pytest.approx(lac.lon, abs=1e-4) == -118.3431
    assert lac.tz == "America/Los_Angeles"

    lal = resolve_nba_team("LAL")
    assert lal.full_name == "Los Angeles Lakers"
    assert "Crypto.com Arena" in lal.arena_name
    assert pytest.approx(lal.lat, abs=1e-4) == 34.0430
    assert pytest.approx(lal.lon, abs=1e-4) == -118.2673
    assert lal.tz == "America/Los_Angeles"

    assert resolve_nba_team("PHX").tz == "America/Phoenix"
    assert resolve_nba_team("IND").tz == "America/Indiana/Indianapolis"
    assert resolve_nba_team("TOR").tz == "America/Toronto"

    # Neutral-site venue override test (e.g. NBA Paris Game at Accor Arena)
    neutral_v = resolve_game_venue(
        "SAS",
        is_neutral=True,
        override={
            "arena_name": "Accor Arena",
            "arena_city": "Paris",
            "lat": 48.8386,
            "lon": 2.3785,
            "tz": "Europe/Paris",
        },
    )
    assert neutral_v.is_neutral is True
    assert neutral_v.tz == "Europe/Paris"
    assert pytest.approx(neutral_v.lat, abs=1e-3) == 48.8386


# ---------------------------------------------------------------------------
# 3. 94-Column Astrological Builder & Leading-Zero 4-Digit `GEO-FIG`
# ---------------------------------------------------------------------------
def _make_sample_nba_games() -> List[NBAScheduledGameInput]:
    games: List[NBAScheduledGameInput] = []
    historical_specs = [
        ("0022600101", "BOS", "NYK", dt.date(2026, 11, 5), 0, 118, 104),   # UP
        ("0022600102", "LAL", "PHX", dt.date(2026, 11, 8), 3, 121, 114),   # UP
        ("0022600103", "LAC", "GSW", dt.date(2026, 11, 12), 3, 105, 112),  # DOWN
        ("0022600104", "MIA", "CHI", dt.date(2026, 11, 15), 0, 116, 109),  # UP
        ("0022600105", "DEN", "DAL", dt.date(2026, 11, 19), 2, 126, 118),  # UP
        ("0022600106", "IND", "TOR", dt.date(2026, 11, 22), 0, 109, 117),  # DOWN
        ("0022600107", "PHX", "UTA", dt.date(2026, 11, 25), 2, 115, 107),  # UP
        ("0022600108", "TOR", "CLE", dt.date(2026, 12, 3), 0, 101, 113),   # DOWN
        ("0022600109", "GSW", "SAC", dt.date(2026, 12, 10), 3, 128, 124),  # UP
        ("0022600110", "MIL", "PHI", dt.date(2026, 12, 18), 1, 108, 114),  # DOWN
        ("0022600111", "ATL", "ORL", dt.date(2026, 12, 18), 2, 99, 106),   # DOWN (same night 12-18)
    ]
    for gid, home, away, gdate, hour_offset, h_sc, a_sc in historical_specs:
        tip_utc = dt.datetime(
            gdate.year, gdate.month, gdate.day, 23, 30, tzinfo=dt.timezone.utc
        ) + dt.timedelta(hours=hour_offset)
        games.append(
            NBAScheduledGameInput(
                game_id=gid,
                home_tricode=home,
                away_tricode=away,
                start_time_utc=tip_utc,
                game_date_et=gdate,
                game_status=3,
                game_status_text="Final",
                home_score=h_sc,
                away_score=a_sc,
            )
        )

    # Same-night slate on 2026-12-25 (2 Final + 1 Scheduled PENDING)
    games.extend(
        [
            NBAScheduledGameInput(
                game_id="0022600401",
                home_tricode="BOS",
                away_tricode="NYK",
                start_time_utc=dt.datetime(2026, 12, 25, 17, 0, tzinfo=dt.timezone.utc),
                game_date_et=dt.date(2026, 12, 25),
                game_status=3,
                game_status_text="Final",
                home_score=118,
                away_score=110,
            ),
            NBAScheduledGameInput(
                game_id="0022600402",
                home_tricode="LAL",
                away_tricode="GSW",
                start_time_utc=dt.datetime(2026, 12, 26, 1, 0, tzinfo=dt.timezone.utc),
                game_date_et=dt.date(2026, 12, 25),
                game_status=3,
                game_status_text="Final",
                home_score=115,
                away_score=122,
            ),
            NBAScheduledGameInput(
                game_id="0022600403",
                home_tricode="LAC",
                away_tricode="PHX",
                start_time_utc=dt.datetime(2026, 12, 26, 3, 30, tzinfo=dt.timezone.utc),
                game_date_et=dt.date(2026, 12, 25),
                game_status=1,
                game_status_text="10:30 pm ET",
                home_score=None,
                away_score=None,
            ),
        ]
    )
    return games


def test_94col_astro_builder_geo_fig_leading_zero_and_mode_divergence() -> None:
    games = _make_sample_nba_games()
    rows_fn, meta_fn = build_94col_dataset_for_games(games, mode="FULL_NAME")
    rows_tr, meta_tr = build_94col_dataset_for_games(games, mode="TRICODE")

    assert len(rows_fn) == len(games) + 1
    assert len(rows_tr) == len(games) + 1
    assert len(rows_fn[0]) == 94
    assert [c.name for c in COLUMNS_94] == rows_fn[0]

    geo_re = re.compile(r"^[01]{4}$")
    saw_leading_zero_geo = False
    saw_gematria_divergence = False

    # Pure calendar/ephemeris/outcome columns that MUST be 100% identical regardless of Gematria mode:
    # 0..2 (DAY, DATE, DAILY PRIC), 19..27 (Row..Moon_Phase_Class), 88..93 (CK..CP: 6 outcome cols)
    pure_astronomy_and_outcome_indices = (
        list(range(0, 3)) + list(range(19, 28)) + list(range(88, 94))
    )
    # Gematria-dependent columns (aspects to DEG1/DEG2/DEG3, ELE-P/PRIM/FINAL, GEO-FIG, BCD channels, Fast/Outer resonance):
    gematria_cascade_indices = [4, 5, 10, 14, 18, 43, 44, 45, 46, 47, 54, 55, 56, 69, 70]

    for idx in range(1, len(rows_fn)):
        r_fn = rows_fn[idx]
        r_tr = rows_tr[idx]
        m_fn = meta_fn[idx - 1]
        m_tr = meta_tr[idx - 1]
        assert len(r_fn) == 94 and len(r_tr) == 94

        # Host stadium ASC and MC degrees depend strictly on (lat, lon, tz, tip_utc), identical across modes
        assert m_fn["asc_deg"] == m_tr["asc_deg"]
        assert m_fn["mc_deg"] == m_tr["mc_deg"]

        # S: GEO-FIG (index 18) must be a 4-char binary string preserving leading zeros (e.g. "0100")
        for geo_val in (r_fn[18], r_tr[18]):
            assert isinstance(geo_val, str) and geo_re.match(geo_val), f"Invalid GEO-FIG: {geo_val!r}"
            if geo_val.startswith("0"):
                saw_leading_zero_geo = True

        for col_i in pure_astronomy_and_outcome_indices:
            assert r_fn[col_i] == r_tr[col_i], (
                f"Pure astronomy/outcome col {col_i+1} ({COLUMNS_94[col_i].name}) differed"
            )
        if any(r_fn[col_i] != r_tr[col_i] for col_i in gematria_cascade_indices):
            saw_gematria_divergence = True

        assert (m_fn["deg1"], m_fn["deg2"], m_fn["deg3"]) != (
            m_tr["deg1"],
            m_tr["deg2"],
            m_tr["deg3"],
        )

    assert saw_leading_zero_geo, "Expected 4-digit GEO-FIG with leading zero preserved"
    assert saw_gematria_divergence, "Expected FULL_NAME and TRICODE to diverge in Gematria-driven columns"


# ---------------------------------------------------------------------------
# 4. Multi-Game Unique `game_id` & Strict Zero Same-Night Leakage
# ---------------------------------------------------------------------------
def test_multi_game_unique_key_and_zero_same_night_leakage(tmp_path: Path) -> None:
    games = _make_sample_nba_games()
    rows_fn, meta_fn = build_94col_dataset_for_games(games, mode="FULL_NAME")
    rows_tr, meta_tr = build_94col_dataset_for_games(games, mode="TRICODE")

    pq_fn = tmp_path / "nba_fullname.parquet"
    pq_tr = tmp_path / "nba_tricode.parquet"
    rows_to_parquet(rows_fn, pq_fn, game_meta_list=meta_fn)
    rows_to_parquet(rows_tr, pq_tr, game_meta_list=meta_tr)

    eng = DuckDBEngine()
    smart = SmartNarrowingEngine()

    audit = eng.get_dataset_audit(FULLNAME_PROFILE_ID, pq_fn)
    assert audit["total_rows"] == 14
    assert audit["settled_rows"] == 13  # 11 historical + 2 Final on 2026-12-25
    assert audit["pending_rows"] == 1   # 1 PENDING on 2026-12-25
    assert len(audit["games_by_date"]["2026-12-25"]) == 3
    assert len(audit["games_by_date"]["2026-12-18"]) == 2

    base1_steps = DEFAULT_FULLNAME_PRIORITY_CHAINS[0]["steps"]

    # Query target game 3 on 2026-12-25 (`0022600403` PHX @ LAC):
    # Even though 2026-12-25 has two earlier Final games (`0022600401` and `0022600402`),
    # zero-leakage guard `Game_Date_ET < '2026-12-25'` MUST exclude BOTH same-night Final games!
    auto_res = smart.run_auto_for_target(
        profile_id=FULLNAME_PROFILE_ID,
        parquet_path=pq_fn,
        conn=None,
        tbl="",
        target_date="2026-12-25",
        chain_steps=base1_steps,
        min_samples=3,
        include_today=False,
        timeframe="FULL_NAME",
        target_game_id="0022600403",
    )
    assert auto_res["target_game_id"] == "0022600403"
    assert auto_res["target_row"]["matchup"] == "PHX @ LAC"
    assert auto_res["final_count"] == auto_res["up_count"] + auto_res["down_count"]
    for twin in auto_res["final_rows"]:
        assert twin["date"] < "2026-12-25", f"Same-night leakage detected: {twin}"
        assert twin["actual_dir"] in ("UP", "DOWN")

    # Manual Workbench with walk_forward=True (`include_today=False`) must also strictly enforce `< '2026-12-25'`
    t_row_402 = eng.get_target_row_dict(
        profile_id=FULLNAME_PROFILE_ID,
        parquet_path=pq_fn,
        target_date="2026-12-25",
        target_game_id="0022600402",
    )
    assert t_row_402 is not None and t_row_402["game_id"] == "0022600402"
    wb = eng.query_workbench(
        profile_id=FULLNAME_PROFILE_ID,
        parquet_path=pq_fn,
        filters=[],
        target_date="2026-12-25",
        walk_forward=True,
        daily_only=True,
        include_pending_in_grid=False,
        target_game_id="0022600402",
    )
    assert wb["baseline"]["settled_count"] == 11  # strictly the 11 settled games prior to 2026-12-25
    assert (
        wb["baseline"]["settled_count"]
        == wb["baseline"]["up_count"] + wb["baseline"]["down_count"]
    )
    assert all(r["norm_date"] < "2026-12-25" for r in wb["grid"]["rows"])

    # Same-night settled pair on 2026-12-18 (`0022600110` & `0022600111`):
    # `0022600110` MUST NOT leak into `0022600111`!
    auto_1218_b = smart.run_auto_for_target(
        profile_id=FULLNAME_PROFILE_ID,
        parquet_path=pq_fn,
        conn=None,
        tbl="",
        target_date="2026-12-18",
        chain_steps=base1_steps,
        min_samples=3,
        include_today=False,
        timeframe="FULL_NAME",
        target_game_id="0022600111",
    )
    assert all(r["date"] < "2026-12-18" for r in auto_1218_b["final_rows"])

    opt = smart.optimize_priority_columns(
        profile_id=FULLNAME_PROFILE_ID,
        parquet_path=pq_fn,
        conn=None,
        tbl="",
        min_samples=3,
        max_steps=4,
        timeframe="FULL_NAME",
    )
    assert opt["evaluated_candidates"] > 0
    assert len(opt["chains"]) > 0


# ---------------------------------------------------------------------------
# 5. Official NBA Results Updater Surgical 7-Cell Mutation (`gameStatus == 3`)
# ---------------------------------------------------------------------------
def test_nba_results_updater_surgical_7_cells_only(tmp_path: Path) -> None:
    storage = StorageManager(data_dir=tmp_path)
    eng = DuckDBEngine()
    smart = SmartNarrowingEngine()

    pending_games = [
        NBAScheduledGameInput(
            game_id="0022600501",
            home_tricode="LAL",
            away_tricode="BOS",
            start_time_utc=dt.datetime(2026, 12, 27, 1, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 26),
            game_status=1,
            game_status_text="8:00 pm ET",
        ),
        NBAScheduledGameInput(
            game_id="0022600502",
            home_tricode="PHX",
            away_tricode="DEN",
            start_time_utc=dt.datetime(2026, 12, 27, 2, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 26),
            game_status=1,
            game_status_text="9:00 pm ET",
        ),
        NBAScheduledGameInput(
            game_id="0022600503",
            home_tricode="NYK",
            away_tricode="MIA",
            start_time_utc=dt.datetime(2026, 12, 27, 0, 30, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 26),
            game_status=1,
            game_status_text="7:30 pm ET",
        ),
    ]
    for mode, pid in (("FULL_NAME", FULLNAME_PROFILE_ID), ("TRICODE", TRICODE_PROFILE_ID)):
        rows, meta = build_94col_dataset_for_games(pending_games, mode=mode)
        rows_to_parquet(rows, storage.parquet_path(pid), game_meta_list=meta)

    # Exact 7 surgically updated outcome cells in COLUMNS_94:
    #   index 2  (C:  DAILY PRIC  = s03)
    #   index 88 (CK: Open_Price  = s89)
    #   index 89 (CL: Close_Price = s90)
    #   index 90 (CM: Price_Change = s91)
    #   index 91 (CN: Return_Pct  = s92)
    #   index 92 (CO: Actual_Dir  = s93)
    #   index 93 (CP: Twin_Result = s94)
    seven_outcome_indices = {2, 88, 89, 90, 91, 92, 93}
    eighty_seven_astro_cols = [
        c.str_col for i, c in enumerate(COLUMNS_94) if i not in seven_outcome_indices
    ]
    assert len(eighty_seven_astro_cols) == 87

    before_snapshots: Dict[str, Dict[str, List[str]]] = {}
    for pid in (FULLNAME_PROFILE_ID, TRICODE_PROFILE_ID):
        tbl_before = pq.read_table(storage.parquet_path(pid))
        before_snapshots[pid] = {col: tbl_before[col].to_pylist() for col in eighty_seven_astro_cols}

    mock_scoreboard = {
        "scoreboard": {
            "gameDate": "2026-12-26",
            "games": [
                {
                    "gameId": "0022600501",
                    "gameStatus": 3,
                    "gameStatusText": "Final/OT",
                    "homeTeam": {"teamTricode": "LAL", "score": 128},
                    "awayTeam": {"teamTricode": "BOS", "score": 124},
                },
                {
                    "gameId": "0022600502",
                    "gameStatus": 2,  # Live Q3 -> MUST NOT SETTLE!
                    "gameStatusText": "Q3 04:12",
                    "homeTeam": {"teamTricode": "PHX", "score": 88},
                    "awayTeam": {"teamTricode": "DEN", "score": 91},
                },
                {
                    "gameId": "0022600503",
                    "gameStatus": 3,
                    "gameStatusText": "Final",
                    "homeTeam": {"teamTricode": "NYK", "score": 105},
                    "awayTeam": {"teamTricode": "MIA", "score": 112},
                },
            ],
        }
    }

    updater = NBAResultsUpdater(
        storage=storage,
        engine=eng,
        smart_engine=smart,
        feed_fetcher=lambda: (mock_scoreboard, None),
    )
    sync_res = updater.sync_prices(trigger="TEST")
    assert sync_res["ok"] is True
    assert sync_res["updated"] is True
    assert sync_res["newly_settled_count"] == 2

    for pid in (FULLNAME_PROFILE_ID, TRICODE_PROFILE_ID):
        tbl_after = pq.read_table(storage.parquet_path(pid))
        # Verify 100% bit-for-bit preservation of all 87 non-price columns!
        for col in eighty_seven_astro_cols:
            assert tbl_after[col].to_pylist() == before_snapshots[pid][col], (
                f"Non-price column {col} was mutated in {pid}!"
            )

        gids = tbl_after["game_id"].to_pylist()
        i1 = gids.index("0022600501")
        i2 = gids.index("0022600502")
        i3 = gids.index("0022600503")

        # Game 1: BOS 124 @ LAL 128 -> Home Win UP
        assert tbl_after["s89"].to_pylist()[i1] == "124"  # Open_Price = Away_Score
        assert tbl_after["s90"].to_pylist()[i1] == "128"  # Close_Price = Home_Score
        assert tbl_after["s91"].to_pylist()[i1] == "4"    # Price_Change = Home - Away
        assert tbl_after["s03"].to_pylist()[i1] == "4"    # DAILY PRIC = Home - Away
        assert tbl_after["s92"].to_pylist()[i1] == "252"  # Return_Pct = Home + Away
        assert tbl_after["s93"].to_pylist()[i1] == "UP"

        # Game 2: gameStatus == 2 -> strictly untouched PENDING!
        assert tbl_after["s93"].to_pylist()[i2] == "PENDING"
        assert tbl_after["s89"].to_pylist()[i2] == "PENDING"
        assert tbl_after["s90"].to_pylist()[i2] == "PENDING"

        # Game 3: MIA 112 @ NYK 105 -> Away Win DOWN
        assert tbl_after["s89"].to_pylist()[i3] == "112"
        assert tbl_after["s90"].to_pylist()[i3] == "105"
        assert tbl_after["s91"].to_pylist()[i3] == "-7"
        assert tbl_after["s03"].to_pylist()[i3] == "-7"
        assert tbl_after["s92"].to_pylist()[i3] == "217"
        assert tbl_after["s93"].to_pylist()[i3] == "DOWN"


# ---------------------------------------------------------------------------
# 6. End-to-End FastAPI API, Dual Mode Discovery Slots, Reports, Excel & Auth
# ---------------------------------------------------------------------------
def test_fastapi_clean_boot_endpoints_xlsx_roundtrip_and_auth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ASSET_CODE == "NBA"
    assert ASSET_NAME_FA == "بسکتبال NBA"
    assert ASSET_NAME_EN == "NBA Basketball"
    assert KALSHI_ENABLED is False
    assert DEFAULT_GOOGLE_SHEET_URL == ""
    assert PRICE_DECIMALS == 0
    assert MIN_VALID_PRICE_USD == 50.0
    assert MAX_VALID_PRICE_USD == 250.0

    monkeypatch.delenv("APP_PASSWORD", raising=False)
    app = create_app(data_dir=tmp_path)

    with TestClient(app) as client:
        # 1. Clean empty boot & health check
        health = client.get("/api/health").json()
        assert health["ok"] is True
        assert health["asset"] == "NBA"
        assert health["kalshi_enabled"] is False

        # Zero Kalshi routes exist
        assert client.get("/api/kalshi/status").status_code == 404
        assert client.get("/api/autopilot/status").status_code == 404

        profs = client.get("/api/profiles").json()
        assert profs["ok"] is True
        assert profs["active_audit"] is None
        for p in profs["profiles"]:
            assert p["spreadsheet_url"] == ""
            assert p["auto_sync_sheets"] is False

        teams_res = client.get("/api/nba/teams").json()
        assert teams_res["ok"] is True
        assert teams_res["count"] == 30

        # 2. Populate both FULL_NAME and TRICODE Parquet tables and test all 5 tabs' APIs
        games = _make_sample_nba_games()
        storage: StorageManager = app.state.storage
        for mode, pid in (("FULL_NAME", FULLNAME_PROFILE_ID), ("TRICODE", TRICODE_PROFILE_ID)):
            rows, meta = build_94col_dataset_for_games(games, mode=mode)
            rows_to_parquet(rows, storage.parquet_path(pid), game_meta_list=meta)

        aud_fn = client.get("/api/audit?timeframe=FULL_NAME").json()
        aud_tr = client.get("/api/audit?timeframe=TRICODE").json()
        assert aud_fn["audit"]["total_rows"] == 14
        assert aud_tr["audit"]["total_rows"] == 14

        # Independent Discovery 1 & Discovery 2 slots per mode
        custom_fn_steps = [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0, "enabled": True},
            {"col_key": "Channel_B_Score", "mode": "range", "tolerance": 15.5, "enabled": True},
        ]
        save_fn = client.post(
            "/api/priority-chains",
            json={
                "timeframe": "FULL_NAME",
                "chain_id": "fullname_discovery_1",
                "min_samples": 5,
                "steps": custom_fn_steps,
            },
        ).json()
        assert save_fn["ok"] is True
        assert save_fn["active_chain_id"] == "fullname_discovery_1"

        # TRICODE discovery slot 1 must remain completely independent (not overwritten by FULL_NAME)
        tr_chains = client.get("/api/priority-chains?timeframe=TRICODE").json()
        tr_disc1 = next(c for c in tr_chains["chains"] if c["id"] == "tricode_discovery_1")
        assert [s["col_key"] for s in tr_disc1["steps"]] != ["DAY", "Channel_B_Score"]

        # Clearing TRICODE discovery slot 1 sets is_empty=True while FULL_NAME discovery slot 1 stays intact
        clr_tr = client.post(
            "/api/priority-chains",
            json={"timeframe": "TRICODE", "delete_chain_id": "tricode_discovery_1"},
        ).json()
        tr_disc1_after = next(c for c in clr_tr["chains"] if c["id"] == "tricode_discovery_1")
        assert tr_disc1_after["is_empty"] is True
        fn_chains_after = client.get("/api/priority-chains?timeframe=FULL_NAME").json()
        fn_disc1_after = next(
            c for c in fn_chains_after["chains"] if c["id"] == "fullname_discovery_1"
        )
        assert fn_disc1_after["is_empty"] is False
        assert [s["col_key"] for s in fn_disc1_after["steps"]] == ["DAY", "Channel_B_Score"]

        # Tab 2: Nightly Signal Board & Suggested 3/3 Combo Candidates + Manual Tab 1 /api/manual/query
        man_q = json.dumps(
            {
                "profile_id": FULLNAME_PROFILE_ID,
                "timeframe": "FULL_NAME",
                "target_date": "2026-12-25",
                "target_game_id": "0022600402",
                "day_filter": "ALL",
                "include_today": False,
                "filters": [],
                "date_search": "",
                "page": 1,
                "page_size": 20,
                "full_columns": False,
                "extra_dropdown_cols": [],
            }
        )
        man_res = client.get("/api/manual/query", params={"q": man_q}).json()
        assert man_res["ok"] is True
        assert man_res["target_row"]["game_id"] == "0022600402"
        assert man_res["stats"]["total_rows"] == 11
        assert all(r["date"] < "2026-12-25" for r in man_res["rows"])

        board = client.get("/api/nba/nightly-board?target_date=2026-12-25").json()
        assert board["ok"] is True
        assert board["summary"]["total_games"] == 3
        assert set(board["combo_baskets"].keys()) == {"FULL_NAME", "TRICODE", "DUAL_3OF3"}

        # Tab 3: Weekly Historical Scorecard broken down by 3/3 & 2/3 + Upcoming PENDING
        wk_q = json.dumps(
            {
                "profile_id": FULLNAME_PROFILE_ID,
                "timeframe": "FULL_NAME",
                "window": "all",
                "min_samples": 3,
                "include_pending_52": True,
            }
        )
        wk_res = client.get("/api/weekly/schedule", params={"q": wk_q}).json()
        assert wk_res["ok"] is True
        assert "tier_3of3" in wk_res["summary"]
        assert "tier_2of3" in wk_res["summary"]

        # Tab 5: Direct Statistical Comparison FULL_NAME vs TRICODE, Combo Simulator & Report XLSX
        # (13 total settled games minus Opening Night 2026-11-05 which has 0 prior settled games = 12 walk-forward evaluated games)
        rep = client.get("/api/nba/analytics-report?window=all").json()
        assert rep["ok"] is True
        assert rep["has_both_modes"] is True
        assert rep["head_to_head"]["evaluated_settled_games"] == 12
        assert len(rep["teams_audit"]) == 30

        rep_xlsx = client.get("/api/reports/export.xlsx?window=all")
        assert rep_xlsx.status_code == 200
        assert rep_xlsx.content[:2] == b"PK"

        # Tab 1: 4-Sheet XLSX Export & Direct 94-Column XLSX Upload Roundtrip
        exp_q = json.dumps(
            {
                "profile_id": FULLNAME_PROFILE_ID,
                "timeframe": "FULL_NAME",
                "filters": [],
                "target_date": "2026-12-25",
                "target_game_id": "0022600403",
                "walk_forward": True,
                "daily_only": True,
            }
        )
        xlsx_resp = client.get("/api/export/xlsx", params={"q": exp_q})
        assert xlsx_resp.status_code == 200
        assert xlsx_resp.content[:2] == b"PK"

        create_p = client.post(
            "/api/profiles",
            json={
                "name": "NBA Custom Upload",
                "symbol": "NBA",
                "spreadsheet_url": "",
                "sheet_tab": "NBA_94",
                "gematria_mode": "FULL_NAME",
                "auto_sync": False,
            },
        ).json()
        custom_pid = create_p["profile"]["id"]

        wb_up = openpyxl.Workbook()
        ws_up = wb_up.active
        ws_up.title = "NBA_94"
        for row_vals in rows:
            ws_up.append(row_vals)
        buf = io.BytesIO()
        wb_up.save(buf)
        buf.seek(0)

        up_res = client.post(
            f"/api/datasets/{custom_pid}/upload",
            files={
                "file": (
                    "nba_94col.xlsx",
                    buf.getvalue(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        ).json()
        assert up_res["ok"] is True
        assert up_res["audit"]["columns_count"] == 94
        assert up_res["audit"]["total_rows"] == 14

        # 3. Optional APP_PASSWORD HMAC Cookie Security Gate
        monkeypatch.setenv("APP_PASSWORD", "test-nba-secret-2026")
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/schema").status_code == 401
        login_res = client.post("/api/auth/login", json={"password": "test-nba-secret-2026"})
        assert login_res.status_code == 200
        assert client.get("/api/schema").status_code == 200


# ---------------------------------------------------------------------------
# 7. 5-Season 113-Column Google Sheets Sync, Season Windows & Locked Base 1
# ---------------------------------------------------------------------------
def test_113col_5season_sheets_sync_windows_and_locked_base1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.asset_config import DEFAULT_FULLNAME_SHEET_TAB, DEFAULT_TRICODE_SHEET_TAB
    from backend.smart_narrowing import DEFAULT_TRICODE_PRIORITY_CHAINS

    # 1. Verify Silver formula is replaced by NBA team-centric Base 1 in both modes
    expected_base1_cols = [
        "DAY",
        "BCD_Phase",
        "Spread_Regime",
        "Ruler_Sync",
        "Channel_B_Score",
        "Channel_C_Score",
    ]
    assert [s["col_key"] for s in DEFAULT_FULLNAME_PRIORITY_CHAINS[0]["steps"]] == expected_base1_cols
    assert [s["col_key"] for s in DEFAULT_TRICODE_PRIORITY_CHAINS[0]["steps"]] == expected_base1_cols
    assert DEFAULT_FULLNAME_SHEET_TAB == "NBA_113COL_UPLOADER_FULLNAME"
    assert DEFAULT_TRICODE_SHEET_TAB == "NBA_113COL_UPLOADER_TRICODE"

    # Build a synthetic 5-season 113-column dataset spanning 2022-23..2026-27:
    #   - 8 historical games in 2022-23..2025-26 (including LAC at historical Crypto.com Arena in 2022-23)
    #   - 4 settled games in current season 2026-27 (including LAC at Intuit Dome)
    #   - 2 PENDING games in 2026-27
    multi_season_games: List[NBAScheduledGameInput] = [
        NBAScheduledGameInput(
            game_id="0022200001",
            home_tricode="LAC",
            away_tricode="LAL",
            start_time_utc=dt.datetime(2022, 10, 21, 2, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2022, 10, 20),
            game_status=3,
            game_status_text="Final",
            home_score=103,
            away_score=97,
        ),
        NBAScheduledGameInput(
            game_id="0022200102",
            home_tricode="BOS",
            away_tricode="PHI",
            start_time_utc=dt.datetime(2022, 11, 18, 0, 30, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2022, 11, 17),
            game_status=3,
            game_status_text="Final",
            home_score=126,
            away_score=117,
        ),
        NBAScheduledGameInput(
            game_id="0022300201",
            home_tricode="DEN",
            away_tricode="PHX",
            start_time_utc=dt.datetime(2023, 12, 8, 2, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2023, 12, 7),
            game_status=3,
            game_status_text="Final",
            home_score=118,
            away_score=111,
        ),
        NBAScheduledGameInput(
            game_id="0022300415",
            home_tricode="NYK",
            away_tricode="MIA",
            start_time_utc=dt.datetime(2024, 1, 26, 0, 30, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2024, 1, 25),
            game_status=3,
            game_status_text="Final",
            home_score=125,
            away_score=109,
        ),
        NBAScheduledGameInput(
            game_id="0022400111",
            home_tricode="GSW",
            away_tricode="DAL",
            start_time_utc=dt.datetime(2024, 11, 15, 3, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2024, 11, 14),
            game_status=3,
            game_status_text="Final",
            home_score=120,
            away_score=117,
        ),
        NBAScheduledGameInput(
            game_id="0022400512",
            home_tricode="MIL",
            away_tricode="IND",
            start_time_utc=dt.datetime(2025, 2, 7, 1, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2025, 2, 6),
            game_status=3,
            game_status_text="Final",
            home_score=112,
            away_score=119,
        ),
        NBAScheduledGameInput(
            game_id="0022500199",
            home_tricode="OKC",
            away_tricode="MIN",
            start_time_utc=dt.datetime(2025, 11, 21, 1, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2025, 11, 20),
            game_status=3,
            game_status_text="Final",
            home_score=116,
            away_score=108,
        ),
        NBAScheduledGameInput(
            game_id="0022500688",
            home_tricode="CLE",
            away_tricode="TOR",
            start_time_utc=dt.datetime(2026, 3, 6, 0, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 3, 5),
            game_status=3,
            game_status_text="Final",
            home_score=121,
            away_score=105,
        ),
        # Current Season 2026-27 (4 settled + 2 PENDING)
        NBAScheduledGameInput(
            game_id="0022600055",
            home_tricode="LAC",
            away_tricode="PHX",
            start_time_utc=dt.datetime(2026, 10, 30, 2, 30, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 10, 29),
            game_status=3,
            game_status_text="Final",
            home_score=115,
            away_score=109,
        ),
        NBAScheduledGameInput(
            game_id="0022600210",
            home_tricode="BOS",
            away_tricode="NYK",
            start_time_utc=dt.datetime(2026, 12, 4, 0, 30, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 3),
            game_status=3,
            game_status_text="Final",
            home_score=118,
            away_score=110,
        ),
        NBAScheduledGameInput(
            game_id="0022600350",
            home_tricode="LAL",
            away_tricode="GSW",
            start_time_utc=dt.datetime(2026, 12, 18, 3, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 17),
            game_status=3,
            game_status_text="Final",
            home_score=124,
            away_score=119,
        ),
        NBAScheduledGameInput(
            game_id="0022600401",
            home_tricode="DEN",
            away_tricode="DAL",
            start_time_utc=dt.datetime(2026, 12, 25, 2, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 24),
            game_status=3,
            game_status_text="Final",
            home_score=122,
            away_score=114,
        ),
        NBAScheduledGameInput(
            game_id="0022600501",
            home_tricode="MIA",
            away_tricode="ORL",
            start_time_utc=dt.datetime(2026, 12, 29, 0, 30, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 28),
            game_status=1,
            game_status_text="7:30 pm ET",
        ),
        NBAScheduledGameInput(
            game_id="0022600502",
            home_tricode="HOU",
            away_tricode="SAS",
            start_time_utc=dt.datetime(2026, 12, 29, 1, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 12, 28),
            game_status=1,
            game_status_text="8:00 pm ET",
        ),
    ]

    extra_19_headers = [
        "GAME_ID",
        "AWAY_TRICODE",
        "HOME_TRICODE",
        "MATCHUP",
        "ARENA_NAME",
        "ARENA_CITY",
        "ARENA_STATE",
        "ARENA_TZ",
        "ARENA_LAT",
        "ARENA_LON",
        "IS_NEUTRAL",
        "START_TIME_UTC",
        "START_TIME_LOCAL",
        "START_TIME_ET",
        "DEG1",
        "DEG2",
        "DEG3",
        "ASC_DEG",
        "MC_DEG",
    ]

    mock_tabs: Dict[str, List[List[str]]] = {}
    for mode, tab_name in (
        ("FULL_NAME", "NBA_113COL_UPLOADER_FULLNAME"),
        ("TRICODE", "NBA_113COL_UPLOADER_TRICODE"),
    ):
        rows_94, meta_list = build_94col_dataset_for_games(multi_season_games, mode=mode)
        rows_113: List[List[str]] = [list(rows_94[0]) + extra_19_headers]
        for idx, (r94, m) in enumerate(zip(rows_94[1:], meta_list)):
            r_copy = list(r94)
            # Explicitly inject 4-digit leading-zero GEO-FIG, Match_Score_Pct, Is_Same_Weekday & Twin_Result
            r_copy[18] = "0001" if idx % 2 == 0 else "0010"
            r_copy[66] = "SAME_DAY"
            r_copy[85] = "74.45"
            r_copy[87] = "62.50" if idx > 0 else "N/A"
            if r_copy[92] in ("UP", "DOWN"):
                r_copy[93] = "WIN" if idx % 2 == 0 else "LOSS"
            is_2022_lac = str(m["game_id"]) == "0022200001"
            extra_vals = [
                str(m["game_id"]),
                str(m["away_tricode"]),
                str(m["home_tricode"]),
                str(m["matchup"]),
                "Crypto.com Arena" if is_2022_lac else str(m["arena_name"]),
                "Los Angeles" if is_2022_lac else str(m["arena_city"]),
                str(m["arena_state"]),
                str(m["arena_tz"]),
                "34.0430" if is_2022_lac else str(m["arena_lat"]),
                "-118.2673" if is_2022_lac else str(m["arena_lon"]),
                "TRUE" if m.get("is_neutral") else "FALSE",
                str(m["start_time_utc"]),
                str(m["start_time_local"]),
                str(m["start_time_et"]),
                str(m["deg1"]),
                str(m["deg2"]),
                str(m["deg3"]),
                str(m["asc_deg"]),
                str(m["mc_deg"]),
            ]
            assert len(r_copy) + len(extra_vals) == 113
            rows_113.append(r_copy + extra_vals)
        mock_tabs[tab_name] = rows_113

    def _fake_fetch_sheet(
        spreadsheet_url_or_id: str, sheet_tab: str, gid=None, timeout_sec: float = 90.0
    ):
        assert "1TestSpreadsheetId5SeasonNBA113Cols" in spreadsheet_url_or_id
        assert sheet_tab in mock_tabs
        return mock_tabs[sheet_tab], "service_account_readonly"

    monkeypatch.setattr("backend.main.fetch_google_sheet_readonly", _fake_fetch_sheet)
    monkeypatch.delenv("APP_PASSWORD", raising=False)

    app = create_app(data_dir=tmp_path)
    with TestClient(app) as client:
        # Legacy 1-season endpoint must be removed (404 on GET; 404/405 on POST when SPA GET fallback is mounted)
        assert client.get("/api/nba/sync-season").status_code == 404
        assert client.post("/api/nba/sync-season", json={}).status_code in (404, 405)

        # Initial /api/sheets/config must be empty & auto_sync_sheets == False
        cfg0 = client.get("/api/sheets/config").json()
        assert cfg0["ok"] is True
        assert cfg0["sheets_config"]["spreadsheet_url"] == ""
        assert cfg0["sheets_config"]["auto_sync_sheets"] is False
        assert cfg0["sheets_config"]["fullname_tab"] == "NBA_113COL_UPLOADER_FULLNAME"
        assert cfg0["sheets_config"]["tricode_tab"] == "NBA_113COL_UPLOADER_TRICODE"

        # Save sheet URL into /app/data/sheets_config.json and trigger atomic dual-tab 113-col sync
        sync_resp = client.post(
            "/api/sheets/config",
            json={
                "spreadsheet_url": "https://docs.google.com/spreadsheets/d/1TestSpreadsheetId5SeasonNBA113Cols/edit",
                "fullname_tab": "NBA_113COL_UPLOADER_FULLNAME",
                "tricode_tab": "NBA_113COL_UPLOADER_TRICODE",
                "sync_now": True,
            },
        ).json()
        assert sync_resp["ok"] is True
        assert sync_resp["sync_result"]["synced"] is True
        assert sync_resp["sync_result"]["fullname_audit"]["total_rows"] == 14
        assert sync_resp["sync_result"]["fullname_audit"]["settled_rows"] == 12
        assert sync_resp["sync_result"]["fullname_audit"]["pending_rows"] == 2
        assert sync_resp["sync_result"]["tricode_audit"]["total_rows"] == 14

        # Also test direct header button endpoint POST /api/sheets/sync
        direct_sync = client.post("/api/sheets/sync", json={}).json()
        assert direct_sync["ok"] is True
        assert direct_sync["synced"] is True
        assert direct_sync["fullname_audit"]["total_rows"] == 14
        assert direct_sync["tricode_audit"]["total_rows"] == 14

        # Verify persisted /app/data/sheets_config.json
        sheets_json = json.loads((tmp_path / "sheets_config.json").read_text(encoding="utf-8"))
        assert sheets_json["spreadsheet_id"] == "1TestSpreadsheetId5SeasonNBA113Cols"
        assert sheets_json["auto_sync_sheets"] is False

        # Verify 113-col fidelity in Parquet: leading-zero GEO-FIG ("0001"/"0010"), Match_Score_Pct,
        # Twin_Result, 10-digit GAME_ID ("0022200001"), and time-aware LAC arena (Crypto.com Arena in 2022 vs Intuit Dome in 2026)
        storage: StorageManager = app.state.storage
        for pid in (FULLNAME_PROFILE_ID, TRICODE_PROFILE_ID):
            tbl = pq.read_table(storage.parquet_path(pid))
            gids = tbl["game_id"].to_pylist()
            assert gids[0] == "0022200001"
            idx_2022_lac = gids.index("0022200001")
            idx_2026_lac = gids.index("0022600055")
            assert tbl["arena_name"].to_pylist()[idx_2022_lac] == "Crypto.com Arena"
            assert tbl["arena_name"].to_pylist()[idx_2026_lac] == "Intuit Dome"
            assert tbl["s19"].to_pylist()[0] == "0001"
            assert tbl["s19"].to_pylist()[1] == "0010"
            assert tbl["s67"].to_pylist()[1] == "SAME_DAY"
            assert tbl["s86"].to_pylist()[1] == "74.45"
            assert tbl["s88"].to_pylist()[1] == "62.50"
            assert tbl["s94"].to_pylist()[1] == "LOSS"
            assert tbl["asc_deg"].to_pylist()[idx_2026_lac] > 0.0 or tbl["mc_deg"].to_pylist()[idx_2026_lac] > 0.0

        # Verify 5-season Walk-Forward windows: `season_2026_27` vs `all`
        rep_season = client.get("/api/nba/analytics-report?window=season_2026_27").json()
        rep_all = client.get("/api/nba/analytics-report?window=all").json()
        assert rep_season["ok"] is True
        assert rep_all["ok"] is True
        # In 2026-27 there are 4 settled games, and ALL 4 have 8+ prior settled games from 2022-26!
        assert rep_season["head_to_head"]["evaluated_settled_games"] == 4
        # Across all 5 seasons there are 12 settled games; game #1 (2022-10-20) has 0 prior settled games -> 11 evaluated
        assert rep_all["head_to_head"]["evaluated_settled_games"] == 11

        wk_season = client.post(
            "/api/weekly/schedule",
            json={"timeframe": "TRICODE", "window": "season_2026_27", "min_samples": 3},
        ).json()
        wk_all = client.post(
            "/api/weekly/schedule",
            json={"timeframe": "TRICODE", "window": "all", "min_samples": 3},
        ).json()
        assert wk_season["ok"] is True
        assert wk_all["ok"] is True
        assert wk_season["summary"]["settled_games"] == 4
        assert wk_all["summary"]["settled_games"] >= 11

        # Verify locked Base 1 save (`[🔒 ذخیره در پایه ۱]`) persists into priority_chains.json,
        # updates ens_ref3_aligned member #1, keeps TRICODE Base 1 untouched, and cannot be deleted!
        custom_b1_steps = [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0, "enabled": True},
            {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0, "enabled": True},
        ]
        save_b1 = client.post(
            "/api/priority-chains",
            json={
                "timeframe": "FULL_NAME",
                "chain_id": "nba-fullname-base-1",
                "min_samples": 3,
                "steps": custom_b1_steps,
            },
        ).json()
        assert save_b1["ok"] is True
        assert save_b1["active_chain_id"] == "nba-fullname-base-1"
        fn_b1 = next(c for c in save_b1["chains"] if c["id"] == "nba-fullname-base-1")
        assert fn_b1["is_custom_base1"] is True
        assert [s["col_key"] for s in fn_b1["steps"]] == ["DAY", "Ruler_Sync"]

        # TRICODE Base 1 must remain on the default 6-step NBA formula
        tr_state = client.get("/api/priority-chains?timeframe=TRICODE").json()
        tr_b1 = next(c for c in tr_state["chains"] if c["id"] == "nba-tricode-base-1")
        assert [s["col_key"] for s in tr_b1["steps"]] == expected_base1_cols

        # Deleting Base 1 must fail with HTTP 400
        del_b1_resp = client.post(
            "/api/priority-chains",
            json={"timeframe": "FULL_NAME", "delete_chain_id": "nba-fullname-base-1"},
        )
        assert del_b1_resp.status_code == 400

        # Evaluating ens_ref3_aligned on 2026-12-24 via /api/auto/run must use the newly saved Base 1 steps as Member #1
        eval_ens = client.post(
            "/api/auto/run",
            json={
                "timeframe": "FULL_NAME",
                "target_date": "2026-12-24",
                "target_game_id": "0022600401",
                "chain_id": "ens_ref3_aligned",
                "min_samples": 3,
            },
        ).json()
        assert eval_ens["ok"] is True
        assert eval_ens["is_ensemble"] is True
        assert eval_ens["ensemble"]["members"][0]["chain_id"] == "nba-fullname-base-1"
        assert "Ruler_Sync" in eval_ens["ensemble"]["members"][0]["name"]
        assert eval_ens["formula_consensus"]["formulas"][0]["chain_id"] == "nba-fullname-base-1"
        assert "Ruler_Sync" in eval_ens["formula_consensus"]["formulas"][0]["name"]


def test_leak_free_pregame_winpct_diff_and_signal_gates(tmp_path: Path) -> None:
    import datetime as dt
    import openpyxl

    from backend.ingestion import rows_to_parquet
    from backend.nba_astro_builder import NBAScheduledGameInput, build_94col_dataset_for_games
    from backend.nba_autopsy_gates import (
        ARENA_POLARITY_REQUIRED_COLS,
        TEAM_MATCHUP_REQUIRED_COLS,
        evaluate_signal_gates,
    )
    from backend.schema import COLUMNS_94
    from backend.smart_narrowing import SmartNarrowingEngine

    assert len(COLUMNS_94) == 94

    # 1. Direct unit verification of Mandatory NO_TRADE = 0 (100.0% Coverage) + Analytical Metadata Flags
    pg_strong_home = {
        "home_games": 6,
        "away_games": 6,
        "home_record": "5-1",
        "away_record": "1-5",
        "home_win_pct": 83.33,
        "away_win_pct": 16.67,
        "win_pct_diff": 66.66,
    }
    # Upset bet on weak Away (`DOWN`) against +66.66% stronger Home -> still ACTIONABLE (NO_TRADE=0), mismatch flagged as analytical metadata
    g_veto = evaluate_signal_gates("DOWN", is_3of3=True, confidence_pct=75.0, pregame_info=pg_strong_home)
    assert g_veto["signal_status"] == "ACTIONABLE"
    assert g_veto["is_actionable"] is True
    assert g_veto["no_trade"] is False
    assert g_veto["is_mismatch_veto"] is False
    assert g_veto["is_mismatch_note"] is True

    # Pro-stronger bet on Home (`UP`) with 3/3 and 75% purity -> ACTIONABLE
    g_act = evaluate_signal_gates("UP", is_3of3=True, confidence_pct=75.0, pregame_info=pg_strong_home)
    assert g_act["signal_status"] == "ACTIONABLE"
    assert g_act["is_actionable"] is True
    assert g_act["no_trade"] is False
    assert g_act["is_mismatch_veto"] is False

    # 2/3 consensus -> ACTIONABLE (NO_TRADE=0), analytical is_weak_2of3 metadata preserved
    g_w2 = evaluate_signal_gates("UP", is_3of3=False, confidence_pct=75.0, pregame_info=pg_strong_home)
    assert g_w2["signal_status"] == "ACTIONABLE"
    assert g_w2["is_actionable"] is True
    assert g_w2["no_trade"] is False
    assert g_w2["is_weak_2of3"] is True

    # Purity < 62% -> ACTIONABLE (NO_TRADE=0), analytical is_low_purity metadata preserved
    g_lp = evaluate_signal_gates("UP", is_3of3=True, confidence_pct=60.0, pregame_info=pg_strong_home)
    assert g_lp["signal_status"] == "ACTIONABLE"
    assert g_lp["is_actionable"] is True
    assert g_lp["no_trade"] is False
    assert g_lp["is_low_purity"] is True

    # Early season (< 5 games played) -> ACTIONABLE and never flags mismatch
    pg_early = {**pg_strong_home, "home_games": 4, "away_games": 6}
    g_early = evaluate_signal_gates("DOWN", is_3of3=True, confidence_pct=75.0, pregame_info=pg_early)
    assert g_early["is_actionable"] is True
    assert g_early["no_trade"] is False
    assert g_early["is_mismatch_veto"] is False

    # 2. Intra-season zero-leakage & season-boundary reset check
    games = []
    # 5 prior dates in 2025-26 where BOS wins every game (5-0) and DET loses every game (0-5)
    for i in range(5):
        d_cur = dt.date(2025, 10, 25) + dt.timedelta(days=i * 2)
        games.append(
            NBAScheduledGameInput(
                game_id=f"002250010{i}",
                home_tricode="BOS",
                away_tricode="NYK",
                start_time_utc=dt.datetime(d_cur.year, d_cur.month, d_cur.day, 23, 30, tzinfo=dt.timezone.utc),
                game_date_et=d_cur,
                game_status=3,
                home_score=118,
                away_score=102,
            )
        )
        games.append(
            NBAScheduledGameInput(
                game_id=f"002250020{i}",
                home_tricode="CLE",
                away_tricode="DET",
                start_time_utc=dt.datetime(d_cur.year, d_cur.month, d_cur.day, 23, 0, tzinfo=dt.timezone.utc),
                game_date_et=d_cur,
                game_status=3,
                home_score=115,
                away_score=99,
            )
        )

    # Same-night pair on 2025-11-15: BOS vs DET AND BOS vs MIA (testing zero same-night leakage)
    games.append(
        NBAScheduledGameInput(
            game_id="0022500301",
            home_tricode="BOS",
            away_tricode="DET",
            start_time_utc=dt.datetime(2025, 11, 15, 22, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2025, 11, 15),
            game_status=3,
            home_score=124,
            away_score=100,
        )
    )
    games.append(
        NBAScheduledGameInput(
            game_id="0022500302",
            home_tricode="MIA",
            away_tricode="BOS",
            start_time_utc=dt.datetime(2025, 11, 16, 1, 0, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2025, 11, 15),
            game_status=3,
            home_score=101,
            away_score=112,
        )
    )
    # New season 2026-27 opener on 2026-10-22: BOS and DET records MUST reset to 0-0!
    games.append(
        NBAScheduledGameInput(
            game_id="0022600001",
            home_tricode="BOS",
            away_tricode="DET",
            start_time_utc=dt.datetime(2026, 10, 22, 23, 30, tzinfo=dt.timezone.utc),
            game_date_et=dt.date(2026, 10, 22),
            game_status=3,
            home_score=114,
            away_score=106,
        )
    )

    rows_tr, meta_tr = build_94col_dataset_for_games(games, mode="TRICODE")
    pq_tr = tmp_path / "nba_tricode.parquet"
    rows_to_parquet(rows_tr, pq_tr, source_label="test_pregame", game_meta_list=meta_tr)

    smart = SmartNarrowingEngine()
    idx_ds = smart._get_indexed("nba_tricode", pq_tr, timeframe="TRICODE")

    pos_301 = idx_ds.game_id_to_pos["0022500301"]
    pos_302 = idx_ds.game_id_to_pos["0022500302"]
    pg_301 = idx_ds.pregame_records[pos_301]
    pg_302 = idx_ds.pregame_records[pos_302]

    # Before 2025-11-15: BOS is 5-0 (100.0%), DET is 0-5 (0.0%), diff = +100.0, and same-night game 301 does NOT leak into 302!
    assert pg_301["home_record"] == "5-0"
    assert pg_301["away_record"] == "0-5"
    assert pg_301["win_pct_diff"] == 100.0
    assert pg_301["both_min5_games"] is True
    assert pg_302["away_record"] == "5-0"

    # On 2026-10-22 (new season 2026-27): BOS and DET must reset strictly to 0-0
    pos_new_season = idx_ds.game_id_to_pos["0022600001"]
    pg_new = idx_ds.pregame_records[pos_new_season]
    assert pg_new["season"] == "2026-27"
    assert pg_new["home_record"] == "0-0"
    assert pg_new["away_record"] == "0-0"
    assert pg_new["both_min5_games"] is False

    # 3. Also test OOS Optimizer early AR..AZ + Arena Polarity constraint & 5-sheet export via FastAPI TestClient
    rows_fn, meta_fn = build_94col_dataset_for_games(games, mode="FULL_NAME")
    app = create_app(data_dir=tmp_path)
    rows_to_parquet(rows_fn, tmp_path / "nba_fullname.parquet", source_label="test_fn", game_meta_list=meta_fn)
    rows_to_parquet(rows_tr, tmp_path / "nba_tricode.parquet", source_label="test_tr", game_meta_list=meta_tr)

    with TestClient(app) as client:
        g_cfg0 = client.get("/api/gates/config").json()
        assert g_cfg0["ok"] is True
        assert g_cfg0["gates_config"]["min_purity_pct"] == 62.0
        assert g_cfg0["gates_config"]["mismatch_threshold_pct"] == 20.0

        g_cfg1 = client.post(
            "/api/gates/config",
            json={"min_purity_pct": 65.0, "mismatch_threshold_pct": 25.0},
        ).json()
        assert g_cfg1["ok"] is True
        assert g_cfg1["gates_config"]["min_purity_pct"] == 65.0
        assert g_cfg1["gates_config"]["mismatch_threshold_pct"] == 25.0

        opt_res = client.post(
            "/api/optimizer/optimize",
            json={
                "timeframe": "TRICODE",
                "min_samples": 2,
                "max_steps": 4,
                "require_day_first": False,
                "enforce_matchup_early": True,
                "target_window": "train_2022_26",
            },
        ).json()
        assert opt_res["ok"] is True
        assert opt_res["is_oos_discovery"] is True
        assert opt_res["enforce_matchup_early"] is True
        assert len(opt_res["chains"]) > 0
        for cand in opt_res["chains"]:
            first3 = {s["col_key"] for s in cand["steps"][:3]}
            assert bool(first3 & TEAM_MATCHUP_REQUIRED_COLS), f"Missing AR..AZ in steps[:3]: {first3}"
            assert bool(first3 & ARENA_POLARITY_REQUIRED_COLS), f"Missing Arena Polarity in steps[:3]: {first3}"

        rep = client.get("/api/nba/analytics-report?window=all").json()
        assert rep["ok"] is True
        assert "actionable" in rep["head_to_head"]["tricode"]
        assert "no_trade" in rep["head_to_head"]["tricode"]
        assert rep["loss_autopsy"] is not None
        assert "pattern1_all_5seasons" in rep["loss_autopsy"]
        assert "pattern2_same_night_clone_trap" in rep["loss_autopsy"]
        assert "pattern3_regimes_5seasons" in rep["loss_autopsy"]
        assert "pattern4_all_5seasons" in rep["loss_autopsy"]

        xlsx_resp = client.get("/api/reports/export.xlsx?window=all")
        assert xlsx_resp.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
        assert "Loss_Autopsy_5Season" in wb.sheetnames




# ---------------------------------------------------------------------------
# 8. 5-Mode Isolation, Leading-Zero Fidelity (`0110` / `0022600462`),
#    Symmetric `sign_range` (Zero OOS Leakage), `Spread_C_vs_B` Removal + `Net_BCD_Total`,
#    `IDX_5_FORM` Zero Leakage, and 100% Coverage (`NO_TRADE == 0`, `Tier1+2+3 == N`)
# ---------------------------------------------------------------------------
def _build_differential_multi_season_rows() -> tuple[List[List[str]], List[NBAScheduledGameInput]]:
    """Build a realistic multi-season differential dataset (24 Train games < 2026-10-01, 6 OOS settled, 3 PENDING)."""
    teams_cycle = ["BOS", "LAL", "DEN", "NYK", "GSW", "MIA", "PHX", "CLE"]
    games: List[NBAScheduledGameInput] = []

    # 24 Train games across 2022-23 .. 2025-26 (< 2026-10-01)
    base_dates_train = [
        dt.date(2023, 1, 10) + dt.timedelta(days=i * 12) for i in range(12)
    ] + [
        dt.date(2025, 11, 1) + dt.timedelta(days=i * 4) for i in range(12)
    ]
    for idx, g_dt in enumerate(base_dates_train):
        h_tri = teams_cycle[idx % len(teams_cycle)]
        a_tri = teams_cycle[(idx + 3) % len(teams_cycle)]
        # Make BOS & DEN strong home winners, MIA/CLE road upsets
        home_wins = (idx % 3 != 0)
        h_sc = 119 if home_wins else 104
        a_sc = 106 if home_wins else 115
        gid = f"2250{idx + 100:04d}"  # intentionally 8 digits without leading zeros to test 10-digit zfill!
        games.append(
            NBAScheduledGameInput(
                game_id=gid,
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=dt.datetime(g_dt.year, g_dt.month, g_dt.day, 23, 30, tzinfo=dt.timezone.utc),
                game_date_et=g_dt,
                game_status=3,
                game_status_text="Final",
                home_score=h_sc,
                away_score=a_sc,
            )
        )

    # 6 Blind OOS settled games in 2026-27 (>= 2026-10-01), including Back-to-Back (1 day rest) and same-night pair
    oos_specs = [
        ("22600451", "BOS", "NYK", dt.date(2026, 12, 18), 0, 122, 108),
        ("22600452", "NYK", "LAL", dt.date(2026, 12, 19), 1, 103, 114),  # NYK on B2B (1 day rest)!
        ("22600453", "DEN", "PHX", dt.date(2026, 12, 22), 2, 118, 110),
        ("22600454", "GSW", "MIA", dt.date(2026, 12, 26), 2, 115, 109),
        ("22600460", "BOS", "CLE", dt.date(2026, 12, 28), 0, 124, 107),  # same-night game 1 on 12-28
        ("22600461", "CLE", "DEN", dt.date(2026, 12, 28), 2, 101, 116),  # same-night game 2 on 12-28
    ]
    for gid, h_tri, a_tri, g_dt, hr_off, h_sc, a_sc in oos_specs:
        games.append(
            NBAScheduledGameInput(
                game_id=gid,
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=dt.datetime(g_dt.year, g_dt.month, g_dt.day, 23, 0, tzinfo=dt.timezone.utc)
                + dt.timedelta(hours=hr_off),
                game_date_et=g_dt,
                game_status=3,
                game_status_text="Final",
                home_score=h_sc,
                away_score=a_sc,
            )
        )

    # 3 Upcoming PENDING games on 2026-12-29 (tonight) in shuffled order to verify tip-off sorting
    pending_specs = [
        ("22600464", "LAL", "GSW", dt.date(2026, 12, 29), dt.datetime(2026, 12, 30, 3, 0, tzinfo=dt.timezone.utc)),
        ("22600462", "BOS", "MIA", dt.date(2026, 12, 29), dt.datetime(2026, 12, 30, 0, 30, tzinfo=dt.timezone.utc)),
        ("22600463", "DEN", "NYK", dt.date(2026, 12, 29), dt.datetime(2026, 12, 30, 1, 30, tzinfo=dt.timezone.utc)),
    ]
    for gid, h_tri, a_tri, g_dt, tip_utc in pending_specs:
        games.append(
            NBAScheduledGameInput(
                game_id=gid,
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=tip_utc,
                game_date_et=g_dt,
                game_status=1,
                game_status_text="Scheduled",
            )
        )

    rows_94, meta_list = build_94col_dataset_for_games(games, mode="FULL_NAME")
    extra_19_headers = [
        "GAME_ID", "AWAY_TRICODE", "HOME_TRICODE", "MATCHUP",
        "ARENA_NAME", "ARENA_CITY", "ARENA_STATE", "ARENA_TZ",
        "ARENA_LAT", "ARENA_LON", "IS_NEUTRAL", "START_TIME_UTC",
        "START_TIME_LOCAL", "START_TIME_ET", "DEG1", "DEG2", "DEG3",
        "ASC_DEG", "MC_DEG",
    ]
    rows_113: List[List[str]] = [list(rows_94[0]) + extra_19_headers]

    # Inject signed positive/negative/zero differential values around 0 into differential columns!
    signed_diff_offsets = [-9.5, -3.2, 0.0, 2.8, 8.75, -6.4, 4.1, 11.2]
    for idx, (r94, m) in enumerate(zip(rows_94[1:], meta_list)):
        rc = list(r94)
        sv = signed_diff_offsets[idx % len(signed_diff_offsets)]
        # Make positive differential correlate with UP and negative correlate with DOWN
        if rc[92] == "UP" and sv < 0:
            sv = abs(sv)
        elif rc[92] == "DOWN" and sv > 0:
            sv = -abs(sv)

        rc[18] = "110" if idx % 2 == 0 else "0011"  # '110' must normalize to '0110'!
        rc[28] = f"{sv:.2f}"          # col 29: Fire_Score
        rc[39] = f"{sv * 0.8:.2f}"    # col 40: Yang_Polarity
        rc[41] = f"{sv * 1.1:.2f}"    # col 42: Net_Polarity
        rc[43] = f"{sv * 1.5:.2f}"    # col 44: Channel_B_Score
        rc[45] = f"{sv * 1.2:.2f}"    # col 46: Channel_C_Score
        rc[47] = f"{sv * 0.5:.2f}"    # col 48: Channel_D_Score
        rc[50] = f"{sv * 0.3:.2f}"    # col 51: Spread_C_vs_B (must be EXCLUDED in differential modes!)
        rc[62] = f"{sv * 0.9:.2f}"    # col 63: Harmony_Ratio
        rc[71] = f"{sv * 0.7:.2f}"    # col 72: Fast5_Net
        rc[74] = f"{sv * 0.6:.2f}"    # col 75: Outer5_Net
        rc[84] = f"{sv * 2.2:.2f}"    # col 85: Astro_Power_Raw

        extra_vals = [
            str(m["game_id"]),  # e.g. '22600462' -> must become 10-digit '0022600462'
            str(m["away_tricode"]),
            str(m["home_tricode"]),
            str(m["matchup"]),
            str(m["arena_name"]),
            str(m["arena_city"]),
            str(m["arena_state"]),
            str(m["arena_tz"]),
            str(m["arena_lat"]),
            str(m["arena_lon"]),
            "FALSE",
            str(m["start_time_utc"]),
            str(m["start_time_local"]),
            str(m["start_time_et"]),
            str(m["deg1"]),
            str(m["deg2"]),
            str(m["deg3"]),
            str(m["asc_deg"]),
            str(m["mc_deg"]),
        ]
        rows_113.append(rc + extra_vals)
    return rows_113, games


def test_5mode_isolation_leading_zeros_sign_range_idx5_and_100pct_3tier(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import copy
    from backend.asset_config import DATASET_MODE_SPECS, DATASET_MODES, DEFAULT_DATASET_MODE
    from backend.nba_autopsy_gates import DIFFERENTIAL_TEAM_PLAYER_COLS
    from backend.schema import DIFFERENTIAL_EXCLUDED_COL_KEYS, NET_BCD_TOTAL_SPEC, resolve_column

    assert DEFAULT_DATASET_MODE == "PLAYER_J1"
    assert DATASET_MODES == ("PLAYER_J1", "SCENARIO_C", "SCENARIO_B", "FULL_NAME", "TRICODE")

    rows_113_diff, _ = _build_differential_multi_season_rows()
    # Create a 94-col fallback sheet for SCENARIO_B to verify primary 113-col -> fallback 94-col resolution + metadata enrichment!
    rows_94_fallback = [r[:94] for r in rows_113_diff]

    mock_sheet_tabs: Dict[str, List[List[str]]] = {
        "NBA_113COL_UPLOADER_PLAYER_J1": rows_113_diff,
        "NBA_113COL_UPLOADER_SCENARIO_C": rows_113_diff,
        # Intentionally omit NBA_113COL_UPLOADER_SCENARIO_B so fallback NBA_94COL_SCENARIO_B is exercised!
        "NBA_94COL_SCENARIO_B": rows_94_fallback,
        "NBA_113COL_UPLOADER_FULLNAME": rows_113_diff,
        "NBA_113COL_UPLOADER_TRICODE": rows_113_diff,
    }

    def _mock_readonly_fetch(
        spreadsheet_url_or_id: str, sheet_tab: str, gid=None, timeout_sec: float = 90.0
    ):
        if sheet_tab not in mock_sheet_tabs:
            raise RuntimeError(f"Tab {sheet_tab} not found")
        return copy.deepcopy(mock_sheet_tabs[sheet_tab]), "service_account_readonly"

    monkeypatch.setattr("backend.main.fetch_google_sheet_readonly", _mock_readonly_fetch)
    monkeypatch.delenv("APP_PASSWORD", raising=False)

    app = create_app(data_dir=tmp_path)
    storage: StorageManager = app.state.storage
    smart: SmartNarrowingEngine = app.state.smart_engine

    # 1. Verify 5 isolated Parquet paths and 5 isolated formula JSON files on /app/data
    pq_paths = {m: storage.parquet_path(DATASET_MODE_SPECS[m]["profile_id"]) for m in DATASET_MODES}
    chain_files = {m: storage.mode_chains_file(m) for m in DATASET_MODES}
    assert len(set(pq_paths.values())) == 5
    assert len(set(chain_files.values())) == 5
    for m in DATASET_MODES:
        assert chain_files[m].exists(), f"Missing isolated chain file for {m}"

    with TestClient(app) as client:
        # Save spreadsheet URL and trigger unified 5-tab sync (`POST /api/sheets/sync-all`)
        client.post(
            "/api/sheets/config",
            json={"spreadsheet_url": "https://docs.google.com/spreadsheets/d/1Prod5ModesTestSheet/edit"},
        )
        sync_all = client.post("/api/sheets/sync-all", json={"reconcile_nba_cdn": False}).json()
        assert sync_all["ok"] is True
        assert set(sync_all["synced_modes"]) == set(DATASET_MODES)
        assert sync_all["per_mode_summaries"]["SCENARIO_B"]["used_tab"] == "NBA_94COL_SCENARIO_B"

        # 2. Verify leading-zero preservation for 4-digit GEO-FIG ('0110') & 10-digit GAME_ID ('0022600462') across ALL 5 modes (including 94-col fallback SCENARIO_B!)
        for m in DATASET_MODES:
            tbl = pq.read_table(pq_paths[m])
            gids = tbl["game_id"].to_pylist()
            geos = tbl["s19"].to_pylist()
            assert "0022600462" in gids, f"10-digit leading zero GAME_ID lost in {m}: {gids[-3:]}"
            assert all(len(g) == 10 and g.startswith("00") for g in gids)
            assert geos[0] == "0110", f"4-digit leading zero GEO-FIG lost in {m}: {geos[0]}"

        # 3. Verify complete formula isolation across all 5 modes
        client.post(
            "/api/priority-chains",
            json={
                "timeframe": "PLAYER_J1",
                "chain_id": "player_j1_discovery_1",
                "min_samples": 3,
                "steps": [
                    {"col_key": "Net_BCD_Total", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                    {"col_key": "Channel_C_Score", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
                ],
            },
        )
        sc_chains = client.get("/api/priority-chains?timeframe=SCENARIO_C").json()
        sc_d1 = next(c for c in sc_chains["chains"] if c["id"] == "scenario_c_discovery_1")
        assert [s["col_key"] for s in sc_d1["steps"]] != ["Net_BCD_Total", "Channel_C_Score"]

        # 4. Verify Symmetric `sign_range` Binning (<0 and >0 NEVER share a bin), `Net_BCD_Total`,
        #    `Spread_C_vs_B` exclusion, and Train-only (< 2026-10-01) quantile lock!
        idx_pj1 = smart._get_indexed("nba_player_j1", pq_paths["PLAYER_J1"], timeframe="PLAYER_J1")
        assert idx_pj1.is_differential is True

        # Verify Net_BCD_Total == Channel_B_Score + Channel_C_Score + Channel_D_Score
        for pos in range(idx_pj1.total_daily):
            b_v = idx_pj1.num_by_col[44][pos] or 0.0
            c_v = idx_pj1.num_by_col[46][pos] or 0.0
            d_v = idx_pj1.num_by_col[48][pos] or 0.0
            assert pytest.approx(idx_pj1.num_by_col[NET_BCD_TOTAL_SPEC.index][pos], abs=1e-4) == (b_v + c_v + d_v)

        # Verify negative (<0), zero (==0), and positive (>0) rows NEVER share a `sign_range` bitmask
        col_b_spec = resolve_column("Channel_B_Score")
        neg_positions = [p for p in idx_pj1.settled_positions if (idx_pj1.num_by_col[44][p] or 0.0) < -1e-6]
        pos_positions = [p for p in idx_pj1.settled_positions if (idx_pj1.num_by_col[44][p] or 0.0) > 1e-6]
        zero_positions = [p for p in idx_pj1.settled_positions if abs(idx_pj1.num_by_col[44][p] or 0.0) <= 1e-9]
        assert neg_positions and pos_positions and zero_positions

        for tol_test in (0.0, 0.33, 50.0):  # Even huge tolerance ±50.0 must NEVER cross 0!
            m_neg, _, b_neg = smart._step_match_mask_for_day(idx_pj1, col_b_spec, neg_positions[0], "sign_range", tol_test)
            m_pos, _, b_pos = smart._step_match_mask_for_day(idx_pj1, col_b_spec, pos_positions[0], "sign_range", tol_test)
            m_zero, _, _ = smart._step_match_mask_for_day(idx_pj1, col_b_spec, zero_positions[0], "sign_range", tol_test)
            assert (m_neg & m_pos) == 0, f"Negative and positive shared a bin at tol={tol_test}!"
            assert (m_neg & m_zero) == 0, f"Negative and zero shared a bin at tol={tol_test}!"
            assert (m_pos & m_zero) == 0, f"Positive and zero shared a bin at tol={tol_test}!"
            if b_neg is not None:
                assert b_neg[1] < 0.0
            if b_pos is not None:
                assert b_pos[0] > 0.0

        # Verify Spread_C_vs_B and Spread_Regime are excluded in differential modes
        col_defs_pj1 = smart.get_column_default_tolerances("nba_player_j1", pq_paths["PLAYER_J1"], timeframe="PLAYER_J1")
        for excl_key in DIFFERENTIAL_EXCLUDED_COL_KEYS:
            assert col_defs_pj1[excl_key]["eligible"] is False
        assert col_defs_pj1["Net_BCD_Total"]["eligible"] is True
        assert col_defs_pj1["Net_BCD_Total"]["mode"] == "sign_range"

        # Verify Train-only (< 2026-10-01) quantile & IDX_5_FORM lock: mutating OOS (>= 2026-10-01) values by 10,000x
        # MUST NOT alter sign_quantiles or Train IDX_5_FORM / Tier thresholds!
        q_before = copy.deepcopy(idx_pj1.sign_quantiles[44])
        wf_before = client.get("/api/nba/walkforward-dashboard?dataset_mode=PLAYER_J1&decision_engine_mode=HYBRID_ASTRO_FORM").json()

        mutated_rows = copy.deepcopy(rows_113_diff)
        for r_i in range(1, len(mutated_rows)):
            # Column 21 (index 20) is ISO date
            if mutated_rows[r_i][20] >= "2026-10-01":
                mutated_rows[r_i][43] = "9999.99"  # Extreme OOS Channel_B_Score mutation
        pq_mut = tmp_path / "mutated_oos_check.parquet"
        rows_to_parquet(mutated_rows, pq_mut, dataset_mode="PLAYER_J1")
        idx_mut = smart._get_indexed("mut_check", pq_mut, timeframe="PLAYER_J1")
        assert idx_mut.sign_quantiles[44] == q_before, "OOS rows leaked into Train-locked sign_quantiles!"

        # 5. Verify Out-of-Sample Discovery & Lock (`POST /api/optimizer/discover-lock`)
        disc_res = client.post(
            "/api/optimizer/discover-lock",
            json={"mode": "PLAYER_J1", "min_samples": 3, "max_steps": 5},
        ).json()
        assert disc_res["ok"] is True
        assert disc_res["selection_bias"] == 0
        pj1_locked = disc_res["results_by_mode"]["PLAYER_J1"]["locked_slots"]
        for slot_name, slot_info in pj1_locked.items():
            step_cols = [s["col_key"] for s in slot_info["steps"]]
            assert "Spread_C_vs_B" not in step_cols
            assert "Spread_Regime" not in step_cols
            early_diff = [c for c in step_cols[:3] if c in DIFFERENTIAL_TEAM_PLAYER_COLS]
            assert len(early_diff) >= 2, f"Expected >=2 differential cols in steps[:3] of {slot_name}, got {step_cols}"

        # 6. Verify IDX_5_FORM Zero Same-Night Leakage & B2B Detection + 100% Coverage (`NO_TRADE == 0`, `Tier1+2+3 == N`)
        coordinator = app.state.decision_coordinator
        bundle = coordinator._evaluate_full_dataset(
            storage=storage,
            smart_engine=smart,
            mode="PLAYER_J1",
            profile_id="nba_player_j1",
            parquet_path=pq_paths["PLAYER_J1"],
        )
        ds_b = bundle["idx_ds"]
        # Same-night games on 2026-12-28: `0022600460` (BOS vs CLE, CLE loses) and `0022600461` (DEN @ CLE):
        # CLE's earlier game on 2026-12-28 MUST NOT leak into CLE's second game on 2026-12-28 or mark it as B2B!
        pos_460 = ds_b.game_id_to_pos["0022600460"]
        pos_461 = ds_b.game_id_to_pos["0022600461"]
        f_460 = bundle["per_game_form_meta"][pos_460]
        f_461 = bundle["per_game_form_meta"][pos_461]
        assert f_460["away_pyth_pct"] == f_461["home_pyth_pct"], "Same-night game leaked into IDX_5_FORM Pythagorean!"
        assert f_461["home_is_b2b"] is False

        # B2B check: NYK played on 2026-12-18 (`0022600451`) and again on 2026-12-19 (`0022600452` = 1 day rest -> B2B!)
        pos_452 = ds_b.game_id_to_pos["0022600452"]
        f_452 = bundle["per_game_form_meta"][pos_452]
        assert f_452["home_rest_days"] == 1
        assert f_452["home_is_b2b"] is True

        # Check all 3 Decision Engine Modes (`HYBRID_ASTRO_FORM`, `PURE_ASTRO_94`, `CONTROL_FORM_ONLY`)
        for eng_mode in ("HYBRID_ASTRO_FORM", "PURE_ASTRO_94", "CONTROL_FORM_ONLY"):
            sw = client.post("/api/decision-engine", json={"decision_engine_mode": eng_mode}).json()
            assert sw["ok"] is True and sw["decision_engine_mode"] == eng_mode

            dash = client.get(f"/api/nba/walkforward-dashboard?dataset_mode=PLAYER_J1&decision_engine_mode={eng_mode}").json()
            assert dash["ok"] is True and dash["has_data"] is True
            assert dash["no_trade_count"] == 0
            assert dash["coverage_pct"] == 100.0
            assert len(dash["windows"]) == 5

            for w in dash["windows"]:
                assert w["no_trade_count"] == 0
                assert w["n_predicted"] == w["n_settled"]
                t1_n = w["tiers"]["TIER_1"]["total"]
                t2_n = w["tiers"]["TIER_2"]["total"]
                t3_n = w["tiers"]["TIER_3"]["total"]
                assert t1_n + t2_n + t3_n == w["n_settled"]
                assert w["home_up"]["predicted"] + w["away_down"]["predicted"] == w["n_settled"]
                if w["window_key"] == "train_2022_26":
                    assert w["tiers"]["TIER_1"]["share_pct"] >= 20.0
                    assert w["tiers"]["TIER_2"]["share_pct"] >= 20.0
                    assert w["tiers"]["TIER_3"]["share_pct"] >= 20.0

            # Verify Upcoming PENDING Decision Desk (sorted by tip-off UTC: 0022600462 -> 0022600463 -> 0022600464)
            p_games = dash["pending_games"]
            assert [g["game_id"] for g in p_games] == ["0022600462", "0022600463", "0022600464"]
            for pg in p_games:
                assert pg["no_trade"] is False
                assert pg["predicted_dir"] in ("UP", "DOWN")
                assert pg["tier_key"] in ("TIER_1", "TIER_2", "TIER_3")
                assert 1 <= pg["fair_cents"] <= 99
                assert pg["fair_up_cents"] + pg["fair_down_cents"] == 100


def test_step4_excluded_discovery_columns_and_orphan_cache_cleanup(tmp_path: Path) -> None:
    """
    Guarantees that post-hoc Step 4 derived columns (`Astro_Power_Pct`, `Astro_Power_Tier`,
    `Match_Score_Pct`, `Twin_Result`) NEVER enter any chain or discovery candidate in ANY of the 5 modes
    (while `Astro_Power_Raw` remains eligible), and verifies safe orphan cache cleanup on `/app/data`.
    """
    import datetime as dt
    import json

    from backend.asset_config import DATASET_MODE_SPECS, DATASET_MODES
    from backend.ingestion import rows_to_parquet
    from backend.nba_astro_builder import NBAScheduledGameInput, build_94col_dataset_for_games
    from backend.schema import COLUMNS_94, EXCLUDED_DISCOVERY_COLUMNS

    assert EXCLUDED_DISCOVERY_COLUMNS == frozenset(
        {"Astro_Power_Pct", "Astro_Power_Tier", "Match_Score_Pct", "Twin_Result"}
    )
    assert "Astro_Power_Raw" not in EXCLUDED_DISCOVERY_COLUMNS

    # Build a synthetic multi-season dataset where Step 4 columns correlate 100% with Actual_Dir
    # to prove the optimizer & discover-lock still completely ignore them across all 5 modes!
    team_pairs = [
        ("BOS", "LAL"),
        ("NYK", "MIA"),
        ("GSW", "DEN"),
        ("DAL", "PHX"),
        ("MIL", "CHI"),
        ("CLE", "ATL"),
    ]
    games_in = []
    for idx in range(24):
        h_tri, a_tri = team_pairs[idx % len(team_pairs)]
        g_date = dt.date(2025, 11, 1) + dt.timedelta(days=idx * 3) if idx < 18 else dt.date(2026, 11, 1) + dt.timedelta(days=(idx - 18) * 3)
        start_utc = dt.datetime(g_date.year, g_date.month, g_date.day, 23, 30, tzinfo=dt.timezone.utc)
        home_wins = (idx % 2 == 0)
        games_in.append(
            NBAScheduledGameInput(
                game_id=f"0022500{700 + idx:03d}",
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=start_utc,
                game_date_et=g_date,
                game_status=3,
                game_status_text="Final",
                home_score=116 if home_wins else 99,
                away_score=101 if home_wins else 112,
            )
        )

    base_rows, base_meta = build_94col_dataset_for_games(games_in, mode="FULL_NAME")
    col_idx_map = {c.col_key: c.index - 1 for c in COLUMNS_94}

    # Pre-seed orphan legacy files AND a protected credential file before creating app
    (tmp_path / "priority_chains.json").write_text('{"chains": []}', encoding="utf-8")
    (tmp_path / "saved_formulas.json").write_text("[]", encoding="utf-8")
    (tmp_path / "legacy_single_slot.parquet").write_bytes(b"ORPHAN")
    (tmp_path / "google_service_account.json").write_text('{"type": "service_account"}', encoding="utf-8")

    app = create_app(data_dir=tmp_path)
    storage: StorageManager = app.state.storage

    # Orphan single-slot files must be cleaned while active configs, 5 chain slots, and service_account file stay intact!
    assert not (tmp_path / "priority_chains.json").exists()
    assert not (tmp_path / "saved_formulas.json").exists()
    assert not (tmp_path / "legacy_single_slot.parquet").exists()
    assert (tmp_path / "sheets_config.json").exists()
    assert (tmp_path / "profiles.json").exists()
    assert (tmp_path / "google_service_account.json").exists()
    for m in DATASET_MODES:
        assert storage.mode_chains_file(m).exists()

    # Write datasets for all 5 modes with 100%-correlated poisoned Step 4 columns + differential signs
    for m_idx, mode in enumerate(DATASET_MODES):
        spec = DATASET_MODE_SPECS[mode]
        m_rows = [list(r) for r in base_rows]
        for r_i in range(1, len(m_rows)):
            is_up = m_rows[r_i][col_idx_map["Actual_Dir"]] == "UP"
            # Poison all 4 blacklisted Step 4 columns with perfect separation
            m_rows[r_i][col_idx_map["Astro_Power_Pct"]] = "99.5" if is_up else "1.5"
            m_rows[r_i][col_idx_map["Astro_Power_Tier"]] = "EXTREME" if is_up else "LOW"
            m_rows[r_i][col_idx_map["Match_Score_Pct"]] = "98.0" if is_up else "12.0"
            m_rows[r_i][col_idx_map["Twin_Result"]] = "WIN" if is_up else "LOSS"
            if spec["is_differential"]:
                sgn = 1.0 if is_up else -1.0
                m_rows[r_i][col_idx_map["Net_Polarity"]] = f"{sgn * (5.0 + m_idx + (r_i % 3)):.2f}"
                m_rows[r_i][col_idx_map["Channel_B_Score"]] = f"{sgn * (7.0 + m_idx):.2f}"
                m_rows[r_i][col_idx_map["Channel_C_Score"]] = f"{sgn * (6.0 + m_idx):.2f}"
                m_rows[r_i][col_idx_map["Channel_D_Score"]] = f"{sgn * (4.0 + m_idx):.2f}"
                m_rows[r_i][col_idx_map["Astro_Power_Raw"]] = f"{sgn * (9.5 + m_idx):.2f}"
        rows_to_parquet(
            m_rows,
            storage.parquet_path(spec["profile_id"]),
            source_label=f"pytest:{mode}",
            game_meta_list=base_meta,
            dataset_mode=mode,
        )

    # Re-run orphan cleanup after all 5 active Parquets exist: none of the 5 active Parquets may be touched!
    cleanup_res = storage.cleanup_orphan_legacy_files()
    for mode in DATASET_MODES:
        assert storage.parquet_path(DATASET_MODE_SPECS[mode]["profile_id"]).exists()
    assert "priority_chains.json" in cleanup_res["removed_files"]
    assert "saved_formulas.json" in cleanup_res["removed_files"]

    with TestClient(app) as client:
        health = client.get("/api/health").json()
        assert set(health["excluded_discovery_columns"]) == set(EXCLUDED_DISCOVERY_COLUMNS)

        # Trigger leak-free OOS discover-lock across ALL 5 modes
        disc = client.post(
            "/api/optimizer/discover-lock",
            json={"mode": "ALL", "min_samples": 3, "max_steps": 5},
        ).json()
        assert disc["ok"] is True
        assert set(disc["locked_modes"]) == set(DATASET_MODES)

        for mode in DATASET_MODES:
            ch_res = client.get(f"/api/priority-chains?timeframe={mode}").json()
            assert ch_res["ok"] is True

            # Astro_Power_Raw must remain eligible while blacklisted Step 4 columns are NOT eligible
            col_defs = ch_res["column_defaults"]
            assert col_defs["Astro_Power_Raw"]["eligible"] is True
            assert col_defs["Astro_Power_Pct"]["eligible"] is False
            assert col_defs["Astro_Power_Tier"]["eligible"] is False
            assert "Match_Score_Pct" not in col_defs
            assert "Twin_Result" not in col_defs

            # Every chain in every mode (built-in, Base 1, Discovery 1 & 2, custom) must have ZERO Step 4 columns
            for ch in ch_res["chains"]:
                step_cols = {s["col_key"] for s in (ch.get("steps") or [])}
                assert step_cols.isdisjoint(EXCLUDED_DISCOVERY_COLUMNS), (
                    f"Blacklisted Step 4 column leaked into {mode} chain {ch['id']}: {step_cols & EXCLUDED_DISCOVERY_COLUMNS}"
                )

            # Direct optimizer endpoint must also return 0 blacklisted Step 4 columns
            opt = client.post(
                "/api/optimizer/optimize",
                json={"timeframe": mode, "min_samples": 3, "max_steps": 5, "target_window": "oos_train"},
            ).json()
            assert opt["ok"] is True
            assert len(opt.get("chains") or []) >= 1
            for alt in opt.get("chains") or []:
                alt_cols = {s["col_key"] for s in alt.get("steps") or []}
                assert alt_cols.isdisjoint(EXCLUDED_DISCOVERY_COLUMNS)

            # Attempting to manually save any blacklisted Step 4 column must be rejected with HTTP 400
            for bad_col in EXCLUDED_DISCOVERY_COLUMNS:
                bad_resp = client.post(
                    "/api/priority-chains",
                    json={
                        "timeframe": mode,
                        "name": f"Bad {bad_col}",
                        "steps": [{"col_key": bad_col, "mode": "exact", "tolerance": 0, "enabled": True}],
                    },
                )
                assert bad_resp.status_code == 400

        # Saving Astro_Power_Raw must still succeed cleanly
        ok_raw = client.post(
            "/api/priority-chains",
            json={
                "timeframe": "SCENARIO_C",
                "name": "Valid Astro_Power_Raw",
                "steps": [{"col_key": "Astro_Power_Raw", "mode": "sign_range", "tolerance": 0, "enabled": True}],
            },
        )
        assert ok_raw.status_code == 200 and ok_raw.json()["ok"] is True

        # If an older persisted JSON on disk had Astro_Power_Pct, loading chains strips it automatically
        sc_file = storage.mode_chains_file("SCENARIO_C")
        sc_disk = json.loads(sc_file.read_text(encoding="utf-8"))
        sc_disk["schema_version"] = 8
        sc_disk["chains"][0]["is_custom_base1"] = True
        sc_disk["chains"][0]["steps"] = [
            {"col_key": "Astro_Power_Pct", "mode": "range", "tolerance": 2.5, "enabled": True},
            {"col_key": "Net_BCD_Total", "mode": "sign_range", "tolerance": 0.0, "enabled": True},
        ]
        sc_file.write_text(json.dumps(sc_disk), encoding="utf-8")
        reloaded = storage.load_chains_state("SCENARIO_C")
        for ch in reloaded["chains"]:
            assert {s["col_key"] for s in (ch.get("steps") or [])}.isdisjoint(EXCLUDED_DISCOVERY_COLUMNS)


def test_r1234_calibration_r2_early_sky_ban_action_tiers_and_tier_u_guard(tmp_path: Path) -> None:
    """
    Production Verification Suite for:
      1. Zero OOS leakage in `R1234` Train-only calibration (`Train < 2026-10-01`) & `/app/data` lock caching.
      2. `R2` strict ban of `DIFFERENTIAL_EARLY_BANNED_SKY_COLS` in `steps[:3]` (strictly `sign_range` signed
         differential columns in steps 1..3; general sky columns allowed only from step 4+) across
         `PLAYER_J1`, `SCENARIO_C`, and `SCENARIO_B`.
      3. `R1` centered Bayesian shrinkage equal-pool zero logit (`U == D => z_ast == 0.0`) & `R4` `tanh` saturation.
      4. `NO_TRADE == 0` (`Tier 1 + Tier 2 + Tier 3 == 100%`) and exact 5-tier Kalshi partition (`sum(Action_Tiers) == N`).
      5. Hard 4-Season `Train` Guard for `Tier U` (`TIER_U_GOLD ★` vs `TIER_U_SILVER`, automatic demotion to `TIER_X`).
    """
    import types

    from backend.asset_config import DATASET_MODE_SPECS, DATASET_MODES
    from backend.nba_autopsy_gates import DIFFERENTIAL_SIGNED_COL_KEYS
    from backend.pregame_form_engine import (
        ACTION_TIER_ORDER,
        classify_kalshi_action_tier_for_game,
        compute_shrunk_astro_logit,
        compute_tanh_saturated_logit,
        evaluate_tier_u_4season_train_guard,
    )
    from backend.schema import DIFFERENTIAL_EARLY_BANNED_SKY_COLS

    # --- A. R1 & R4 exact mathematical invariants ---
    assert compute_shrunk_astro_logit(0, 0, 30.0) == 0.0
    assert compute_shrunk_astro_logit(14, 14, 30.0) == 0.0
    assert compute_tanh_saturated_logit(0.0, 0.28) == 0.0
    z_small_pool = compute_shrunk_astro_logit(4, 1, 30.0)
    z_large_pool = compute_shrunk_astro_logit(40, 10, 30.0)
    assert 0.0 < z_small_pool < z_large_pool
    assert abs(compute_tanh_saturated_logit(5.0, 0.28)) <= 0.28 + 1e-9

    # --- B. Hard 4-Season Train Guard unit verification (`N_train >= 50` & `Edge >= +2.5%` & zero OOS leakage) ---
    # Case 1: Under-sampled Train (`N_train = 30 < 50`), even with huge OOS upset wins -> MUST reject to TIER_X!
    n_tot_case1 = 80
    ds_case1 = types.SimpleNamespace(
        actual_dirs=["DOWN"] * n_tot_case1,  # Pure_Astro_Dir="DOWN" wins 100% of upsets
    )
    guard_small_n = evaluate_tier_u_4season_train_guard(
        ds_case1,
        train_positions=list(range(30)),  # N_train = 30 < 50
        form_probs_up=[0.60] * n_tot_case1,  # Form_Dir = UP (60% < 65%)
        astro_pred_dirs=["DOWN"] * n_tot_case1,
        astro_fin_counts=[28] * n_tot_case1,
        astro_raw_conf_pct=[62.0] * n_tot_case1,
        astro_is_3of3=[True] * n_tot_case1,
        oos_positions_for_audit_only=list(range(30, 80)),
    )
    assert guard_small_n["gold_active"] is False
    assert guard_small_n["silver_active"] is False
    assert guard_small_n["any_active"] is False
    assert guard_small_n["status_code"] == "INACTIVE_ALL_TO_TIER_X"

    # Rejected sub-branch MUST classify candidate game as TIER_X (never TIER_U)
    demoted_info = classify_kalshi_action_tier_for_game(
        form_prob_up=0.60,
        pure_astro_dir="DOWN",
        raw_purity_pct=62.0,
        n_twins=28,
        is_3of3=True,
        model_prob_up=0.54,
        model_pred_dir="UP",
        model_tier_key="TIER_2",
        home_tricode="NYK",
        away_tricode="BOS",
        home_full_name="New York Knicks",
        away_full_name="Boston Celtics",
        tier_u_guard=guard_small_n,
    )
    assert demoted_info["action_tier_key"] == "TIER_X"
    assert demoted_info["is_contrarian"] is False

    # Case 2: `N_train = 60 >= 50` with strong Train upset edge (`55% vs 40% Exp = +15% >= +2.5%`) in both H1 & H2:
    # GOLD (`3/3`) passes, while SILVER (`2/3`) stays blocked by the LOSO silver guard and demotes to TIER_X!
    n_train_c2 = 120
    actual_c2 = []
    is33_c2 = []
    for idx in range(n_train_c2):
        # Even indices: 3/3 GOLD (60 games, 33 wins = 55.0% > 40.0% expected -> +15.0% edge)
        # Odd indices:  2/3 SILVER (60 games, 33 wins = 55.0%, still blocked by enforce_loso_silver_ban=True)
        is_gold = (idx % 2 == 0)
        is33_c2.append(is_gold)
        half_pos = (idx // 2) % 30
        actual_c2.append("DOWN" if half_pos < 17 else "UP")
    ds_case2 = types.SimpleNamespace(actual_dirs=actual_c2)
    guard_gold_ok = evaluate_tier_u_4season_train_guard(
        ds_case2,
        train_positions=list(range(n_train_c2)),
        form_probs_up=[0.60] * n_train_c2,
        astro_pred_dirs=["DOWN"] * n_train_c2,
        astro_fin_counts=[30] * n_train_c2,
        astro_raw_conf_pct=[63.5] * n_train_c2,
        astro_is_3of3=is33_c2,
    )
    assert guard_gold_ok["gold_active"] is True
    assert guard_gold_ok["silver_active"] is False
    assert guard_gold_ok["status_code"] == "ONLY_GOLD_ACTIVE"

    gold_game_tier = classify_kalshi_action_tier_for_game(
        form_prob_up=0.59,
        pure_astro_dir="DOWN",
        raw_purity_pct=64.0,
        n_twins=29,
        is_3of3=True,
        model_prob_up=0.53,
        model_pred_dir="UP",
        model_tier_key="TIER_3",
        home_tricode="CLE",
        away_tricode="PHX",
        home_full_name="Cleveland Cavaliers",
        away_full_name="Phoenix Suns",
        tier_u_guard=guard_gold_ok,
    )
    assert gold_game_tier["action_tier_key"] == "TIER_U"
    assert gold_game_tier["is_contrarian"] is True
    assert gold_game_tier["contrarian_team_tricode"] == "PHX"
    assert gold_game_tier["upset_fair_cents"] == 47
    assert gold_game_tier["max_buy_cents"] == 43  # Upset_Fair_Cents - 4c

    silver_game_demoted = classify_kalshi_action_tier_for_game(
        form_prob_up=0.59,
        pure_astro_dir="DOWN",
        raw_purity_pct=64.0,
        n_twins=29,
        is_3of3=False,  # 2/3 SILVER -> must demote to TIER_X!
        model_prob_up=0.53,
        model_pred_dir="UP",
        model_tier_key="TIER_3",
        home_tricode="CLE",
        away_tricode="PHX",
        home_full_name="Cleveland Cavaliers",
        away_full_name="Phoenix Suns",
        tier_u_guard=guard_gold_ok,
    )
    assert silver_game_demoted["action_tier_key"] == "TIER_X"

    # Verify TIER_H (divergent Tier 1 heavy form favorite -> contrarian forbidden) & UP >= 70% trap -> TIER_X
    tier_h_info = classify_kalshi_action_tier_for_game(
        form_prob_up=0.78,
        pure_astro_dir="DOWN",
        raw_purity_pct=65.0,
        n_twins=30,
        is_3of3=True,
        model_prob_up=0.71,
        model_pred_dir="UP",
        model_tier_key="TIER_1",
        home_tricode="OKC",
        away_tricode="ATL",
        home_full_name="Oklahoma City Thunder",
        away_full_name="Atlanta Hawks",
        tier_u_guard=guard_gold_ok,
    )
    assert tier_h_info["action_tier_key"] == "TIER_H"
    assert tier_h_info["is_contrarian"] is False
    assert tier_h_info["recommended_team_tricode"] == "OKC"

    trap_up_info = classify_kalshi_action_tier_for_game(
        form_prob_up=0.68,  # Form_Conf < 75%
        pure_astro_dir="UP",
        raw_purity_pct=73.0,  # Raw_Purity >= 70% on UP -> weak-form UP trap!
        n_twins=26,
        is_3of3=True,
        model_prob_up=0.70,
        model_pred_dir="UP",
        model_tier_key="TIER_1",
        home_tricode="BOS",
        away_tricode="MIA",
        home_full_name="Boston Celtics",
        away_full_name="Miami Heat",
        tier_u_guard=guard_gold_ok,
    )
    assert trap_up_info["action_tier_key"] == "TIER_X"

    # --- C. End-to-End R2 Early Sky Ban, Zero OOS Leakage, and 5-Tier Partition across FastAPI ---
    team_pairs = [
        ("BOS", "LAL"),
        ("NYK", "MIA"),
        ("OKC", "DEN"),
        ("CLE", "PHX"),
        ("MIL", "CHI"),
        ("DAL", "GSW"),
    ]
    games_all: List[NBAScheduledGameInput] = []
    # 48 Train games across 4 seasons (< 2026-10-01, >= 40 so real L2 calibration persists on disk)
    # + 8 OOS settled games (>= 2026-10-20) + 3 PENDING games on 2026-12-30
    train_season_starts = [
        dt.date(2022, 11, 2),
        dt.date(2023, 11, 2),
        dt.date(2024, 11, 2),
        dt.date(2025, 11, 2),
    ]
    gid_seq = 1
    for s_idx, s_start in enumerate(train_season_starts):
        for k in range(12):
            h_tri, a_tri = team_pairs[(s_idx + k) % len(team_pairs)]
            g_dt = s_start + dt.timedelta(days=k * 4)
            h_win = ((s_idx + k) % 2 == 0)
            games_all.append(
                NBAScheduledGameInput(
                    game_id=f"0022{s_idx + 2}00{gid_seq:03d}",
                    home_tricode=h_tri,
                    away_tricode=a_tri,
                    start_time_utc=dt.datetime(g_dt.year, g_dt.month, g_dt.day, 23, 30, tzinfo=dt.timezone.utc),
                    game_date_et=g_dt,
                    game_status=3,
                    game_status_text="Final",
                    home_score=118 if h_win else 101,
                    away_score=104 if h_win else 115,
                )
            )
            gid_seq += 1

    for k in range(8):
        h_tri, a_tri = team_pairs[k % len(team_pairs)]
        g_dt = dt.date(2026, 11, 3) + dt.timedelta(days=k * 6)
        h_win = (k % 3 != 0)
        games_all.append(
            NBAScheduledGameInput(
                game_id=f"0022600{800 + k:03d}",
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=dt.datetime(g_dt.year, g_dt.month, g_dt.day, 23, 30, tzinfo=dt.timezone.utc),
                game_date_et=g_dt,
                game_status=3,
                game_status_text="Final",
                home_score=119 if h_win else 102,
                away_score=106 if h_win else 114,
            )
        )

    for k in range(3):
        h_tri, a_tri = team_pairs[(k + 2) % len(team_pairs)]
        games_all.append(
            NBAScheduledGameInput(
                game_id=f"0022600{910 + k:03d}",
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=dt.datetime(2026, 12, 31, k, 0, tzinfo=dt.timezone.utc),
                game_date_et=dt.date(2026, 12, 30),
                game_status=1,
                game_status_text="7:30 pm ET",
                home_score=None,
                away_score=None,
            )
        )

    base_rows, base_meta = build_94col_dataset_for_games(games_all, mode="FULL_NAME")
    col_idx = {c.col_key: c.index - 1 for c in COLUMNS_94}

    app = create_app(data_dir=tmp_path)
    storage: StorageManager = app.state.storage

    def _write_mode_parquets(flip_oos: bool = False) -> None:
        for m_idx, mode in enumerate(DATASET_MODES):
            spec = DATASET_MODE_SPECS[mode]
            m_rows = [list(r) for r in base_rows]
            m_meta = [dict(mm) for mm in base_meta]
            for r_i in range(1, len(m_rows)):
                row_date = games_all[r_i - 1].game_date_et.isoformat()
                act = m_rows[r_i][col_idx["Actual_Dir"]]
                if flip_oos and row_date >= "2026-10-01" and act in ("UP", "DOWN"):
                    act = "DOWN" if act == "UP" else "UP"
                    m_rows[r_i][col_idx["Actual_Dir"]] = act
                    m_rows[r_i][col_idx["Open_Price"]] = "115" if act == "DOWN" else "102"
                    m_rows[r_i][col_idx["Close_Price"]] = "102" if act == "DOWN" else "115"
                    m_rows[r_i][col_idx["Price_Change"]] = "-13" if act == "DOWN" else "13"
                    m_rows[r_i][col_idx["DAILY PRIC"]] = "-13" if act == "DOWN" else "13"
                is_up = (act == "UP")
                # Poison general sky columns (`DAY`, `Ruler_Sync`) with 100% correlation to prove R2 still bans them in steps 1..3!
                m_rows[r_i][col_idx["DAY"]] = "Wednesday" if is_up else "Thursday"
                m_rows[r_i][col_idx["Ruler_Sync"]] = "Aligned" if is_up else "Cross"
                if spec["is_differential"]:
                    sgn = 1.0 if is_up else -1.0
                    m_rows[r_i][col_idx["Net_Polarity"]] = f"{sgn * (4.5 + m_idx + (r_i % 3)):.2f}"
                    m_rows[r_i][col_idx["Channel_D_Score"]] = f"{sgn * (3.5 + m_idx):.2f}"
                    m_rows[r_i][col_idx["Channel_B_Score"]] = f"{sgn * (5.5 + m_idx):.2f}"
                    m_rows[r_i][col_idx["Channel_C_Score"]] = f"{sgn * (4.0 + m_idx):.2f}"
                    m_rows[r_i][col_idx["Friend_Weight"]] = f"{sgn * (3.2 + (r_i % 2)):.2f}"
                    m_rows[r_i][col_idx["Opposite_Pct"]] = f"{-sgn * (2.4 + (r_i % 2)):.2f}"
                    m_rows[r_i][col_idx["Yin_Score"]] = f"{sgn * (2.8 + m_idx):.2f}"
                    m_rows[r_i][col_idx["Outer5_Net"]] = f"{sgn * (3.6 + (r_i % 4)):.2f}"
            rows_to_parquet(
                m_rows,
                storage.parquet_path(spec["profile_id"]),
                source_label=f"r1234-test:{mode}",
                game_meta_list=m_meta,
                dataset_mode=mode,
            )

    _write_mode_parquets(flip_oos=False)

    with TestClient(app) as client:
        disc_1 = client.post(
            "/api/optimizer/discover-lock",
            json={"mode": "ALL", "min_samples": 3, "max_steps": 5},
        ).json()
        assert disc_1["ok"] is True
        assert disc_1["selection_bias"] == 0

        # 1. Verify R2 strict ban in steps 1..3 for ALL 3 differential modes (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`)
        for diff_mode in ("PLAYER_J1", "SCENARIO_C", "SCENARIO_B"):
            ch_state = client.get(f"/api/priority-chains?timeframe={diff_mode}").json()
            for ch in ch_state["chains"]:
                if ch.get("is_ensemble") or ch.get("is_empty"):
                    continue
                steps = ch.get("steps") or []
                assert len(steps) >= 3
                for st_idx, st in enumerate(steps[:3], start=1):
                    ck = st["col_key"]
                    assert ck not in DIFFERENTIAL_EARLY_BANNED_SKY_COLS, (
                        f"R2 violation in {diff_mode} chain {ch['id']} step {st_idx}: banned sky col {ck}!"
                    )
                    assert ck in DIFFERENTIAL_SIGNED_COL_KEYS, (
                        f"R2 violation in {diff_mode} chain {ch['id']} step {st_idx}: non-differential col {ck}!"
                    )
                    assert st["mode"] == "sign_range", (
                        f"R2 violation in {diff_mode} chain {ch['id']} step {st_idx}: expected sign_range, got {st['mode']}!"
                    )

        # 2. Verify walkforward-dashboard & nightly-board 100% coverage (`NO_TRADE == 0`) & 5-Tier partition (`sum == N`)
        dash_before = client.get(
            "/api/nba/walkforward-dashboard?dataset_mode=PLAYER_J1&decision_engine_mode=HYBRID_ASTRO_FORM"
        ).json()
        assert dash_before["ok"] is True
        assert dash_before["no_trade_count"] == 0
        assert dash_before["coverage_pct"] == 100.0
        assert dash_before["hybrid_calibration"]["architecture"] == "R1234_V1"

        for win_key in ("train_2022_26", "season_2026_27"):
            act_win = dash_before["action_tiers_historical"][win_key]
            sum_tiers = sum(act_win["tiers"][k]["total"] for k in ACTION_TIER_ORDER)
            assert sum_tiers == act_win["n_settled"] == act_win["tier_sum_check"]

        baskets = dash_before["slate_operational_baskets"]
        assert baskets["slate_date"] == "2026-12-30"
        assert baskets["total_games"] == 3
        assert (
            baskets["combo_basket"]["total_count"]
            + baskets["tier_h_basket"]["count"]
            + baskets["tier_u_basket"]["count"]
            + baskets["tier_x_basket"]["count"]
            == baskets["total_games"]
        )

        nb = client.get("/api/nba/nightly-board?target_date=2026-12-30&dataset_mode=PLAYER_J1").json()
        assert nb["ok"] is True
        kov = nb["kalshi_operational_view"]
        assert kov["dataset_mode"] == "PLAYER_J1"
        assert kov["slate_operational_baskets"]["partition_sum_check"] == 3

        # Snapshot Train-locked R1234 calibration stored on `/app/data/priority_chains_player_j1.json`
        cal_locked_before = storage.load_mode_r1234_calibration("PLAYER_J1")
        assert cal_locked_before is not None

        # 3. Flip 100% of Blind OOS (`>= 2026-10-01`) outcomes and re-run discover-lock & evaluation:
        #    Every single R1234 Train parameter & locked chain MUST remain 100% IDENTICAL (zero OOS leakage)!
        _write_mode_parquets(flip_oos=True)
        app.state.decision_coordinator.invalidate("PLAYER_J1")
        disc_2 = client.post(
            "/api/optimizer/discover-lock",
            json={"mode": "PLAYER_J1", "min_samples": 3, "max_steps": 5},
        ).json()
        assert disc_2["ok"] is True
        cal_locked_after = storage.load_mode_r1234_calibration("PLAYER_J1")
        assert cal_locked_after is not None
        for invariant_key in (
            "train_lock_signature",
            "k_star",
            "c_star",
            "intercept",
            "w_form",
            "w_astro_33",
            "w_astro_23",
            "train_q33_margin",
            "train_q67_margin",
        ):
            assert cal_locked_before[invariant_key] == cal_locked_after[invariant_key], (
                f"OOS leakage detected in {invariant_key}!"
            )
        dash_after = client.get(
            "/api/nba/walkforward-dashboard?dataset_mode=PLAYER_J1&decision_engine_mode=HYBRID_ASTRO_FORM"
        ).json()
        assert dash_before["hybrid_calibration"] == dash_after["hybrid_calibration"]
        assert dash_before["tier_thresholds_locked"] == dash_after["tier_thresholds_locked"]
        assert (
            dash_before["tier_u_train_guard"]["gold_active"]
            == dash_after["tier_u_train_guard"]["gold_active"]
        )
        assert (
            dash_before["tier_u_train_guard"]["thresholds_audit"]["theta_065"]["TIER_U_GOLD"]["train"]
            == dash_after["tier_u_train_guard"]["thresholds_audit"]["theta_065"]["TIER_U_GOLD"]["train"]
        )


def _make_minimal_nba_injury_pdf_bytes(text_stream: str) -> bytes:
    """Build a valid pure-ASCII PDF-1.4 document parseable by `pypdf.PdfReader` with zero external tools."""
    def _esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    words = [w for w in text_stream.split() if w]
    content = (
        "BT\n/F1 10 Tf\n50 750 Td\n12 TL\n"
        + "\n".join(f"({_esc(w)}) Tj T*" for w in words)
        + "\nET\n"
    )
    cb = content.encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        f"4 0 obj\n<< /Length {len(cb)} >>\nstream\n".encode("latin-1") + cb + b"endstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: List[int] = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)


def test_live_injury_monitor_waterfall_safety_gate_scheduler_and_zero_backtest_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Verify:
      1. 3-Source Waterfall Cascade (`cdn.nba.com` boxscore -> `ak-static.cms.nba.com` PDF via `pypdf` -> ESPN JSON)
         with mocked HTTP (zero live network calls) and 5-second timeout enforcement.
      2. Adaptive scheduler cadence: `300s` (`FAST_5M_PREGAME`) when nearest `PENDING` tip-off `< 150` min,
         and `1800s` (`STANDARD_30M`) otherwise.
      3. 3-State Kalshi Combo Safety Gate (`READY`, `HOLD_GTD` with ET/PST 30-min legal deadline, `STAR_OUT_ALERT`
         relative to `Last Sync Timestamp` + dynamic transition to `READY` after sheet resync).
      4. Safe PDF 404 fallback (`FALLBACK_UNPUBLISHED`) seamlessly degrading to ESPN JSON.
      5. 100% Zero Mutation of historical backtest (`windows`, `NO_TRADE == 0`, `R1234`, `Action_Tier`, `Model_Prob_UP`).
    """
    from typing import Mapping

    from backend.asset_config import DATASET_MODES, DATASET_MODE_SPECS
    from backend.ingestion import rows_to_parquet
    from backend.live_injury_monitor import HTTP_TIMEOUT_SEC, LiveInjuryMonitor
    from backend.nba_astro_builder import NBAScheduledGameInput, build_94col_dataset_for_games
    from backend.schema import COLUMNS_94

    monkeypatch.delenv("APP_PASSWORD", raising=False)

    team_pairs = [
        ("DET", "NOP"),
        ("TOR", "WAS"),
        ("CHI", "BOS"),
        ("GSW", "HOU"),
        ("PHX", "PHI"),
        ("UTA", "NYK"),
    ]
    games_all: List[NBAScheduledGameInput] = []
    gid_seq = 1
    for s_idx, (yr, mo) in enumerate(((2022, 11), (2023, 11), (2024, 11), (2025, 11))):
        for k in range(10):
            h_tri, a_tri = team_pairs[(s_idx + k) % len(team_pairs)]
            g_dt = dt.date(yr, mo, 2) + dt.timedelta(days=k * 4)
            h_win = ((s_idx + k) % 2 == 0)
            games_all.append(
                NBAScheduledGameInput(
                    game_id=f"0022{s_idx + 2}00{gid_seq:03d}",
                    home_tricode=h_tri,
                    away_tricode=a_tri,
                    start_time_utc=dt.datetime(g_dt.year, g_dt.month, g_dt.day, 23, 30, tzinfo=dt.timezone.utc),
                    game_date_et=g_dt,
                    game_status=3,
                    game_status_text="Final",
                    home_score=116 if h_win else 102,
                    away_score=104 if h_win else 114,
                )
            )
            gid_seq += 1

    # 8 Blind OOS settled games in 2026-27
    for k in range(8):
        h_tri, a_tri = team_pairs[k % len(team_pairs)]
        g_dt = dt.date(2026, 11, 5) + dt.timedelta(days=k * 5)
        h_win = (k % 3 != 0)
        games_all.append(
            NBAScheduledGameInput(
                game_id=f"0022600{300 + k:03d}",
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=dt.datetime(g_dt.year, g_dt.month, g_dt.day, 23, 30, tzinfo=dt.timezone.utc),
                game_date_et=g_dt,
                game_status=3,
                game_status_text="Final",
                home_score=118 if h_win else 103,
                away_score=105 if h_win else 115,
            )
        )

    # 4 PENDING games tonight (`2026-12-30`):
    #   0022600471: NOP @ DET at 19:00 ET (00:00 UTC Dec 31) -> legal 30m deadline 18:30 ET / 15:30 PST
    #   0022600472: WAS @ TOR at 19:30 ET (00:30 UTC Dec 31) -> legal 30m deadline 19:00 ET / 16:00 PST
    #   0022600473: BOS @ CHI at 20:00 ET (01:00 UTC Dec 31) -> LINEUP_LOCKED via Source 1 boxscore JSON
    #   0022600476: HOU @ GSW at 22:00 ET (03:00 UTC Dec 31) -> STAR_OUT_ALERT (fresh star Out > last_synced_at)
    pending_tonight = [
        ("0022600471", "DET", "NOP", dt.datetime(2026, 12, 31, 0, 0, tzinfo=dt.timezone.utc), "7:00 pm ET"),
        ("0022600472", "TOR", "WAS", dt.datetime(2026, 12, 31, 0, 30, tzinfo=dt.timezone.utc), "7:30 pm ET"),
        ("0022600473", "CHI", "BOS", dt.datetime(2026, 12, 31, 1, 0, tzinfo=dt.timezone.utc), "8:00 pm ET"),
        ("0022600476", "GSW", "HOU", dt.datetime(2026, 12, 31, 3, 0, tzinfo=dt.timezone.utc), "10:00 pm ET"),
    ]
    for gid, h_tri, a_tri, tip_utc, st_txt in pending_tonight:
        games_all.append(
            NBAScheduledGameInput(
                game_id=gid,
                home_tricode=h_tri,
                away_tricode=a_tri,
                start_time_utc=tip_utc,
                game_date_et=dt.date(2026, 12, 30),
                game_status=1,
                game_status_text=st_txt,
                home_score=None,
                away_score=None,
            )
        )

    base_rows, base_meta = build_94col_dataset_for_games(games_all, mode="FULL_NAME")
    col_idx = {c.col_key: c.index - 1 for c in COLUMNS_94}

    app = create_app(data_dir=tmp_path)
    storage: StorageManager = app.state.storage
    for m_idx, mode in enumerate(DATASET_MODES):
        spec = DATASET_MODE_SPECS[mode]
        m_rows = [list(r) for r in base_rows]
        if spec["is_differential"]:
            for r_i in range(1, len(m_rows)):
                sgn = 1.0 if (r_i % 2 == 0) else -1.0
                m_rows[r_i][col_idx["Net_Polarity"]] = f"{sgn * (4.0 + m_idx):.2f}"
                m_rows[r_i][col_idx["Channel_D_Score"]] = f"{sgn * 3.0:.2f}"
                m_rows[r_i][col_idx["Channel_B_Score"]] = f"{sgn * 5.0:.2f}"
                m_rows[r_i][col_idx["Channel_C_Score"]] = f"{sgn * 3.5:.2f}"
        rows_to_parquet(
            m_rows,
            storage.parquet_path(spec["profile_id"]),
            source_label=f"inj-test:{mode}",
            game_meta_list=base_meta,
            dataset_mode=mode,
        )

    def _set_test_last_synced_at(ts_iso: str) -> None:
        cfg_cur = storage.load_sheets_config()
        cfg_cur["last_synced_at"] = ts_iso
        cfg_cur["last_sync_source"] = "SYNCED_TEST"
        cfg_cur["per_mode_sync"] = {
            "PLAYER_J1": {"last_synced_at": ts_iso, "source": "SYNCED_TEST"}
        }
        storage._write_json_atomic(storage.sheets_config_file, cfg_cur)

    # Set initial Google Sheets `last_synced_at` to 19:00 UTC (14:00 ET)
    _set_test_last_synced_at("2026-12-30T19:00:00+00:00")

    with TestClient(app) as client:
        # Snapshot baseline Walk-Forward backtest & PENDING probabilities BEFORE any live injury monitor refresh
        dash_baseline = client.get(
            "/api/nba/walkforward-dashboard?dataset_mode=PLAYER_J1&decision_engine_mode=HYBRID_ASTRO_FORM"
        ).json()
        assert dash_baseline["ok"] is True
        assert dash_baseline["no_trade_count"] == 0
        baseline_probs = {
            g["game_id"]: (
                g["model_prob_up_pct"],
                g["fair_cents"],
                g["tier_key"],
                g["action_tier"]["action_tier_key"],
            )
            for g in dash_baseline["pending_games"]
        }
        assert len(baseline_probs) == 4

        # 1. Verify Adaptive Scheduler Cadence (`< 150 min` -> `300s` vs `>= 150 min` -> `1800s`)
        monitor: LiveInjuryMonitor = app.state.injury_monitor
        p_fast, m_fast, min_fast, _ = monitor.compute_adaptive_poll_interval(
            now_utc=dt.datetime(2026, 12, 30, 22, 35, tzinfo=dt.timezone.utc)  # 85 min before 00:00 UTC
        )
        assert p_fast == 300
        assert m_fast == "FAST_5M_PREGAME"
        assert min_fast == 85.0

        p_std, m_std, min_std, _ = monitor.compute_adaptive_poll_interval(
            now_utc=dt.datetime(2026, 12, 30, 18, 0, tzinfo=dt.timezone.utc)  # 360 min before 00:00 UTC
        )
        assert p_std == 1800
        assert m_std == "STANDARD_30M"
        assert min_std == 360.0

        # 2. Configure Mocked 3-Source Waterfall HTTP Fetcher (strictly verifying 5.0s timeout parameter)
        pdf_2230_bytes = _make_minimal_nba_injury_pdf_bytes(
            """
            Injury Report: 12/30/26 05:30 PM Page 1 of 1
            Game Date Game Time Matchup Team Player Name Current Status Reason
            12/30/2026 07:00 (ET) NOP@DET Detroit Pistons Duren, Jalen Questionable Injury/Illness - Right Hamstring; Injury Management
            New Orleans Pelicans Williamson, Zion Questionable Injury/Illness - Left Hamstring; Strain
            07:30 (ET) WAS@TOR Toronto Raptors Quickley, Immanuel Questionable Injury/Illness - Right Finger; Sprain
            Washington Wizards Coulibaly, Bilal Questionable Injury/Illness - Right Ankle; Soreness
            08:00 (ET) BOS@CHI Boston Celtics Tatum, Jayson Available
            Chicago Bulls White, Coby Available
            10:00 (ET) HOU@GSW Houston Rockets Sengun, Alperen Out Injury/Illness - Left Calf; Tightness
            Golden State Warriors Curry, Stephen Out Injury/Illness - Bilateral Knee; Management
            """
        )

        boxscore_473_payload = {
            "game": {
                "gameId": "0022600473",
                "gameStatus": 1,
                "awayTeam": {
                    "teamTricode": "BOS",
                    "players": [
                        {"name": "Jayson Tatum", "status": "ACTIVE", "starter": "1", "position": "SF"},
                        {"name": "Jaylen Brown", "status": "ACTIVE", "starter": "1", "position": "SG"},
                        {"name": "Derrick White", "status": "ACTIVE", "starter": "1", "position": "PG"},
                        {"name": "Jrue Holiday", "status": "ACTIVE", "starter": "1", "position": "G"},
                        {"name": "Al Horford", "status": "ACTIVE", "starter": "1", "position": "C"},
                    ],
                },
                "homeTeam": {
                    "teamTricode": "CHI",
                    "players": [
                        {"name": "Coby White", "status": "ACTIVE", "starter": "1", "position": "PG"},
                        {"name": "Josh Giddey", "status": "ACTIVE", "starter": "1", "position": "SG"},
                        {"name": "Zach LaVine", "status": "ACTIVE", "starter": "1", "position": "SF"},
                        {"name": "Patrick Williams", "status": "ACTIVE", "starter": "1", "position": "PF"},
                        {"name": "Nikola Vucevic", "status": "ACTIVE", "starter": "1", "position": "C"},
                    ],
                },
            }
        }

        espn_injuries_payload = {
            "injuries": [
                {
                    "displayName": "Toronto Raptors",
                    "injuries": [
                        {
                            "status": "Day-To-Day",
                            "date": "2026-12-30T21:45Z",
                            "athlete": {"displayName": "Immanuel Quickley", "team": {"abbreviation": "TOR"}},
                            "shortComment": "Quickley (finger) is questionable for Wednesday's game against Washington.",
                            "details": {"type": "Finger", "returnDate": "2026-12-30"},
                        }
                    ],
                },
                {
                    "displayName": "Washington Wizards",
                    "injuries": [
                        {
                            "status": "Day-To-Day",
                            "date": "2026-12-30T21:40Z",
                            "athlete": {"displayName": "Bilal Coulibaly", "team": {"abbreviation": "WSH"}},
                            "shortComment": "Coulibaly (ankle) is questionable Wednesday.",
                            "details": {"type": "Ankle", "returnDate": "2026-12-30"},
                        }
                    ],
                },
                {
                    "displayName": "New Orleans Pelicans",
                    "injuries": [
                        {
                            "status": "Day-To-Day",
                            "date": "2026-12-30T21:30Z",
                            "athlete": {"displayName": "Zion Williamson", "team": {"abbreviation": "NO"}},
                            "shortComment": "Williamson (hamstring) is questionable Wednesday at Detroit.",
                            "details": {"type": "Hamstring", "returnDate": "2026-12-30"},
                        }
                    ],
                },
                {
                    "displayName": "Houston Rockets",
                    "injuries": [
                        {
                            "status": "Out",
                            "date": "2026-12-30T22:15Z",
                            "athlete": {"displayName": "Alperen Sengun", "team": {"abbreviation": "HOU"}},
                            "shortComment": "Sengun (calf) has been ruled out for Wednesday's game at Golden State.",
                            "details": {"type": "Calf", "returnDate": "2027-01-02"},
                        }
                    ],
                },
                {
                    "displayName": "Golden State Warriors",
                    "injuries": [
                        {
                            "status": "Out",
                            "date": "2026-12-30T22:20Z",
                            "athlete": {"displayName": "Stephen Curry", "team": {"abbreviation": "GS"}},
                            "shortComment": "Curry (knee) has been ruled out for Wednesday's game against Houston.",
                            "details": {"type": "Knee", "returnDate": "2027-01-01"},
                        }
                    ],
                },
            ]
        }

        espn_scoreboard_payload = {
            "events": [
                {
                    "competitions": [
                        {
                            "competitors": [
                                {
                                    "team": {"abbreviation": "DET"},
                                    "leaders": [
                                        {"name": "reboundsPerGame", "leaders": [{"athlete": {"displayName": "Jalen Duren"}}]}
                                    ],
                                },
                                {
                                    "team": {"abbreviation": "NO"},
                                    "leaders": [
                                        {"name": "pointsPerGame", "leaders": [{"athlete": {"displayName": "Zion Williamson"}}]}
                                    ],
                                },
                            ]
                        }
                    ]
                },
                {
                    "competitions": [
                        {
                            "competitors": [
                                {
                                    "team": {"abbreviation": "TOR"},
                                    "leaders": [
                                        {"name": "assistsPerGame", "leaders": [{"athlete": {"displayName": "Immanuel Quickley"}}]}
                                    ],
                                },
                                {
                                    "team": {"abbreviation": "WSH"},
                                    "leaders": [
                                        {"name": "pointsPerGame", "leaders": [{"athlete": {"displayName": "Bilal Coulibaly"}}]}
                                    ],
                                },
                            ]
                        }
                    ]
                },
                {
                    "competitions": [
                        {
                            "competitors": [
                                {
                                    "team": {"abbreviation": "HOU"},
                                    "leaders": [
                                        {"name": "pointsPerGame", "leaders": [{"athlete": {"displayName": "Alperen Sengun"}}]}
                                    ],
                                },
                                {
                                    "team": {"abbreviation": "GS"},
                                    "leaders": [
                                        {"name": "pointsPerGame", "leaders": [{"athlete": {"displayName": "Stephen Curry"}}]}
                                    ],
                                },
                            ]
                        }
                    ]
                },
            ]
        }

        pdf_enabled = {"value": True}
        called_urls: List[str] = []

        def _mock_http_fetcher(url: str, headers: Mapping[str, str], timeout_sec: float):
            assert timeout_sec == HTTP_TIMEOUT_SEC == 5.0
            called_urls.append(url)
            if "boxscore_0022600473.json" in url:
                return 200, json.dumps(boxscore_473_payload).encode("utf-8"), None
            if "boxscore_" in url:
                return 403, b"", "HTTP 403"
            if "Injury-Report_2026-12-30_05_30PM.pdf" in url and pdf_enabled["value"]:
                return 200, pdf_2230_bytes, None
            if "ak-static.cms.nba.com/referee/injury/" in url:
                return 404, b"", "HTTP 404"
            if url.endswith("/injuries"):
                return 200, json.dumps(espn_injuries_payload).encode("utf-8"), None
            if "scoreboard" in url:
                return 200, json.dumps(espn_scoreboard_payload).encode("utf-8"), None
            raise AssertionError(f"Unexpected unmocked URL requested: {url}")

        monitor.http_fetcher = _mock_http_fetcher
        monitor._now_fn = lambda: dt.datetime(2026, 12, 30, 22, 35, tzinfo=dt.timezone.utc)

        # 3. Trigger POST /api/injuries/refresh & GET /api/injuries/today
        ref_res = client.post(
            "/api/injuries/refresh",
            json={"dataset_mode": "PLAYER_J1", "target_date": "2026-12-30"},
        ).json()
        assert ref_res["ok"] is True
        assert ref_res["poll_interval_sec"] == 300
        assert ref_res["poll_mode"] == "FAST_5M_PREGAME"
        assert ref_res["sources"]["cdn_boxscore"]["lineup_locked_games"] == 1
        assert ref_res["sources"]["nba_official_pdf"]["status"] == "OK"
        assert ref_res["sources"]["espn_json"]["status"] == "OK"

        today_res = client.get(
            "/api/injuries/today?target_date=2026-12-30&dataset_mode=PLAYER_J1"
        ).json()
        assert today_res["ok"] is True
        assert today_res["summary"] == {
            "monitored_pending_games": 4,
            "ready_count": 1,
            "hold_gtd_count": 2,
            "star_out_alert_count": 1,
            "lineup_locked_count": 1,
        }

        by_gid = {g["game_id"]: g for g in today_res["games"]}
        # NOP @ DET: Jalen Duren (DET) & Zion Williamson (NOP) Questionable -> HOLD_GTD with 18:30 ET & 15:30 PST
        g_det = by_gid["0022600471"]
        assert g_det["combo_safety_gate"]["gate_status"] == "HOLD_GTD"
        assert g_det["combo_safety_gate"]["deadline_et"] == "18:30 ET"
        assert "15:30" in g_det["combo_safety_gate"]["deadline_pst"]
        det_players = {p["player_name"]: p for p in g_det["home_team_report"]["players"]}
        assert det_players["Jalen Duren"]["status_code"] == "GTD"

        # WAS @ TOR: Immanuel Quickley (TOR) Questionable -> HOLD_GTD with 19:00 ET & 16:00 PST
        g_tor = by_gid["0022600472"]
        assert g_tor["combo_safety_gate"]["gate_status"] == "HOLD_GTD"
        assert g_tor["combo_safety_gate"]["deadline_et"] == "19:00 ET"
        assert "16:00" in g_tor["combo_safety_gate"]["deadline_pst"]
        tor_players = {p["player_name"]: p for p in g_tor["home_team_report"]["players"]}
        assert tor_players["Immanuel Quickley"]["status_code"] == "GTD"

        # BOS @ CHI: Source 1 Official Boxscore LINEUP_LOCKED -> READY
        g_chi = by_gid["0022600473"]
        assert g_chi["lineup_locked"] is True
        assert g_chi["lineup_stage"] == "LINEUP_LOCKED"
        assert g_chi["combo_safety_gate"]["gate_status"] == "READY"
        assert len(g_chi["away_team_report"]["starters"]) == 5
        assert len(g_chi["home_team_report"]["starters"]) == 5

        # HOU @ GSW: Fresh Star Out after 19:00 UTC Last Sync -> STAR_OUT_ALERT
        g_gsw = by_gid["0022600476"]
        assert g_gsw["combo_safety_gate"]["gate_status"] == "STAR_OUT_ALERT"
        assert g_gsw["combo_safety_gate"]["needs_sheet_resync"] is True

        # 4. Verify GET /api/nba/nightly-board attaches live_injury_monitor & per-game combo_safety_gate
        nb_live = client.get("/api/nba/nightly-board?target_date=2026-12-30&dataset_mode=PLAYER_J1").json()
        assert nb_live["ok"] is True
        assert nb_live["live_injury_monitor"]["summary"]["monitored_pending_games"] == 4
        kov_games = {g["game_id"]: g for g in nb_live["kalshi_operational_view"]["games"]}
        assert kov_games["0022600471"]["live_injury"]["combo_safety_gate"]["gate_status"] == "HOLD_GTD"
        assert kov_games["0022600473"]["live_injury"]["combo_safety_gate"]["gate_status"] == "READY"
        assert kov_games["0022600476"]["live_injury"]["combo_safety_gate"]["gate_status"] == "STAR_OUT_ALERT"

        # 5. Simulate user re-syncing Google Sheets AFTER the star injury timestamp (22:34 UTC > 22:30 UTC)
        #    -> STAR_OUT_ALERT must clear to READY dynamically!
        _set_test_last_synced_at("2026-12-30T22:34:00+00:00")
        today_after_resync = client.get(
            "/api/injuries/today?target_date=2026-12-30&dataset_mode=PLAYER_J1"
        ).json()
        assert today_after_resync["summary"]["star_out_alert_count"] == 0
        by_gid_resync = {g["game_id"]: g for g in today_after_resync["games"]}
        assert by_gid_resync["0022600476"]["combo_safety_gate"]["gate_status"] == "READY"
        assert by_gid_resync["0022600476"]["combo_safety_gate"]["needs_sheet_resync"] is False

        # 6. Verify Safe PDF Fallback when ak-static.cms.nba.com PDF is unpublished (all 404s)
        pdf_enabled["value"] = False
        monitor._pdf_cache = None
        fallback_res = client.post(
            "/api/injuries/refresh",
            json={"dataset_mode": "PLAYER_J1", "target_date": "2026-12-30"},
        ).json()
        assert fallback_res["ok"] is True
        assert fallback_res["sources"]["nba_official_pdf"]["status"] == "FALLBACK_UNPUBLISHED"
        assert fallback_res["sources"]["espn_json"]["status"] == "OK"
        fb_by_gid = {g["game_id"]: g for g in fallback_res["games"]}
        assert fb_by_gid["0022600472"]["combo_safety_gate"]["gate_status"] == "HOLD_GTD"

        # 7. STRICT ZERO HISTORICAL BACKTEST & MODEL_PROB_UP MUTATION PROOF
        dash_after_inj = client.get(
            "/api/nba/walkforward-dashboard?dataset_mode=PLAYER_J1&decision_engine_mode=HYBRID_ASTRO_FORM"
        ).json()
        assert dash_after_inj["no_trade_count"] == 0
        assert dash_after_inj["coverage_pct"] == 100.0
        assert dash_after_inj["windows"] == dash_baseline["windows"]
        assert dash_after_inj["hybrid_calibration"] == dash_baseline["hybrid_calibration"]
        assert dash_after_inj["action_tiers_historical"] == dash_baseline["action_tiers_historical"]
        after_probs = {
            g["game_id"]: (
                g["model_prob_up_pct"],
                g["fair_cents"],
                g["tier_key"],
                g["action_tier"]["action_tier_key"],
            )
            for g in dash_after_inj["pending_games"]
        }
        assert after_probs == baseline_probs
        assert all("live_injury" in g for g in dash_after_inj["pending_games"])


def test_kalshi_t1_anchor_h_t2_value_plus_t3_fresh_vs_long_term_injury_and_market_veto(
    tmp_path: Path,
) -> None:
    """
    Comprehensive Verification Suite for the 3 Smart Kalshi Operational Adjustments:
      1. `T3b`: Public Kalshi `KXNBAGAME` v2 parser (`yes_ask_dollars`), 2-min TTL cache,
         `Edge ¢ = Fair_Adj ¢ - Kalshi Live ¢`, and `Market Sanity Veto` (`Kalshi < Base Fair - 12¢`).
      2. `T3a`: 15-game participation (`> 5` consecutive missed games => `LONG_TERM_OUT` without
         false `STAR_OUT_ALERT` and `0.0` logit delta; `<= 5` missed => `FRESH_STAR_OUT` with
         exact `-0.28` / `+0.28` logit adjustment on `PENDING` `Fair_Adj ¢`, zero mutation of base `Model_Prob_UP`).
      3. `T1` (`ANCHOR_H ★`), `T2` (`VALUE_PLUS ★ >= 68% & <= Fair_Adj - 4¢ & no opposing 3/3 ★`),
         and optimal balanced `2+2` (4 legs) & `3+2` (5 legs) split combos.
    """
    import math
    from typing import Mapping

    from backend.kalshi_live_prices import (
        KalshiLivePriceFeed,
        evaluate_game_kalshi_market_gate,
        parse_kalshi_market_quote,
        parse_kalshi_nba_ticker,
    )
    from backend.live_injury_monitor import (
        LiveInjuryMonitor,
        compute_pending_card_injury_adjusted_fair,
        count_consecutive_missed_games,
    )
    from backend.pregame_form_engine import (
        build_balanced_split_combos,
        build_slate_operational_baskets,
    )

    # --- 1. T3b: Kalshi Ticker, Dollar String Parsing, 2-Min Cache & Market Sanity Veto (>12¢) ---
    tk = parse_kalshi_nba_ticker("KXNBAGAME-26DEC31BKNSAC-BKN")
    assert tk is not None
    assert tk["date"] == "2026-12-31"
    assert tk["away_tricode"] == "BKN"
    assert tk["home_tricode"] == "SAC"
    assert tk["side_tricode"] == "BKN"

    q_bkn = parse_kalshi_market_quote(
        {
            "ticker": "KXNBAGAME-26DEC31BKNSAC-BKN",
            "status": "active",
            "yes_bid": None,
            "yes_ask": None,
            "yes_bid_dollars": "0.6400",
            "yes_ask_dollars": "0.6500",
            "last_price_dollars": "0.6500",
            "volume_fp": "63435.18",
        }
    )
    assert q_bkn is not None
    assert q_bkn["kalshi_live_cents"] == 65
    assert q_bkn["yes_bid_cents"] == 64
    assert q_bkn["yes_ask_cents"] == 65

    call_count = {"n": 0}
    should_fail = {"v": False}

    def _mock_kalshi_http(url: str, headers: Mapping[str, str], timeout_sec: float):
        call_count["n"] += 1
        assert "series_ticker=KXNBAGAME" in url
        if should_fail["v"]:
            return 503, b"", "HTTP 503"
        body = {
            "cursor": "",
            "markets": [
                {
                    "ticker": "KXNBAGAME-26DEC31BKNSAC-BKN",
                    "status": "active",
                    "yes_bid_dollars": "0.6400",
                    "yes_ask_dollars": "0.6500",
                },
                {
                    "ticker": "KXNBAGAME-26DEC31MIAOKC-OKC",
                    "status": "active",
                    "yes_bid_dollars": "0.5500",
                    "yes_ask_dollars": "0.5600",
                },
            ],
        }
        return 200, json.dumps(body).encode("utf-8"), None

    feed = KalshiLivePriceFeed(http_fetcher=_mock_kalshi_http, cache_ttl_sec=120.0)
    snap1 = feed.get_snapshot()
    assert snap1["available"] is True
    assert snap1["cache_hit"] is False
    assert snap1["markets_count"] == 2
    assert call_count["n"] == 1

    # Second call within 2-min TTL MUST hit memory cache without calling HTTP again
    snap2 = feed.get_snapshot()
    assert snap2["cache_hit"] is True
    assert call_count["n"] == 1

    # Graceful stale fallback when upstream fails on forced refresh
    should_fail["v"] = True
    snap_stale = feed.get_snapshot(force_refresh=True)
    assert snap_stale["available"] is True
    assert snap_stale["is_stale"] is True
    assert snap_stale["status"] == "STALE_CACHE_FALLBACK"

    # Market Sanity Veto exact boundary (> 12c below Base Fair c)
    okc_quotes = feed.lookup_matchup_quotes(
        game_date="2026-12-31", away_tricode="MIA", home_tricode="OKC", snapshot=snap1
    )
    veto_20c = evaluate_game_kalshi_market_gate(
        away_tricode="MIA",
        home_tricode="OKC",
        recommended_team_tricode="OKC",
        base_fair_cents=76,
        fair_adj_cents=70,
        matchup_quotes=okc_quotes,
    )
    assert veto_20c["kalshi_live_cents"] == 56
    assert veto_20c["edge_cents"] == 14  # 70 - 56
    assert veto_20c["market_sanity_veto"] is True  # 76 - 56 = 20 > 12

    no_veto_exact_12c = evaluate_game_kalshi_market_gate(
        away_tricode="MIA",
        home_tricode="OKC",
        recommended_team_tricode="OKC",
        base_fair_cents=68,  # 68 - 56 = 12 (not strictly > 12)
        fair_adj_cents=68,
        matchup_quotes=okc_quotes,
    )
    assert no_veto_exact_12c["market_sanity_veto"] is False

    # --- 2. T3a: 15-Game LONG_TERM_OUT (>5 missed) vs FRESH_STAR_OUT (<=5 missed) & -0.28/+0.28 Logit ---
    last15_det = [(f"401910{100 + i}", f"2026-12-{i + 1:02d}") for i in range(15)]
    # Cade Cunningham: 0 played in last 15 -> 15 consecutive missed (> 5 => LONG_TERM_OUT)
    c_missed_cade, p15_cade = count_consecutive_missed_games(last15_det, set(), "2026-11-22")
    assert c_missed_cade == 15 and p15_cade == 0
    # Tyrese Haliburton: played game #8 (index 7), missed games #9..#15 -> 7 consecutive missed (> 5 => LONG_TERM_OUT)
    c_missed_hali, p15_hali = count_consecutive_missed_games(
        last15_det, {last15_det[7][0]}, last15_det[7][1]
    )
    assert c_missed_hali == 7 and p15_hali == 1
    # Fresh star: played game #14 (index 13), missed only game #15 -> 1 consecutive missed (<= 5 => FRESH_STAR_OUT)
    c_missed_fresh, p15_fresh = count_consecutive_missed_games(
        last15_det, {last15_det[13][0]}, last15_det[13][1]
    )
    assert c_missed_fresh == 1 and p15_fresh == 1

    # Verify exact -0.28 / +0.28 logit formula on PENDING card without mutating base Model_Prob_UP
    pending_card = {
        "game_id": "0022600999",
        "actual_dir": "PENDING",
        "predicted_dir": "DOWN",  # Away team LAL selected
        "model_prob_up_pct": 20.0,  # Base Home(NOP)=20%, Away(LAL)=80% -> z_base = ln(0.2/0.8) = -1.386294
        "fair_prob_pct": 80.0,
        "fair_cents": 80,
        "fair_up_cents": 20,
        "fair_down_cents": 80,
    }
    # Home team (NOP, opponent of LAL) has 1 fresh star out (Zion) -> delta_logit_up = -0.28 => LAL gets +0.28 logit!
    compute_pending_card_injury_adjusted_fair(
        pending_card,
        home_fresh_star_outs=["Zion Williamson"],
        away_fresh_star_outs=[],
    )
    assert pending_card["model_prob_up_pct"] == 20.0  # Untouched base!
    assert pending_card["fair_cents"] == 80           # Untouched base!
    assert pending_card["injury_logit_delta_up"] == -0.28
    assert pending_card["injury_logit_delta_selected"] == 0.28
    expected_p_up = 1.0 / (1.0 + math.exp(-(math.log(0.20 / 0.80) - 0.28)))
    expected_lal_cents = int(round((1.0 - expected_p_up) * 100.0))
    assert pending_card["fair_adj_cents"] == expected_lal_cents == 84

    # Verify LONG_TERM_OUT suppresses false STAR_OUT_ALERT in LiveInjuryMonitor
    app_lt = create_app(data_dir=tmp_path)
    mon_lt: LiveInjuryMonitor = app_lt.state.injury_monitor
    roster_cade_lt = mon_lt._merge_team_roster_status(
        game_date="2027-01-01",
        team_tricode="DET",
        cdn_side=None,
        lineup_locked=False,
        pdf_parsed={"by_date_team": {}, "submitted_by_date_team": {("2027-01-01", "DET"): True}},
        pdf_meta={},
        espn_injuries_team=[
            {
                "player_name": "Cade Cunningham",
                "player_key": "cade cunningham",
                "athlete_id": "4432166",
                "team_tricode": "DET",
                "position": "PG",
                "status_code": "OUT",
                "raw_status": "Out",
                "reason": "Knee",
                "reported_at_utc": "2026-12-31T21:00:00Z",  # Newer than sheet sync, yet 15 games missed!
                "is_two_way_gleague": False,
                "source": "ESPN_INJURIES_JSON",
            }
        ],
        espn_leaders_team=None,
        last_sheet_sync_dt=dt.datetime(2026, 12, 30, 12, 0, tzinfo=dt.timezone.utc),
        now_utc=dt.datetime(2026, 12, 31, 22, 0, tzinfo=dt.timezone.utc),
        team_participation_by_key={
            "cade cunningham": {
                "consecutive_missed_games": 15,
                "played_in_last_15": 0,
                "last_played_date": "2026-11-22",
            }
        },
    )
    cade_p = roster_cade_lt["players"][0]
    assert cade_p["is_long_term_out"] is True
    assert cade_p["is_fresh_star_out"] is False
    assert cade_p["absence_type"] == "LONG_TERM_OUT"
    empty_opp = {"players": [], "official_pdf_submitted": True, "chips": [], "starters": []}
    gate_det = mon_lt._evaluate_combo_safety_gate(
        game={
            "game_id": "0022600501",
            "home_tricode": "DET",
            "away_tricode": "ORL",
            "start_time_utc": "2027-01-02T00:30:00Z",
        },
        away_roster=empty_opp,
        home_roster=roster_cade_lt,
        selected_team_tricode="DET",
        action_tier_key="COMBO_CORE",
        lineup_locked=False,
        last_sheet_synced_at="2026-12-30T12:00:00Z",
        now_utc=dt.datetime(2026, 12, 31, 22, 0, tzinfo=dt.timezone.utc),
    )
    assert gate_det["gate_status"] == "READY"
    assert gate_det["selected_team_fresh_star_outs"] == []
    assert gate_det["selected_team_long_term_star_outs_15g"] == ["Cade Cunningham"]

    # --- 3. T1 (ANCHOR_H ★), T2 (VALUE_PLUS ★), Market Sanity Veto & 2+2 / 3+2 Split Combos ---
    def _mk_pending_card(
        gid: str,
        matchup: str,
        pred_dir: str,
        team: str,
        tier_key: str,
        at_key: str,
        base_fair: int,
        adj_fair: int,
        kalshi_c: int,
        *,
        gate_st: str = "READY",
        sel_fresh_15g: Optional[List[str]] = None,
        ast_dir: str = "UP",
        ast_3of3: bool = False,
    ) -> Dict[str, Any]:
        veto = (base_fair - kalshi_c) > 12
        return {
            "game_id": gid,
            "date": "2026-12-31",
            "matchup": matchup,
            "start_time_utc": f"2027-01-01T0{gid[-1]}:00:00Z",
            "actual_dir": "PENDING",
            "predicted_dir": pred_dir,
            "predicted_team_tricode": team,
            "tier_key": tier_key,
            "tier_short_fa": tier_key,
            "fair_prob_pct": float(base_fair),
            "fair_cents": base_fair,
            "fair_adj_prob_pct": float(adj_fair),
            "fair_adj_cents": adj_fair,
            "astro_twins": {"astro_predicted_dir": ast_dir, "is_3of3": ast_3of3, "raw_purity_pct": 62.0},
            "action_tier": {
                "action_tier_key": at_key,
                "recommended_team_tricode": team,
                "recommended_dir": pred_dir,
            },
            "live_injury": {
                "combo_safety_gate": {
                    "gate_status": gate_st,
                    "selected_team_fresh_star_outs_15g": list(sel_fresh_15g or []),
                }
            },
            "kalshi_market": {
                "available": True,
                "kalshi_live_cents": kalshi_c,
                "base_fair_cents": base_fair,
                "fair_adj_cents": adj_fair,
                "edge_cents": adj_fair - kalshi_c,
                "market_sanity_veto": veto,
                "veto_badge_fa": "⚠️ شکاف بازار" if veto else None,
            },
        }

    cards_6 = [
        # 1. Clean COMBO_CORE (BOS 82c <= 92c) -> CORE ★
        _mk_pending_card("g1", "BOS @ UTA", "DOWN", "BOS", "TIER_1", "COMBO_CORE", 92, 92, 82, ast_dir="DOWN", ast_3of3=True),
        # 2. Clean COMBO_CORE (SAS 89c <= 90c) -> CORE ★
        _mk_pending_card("g2", "SAS @ WAS", "DOWN", "SAS", "TIER_1", "COMBO_CORE", 90, 90, 89, ast_dir="DOWN"),
        # 3. T1: TIER_H with READY & Kalshi 76c <= Fair_Adj 78c -> promoted to ANCHOR_H ★!
        _mk_pending_card("g3", "PHI @ MIL", "DOWN", "PHI", "TIER_1", "TIER_H", 78, 78, 76, ast_dir="UP", ast_3of3=True),
        # 4. T2: Tier 2 (divergent 2/3 astro, formerly TIER_X) with Fair_Adj 69% >= 68%, READY, Kalshi 65c <= 69-4 -> VALUE_PLUS ★!
        _mk_pending_card("g4", "BKN @ SAC", "DOWN", "BKN", "TIER_2", "TIER_X", 69, 69, 65, ast_dir="UP", ast_3of3=False),
        # 5. VETOED COMBO_CORE: Market Sanity Veto (Kalshi 56c vs Base Fair 76c -> -20c > 12c) -> excluded from combo!
        _mk_pending_card("g5", "MIA @ OKC", "UP", "OKC", "TIER_1", "COMBO_CORE", 76, 70, 56, ast_dir="UP", ast_3of3=True),
        # 6. REJECTED T2: Tier 2 where astro IS 3/3 ★ against predicted_dir -> must NOT enter as VALUE_PLUS ★!
        _mk_pending_card("g6", "CLE @ CHI", "DOWN", "CLE", "TIER_2", "TIER_X", 70, 70, 62, ast_dir="UP", ast_3of3=True),
    ]

    baskets_4leg = build_slate_operational_baskets("2026-12-31", cards_6, {"any_active": False})
    assert baskets_4leg["partition_sum_check"] == 6
    cb4 = baskets_4leg["combo_basket"]
    assert cb4["total_count"] == 4
    assert cb4["anchor_h_count"] == 1
    assert cb4["value_plus_count"] == 1
    assert {g["game_id"]: g["combo_leg_role"] for g in (cb4["core_games"] + cb4["plus_games"])} == {
        "g1": "COMBO_CORE",
        "g2": "COMBO_CORE",
        "g3": "ANCHOR_H",
        "g4": "VALUE_PLUS",
    }
    # 4 approved legs -> must generate balanced 2+2 split combos!
    assert cb4["split_combos"] is not None
    assert cb4["split_combos"]["mode"] == "2+2"
    assert [c["leg_count"] for c in cb4["split_combos"]["combos"]] == [2, 2]

    # Add a 5th approved leg -> must generate balanced 3+2 split combos!
    cards_7 = cards_6 + [
        _mk_pending_card("g7", "DEN @ POR", "DOWN", "DEN", "TIER_2", "COMBO_PLUS", 72, 72, 66, ast_dir="DOWN", ast_3of3=False)
    ]
    baskets_5leg = build_slate_operational_baskets("2026-12-31", cards_7, {"any_active": False})
    assert baskets_5leg["partition_sum_check"] == 7
    cb5 = baskets_5leg["combo_basket"]
    assert cb5["total_count"] == 5
    assert cb5["split_combos"] is not None
    assert cb5["split_combos"]["mode"] == "3+2"
    assert [c["leg_count"] for c in cb5["split_combos"]["combos"]] == [3, 2]
    assert build_balanced_split_combos(cb5["core_games"][:2]) is None
