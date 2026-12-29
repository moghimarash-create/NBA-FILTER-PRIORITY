"""100% Database-Driven Multi-Game DuckDB + Parquet Query, Funnel, Anti-Overfitting KPI, Scanner & Radar Engine for NBA-FILTER-PRIORITY."""
from __future__ import annotations

import datetime
import io
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import duckdb
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from .asset_config import ASSET_NAME_FA, PRICE_DECIMALS, SERVICE_CODE, normalize_dataset_mode
from .schema import COLUMNS_94, KEY_GRID_COLUMNS, resolve_column


def _format_stats_dict(
    up_count: int,
    down_count: int,
    pending_count: int,
    total_matched: int,
    avg_chg: Optional[float],
    sum_chg: Optional[float],
    avg_ret: Optional[float],
    sum_ret: Optional[float],
) -> Dict[str, Any]:
    up = int(up_count or 0)
    dn = int(down_count or 0)
    pend = int(pending_count or 0)
    tot = int(total_matched or 0)
    settled = up + dn
    if settled > 0:
        up_pct = round(up / settled * 100.0, 2)
        dn_pct = round(dn / settled * 100.0, 2)
        win_rate = round(max(up, dn) / settled * 100.0, 2)
        if up > dn:
            dom = "UP"
        elif dn > up:
            dom = "DOWN"
        else:
            dom = "NEUTRAL"
    else:
        up_pct = 0.0
        dn_pct = 0.0
        win_rate = 0.0
        dom = "NEUTRAL"

    raw_avg_chg = round(float(avg_chg), max(1, PRICE_DECIMALS)) if avg_chg is not None else 0.0
    raw_sum_chg = round(float(sum_chg), PRICE_DECIMALS) if sum_chg is not None else 0.0
    raw_avg_ret = round(float(avg_ret), 1) if avg_ret is not None else 0.0
    raw_sum_ret = round(float(sum_ret), PRICE_DECIMALS) if sum_ret is not None else 0.0

    sign_mult = -1.0 if dom == "DOWN" else (1.0 if dom == "UP" else 0.0)
    return {
        "total_rows": tot,
        "settled_count": settled,
        "up_count": up,
        "down_count": dn,
        "pending_count": pend,
        "up_pct": up_pct,
        "down_pct": dn_pct,
        "win_rate_pct": win_rate,
        "dominant_dir": dom,
        "avg_price_change": raw_avg_chg,
        "sum_price_change": raw_sum_chg,
        "avg_return_pct": raw_avg_ret,
        "sum_return_pct": raw_sum_ret,
        "directional_avg_usd": round(raw_avg_chg * sign_mult, 1) if dom in ("UP", "DOWN") else 0.0,
        "directional_sum_usd": round(raw_sum_chg * sign_mult, PRICE_DECIMALS) if dom in ("UP", "DOWN") else 0.0,
    }


def _date_minus_days(iso_date: str, days: int) -> str:
    try:
        dt = datetime.date.fromisoformat(iso_date)
        return (dt - datetime.timedelta(days=days)).isoformat()
    except ValueError:
        return "1900-01-01"


