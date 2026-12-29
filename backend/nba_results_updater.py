"""
Official NBA Results Sync Engine (`backend/nba_results_updater.py`) for NBA-FILTER-PRIORITY.

Replaces `price_updater.py` with zero `yfinance` / Yahoo dependencies:
- Fetches official NBA live scoreboard & season schedule from:
    * `https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json`
    * `https://cdn.nba.com/static/json/staticData/scheduleLeagueV2_1.json`
  with standard browser `User-Agent`, `Referer: https://www.nba.com/`, and `Origin: https://www.nba.com`.
- Settles STRICTLY `gameStatus == 3` (`Final`, including Overtime `OT`) games; `gameStatus in (1, 2)` remain `PENDING`.
- Surgical 7-Cell Outcome Mutation ONLY (100% zero mutation across all 87 non-price astro/decan/GEO-FIG/gematria columns):
    1. `DAILY PRIC` (col 3, idx 2)   = `Home_Score - Away_Score`
    2. `Open_Price` (col 89, idx 88) = `Away_Score`
    3. `Close_Price` (col 90, idx 89)= `Home_Score`
    4. `Price_Change` (col 91, idx 90)= `Home_Score - Away_Score`
    5. `Return_Pct` (col 92, idx 91) = `Home_Score + Away_Score`
    6. `Actual_Dir` (col 93, idx 92) = `'UP'` (Home Win) | `'DOWN'` (Away Win)
    7. `Twin_Result` (col 94, idx 93)= `'N/A'`
- Updates BOTH `/app/data/nba_fullname.parquet` and `/app/data/nba_tricode.parquet` atomically and exposes
  an autonomous background asyncio scheduler plus `GET /api/prices/status` and `POST /api/prices/sync`.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from zoneinfo import ZoneInfo

import pyarrow.parquet as pq

from .asset_config import (
    CORE_PROFILE_IDS,
    FULLNAME_PROFILE_ID,
    NBA_SCHEDULE_URL,
    NBA_SCOREBOARD_URL,
    TRICODE_PROFILE_ID,
    validate_nba_score,
)
from .ingestion import normalize_nba_game_id_str, rows_to_parquet
from .nba_astro_builder import fetch_nba_cdn_json
from .schema import COLUMNS_94, normalize_date_str
from .storage import StorageManager

NY_TZ = ZoneInfo("America/New_York")
BACKGROUND_SYNC_INTERVAL_SEC: int = 900  # Every 15 minutes in production

NBAFeedFetcherFn = Callable[[], Tuple[Optional[Mapping[str, Any]], Optional[Mapping[str, Any]]]]

META_COLS_TO_PRESERVE: Tuple[str, ...] = (
    "game_id",
    "norm_date",
    "away_tricode",
    "home_tricode",
    "away_full_name",
    "home_full_name",
    "matchup",
    "arena_name",
    "arena_city",
    "arena_state",
    "arena_tz",
    "arena_lat",
    "arena_lon",
    "is_neutral",
    "start_time_utc",
    "start_time_local",
    "start_time_et",
    "deg1",
    "deg2",
    "deg3",
    "home_gem",
    "away_gem",
    "combined_gem",
    "asc_deg",
    "mc_deg",
    "game_status",
    "game_status_text",
)


def _atomic_write_json(target_path: Path, data: Any) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target_path.parent),
            prefix=f".{target_path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_name = tf.name
            json.dump(data, tf, ensure_ascii=False, indent=2)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_name, target_path)
    except Exception:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        raise


def extract_final_nba_games_map(
    scoreboard_payload: Optional[Mapping[str, Any]],
    schedule_payload: Optional[Mapping[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """
    Build lookup dictionary of ONLY `gameStatus == 3` (`Final`, including OT) NBA games indexed by:
      - official `game_id` (`"0022600439"`)
      - composite key `"YYYY-MM-DD_AWAY_HOME"` (e.g. `"2026-12-25_CLE_NYK"`)
    Any game with `gameStatus != 3` (1 = Scheduled, 2 = Live/In-Progress) is strictly excluded!
    """
    finals: Dict[str, Dict[str, Any]] = {}

    def _ingest_game(g: Mapping[str, Any], fallback_date_iso: str = "") -> None:
        try:
            status_num = int(g.get("gameStatus") or 0)
        except (TypeError, ValueError):
            return
        if status_num != 3:
            return

        ht = g.get("homeTeam") or {}
        at = g.get("awayTeam") or {}
        h_tri = str(ht.get("teamTricode") or "").strip().upper()
        a_tri = str(at.get("teamTricode") or "").strip().upper()
        raw_h = ht.get("score")
        raw_a = at.get("score")
        if raw_h is None or raw_a is None:
            return
        if validate_nba_score(raw_h) is None or validate_nba_score(raw_a) is None:
            return
        h_sc = int(round(float(raw_h)))
        a_sc = int(round(float(raw_a)))
        if h_sc == a_sc:
            # NBA Final games (including OT) never end in a tie
            return

        gid = normalize_nba_game_id_str(g.get("gameId"))
        est_raw = str(g.get("gameDateEst") or g.get("gameEt") or fallback_date_iso or "").strip()
        date_iso = est_raw[:10] if len(est_raw) >= 10 and est_raw[4:5] == "-" else fallback_date_iso
        if not date_iso:
            utc_raw = str(g.get("gameTimeUTC") or g.get("gameDateTimeUTC") or "").strip()
            if utc_raw:
                try:
                    iso_u = utc_raw[:-1] + "+00:00" if utc_raw.endswith(("Z", "z")) else utc_raw
                    date_iso = datetime.datetime.fromisoformat(iso_u).astimezone(NY_TZ).date().isoformat()
                except ValueError:
                    date_iso = ""

        rec = {
            "game_id": gid,
            "date_et": date_iso,
            "away_tricode": a_tri,
            "home_tricode": h_tri,
            "away_score": a_sc,
            "home_score": h_sc,
            "score_diff": h_sc - a_sc,
            "total_points": h_sc + a_sc,
            "actual_dir": "UP" if h_sc > a_sc else "DOWN",
            "game_status": 3,
            "game_status_text": str(g.get("gameStatusText") or "Final").strip() or "Final",
        }
        if gid:
            finals[gid] = rec
        if date_iso and a_tri and h_tri:
            finals[f"{date_iso}_{a_tri}_{h_tri}"] = rec

    if schedule_payload:
        ls = schedule_payload.get("leagueSchedule") or {}
        for gd in ls.get("gameDates") or []:
            for g_item in gd.get("games") or []:
                _ingest_game(g_item)

    # Overlay todaysScoreboard_00.json second so just-finished live Final/OT games win immediately
    if scoreboard_payload:
        sb = scoreboard_payload.get("scoreboard") or {}
        sb_date = str(sb.get("gameDate") or "").strip()[:10]
        for g_item in sb.get("games") or []:
            _ingest_game(g_item, fallback_date_iso=sb_date)

    return finals


class NBAResultsUpdater:
    """
    Surgical In-Place NBA Results Updater (`gameStatus == 3` Final with OT) across
    `/app/data/nba_fullname.parquet` & `/app/data/nba_tricode.parquet`.
    Never touches any of the 87 non-price astrological, decan, 4-digit `GEO-FIG`, or gematria columns.
    """

    def __init__(
        self,
        storage: StorageManager,
        engine: Any,
        smart_engine: Any,
        *,
        feed_fetcher: Optional[NBAFeedFetcherFn] = None,
        poll_interval_sec: int = BACKGROUND_SYNC_INTERVAL_SEC,
    ) -> None:
        self.storage = storage
        self.engine = engine
        self.smart_engine = smart_engine
        self._feed_fetcher = feed_fetcher
        self.poll_interval_sec = max(60, int(poll_interval_sec))
        self.status_file = self.storage.data_dir / "nba_results_sync_status.json"
        self._lock = threading.RLock()
        self._bg_task: Optional[asyncio.Task[None]] = None
        self._stop_event: Optional[asyncio.Event] = None

    @staticmethod
    def _format_et(dt_utc: datetime.datetime) -> str:
        ny = dt_utc.astimezone(NY_TZ)
        tz_abbr = ny.tzname() or "ET"
        return f"{ny.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"

    def _load_saved_status(self) -> Dict[str, Any]:
        if not self.status_file.exists():
            return {}
        try:
            with open(self.status_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _default_fetch_feeds(self) -> Tuple[Optional[Mapping[str, Any]], Optional[Mapping[str, Any]]]:
        sb: Optional[Mapping[str, Any]] = None
        sc: Optional[Mapping[str, Any]] = None
        last_err: Optional[Exception] = None
        try:
            sb = fetch_nba_cdn_json(NBA_SCOREBOARD_URL, timeout=20.0)
        except Exception as exc:
            last_err = exc
        try:
            sc = fetch_nba_cdn_json(NBA_SCHEDULE_URL, timeout=35.0)
        except Exception as exc:
            last_err = exc
        if sb is None and sc is None:
            raise RuntimeError(f"عدم دسترسی به فید رسمی نتایج NBA (cdn.nba.com): {last_err}")
        return sb, sc

    def get_status(
        self,
        profile_id: Optional[str] = None,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Dict[str, Any]:
        dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
        if dt_now.tzinfo is None:
            dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
        ny_today = dt_now.astimezone(NY_TZ).date()
        saved = self._load_saved_status()

        last_settled_date: Optional[str] = saved.get("last_settled_date")
        first_pending_date: Optional[str] = saved.get("first_pending_date")
        settled_rows: Optional[int] = saved.get("settled_rows")
        pending_rows: Optional[int] = saved.get("pending_rows")
        has_dataset = False

        try:
            state = self.storage.load_profiles_state()
            pid = profile_id or state["active_profile_id"]
            pq_path = self.storage.parquet_path(pid)
            if pq_path.exists():
                has_dataset = True
                audit = self.engine.get_dataset_audit(pid, pq_path)
                last_settled_date = audit.get("last_settled_date")
                first_pending_date = audit.get("first_pending_date")
                settled_rows = audit.get("settled_rows")
                pending_rows = audit.get("pending_rows")
        except Exception:
            pass

        needs_settlement = bool(
            has_dataset and first_pending_date and first_pending_date <= ny_today.isoformat()
        )
        last_err = saved.get("last_error")
        last_sync_et = saved.get("last_success_et") or saved.get("last_attempt_et")
        last_sync_utc = saved.get("last_success_utc") or saved.get("last_attempt_utc")
        last_status_val = "ERROR" if last_err else ("OK" if last_sync_utc else "READY")

        return {
            "ok": True,
            "symbol": "NBA",
            "feed_source": "cdn.nba.com (todaysScoreboard_00 + scheduleLeagueV2_1)",
            "session_close_rule": "gameStatus == 3 (Final + OT)",
            "auto_enabled": True,
            "auto_schedule_enabled": True,
            "poll_interval_sec": self.poll_interval_sec,
            "auto_sync_sheets": False,
            "has_dataset": has_dataset,
            "now_utc": dt_now.isoformat(),
            "now_et": self._format_et(dt_now),
            "settled_cutoff_date": ny_today.isoformat(),
            "needs_settlement": needs_settlement,
            "last_settled_date": last_settled_date,
            "last_settled_matchup": saved.get("latest_matchup"),
            "last_settled_score": saved.get("latest_score_label"),
            "first_pending_date": first_pending_date,
            "settled_rows": settled_rows,
            "pending_rows": pending_rows,
            "latest_away_score": saved.get("latest_open_price"),
            "latest_home_score": saved.get("latest_close_price"),
            "latest_score_diff": saved.get("latest_price_change"),
            "latest_total_points": saved.get("latest_return_pct"),
            "latest_actual_dir": saved.get("latest_actual_dir"),
            "last_attempt_utc": saved.get("last_attempt_utc"),
            "last_attempt_et": saved.get("last_attempt_et"),
            "last_success_utc": saved.get("last_success_utc"),
            "last_success_et": saved.get("last_success_et"),
            "last_sync_utc": last_sync_utc,
            "last_sync_et": last_sync_et,
            "last_trigger": saved.get("last_trigger"),
            "last_status": last_status_val,
            "last_message": str(saved.get("last_message") or ""),
            "newly_settled_games": saved.get("newly_settled_games") or [],
            "newly_settled_dates": saved.get("newly_settled_dates") or [],
            "last_error": last_err,
        }

    def _update_single_parquet_in_place(
        self,
        pid: str,
        pq_path: Path,
        finals_map: Mapping[str, Mapping[str, Any]],
    ) -> Tuple[bool, List[Dict[str, Any]]]:
        schema_names = set(pq.read_schema(pq_path).names)
        read_cols = [c.str_col for c in COLUMNS_94] + [m for m in META_COLS_TO_PRESERVE if m in schema_names]
        tbl = pq.read_table(pq_path, columns=read_cols)
        num_rows = tbl.num_rows
        cols_py = [tbl[c.str_col].to_pylist() for c in COLUMNS_94]
        meta_py = {m: tbl[m].to_pylist() for m in META_COLS_TO_PRESERVE if m in schema_names}

        header_94 = [c.name for c in COLUMNS_94]
        updated_rows: List[List[str]] = [header_94]
        updated_meta: List[Dict[str, Any]] = []
        newly_settled: List[Dict[str, Any]] = []

        for r_i in range(num_rows):
            row_out = [str(cols_py[c_i][r_i] or "") for c_i in range(94)]
            m_rec: Dict[str, Any] = {m: meta_py[m][r_i] for m in meta_py}
            gid = normalize_nba_game_id_str(m_rec.get("game_id"))
            if gid:
                m_rec["game_id"] = gid
            nd = str(m_rec.get("norm_date") or normalize_date_str(row_out[20], row_out[1]) or "").strip()
            a_tri = str(m_rec.get("away_tricode") or "").strip().upper()
            h_tri = str(m_rec.get("home_tricode") or "").strip().upper()
            comp_key = f"{nd}_{a_tri}_{h_tri}" if (nd and a_tri and h_tri) else ""

            cur_dir = row_out[92].strip().upper()
            if cur_dir not in ("UP", "DOWN"):
                fin = finals_map.get(gid) or (finals_map.get(comp_key) if comp_key else None)
                if fin is not None and int(fin.get("game_status") or 0) == 3:
                    a_sc = int(fin["away_score"])
                    h_sc = int(fin["home_score"])
                    diff_sc = h_sc - a_sc
                    tot_sc = h_sc + a_sc
                    dir_str = "UP" if h_sc > a_sc else "DOWN"

                    # STRICTLY mutate ONLY the 7 outcome cells; all 87 non-price astro/GEO-FIG/gematria cells untouched!
                    row_out[2] = str(diff_sc)
                    row_out[88] = str(a_sc)
                    row_out[89] = str(h_sc)
                    row_out[90] = str(diff_sc)
                    row_out[91] = str(tot_sc)
                    row_out[92] = dir_str
                    if row_out[93].strip().upper() in ("", "PENDING"):
                        row_out[93] = "N/A"

                    m_rec["game_status"] = 3
                    m_rec["game_status_text"] = str(fin.get("game_status_text") or "Final")
                    newly_settled.append(
                        {
                            "game_id": gid or fin.get("game_id") or comp_key,
                            "date": nd or fin.get("date_et") or "",
                            "matchup": f"{a_tri or fin.get('away_tricode')} @ {h_tri or fin.get('home_tricode')}",
                            "away_score": a_sc,
                            "home_score": h_sc,
                            "score_diff": diff_sc,
                            "total_points": tot_sc,
                            "actual_dir": dir_str,
                        }
                    )

            updated_rows.append(row_out)
            updated_meta.append(m_rec)

        if not newly_settled:
            return False, []

        rows_to_parquet(
            updated_rows,
            pq_path,
            source_label="nba_results_sync",
            game_meta_list=updated_meta if meta_py else None,
        )
        self.storage.update_profile_sync_meta(pid, "nba_results_sync")
        self.engine.invalidate(pid)
        self.smart_engine.invalidate(pid)
        return True, newly_settled

    def sync_prices(
        self,
        *,
        profile_id: Optional[str] = None,
        now_utc: Optional[datetime.datetime] = None,
        trigger: str = "MANUAL",
    ) -> Dict[str, Any]:
        """
        Synchronize `gameStatus == 3` (`Final` + `OT`) NBA scores surgically across all 5 isolated
        DatasetMode Parquet files (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`, `FULL_NAME`, `TRICODE`)
        without modifying any of the 87 non-price columns.
        """
        with self._lock:
            dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
            if dt_now.tzinfo is None:
                dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
            now_iso = dt_now.isoformat()
            now_et = self._format_et(dt_now)

            state = self.storage.load_profiles_state()
            active_pid = profile_id or state["active_profile_id"]

            # Sync all 5 core modes whenever they exist on disk (plus custom profile_id if specified)
            candidate_pids: List[str] = []
            for p_cand in (active_pid, *CORE_PROFILE_IDS):
                if p_cand and p_cand not in candidate_pids and self.storage.parquet_path(p_cand).exists():
                    candidate_pids.append(p_cand)

            if not candidate_pids:
                msg = (
                    "دیتابیس NBA هنوز خالی است؛ روی «به‌روزرسانی از شیت‌ها» کلیک کنید "
                    "یا فایل اکسل ۹۴/۱۱۳ ستونی (.xlsx) را بارگذاری نمایید."
                )
                return {
                    "ok": True,
                    "synced": False,
                    "updated": False,
                    "profile_id": active_pid,
                    "reason": "dataset_empty",
                    "message": msg,
                    "newly_settled_count": 0,
                    "newly_settled_games": [],
                    "newly_settled_dates": [],
                    "status": self.get_status(active_pid, now_utc=dt_now),
                }

            try:
                fetcher = self._feed_fetcher or self._default_fetch_feeds
                sb_payload, sc_payload = fetcher()
                finals_map = extract_final_nba_games_map(sb_payload, sc_payload)

                any_updated = False
                primary_newly_settled: List[Dict[str, Any]] = []
                for idx_p, pid_t in enumerate(candidate_pids):
                    pq_t = self.storage.parquet_path(pid_t)
                    upd_flag, settled_list = self._update_single_parquet_in_place(pid_t, pq_t, finals_map)
                    if upd_flag:
                        any_updated = True
                    if idx_p == 0 or not primary_newly_settled:
                        if settled_list:
                            primary_newly_settled = settled_list

                primary_pq = self.storage.parquet_path(candidate_pids[0])
                audit_now = self.engine.get_dataset_audit(candidate_pids[0], primary_pq)
                newly_dates = sorted({g["date"] for g in primary_newly_settled if g.get("date")})

                latest_g = primary_newly_settled[-1] if primary_newly_settled else None
                prev_saved = self._load_saved_status()

                if any_updated and latest_g:
                    msg = (
                        f"{len(primary_newly_settled)} مسابقه NBA با وضعیت قطعی Final (با احتساب OT) تسویه شد "
                        f"(آخرین نتیجه: {latest_g['matchup']} · {latest_g['away_score']}-{latest_g['home_score']} ← {latest_g['actual_dir']})."
                    )
                else:
                    msg = (
                        f"تمام مسابقات پایان‌یافته NBA تا تاریخ {audit_now.get('last_settled_date') or 'جاری'} "
                        f"به‌روز هستند ({audit_now.get('settled_rows', 0)} بازی Final، {audit_now.get('pending_rows', 0)} بازی PENDING)."
                    )

                status_payload = {
                    **prev_saved,
                    "last_settled_date": audit_now.get("last_settled_date"),
                    "first_pending_date": audit_now.get("first_pending_date"),
                    "settled_rows": audit_now.get("settled_rows"),
                    "pending_rows": audit_now.get("pending_rows"),
                    "latest_matchup": latest_g["matchup"] if latest_g else prev_saved.get("latest_matchup"),
                    "latest_score_label": (
                        f"{latest_g['away_score']}-{latest_g['home_score']}"
                        if latest_g
                        else prev_saved.get("latest_score_label")
                    ),
                    "latest_open_price": latest_g["away_score"] if latest_g else prev_saved.get("latest_open_price"),
                    "latest_close_price": latest_g["home_score"] if latest_g else prev_saved.get("latest_close_price"),
                    "latest_price_change": latest_g["score_diff"] if latest_g else prev_saved.get("latest_price_change"),
                    "latest_return_pct": latest_g["total_points"] if latest_g else prev_saved.get("latest_return_pct"),
                    "latest_actual_dir": latest_g["actual_dir"] if latest_g else prev_saved.get("latest_actual_dir"),
                    "last_attempt_utc": now_iso,
                    "last_attempt_et": now_et,
                    "last_success_utc": now_iso,
                    "last_success_et": now_et,
                    "last_trigger": trigger,
                    "last_message": msg,
                    "newly_settled_games": primary_newly_settled,
                    "newly_settled_dates": newly_dates,
                    "last_error": None,
                }
                _atomic_write_json(self.status_file, status_payload)

                return {
                    "ok": True,
                    "synced": True,
                    "updated": any_updated,
                    "profile_id": candidate_pids[0],
                    "updated_profiles": candidate_pids if any_updated else [],
                    "symbol": "NBA",
                    "trigger": trigger,
                    "newly_settled_count": len(primary_newly_settled),
                    "newly_settled_games": primary_newly_settled,
                    "newly_settled_dates": newly_dates,
                    "latest_settled_date": audit_now.get("last_settled_date"),
                    "message": msg,
                    "audit": audit_now,
                    "status": self.get_status(candidate_pids[0], now_utc=dt_now),
                }
            except Exception as exc:
                prev_saved = self._load_saved_status()
                err_txt = str(exc)
                _atomic_write_json(
                    self.status_file,
                    {
                        **prev_saved,
                        "last_attempt_utc": now_iso,
                        "last_attempt_et": now_et,
                        "last_trigger": trigger,
                        "last_error": err_txt,
                        "last_message": f"خطا در دریافت نتایج NBA: {err_txt}",
                    },
                )
                raise

    async def start_background_loop(self) -> None:
        """Start autonomous background NBA Final results sync scheduler (disabled during pytest)."""
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        if self._bg_task is not None and not self._bg_task.done():
            return
        self._stop_event = asyncio.Event()

        async def _runner() -> None:
            assert self._stop_event is not None
            while not self._stop_event.is_set():
                try:
                    has_any = any(
                        self.storage.parquet_path(pid_c).exists()
                        for pid_c in CORE_PROFILE_IDS
                    )
                    if has_any:
                        await asyncio.to_thread(self.sync_prices, trigger="AUTO_SCHEDULER")
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=float(self.poll_interval_sec))
                except asyncio.TimeoutError:
                    continue

        self._bg_task = asyncio.create_task(_runner())

    async def stop_background_loop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._bg_task is not None:
            try:
                await asyncio.wait_for(self._bg_task, timeout=3.0)
            except Exception:
                self._bg_task.cancel()
            self._bg_task = None