_NBA_META_DEFAULTS: Tuple[Tuple[str, str], ...] = (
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


class DuckDBEngine:
    """Thread-safe in-memory DuckDB query engine backed by persistent multi-game NBA Parquet files."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._conn = duckdb.connect(database=":memory:")
        self._loaded_mtimes: Dict[str, int] = {}
        self._table_cols: Dict[str, set[str]] = {}
        self._audit_cache: Dict[str, Dict[str, Any]] = {}
        self._target_row_cache: Dict[Tuple[str, str, str], Optional[Dict[str, Any]]] = {}

    def _table_name(self, profile_id: str) -> str:
        safe = re.sub(r"[^a-zA-Z0-9_]", "_", profile_id.strip().lower())
        return f"dataset_{safe}"

    def ensure_loaded(self, profile_id: str, parquet_path: Path, force: bool = False) -> str:
        if not parquet_path.exists():
            raise FileNotFoundError(f"فایل دیتابیس Parquet برای پروفایل '{profile_id}' یافت نشد: {parquet_path}")
        mtime = parquet_path.stat().st_mtime_ns
        tbl = self._table_name(profile_id)
        with self._lock:
            if force or self._loaded_mtimes.get(profile_id) != mtime:
                escaped_path = str(parquet_path).replace("'", "''")
                self._conn.execute(
                    f"CREATE OR REPLACE TABLE {tbl} AS SELECT * FROM read_parquet('{escaped_path}')"
                )
                cols = {
                    str(r[0])
                    for r in self._conn.execute(f"DESCRIBE {tbl}").fetchall()
                }
                self._table_cols[profile_id] = cols
                self._loaded_mtimes[profile_id] = mtime
                self._audit_cache.pop(profile_id, None)
                for k in list(self._target_row_cache.keys()):
                    if k[0] == profile_id:
                        self._target_row_cache.pop(k, None)
        return tbl

    def _meta_select_sql(self, profile_id: str) -> str:
        cols = self._table_cols.get(profile_id, set())
        parts: List[str] = []
        for col_name, fallback_expr in _NBA_META_DEFAULTS:
            if col_name in cols:
                parts.append(col_name)
            else:
                parts.append(f"{fallback_expr} AS {col_name}")
        return ", ".join(parts)

    @staticmethod
    def _unpack_meta_dict(row_slice: Sequence[Any]) -> Dict[str, Any]:
        return {
            "game_id": str(row_slice[0] or ""),
            "matchup": str(row_slice[1] or ""),
            "away_tricode": str(row_slice[2] or ""),
            "home_tricode": str(row_slice[3] or ""),
            "away_full_name": str(row_slice[4] or ""),
            "home_full_name": str(row_slice[5] or ""),
            "arena_name": str(row_slice[6] or ""),
            "arena_city": str(row_slice[7] or ""),
            "arena_state": str(row_slice[8] or ""),
            "arena_tz": str(row_slice[9] or "America/New_York"),
            "arena_lat": float(row_slice[10] or 0.0),
            "arena_lon": float(row_slice[11] or 0.0),
            "is_neutral": bool(row_slice[12]),
            "start_time_utc": str(row_slice[13] or ""),
            "start_time_local": str(row_slice[14] or ""),
            "start_time_et": str(row_slice[15] or ""),
            "deg1": int(row_slice[16] or 0),
            "deg2": int(row_slice[17] or 0),
            "deg3": int(row_slice[18] or 0),
            "home_gem": int(row_slice[19] or 0),
            "away_gem": int(row_slice[20] or 0),
            "combined_gem": int(row_slice[21] or 0),
            "asc_deg": round(float(row_slice[22] or 0.0), 2),
            "mc_deg": round(float(row_slice[23] or 0.0), 2),
            "game_status": int(row_slice[24] or 1),
            "game_status_text": str(row_slice[25] or ""),
        }

    def invalidate(self, profile_id: str) -> None:
        with self._lock:
            self._loaded_mtimes.pop(profile_id, None)
            self._table_cols.pop(profile_id, None)
            self._audit_cache.pop(profile_id, None)
            for k in list(self._target_row_cache.keys()):
                if k[0] == profile_id:
                    self._target_row_cache.pop(k, None)

    def get_dataset_audit(self, profile_id: str, parquet_path: Path) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tbl = self.ensure_loaded(profile_id, parquet_path)
        with self._lock:
            if profile_id in self._audit_cache:
                cached = dict(self._audit_cache[profile_id])
                cached["query_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
                return cached

            row = self._conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_rows,
                    COUNT(*) FILTER (WHERE is_daily) AS daily_rows,
                    COUNT(*) FILTER (WHERE is_daily AND actual_dir_norm IN ('UP', 'DOWN')) AS settled_rows,
                    COUNT(*) FILTER (WHERE is_daily AND actual_dir_norm = 'UP') AS up_rows,
                    COUNT(*) FILTER (WHERE is_daily AND actual_dir_norm = 'DOWN') AS down_rows,
                    COUNT(*) FILTER (WHERE is_daily AND actual_dir_norm = 'PENDING') AS pending_rows,
                    MIN(norm_date) FILTER (WHERE is_daily AND norm_date <> '') AS min_date,
                    MAX(norm_date) FILTER (WHERE is_daily AND norm_date <> '') AS max_date,
                    MAX(norm_date) FILTER (WHERE is_daily AND actual_dir_norm IN ('UP', 'DOWN') AND norm_date <> '') AS last_settled_date,
                    MIN(norm_date) FILTER (WHERE is_daily AND actual_dir_norm = 'PENDING' AND norm_date <> '') AS first_pending_date,
                    COUNT(DISTINCT norm_date) FILTER (WHERE is_daily AND norm_date <> '') AS unique_dates_count
                FROM {tbl}
                """
            ).fetchone()

            meta_sql = self._meta_select_sql(profile_id)
            cols = self._table_cols.get(profile_id, set())
            order_time = "start_time_utc ASC, row_order ASC" if "start_time_utc" in cols else "row_order ASC"
            game_rows = self._conn.execute(
                f"""
                SELECT
                    row_order,
                    norm_date,
                    actual_dir_norm,
                    s22,
                    n89,
                    n90,
                    n91,
                    n92,
                    {meta_sql}
                FROM {tbl}
                WHERE is_daily AND norm_date <> ''
                ORDER BY norm_date ASC, {order_time}
                """
            ).fetchall()

            games_by_date: Dict[str, List[Dict[str, Any]]] = {}
            weekday_by_date: Dict[str, str] = {}
            for gr in game_rows:
                nd = str(gr[1] or "")
                adir = str(gr[2] or "PENDING")
                wkd = str(gr[3] or "")
                away_sc = int(round(float(gr[4]))) if gr[4] is not None else None
                home_sc = int(round(float(gr[5]))) if gr[5] is not None else None
                margin = int(round(float(gr[6]))) if gr[6] is not None else None
                tot_pts = int(round(float(gr[7]))) if gr[7] is not None else None
                m_info = self._unpack_meta_dict(gr[8:34])
                if wkd and nd not in weekday_by_date:
                    weekday_by_date[nd] = wkd
                games_by_date.setdefault(nd, []).append(
                    {
                        "row_order": int(gr[0]),
                        "game_id": m_info["game_id"],
                        "date": nd,
                        "actual_dir": adir,
                        "weekday": wkd,
                        "matchup": m_info["matchup"] or f"Game #{gr[0]}",
                        "away_tricode": m_info["away_tricode"],
                        "home_tricode": m_info["home_tricode"],
                        "away_full_name": m_info["away_full_name"],
                        "home_full_name": m_info["home_full_name"],
                        "arena_name": m_info["arena_name"],
                        "arena_city": m_info["arena_city"],
                        "arena_tz": m_info["arena_tz"],
                        "is_neutral": m_info["is_neutral"],
                        "start_time_et": m_info["start_time_et"],
                        "start_time_local": m_info["start_time_local"],
                        "deg1": m_info["deg1"],
                        "deg2": m_info["deg2"],
                        "deg3": m_info["deg3"],
                        "asc_deg": m_info["asc_deg"],
                        "mc_deg": m_info["mc_deg"],
                        "away_score": away_sc,
                        "home_score": home_sc,
                        "margin": margin,
                        "total_points": tot_pts,
                        "game_status": m_info["game_status"],
                        "game_status_text": m_info["game_status_text"],
                    }
                )

            dates_summary: List[Dict[str, Any]] = []
            for nd in sorted(games_by_date.keys()):
                g_list = games_by_date[nd]
                u_cnt = sum(1 for g in g_list if g["actual_dir"] == "UP")
                d_cnt = sum(1 for g in g_list if g["actual_dir"] == "DOWN")
                p_cnt = sum(1 for g in g_list if g["actual_dir"] == "PENDING")
                if p_cnt == len(g_list):
                    agg_dir = "PENDING"
                elif len(g_list) == 1:
                    agg_dir = g_list[0]["actual_dir"]
                elif u_cnt > 0 and d_cnt == 0 and p_cnt == 0:
                    agg_dir = "UP"
                elif d_cnt > 0 and u_cnt == 0 and p_cnt == 0:
                    agg_dir = "DOWN"
                else:
                    agg_dir = "SETTLED" if p_cnt == 0 else "PARTIAL"
                dates_summary.append(
                    {
                        "date": nd,
                        "actual_dir": agg_dir,
                        "weekday": weekday_by_date.get(nd, ""),
                        "games_count": len(g_list),
                        "settled_count": u_cnt + d_cnt,
                        "up_count": u_cnt,
                        "down_count": d_cnt,
                        "pending_count": p_cnt,
                    }
                )

            audit = {
                "profile_id": profile_id,
                "columns_count": 94,
                "total_rows": int(row[0] or 0),
                "daily_rows": int(row[1] or 0),
                "weekly_monthly_rows": 0,
                "settled_rows": int(row[2] or 0),
                "up_rows": int(row[3] or 0),
                "down_rows": int(row[4] or 0),
                "pending_rows": int(row[5] or 0),
                "min_date": row[6] or "",
                "max_date": row[7] or "",
                "last_settled_date": row[8] or "",
                "first_pending_date": row[9] or "",
                "unique_dates_count": int(row[10] or 0),
                "weekly_rows": 0,
                "weekly_settled_rows": 0,
                "weekly_up_rows": 0,
                "weekly_down_rows": 0,
                "weekly_pending_rows": 0,
                "weekly_min_date": "",
                "weekly_max_date": "",
                "weekly_last_settled_date": "",
                "weekly_first_pending_date": "",
                "dates": dates_summary,
                "weekly_dates": [],
                "games_by_date": games_by_date,
                "parquet_size_kb": round(parquet_path.stat().st_size / 1024.0, 1),
                "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }
            self._audit_cache[profile_id] = audit
            return dict(audit)

    # ---- Filter compilation ----
    @staticmethod
    def compile_single_filter(step: Dict[str, Any]) -> Tuple[Optional[str], List[Any], ColumnSpec]:
        """Compile a single filter step into a parameterized DuckDB SQL predicate."""
        spec = resolve_column(step.get("col_key") or step.get("column") or step.get("excel_letter"))
        if not step.get("enabled", True):
            return None, [], spec

        negate = bool(step.get("negate", False))
        clauses: List[str] = []
        params: List[Any] = []

        values = step.get("values")
        if isinstance(values, list) and len(values) > 0:
            str_vals = [str(v) for v in values]
            has_blank_token = "(BLANK)" in str_vals or "" in str_vals
            non_blank = [v.strip() for v in str_vals if v not in ("(BLANK)", "")]
            sub_parts: List[str] = []
            if non_blank:
                placeholders = ", ".join(["?"] * len(non_blank))
                sub_parts.append(f"{spec.str_col} IN ({placeholders})")
                params.extend(non_blank)
            if has_blank_token:
                sub_parts.append(f"{spec.str_col} = ''")
            if sub_parts:
                clauses.append("(" + " OR ".join(sub_parts) + ")")

        min_val = step.get("min")
        max_val = step.get("max")
        has_min = min_val is not None and str(min_val).strip() != ""
        has_max = max_val is not None and str(max_val).strip() != ""
        if (has_min or has_max) and spec.has_numeric:
            rng_parts = [f"{spec.num_col} IS NOT NULL"]
            if has_min:
                rng_parts.append(f"{spec.num_col} >= ?")
                params.append(float(min_val))
            if has_max:
                rng_parts.append(f"{spec.num_col} <= ?")
                params.append(float(max_val))
            clauses.append("(" + " AND ".join(rng_parts) + ")")
        elif (has_min or has_max) and spec.kind == "date":
            rng_parts = ["norm_date <> ''"]
            if has_min:
                rng_parts.append("norm_date >= ?")
                params.append(str(min_val).strip())
            if has_max:
                rng_parts.append("norm_date <= ?")
                params.append(str(max_val).strip())
            clauses.append("(" + " AND ".join(rng_parts) + ")")

        if not clauses:
            return None, [], spec

        combined = " AND ".join(clauses)
        if negate:
            combined = f"NOT ({combined})"
        return f"({combined})", params, spec

    @classmethod
    def describe_filter_step(cls, step: Dict[str, Any], spec: ColumnSpec) -> str:
        neg = "NOT " if step.get("negate") else ""
        vals = step.get("values") or []
        min_v = step.get("min")
        max_v = step.get("max")
        parts: List[str] = []
        if vals:
            joined = " | ".join(str(v) for v in vals[:4])
            if len(vals) > 4:
                joined += f" (+{len(vals) - 4})"
            parts.append(f"= {joined}")
        has_min = min_v is not None and str(min_v).strip() != ""
        has_max = max_v is not None and str(max_v).strip() != ""
        if has_min and has_max:
            parts.append(f"[{min_v} .. {max_v}]")
        elif has_min:
            parts.append(f">= {min_v}")
        elif has_max:
            parts.append(f"<= {max_v}")
        expr = " ".join(parts) if parts else "بدون شرط"
        return f"{neg}{spec.excel_letter}:{spec.name} {expr}"

    # ---- Workbench Column Metadata & Target Game Row ----
    def get_target_row_dict(
        self,
        profile_id: str,
        parquet_path: Path,
        target_date: Optional[str] = None,
        daily_only: bool = True,
        weekly_only: bool = False,
        target_game_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        tbl = self.ensure_loaded(profile_id, parquet_path)
        audit = self.get_dataset_audit(profile_id, parquet_path)
        default_dt = audit["last_settled_date"] or audit["max_date"]
        req_date = (target_date or "").strip()
        req_gid = (target_game_id or "").strip()
        t_date = req_date or default_dt
        if not t_date and not req_gid:
            return None

        cache_k = (profile_id, t_date, req_gid)
        with self._lock:
            if cache_k in self._target_row_cache:
                return self._target_row_cache[cache_k]

            str_select = ", ".join(c.str_col for c in COLUMNS_94)
            meta_sql = self._meta_select_sql(profile_id)
            cols = self._table_cols.get(profile_id, set())
            order_time = "start_time_utc ASC, row_order ASC" if "start_time_utc" in cols else "row_order ASC"

            row = None
            if req_gid and "game_id" in cols:
                if req_date:
                    row = self._conn.execute(
                        f"""
                        SELECT row_order, norm_date, is_daily, actual_dir_norm, n89, n90, n91, n92,
                               {meta_sql}, {str_select}
                        FROM {tbl}
                        WHERE game_id = ? AND norm_date = ?
                        LIMIT 1
                        """,
                        [req_gid, req_date],
                    ).fetchone()
                else:
                    row = self._conn.execute(
                        f"""
                        SELECT row_order, norm_date, is_daily, actual_dir_norm, n89, n90, n91, n92,
                               {meta_sql}, {str_select}
                        FROM {tbl}
                        WHERE game_id = ?
                        LIMIT 1
                        """,
                        [req_gid],
                    ).fetchone()

            if row is None and t_date:
                row = self._conn.execute(
                    f"""
                    SELECT row_order, norm_date, is_daily, actual_dir_norm, n89, n90, n91, n92,
                           {meta_sql}, {str_select}
                    FROM {tbl}
                    WHERE norm_date = ?
                    ORDER BY {order_time}
                    LIMIT 1
                    """,
                    [t_date],
                ).fetchone()

            if row is None and default_dt and default_dt != t_date:
                row = self._conn.execute(
                    f"""
                    SELECT row_order, norm_date, is_daily, actual_dir_norm, n89, n90, n91, n92,
                           {meta_sql}, {str_select}
                    FROM {tbl}
                    WHERE norm_date = ?
                    ORDER BY {order_time}
                    LIMIT 1
                    """,
                    [default_dt],
                ).fetchone()

            if row is None:
                self._target_row_cache[cache_k] = None
                return None

            meta_info = self._unpack_meta_dict(row[8:34])
            str_base = 34
            values_by_key: Dict[str, str] = {}
            values_by_letter: Dict[str, str] = {}
            for idx_0, spec in enumerate(COLUMNS_94):
                cell_str = row[str_base + idx_0] if row[str_base + idx_0] is not None else ""
                values_by_key[spec.col_key] = cell_str
                values_by_letter[spec.excel_letter] = cell_str

            resolved_date = str(row[1] or "")
            res_dict = {
                "row_order": int(row[0]),
                "date": resolved_date,
                "is_daily": bool(row[2]),
                "actual_dir": row[3] or "",
                "open_price": row[4],
                "close_price": row[5],
                "price_change": row[6],
                "return_pct": row[7],
                **meta_info,
                "games_on_date": audit.get("games_by_date", {}).get(resolved_date, []),
                "values": values_by_key,
                "by_letter": values_by_letter,
            }
            self._target_row_cache[cache_k] = res_dict
            return res_dict

    # ---- Core Filter Query: Funnel + 4 Anti-Overfitting KPIs + Target Game Verdict + Paginated Grid ----
    def query_workbench(
        self,
        profile_id: str,
        parquet_path: Path,
        filters: Sequence[Dict[str, Any]],
        target_date: Optional[str] = None,
        walk_forward: bool = False,
        daily_only: bool = True,
        include_pending_in_grid: bool = True,
        page: int = 1,
        page_size: int = 50,
        sort_by: str = "Date",
        sort_dir: str = "DESC",
        search_text: str = "",
        full_columns: bool = False,
        weekly_only: bool = False,
        target_game_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tbl = self.ensure_loaded(profile_id, parquet_path)
        audit = self.get_dataset_audit(profile_id, parquet_path)

        target_row = self.get_target_row_dict(
            profile_id,
            parquet_path,
            target_date,
            daily_only=True,
            target_game_id=target_game_id,
        )
        t_date = (
            target_row["date"]
            if target_row
            else ((target_date or "").strip() or audit["last_settled_date"] or audit["max_date"])
        )
        max_settled = audit["last_settled_date"] or t_date

        base_clauses: List[str] = ["1=1", "is_daily"]
        base_params: List[Any] = []

        # Strict Zero-Leakage Statistical Pool: Game_Date_ET < Target_Game_Date_ET when walk_forward=True
        stat_pool_clauses = list(base_clauses)
        stat_pool_params = list(base_params)
        if walk_forward and t_date:
            stat_pool_clauses.append("(norm_date <> '' AND norm_date < ?)")
            stat_pool_params.append(t_date)

        compiled_steps: List[Dict[str, Any]] = []
        active_predicates: List[str] = []
        active_params: List[Any] = []
        active_col_keys: set[str] = set()

        for idx, raw_step in enumerate(filters, start=1):
            sql_pred, step_params, spec = self.compile_single_filter(raw_step)
            enabled = bool(raw_step.get("enabled", True))
            active_col_keys.add(spec.col_key)
            step_meta = {
                "step_index": idx,
                "id": raw_step.get("id") or f"step-{idx}",
                "col_key": spec.col_key,
                "excel_letter": spec.excel_letter,
                "name": spec.name,
                "persian_label": spec.persian_label,
                "enabled": enabled,
                "negate": bool(raw_step.get("negate", False)),
                "values": raw_step.get("values") or [],
                "min": raw_step.get("min"),
                "max": raw_step.get("max"),
                "label": self.describe_filter_step(raw_step, spec),
                "sql_pred": sql_pred,
                "sql_params": step_params,
            }
            compiled_steps.append(step_meta)
            if enabled and sql_pred:
                active_predicates.append(sql_pred)
                active_params.extend(step_params)

        funnel_selects: List[str] = [
            "COUNT(*) FILTER (WHERE actual_dir_norm = 'UP')",
            "COUNT(*) FILTER (WHERE actual_dir_norm = 'DOWN')",
            "COUNT(*) FILTER (WHERE actual_dir_norm = 'PENDING')",
            "COUNT(*)",
            "AVG(n91) FILTER (WHERE actual_dir_norm IN ('UP', 'DOWN'))",
            "SUM(n91) FILTER (WHERE actual_dir_norm IN ('UP', 'DOWN'))",
            "AVG(n92) FILTER (WHERE actual_dir_norm IN ('UP', 'DOWN'))",
            "SUM(n92) FILTER (WHERE actual_dir_norm IN ('UP', 'DOWN'))",
        ]
        funnel_params: List[Any] = []
        cum_preds: List[str] = []
        cum_params: List[Any] = []

        for st in compiled_steps:
            if st["enabled"] and st["sql_pred"]:
                cum_preds.append(st["sql_pred"])
                cum_params.extend(st["sql_params"])
            cond = " AND ".join(cum_preds) if cum_preds else "TRUE"
            funnel_selects.extend(
                [
                    f"COUNT(*) FILTER (WHERE ({cond}) AND actual_dir_norm = 'UP')",
                    f"COUNT(*) FILTER (WHERE ({cond}) AND actual_dir_norm = 'DOWN')",
                    f"COUNT(*) FILTER (WHERE ({cond}) AND actual_dir_norm = 'PENDING')",
                    f"COUNT(*) FILTER (WHERE ({cond}))",
                    f"AVG(n91) FILTER (WHERE ({cond}) AND actual_dir_norm IN ('UP', 'DOWN'))",
                    f"SUM(n91) FILTER (WHERE ({cond}) AND actual_dir_norm IN ('UP', 'DOWN'))",
                    f"AVG(n92) FILTER (WHERE ({cond}) AND actual_dir_norm IN ('UP', 'DOWN'))",
                    f"SUM(n92) FILTER (WHERE ({cond}) AND actual_dir_norm IN ('UP', 'DOWN'))",
                ]
            )
            for _ in range(8):
                funnel_params.extend(cum_params)

        stat_where_sql = " AND ".join(stat_pool_clauses)
        t_sql0 = time.perf_counter()
        with self._lock:
            f_row = self._conn.execute(
                f"SELECT {', '.join(funnel_selects)} FROM {tbl} WHERE {stat_where_sql}",
                funnel_params + stat_pool_params,
            ).fetchone()

        baseline_stats = _format_stats_dict(*f_row[0:8])
        funnel_steps_out: List[Dict[str, Any]] = []
        prev_settled = baseline_stats["settled_count"]

        for i, st in enumerate(compiled_steps):
            offset = (i + 1) * 8
            st_stats = _format_stats_dict(*f_row[offset : offset + 8])
            retention_pct = (
                round(st_stats["settled_count"] / prev_settled * 100.0, 1)
                if prev_settled > 0
                else 0.0
            )
            prev_settled = st_stats["settled_count"]
            funnel_steps_out.append(
                {
                    "step_index": st["step_index"],
                    "id": st["id"],
                    "col_key": st["col_key"],
                    "excel_letter": st["excel_letter"],
                    "name": st["name"],
                    "persian_label": st["persian_label"],
                    "enabled": st["enabled"],
                    "negate": st["negate"],
                    "values": st["values"],
                    "min": st["min"],
                    "max": st["max"],
                    "label": st["label"],
                    "retention_pct": retention_pct,
                    "stats": st_stats,
                }
            )

        if walk_forward and t_date:
            anchor = t_date
            op_upper = "<"
        else:
            anchor = max_settled
            op_upper = "<="

        d_365 = _date_minus_days(anchor, 365)
        d_90 = _date_minus_days(anchor, 90)
        d_45 = _date_minus_days(anchor, 45)
        d_30 = _date_minus_days(anchor, 30)

        full_filter_clauses = stat_pool_clauses + active_predicates
        full_filter_params = stat_pool_params + active_params
        full_where_sql = " AND ".join(full_filter_clauses)

        def _win_aggs(date_pred: str) -> str:
            return f"""
                COUNT(*) FILTER (WHERE {date_pred} AND actual_dir_norm = 'UP'),
                COUNT(*) FILTER (WHERE {date_pred} AND actual_dir_norm = 'DOWN'),
                COUNT(*) FILTER (WHERE {date_pred} AND actual_dir_norm = 'PENDING'),
                COUNT(*) FILTER (WHERE {date_pred}),
                AVG(n91) FILTER (WHERE {date_pred} AND actual_dir_norm IN ('UP', 'DOWN')),
                SUM(n91) FILTER (WHERE {date_pred} AND actual_dir_norm IN ('UP', 'DOWN')),
                AVG(n92) FILTER (WHERE {date_pred} AND actual_dir_norm IN ('UP', 'DOWN')),
                SUM(n92) FILTER (WHERE {date_pred} AND actual_dir_norm IN ('UP', 'DOWN'))
            """

        kpi_sql = f"""
            SELECT
                {_win_aggs("TRUE")},
                {_win_aggs(f"(norm_date >= '{d_365}' AND norm_date {op_upper} '{anchor}')")},
                {_win_aggs(f"(norm_date >= '{d_90}' AND norm_date {op_upper} '{anchor}')")},
                {_win_aggs(f"(norm_date >= '{d_45}' AND norm_date {op_upper} '{anchor}')")},
                {_win_aggs(f"(norm_date >= '{d_30}' AND norm_date {op_upper} '{anchor}')")}
            FROM {tbl}
            WHERE {full_where_sql}
        """
        with self._lock:
            k_row = self._conn.execute(kpi_sql, full_filter_params).fetchone()
        filter_sql_ms = round((time.perf_counter() - t_sql0) * 1000.0, 2)

        kpi_full = _format_stats_dict(*k_row[0:8])
        kpi_365 = _format_stats_dict(*k_row[8:16])
        kpi_90 = _format_stats_dict(*k_row[16:24])
        kpi_45 = _format_stats_dict(*k_row[24:32])
        kpi_30 = _format_stats_dict(*k_row[32:40])

        meta_sql = self._meta_select_sql(profile_id)
        pend_where_clauses = base_clauses + ["actual_dir_norm = 'PENDING'"] + active_predicates
        pend_where_params = base_params + active_params
        with self._lock:
            pending_matched_rows = self._conn.execute(
                f"""
                SELECT norm_date, s22, s19, s50, s39, s43, s87, {meta_sql}
                FROM {tbl}
                WHERE {' AND '.join(pend_where_clauses)}
                ORDER BY norm_date ASC, row_order ASC
                """,
                pend_where_params,
            ).fetchall()

        kpi_full["upcoming_pending_matches"] = len(pending_matched_rows)

        target_matches_filter = False
        if target_row:
            if not active_predicates:
                target_matches_filter = True
            else:
                t_check_clauses = ["row_order = ?"] + active_predicates
                t_check_params: List[Any] = [target_row["row_order"]] + active_params
                with self._lock:
                    chk = self._conn.execute(
                        f"SELECT COUNT(*) FROM {tbl} WHERE {' AND '.join(t_check_clauses)}",
                        t_check_params,
                    ).fetchone()
                target_matches_filter = bool(chk and chk[0] > 0)

        predicted_dir = kpi_full["dominant_dir"]
        t_actual_dir = target_row["actual_dir"] if target_row else ""
        if t_actual_dir == "PENDING":
            verdict = "PENDING"
        elif t_actual_dir in ("UP", "DOWN"):
            if predicted_dir in ("UP", "DOWN"):
                verdict = "WIN" if predicted_dir == t_actual_dir else "LOSS"
            else:
                verdict = "NEUTRAL"
        else:
            verdict = "UNKNOWN"

        target_audit = {
            "target_date": t_date,
            "target_game_id": target_row["game_id"] if target_row else "",
            "matchup": target_row["matchup"] if target_row else "",
            "arena_name": target_row["arena_name"] if target_row else "",
            "exists": target_row is not None,
            "matches_active_filter": target_matches_filter,
            "actual_dir": t_actual_dir,
            "predicted_dir": predicted_dir,
            "verdict": verdict,
            "open_price": target_row["open_price"] if target_row else None,
            "close_price": target_row["close_price"] if target_row else None,
            "price_change": target_row["price_change"] if target_row else None,
            "return_pct": target_row["return_pct"] if target_row else None,
            "summary_badges": {
                "Weekday": target_row["values"].get("Weekday", "") if target_row else "",
                "GEO-FIG": target_row["values"].get("GEO-FIG", "") if target_row else "",
                "BCD_Phase": target_row["values"].get("BCD_Phase", "") if target_row else "",
                "Elem_Pair": target_row["values"].get("Elem_Pair", "") if target_row else "",
                "Polarity_Lock": target_row["values"].get("Polarity_Lock", "") if target_row else "",
                "Astro_Power_Tier": target_row["values"].get("Astro_Power_Tier", "") if target_row else "",
            },
        }

        grid_clauses = list(base_clauses) + list(active_predicates)
        grid_params = list(base_params) + list(active_params)
        if walk_forward and t_date:
            if include_pending_in_grid:
                grid_clauses.append("(norm_date < ? OR actual_dir_norm = 'PENDING' OR norm_date = ?)")
                grid_params.extend([t_date, t_date])
            else:
                grid_clauses.append("norm_date < ?")
                grid_params.append(t_date)
        elif not include_pending_in_grid:
            grid_clauses.append("actual_dir_norm <> 'PENDING'")

        q_search = (search_text or "").strip()
        cols = self._table_cols.get(profile_id, set())
        if q_search:
            like_pat = f"%{q_search}%"
            if "matchup" in cols and "arena_name" in cols:
                grid_clauses.append(
                    "(norm_date ILIKE ? OR matchup ILIKE ? OR arena_name ILIKE ? OR s01 ILIKE ? OR s19 ILIKE ? OR s50 ILIKE ? OR s93 ILIKE ?)"
                )
                grid_params.extend([like_pat] * 7)
            else:
                grid_clauses.append(
                    "(norm_date ILIKE ? OR s01 ILIKE ? OR s19 ILIKE ? OR s39 ILIKE ? OR s50 ILIKE ? OR s93 ILIKE ?)"
                )
                grid_params.extend([like_pat] * 6)

        grid_where = " AND ".join(grid_clauses)

        try:
            sort_spec = resolve_column(sort_by)
            if sort_spec.index == 21:
                order_expr = "norm_date"
            elif sort_spec.has_numeric:
                order_expr = sort_spec.num_col
            else:
                order_expr = sort_spec.str_col
        except KeyError:
            order_expr = "norm_date"
        dir_sql = "ASC" if str(sort_dir).upper() == "ASC" else "DESC"

        safe_page = max(1, int(page))
        safe_size = max(10, min(500, int(page_size)))
        offset = (safe_page - 1) * safe_size

        if full_columns:
            projected_specs = COLUMNS_94
        else:
            wanted_keys = set(KEY_GRID_COLUMNS) | active_col_keys
            projected_specs = [c for c in COLUMNS_94 if c.col_key in wanted_keys]

        str_cols_sql = ", ".join(c.str_col for c in projected_specs)
        with self._lock:
            total_grid_rows = int(
                self._conn.execute(
                    f"SELECT COUNT(*) FROM {tbl} WHERE {grid_where}",
                    grid_params,
                ).fetchone()[0]
                or 0
            )
            raw_grid = self._conn.execute(
                f"""
                SELECT row_order, norm_date, actual_dir_norm, {meta_sql}, {str_cols_sql}
                FROM {tbl}
                WHERE {grid_where}
                ORDER BY {order_expr} {dir_sql} NULLS LAST, row_order {dir_sql}
                LIMIT ? OFFSET ?
                """,
                grid_params + [safe_size, offset],
            ).fetchall()

        rows_out = []
        cell_base = 3 + 26
        for r in raw_grid:
            m_info = self._unpack_meta_dict(r[3:29])
            cells = {
                spec.col_key: (r[cell_base + idx_0] if r[cell_base + idx_0] is not None else "")
                for idx_0, spec in enumerate(projected_specs)
            }
            rows_out.append(
                {
                    "row_order": int(r[0]),
                    "norm_date": r[1] or "",
                    "actual_dir": r[2] or "",
                    **m_info,
                    "cells": cells,
                }
            )

        return {
            "filter_sql_ms": filter_sql_ms,
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "walk_forward": walk_forward,
            "daily_only": daily_only,
            "anchor_date": anchor,
            "baseline": baseline_stats,
            "funnel": funnel_steps_out,
            "kpis": {
                "full_history": {
                    "title": "کل تاریخچه (< تاریخ بازی هدف)" if walk_forward else "کل تاریخچه فصل NBA",
                    "window_label": f"< {t_date}" if walk_forward else f"{audit['min_date']} → {max_settled}",
                    **kpi_full,
                },
                "last_365d": {
                    "title": "۳۶۵ روز اخیر",
                    "window_label": f"{d_365} → {anchor}",
                    **kpi_365,
                },
                "last_90d": {
                    "title": "۹۰ روز اخیر",
                    "window_label": f"{d_90} → {anchor}",
                    **kpi_90,
                },
                "last_45d": {
                    "title": "۴۵ / ۳۰ روز اخیر",
                    "window_label": f"45d: {d_45} · 30d: {d_30}",
                    **kpi_45,
                    "sub_30d": kpi_30,
                },
            },
            "target_audit": target_audit,
            "upcoming_pending_matches": [
                {
                    "date": pr[0],
                    "weekday": pr[1],
                    "geo_fig": pr[2],
                    "bcd_phase": pr[3],
                    "elem_pair": pr[4],
                    "polarity_lock": pr[5],
                    "astro_power_tier": pr[6],
                    **self._unpack_meta_dict(pr[7:33]),
                }
                for pr in pending_matched_rows
            ],
            "grid": {
                "page": safe_page,
                "page_size": safe_size,
                "total_rows": total_grid_rows,
                "total_pages": max(1, (total_grid_rows + safe_size - 1) // safe_size),
                "rows": rows_out,
            },
        }

    # ---- 3-Sheet Excel (.xlsx) Export (Zero Kalshi — Pure NBA 94-Column & Twin Projections) ----
    def export_filtered_xlsx(
        self,
        profile: Dict[str, Any],
        parquet_path: Path,
        filters: Sequence[Dict[str, Any]],
        target_date: Optional[str] = None,
        walk_forward: bool = False,
        daily_only: bool = True,
        score_projections: Optional[Dict[str, Any]] = None,
        override_row_orders: Optional[List[int]] = None,
        target_game_id: Optional[str] = None,
    ) -> bytes:
        wb_res = self.query_workbench(
            profile_id=profile["id"],
            parquet_path=parquet_path,
            filters=filters,
            target_date=target_date,
            walk_forward=walk_forward,
            daily_only=daily_only,
            include_pending_in_grid=True,
            page=1,
            page_size=500,
            target_game_id=target_game_id,
        )

        tbl = self.ensure_loaded(profile["id"], parquet_path)
        str_cols_sql = ", ".join(c.str_col for c in COLUMNS_94)
        if override_row_orders is not None:
            if len(override_row_orders) == 0:
                all_matched_rows = []
            else:
                safe_orders = ", ".join(str(int(ro)) for ro in override_row_orders)
                with self._lock:
                    all_matched_rows = self._conn.execute(
                        f"""
                        SELECT {str_cols_sql}
                        FROM {tbl}
                        WHERE row_order IN ({safe_orders})
                        ORDER BY norm_date DESC, row_order DESC
                        """
                    ).fetchall()
        else:
            clauses = ["1=1", "is_daily"]
            params: List[Any] = []
            if walk_forward and wb_res["target_audit"]["target_date"]:
                td = wb_res["target_audit"]["target_date"]
                clauses.append("(norm_date < ? OR actual_dir_norm = 'PENDING' OR norm_date = ?)")
                params.extend([td, td])
            for st in filters:
                sql_p, prms, _ = self.compile_single_filter(st)
                if sql_p:
                    clauses.append(sql_p)
                    params.extend(prms)

            with self._lock:
                all_matched_rows = self._conn.execute(
                    f"""
                    SELECT {str_cols_sql}
                    FROM {tbl}
                    WHERE {' AND '.join(clauses)}
                    ORDER BY norm_date DESC, row_order DESC
                    """,
                    params,
                ).fetchall()

        wb = openpyxl.Workbook()
        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        green_fill = PatternFill(start_color="DCFCE7", end_color="DCFCE7", fill_type="solid")
        header_font = Font(bold=True, color="F8FAFC")

        # Sheet 1: Summary_And_Funnel
        from .smart_narrowing import DEFAULT_PRIORITY_CHAINS_BY_MODE

        g_mode = normalize_dataset_mode(profile.get("dataset_mode") or profile.get("gematria_mode"))
        default_base1_name = DEFAULT_PRIORITY_CHAINS_BY_MODE[g_mode][0]["name"]
        ws1 = wb.active
        ws1.title = "Summary_And_Funnel"
        ws1.append([f"{SERVICE_CODE} — گزارش تحلیلی فیلتر دیتابیس ۹۴ ستونی {ASSET_NAME_FA} ({g_mode})"])
        ws1["A1"].font = Font(bold=True, size=13)
        ws1.append(
            [
                "پروفایل داده",
                profile.get("name", ""),
                "حالت جمتریا",
                g_mode,
                "فرمول پایه ۱ قفل‌شده مرجع",
                default_base1_name,
            ]
        )
        ws1.append(
            [
                "تاریخ هدف",
                wb_res["target_audit"]["target_date"],
                "مسابقه هدف",
                wb_res["target_audit"].get("matchup") or wb_res["target_audit"].get("target_game_id", ""),
                "حالت Walk-Forward",
                "فعال (< تاریخ بازی هدف)" if walk_forward else "کل تاریخچه",
                "نتیجه بازی هدف",
                wb_res["target_audit"]["verdict"],
            ]
        )
        ws1.append([])
        ws1.append(["بازه زمانی KPI", "تعداد تسویه (N)", "برد میزبان (UP)", "برد میهمان (DOWN)", "جهت غالب", "نرخ برد (Win Rate %)", "میانگین تفاضل امتیاز", "میانگین مجموع امتیاز"])
        for cell in ws1[ws1.max_row]:
            cell.fill = header_fill
            cell.font = header_font

        for key in ("full_history", "last_365d", "last_90d", "last_45d"):
            k = wb_res["kpis"][key]
            ws1.append(
                [
                    f"{k['title']} ({k['window_label']})",
                    k["settled_count"],
                    k["up_count"],
                    k["down_count"],
                    k["dominant_dir"],
                    k["win_rate_pct"],
                    k["avg_price_change"],
                    k["avg_return_pct"],
                ]
            )

        ws1.append([])
        ws1.append(["پله قیف اولویت", "شرط فیلتر", "وضعیت", "تعداد تسویه (N)", "برد میزبان (UP)", "برد میهمان (DOWN)", "PENDING", "جهت غالب", "Win Rate (%)", "میانگین تفاضل امتیاز"])
        for cell in ws1[ws1.max_row]:
            cell.fill = header_fill
            cell.font = header_font

        b_st = wb_res["baseline"]
        ws1.append(["Step 0 (Baseline)", "بدون فیلتر (پایه)", "ON", b_st["settled_count"], b_st["up_count"], b_st["down_count"], b_st["pending_count"], b_st["dominant_dir"], b_st["win_rate_pct"], b_st["avg_price_change"]])
        for f_step in wb_res["funnel"]:
            s_st = f_step["stats"]
            ws1.append(
                [
                    f"Step {f_step['step_index']}",
                    f_step["label"],
                    "ON" if f_step["enabled"] else "OFF",
                    s_st["settled_count"],
                    s_st["up_count"],
                    s_st["down_count"],
                    s_st["pending_count"],
                    s_st["dominant_dir"],
                    s_st["win_rate_pct"],
                    s_st["avg_price_change"],
                ]
            )

        # Sheet 2: Filtered_Rows_94Cols
        ws2 = wb.create_sheet(title="Filtered_Rows_94Cols")
        ws2.append([f"{c.excel_letter} · {c.name}" if c.name.startswith("BLANK_") else c.name for c in COLUMNS_94])
        for cell in ws2[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        ws2.freeze_panes = "A2"

        for r_tuple in all_matched_rows:
            row_idx = ws2.max_row + 1
            for col_i, val_str in enumerate(r_tuple, start=1):
                c_cell = ws2.cell(row=row_idx, column=col_i)
                s_val = str(val_str) if val_str is not None else ""
                c_cell.value = s_val
                c_cell.number_format = "@"

        # Sheet 3: NBA_Target_Game_And_Twins
        ws4 = wb.create_sheet(title="NBA_Target_Game_And_Twins")
        ws4.append([f"{SERVICE_CODE} — مشخصات مسابقه هدف و بازی‌های همزاد بدون نشت (Game_Date_ET < Target)"])
        ws4["A1"].font = Font(bold=True, size=13)
        if score_projections:
            ws4.append(
                [
                    "Target_Date",
                    score_projections.get("target_date", ""),
                    "Game_ID",
                    score_projections.get("target_game_id", ""),
                    "Matchup",
                    score_projections.get("matchup", ""),
                    "Arena",
                    score_projections.get("arena_name", ""),
                ]
            )
            ws4.append(
                [
                    "Signal_Dir",
                    score_projections.get("predicted_dir", ""),
                    "Predicted_Winner",
                    "برد میزبان (HOME)" if score_projections.get("predicted_dir") == "UP" else "برد میهمان (AWAY)",
                    "Total_LeakFree_Twins_N",
                    score_projections.get("total_twins", 0),
                    "UP_vs_DOWN_Twins",
                    f"{score_projections.get('up_twins', 0)} UP / {score_projections.get('down_twins', 0)} DOWN",
                ]
            )
            ws4.append(
                [
                    "DEG1_Home",
                    score_projections.get("deg1", 0),
                    "DEG2_Away",
                    score_projections.get("deg2", 0),
                    "DEG3_Combined",
                    score_projections.get("deg3", 0),
                    "Median_Margin_HomeMinusAway",
                    score_projections.get("median_margin"),
                ]
            )
            ws4.append([])
            ws4.append(
                [
                    "Twin_Date",
                    "Twin_Game_ID",
                    "Twin_Matchup",
                    "Actual_Dir",
                    "Away_Score (Open)",
                    "Home_Score (Close)",
                    "Margin (Home-Away)",
                    "Total_Points (Home+Away)",
                ]
            )
            for cell in ws4[ws4.max_row]:
                cell.fill = header_fill
                cell.font = header_font
            for tw in score_projections.get("twins") or []:
                ws4.append(
                    [
                        tw.get("date", ""),
                        tw.get("game_id", ""),
                        tw.get("matchup", ""),
                        tw.get("actual_dir", ""),
                        tw.get("open_price"),
                        tw.get("close_price"),
                        tw.get("price_change"),
                        tw.get("return_pct"),
                    ]
                )
                if tw.get("actual_dir") == score_projections.get("predicted_dir"):
                    for cell in ws4[ws4.max_row]:
                        cell.fill = green_fill

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
