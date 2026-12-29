"""Read-only Google Sheets sync, 94-Col XLSX/CSV upload parser, and atomic Multi-Game Parquet writer."""
from __future__ import annotations

import base64
import csv
import datetime
import io
import json
import os
import re
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import httpx
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq

from .asset_config import (
    MAX_VALID_PRICE_USD,
    MIN_VALID_PRICE_USD,
    PRICE_DECIMALS,
    normalize_dataset_mode,
    profile_id_to_mode,
    validate_nba_score,
)
from .nba_arenas_config import NBA_TEAMS_BY_TRICODE, resolve_game_venue, resolve_nba_team
from .nba_gematria import compute_game_degrees
from .schema import COLUMNS_94, clean_numeric_value, normalize_date_str

READONLY_SHEETS_SCOPE = "https://www.googleapis.com/auth/spreadsheets.readonly"
_COMPOSITE_GAME_ID_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[_-]([A-Z]{3})[_@-]([A-Z]{3})$", re.IGNORECASE)
_MATCHUP_RE = re.compile(r"\b([A-Z]{3})\s*(?:@|VS\.?|V)\s*([A-Z]{3})\b", re.IGNORECASE)


def normalize_nba_game_id_str(raw_val: Any) -> str:
    """Strictly preserve 10-digit NBA GAME_ID leading zeros (e.g. '22600462' or '22600462.0' -> '0022600462')."""
    s = str(raw_val or "").strip().lstrip("'")
    if not s:
        return ""
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    if s.isdigit() and 6 <= len(s) <= 10:
        return s.zfill(10)
    return s


def normalize_geo_fig_str(raw_val: Any) -> str:
    """Strictly preserve 4-digit binary GEO-FIG leading zeros (e.g. '110' or '110.0' -> '0110')."""
    s = str(raw_val or "").strip().lstrip("'")
    if not s:
        return ""
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    if len(s) <= 4 and all(ch in ("0", "1") for ch in s):
        return s.zfill(4)
    return s


def parse_spreadsheet_id_and_gid(url_or_id: str, explicit_gid: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """Extract spreadsheet_id and optional gid from a Google Sheets URL or bare ID."""
    raw = (url_or_id or "").strip()
    if not raw:
        raise ValueError("آدرس یا شناسه Google Sheet خالی است.")
    m_id = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", raw)
    spreadsheet_id = m_id.group(1) if m_id else raw.split("/")[0].split("?")[0]

    gid = explicit_gid
    if not gid:
        m_gid = re.search(r"[?#&]gid=(\d+)", raw)
        if m_gid:
            gid = m_gid.group(1)
    return spreadsheet_id, gid


def _load_service_account_dict(raw_env: str) -> dict:
    txt = raw_env.strip()
    if txt.startswith("{"):
        return json.loads(txt)
    padded = txt + ("=" * ((4 - len(txt) % 4) % 4))
    decoded = base64.b64decode(padded).decode("utf-8")
    return json.loads(decoded)


def fetch_google_sheet_readonly(
    spreadsheet_url_or_id: str,
    sheet_tab: str,
    gid: Optional[str] = None,
    timeout_sec: float = 90.0,
) -> Tuple[List[List[str]], str]:
    """Strictly Read-Only fetch of a Google Sheet tab as 2D list of FORMATTED_STRING values (up to 130 cols A..DZ)."""
    spreadsheet_id, resolved_gid = parse_spreadsheet_id_and_gid(spreadsheet_url_or_id, gid)
    tab_name = (sheet_tab or "").strip()
    if not tab_name:
        raise ValueError("نام تب شیت (Sheet Tab Name) الزامی است.")

    errors: List[str] = []
    encoded_range = urllib.parse.quote(f"'{tab_name}'!A1:DZ", safe="")
    sheets_api_url = (
        f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/"
        f"{encoded_range}?valueRenderOption=FORMATTED_VALUE"
    )

    sa_env = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if sa_env:
        try:
            from google.auth.transport.requests import Request as GoogleAuthRequest
            from google.oauth2 import service_account

            sa_info = _load_service_account_dict(sa_env)
            creds = service_account.Credentials.from_service_account_info(
                sa_info,
                scopes=[READONLY_SHEETS_SCOPE],
            )
            creds.refresh(GoogleAuthRequest())
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.get(
                    sheets_api_url,
                    headers={"Authorization": f"Bearer {creds.token}"},
                )
            if resp.status_code == 200:
                payload = resp.json()
                values = payload.get("values", [])
                if not values:
                    raise ValueError(f"تب '{tab_name}' در Google Sheet خالی است.")
                return [[str(cell) for cell in row] for row in values], "service_account_readonly"
            errors.append(f"ServiceAccount HTTP {resp.status_code}: {resp.text[:200]}")
        except Exception as exc:
            errors.append(f"ServiceAccount error: {exc}")

    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if api_key:
        try:
            with httpx.Client(timeout=timeout_sec) as client:
                resp = client.get(f"{sheets_api_url}&key={urllib.parse.quote(api_key)}")
            if resp.status_code == 200:
                values = resp.json().get("values", [])
                if values:
                    return [[str(cell) for cell in row] for row in values], "api_key_readonly"
            errors.append(f"APIKey HTTP {resp.status_code}")
        except Exception as exc:
            errors.append(f"APIKey error: {exc}")

    csv_urls = [
        f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(tab_name)}",
    ]
    if resolved_gid:
        csv_urls.insert(
            0,
            f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv&gid={urllib.parse.quote(str(resolved_gid))}",
        )

    with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
        for url in csv_urls:
            try:
                resp = client.get(url)
                ctype = resp.headers.get("content-type", "").lower()
                final_url = str(resp.url)
                body_head = resp.text[:300].lstrip().lower()
                if (
                    resp.status_code == 200
                    and "accounts.google.com" not in final_url
                    and "text/html" not in ctype
                    and not body_head.startswith("<!doctype")
                    and not body_head.startswith("<html")
                ):
                    parsed = parse_csv_text(resp.text)
                    if len(parsed) >= 2:
                        return parsed, "public_csv_readonly"
                else:
                    errors.append(f"Public CSV unavailable (HTTP {resp.status_code})")
            except Exception as exc:
                errors.append(f"Public CSV fallback error: {exc}")

    hint = (
        "شیت منبع خصوصی (Private) است و متغیر محیطی GOOGLE_SERVICE_ACCOUNT_JSON تنظیم نشده است یا دسترسی به شیت ندارد. "
        "می‌توانید سرویس‌اکانت را تنظیم کرده و «به‌روزرسانی از شیت‌ها» را بزنید یا فایل .xlsx استاندارد ۹۴/۱۱۳ ستونی را مستقیماً بارگذاری نمایید."
    )
    detail = " | ".join(errors) if errors else "No credentials"
    raise RuntimeError(f"{hint} ({detail})")


def fetch_google_sheet_with_fallback(
    spreadsheet_url_or_id: str,
    primary_tab: str,
    primary_gid: Optional[str] = None,
    fallback_tab: Optional[str] = None,
    fallback_gid: Optional[str] = None,
    timeout_sec: float = 90.0,
) -> Tuple[List[List[str]], str, str]:
    """
    Strictly Read-Only fetch trying `primary_tab` (`NBA_113COL_UPLOADER_*`) first,
    automatically falling back to `fallback_tab` (`NBA_94COL_*`) if the primary tab is unavailable.
    Returns `(rows_2d, auth_source, resolved_tab_name)`.
    """
    p_tab = (primary_tab or "").strip()
    f_tab = (fallback_tab or "").strip()
    primary_err: Optional[Exception] = None
    if p_tab:
        try:
            rows, auth_src = fetch_google_sheet_readonly(
                spreadsheet_url_or_id,
                p_tab,
                gid=primary_gid,
                timeout_sec=timeout_sec,
            )
            return rows, auth_src, p_tab
        except Exception as exc:
            primary_err = exc
            if not f_tab or f_tab == p_tab:
                raise
    if f_tab:
        try:
            rows, auth_src = fetch_google_sheet_readonly(
                spreadsheet_url_or_id,
                f_tab,
                gid=fallback_gid,
                timeout_sec=timeout_sec,
            )
            return rows, f"{auth_src}_fallback", f_tab
        except Exception as fb_exc:
            if primary_err is not None:
                raise RuntimeError(f"Primary tab '{p_tab}' failed ({primary_err}); Fallback tab '{f_tab}' failed ({fb_exc})") from fb_exc
            raise
    if primary_err is not None:
        raise primary_err
    raise ValueError("نام تب شیت (Sheet Tab Name) الزامی است.")


def extract_parquet_game_meta(parquet_path: Path) -> List[Dict[str, Any]]:
    """Read row-aligned game metadata (`game_id`, `norm_date`, team tricodes, arena, tip-off times) from an existing 113-col Parquet."""
    if not parquet_path.exists():
        return []
    meta_fields = (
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
        "asc_deg",
        "mc_deg",
    )
    schema_names = set(pq.read_schema(parquet_path).names)
    present = [f for f in meta_fields if f in schema_names]
    if not present:
        return []
    tbl = pq.read_table(parquet_path, columns=present)
    cols_py = {f: tbl[f].to_pylist() for f in present}
    out: List[Dict[str, Any]] = []
    for i in range(tbl.num_rows):
        rec = {f: cols_py[f][i] for f in present}
        if "game_id" in rec:
            rec["game_id"] = normalize_nba_game_id_str(rec["game_id"])
        out.append(rec)
    return out


def parse_csv_text(text: str) -> List[List[str]]:
    """Parse CSV text preserving all cell strings verbatim (including 4-digit leading-zero GEO-FIG)."""
    cleaned = text.lstrip("\ufeff")
    reader = csv.reader(io.StringIO(cleaned))
    return [[cell for cell in row] for row in reader if any(c.strip() for c in row) or len(row) >= 10]


def _format_openpyxl_cell(val: object, col_idx_0based: int, number_format: Optional[str] = None) -> str:
    """Convert an openpyxl cell value to a faithful formatted string preserving 0100, 0022600462, +-+, etc."""
    if val is None:
        return ""
    if isinstance(val, str):
        return val.strip("\r\n")
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (datetime.datetime, datetime.date)):
        if col_idx_0based == 1:
            return f"{val.month}/{val.day}/{val.year}"
        return val.strftime("%Y-%m-%d")
    if isinstance(val, int):
        if col_idx_0based == 18:
            return f"{val:04d}"
        if number_format and "0000000000" in number_format:
            return f"{val:010d}"
        if number_format and "0000" in number_format:
            return f"{val:04d}"
        return str(val)
    if isinstance(val, float):
        if val.is_integer():
            iv = int(val)
            if col_idx_0based == 18:
                return f"{iv:04d}"
            return str(iv)
        formatted = f"{val:.6f}".rstrip("0").rstrip(".")
        return "0" if formatted in ("-0", "") else formatted
    return str(val)


def parse_xlsx_bytes(file_bytes: bytes, preferred_sheet: Optional[str] = None) -> Tuple[List[List[str]], str]:
    """Read an uploaded .xlsx workbook into a 2D list of strings (preserving optional extra metadata cols >94)."""
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=False)
    chosen_name = wb.sheetnames[0]
    if preferred_sheet and preferred_sheet in wb.sheetnames:
        chosen_name = preferred_sheet
    else:
        best_cols = -1
        for name in wb.sheetnames:
            ws_candidate = wb[name]
            mc = ws_candidate.max_column or 0
            if mc > best_cols:
                best_cols = mc
                chosen_name = name

    ws = wb[chosen_name]
    rows_out: List[List[str]] = []
    for row in ws.iter_rows(values_only=False):
        str_row = [
            _format_openpyxl_cell(cell.value, idx, getattr(cell, "number_format", None))
            for idx, cell in enumerate(row[:130])
        ]
        if not any(c.strip() for c in str_row):
            continue
        rows_out.append(str_row)
    wb.close()
    if len(rows_out) < 2:
        raise ValueError(f"فایل اکسل در تب '{chosen_name}' داده معتبری ندارد.")
    return rows_out, chosen_name


def _infer_uploaded_game_meta(
    raw_full_row: Sequence[str],
    padded_94: Sequence[str],
    extra_header_map: Mapping[str, int],
    norm_date: str,
    seq_on_day: int,
    gematria_mode: str,
    seen_game_ids: set[str],
    fallback_meta_row: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Build deterministic per-game metadata for uploaded 94/113-col XLSX/CSV/Google-Sheet rows so multiple games
    on the same date NEVER overwrite each other (`game_id` is strictly unique per row and 10-digit leading zeros are preserved).
    """
    def _extra(col_alias: str) -> str:
        idx = extra_header_map.get(col_alias.upper())
        if idx is not None and idx < len(raw_full_row):
            return str(raw_full_row[idx] or "").strip()
        return ""

    raw_gid = normalize_nba_game_id_str(_extra("GAME_ID") or _extra("GAMEID"))
    away_tri = (_extra("AWAY_TRICODE") or _extra("AWAY") or "").upper()
    home_tri = (_extra("HOME_TRICODE") or _extra("HOME") or "").upper()

    # If a 94-col fallback sheet lacks cols 95..113, enrich from row-aligned 113-col reference metadata when norm_date matches
    if (
        fallback_meta_row is not None
        and (not raw_gid or away_tri not in NBA_TEAMS_BY_TRICODE or home_tri not in NBA_TEAMS_BY_TRICODE)
        and str(fallback_meta_row.get("norm_date") or "").strip() == norm_date
    ):
        if not raw_gid:
            raw_gid = normalize_nba_game_id_str(fallback_meta_row.get("game_id"))
        if away_tri not in NBA_TEAMS_BY_TRICODE:
            away_tri = str(fallback_meta_row.get("away_tricode") or "").strip().upper()
        if home_tri not in NBA_TEAMS_BY_TRICODE:
            home_tri = str(fallback_meta_row.get("home_tricode") or "").strip().upper()

    # Only fall back to regex scanning when explicit 113-col metadata (GAME_ID + AWAY_TRICODE + HOME_TRICODE) is incomplete
    if not (raw_gid and away_tri in NBA_TEAMS_BY_TRICODE and home_tri in NBA_TEAMS_BY_TRICODE):
        for candidate_txt in (
            raw_gid,
            _extra("MATCHUP"),
            padded_94[1],
            padded_94[22],
            padded_94[87],
            padded_94[93],
        ):
            if not candidate_txt:
                continue
            m_comp = _COMPOSITE_GAME_ID_RE.match(candidate_txt.strip())
            if m_comp:
                if not away_tri:
                    away_tri = m_comp.group(2).upper()
                if not home_tri:
                    home_tri = m_comp.group(3).upper()
                if not raw_gid:
                    raw_gid = f"{m_comp.group(1)}_{away_tri}_{home_tri}"
                break
            m_mu = _MATCHUP_RE.search(candidate_txt.strip())
            if m_mu and m_mu.group(1).upper() in NBA_TEAMS_BY_TRICODE and m_mu.group(2).upper() in NBA_TEAMS_BY_TRICODE:
                if not away_tri:
                    away_tri = m_mu.group(1).upper()
                if not home_tri:
                    home_tri = m_mu.group(2).upper()

    raw_gid = normalize_nba_game_id_str(raw_gid)
    if not raw_gid:
        if away_tri in NBA_TEAMS_BY_TRICODE and home_tri in NBA_TEAMS_BY_TRICODE and norm_date:
            raw_gid = f"{norm_date}_{away_tri}_{home_tri}"
        elif norm_date:
            raw_gid = f"{norm_date}_G{seq_on_day:02d}"
        else:
            raw_gid = f"ROW_{len(seen_game_ids) + 1:04d}"

    base_gid = raw_gid
    dup_idx = 2
    while raw_gid in seen_game_ids:
        raw_gid = f"{base_gid}_{dup_idx}"
        dup_idx += 1
    seen_game_ids.add(raw_gid)

    fb = fallback_meta_row if (fallback_meta_row is not None and str(fallback_meta_row.get("norm_date") or "").strip() == norm_date) else {}
    is_neutral_flag = (
        _extra("IS_NEUTRAL").strip().upper() in ("TRUE", "1", "YES")
        if _extra("IS_NEUTRAL")
        else bool(fb.get("is_neutral", False))
    )

    if home_tri in NBA_TEAMS_BY_TRICODE and away_tri in NBA_TEAMS_BY_TRICODE:
        h_spec = resolve_nba_team(home_tri)
        a_spec = resolve_nba_team(away_tri)
        venue = resolve_game_venue(h_spec.tricode)
        h_lbl = h_spec.tricode if gematria_mode == "TRICODE" else h_spec.full_name
        a_lbl = a_spec.tricode if gematria_mode == "TRICODE" else a_spec.full_name
        g_deg = compute_game_degrees(h_lbl, a_lbl, mode=gematria_mode)
        return {
            "game_id": raw_gid,
            "away_tricode": a_spec.tricode,
            "home_tricode": h_spec.tricode,
            "away_full_name": a_spec.full_name,
            "home_full_name": h_spec.full_name,
            "matchup": _extra("MATCHUP") or str(fb.get("matchup") or f"{a_spec.tricode} @ {h_spec.tricode}"),
            "arena_name": _extra("ARENA_NAME") or str(fb.get("arena_name") or venue.arena_name),
            "arena_city": _extra("ARENA_CITY") or str(fb.get("arena_city") or venue.arena_city),
            "arena_state": _extra("ARENA_STATE") or str(fb.get("arena_state") or venue.arena_state),
            "arena_tz": _extra("ARENA_TZ") or str(fb.get("arena_tz") or venue.tz),
            "arena_lat": float(_extra("ARENA_LAT") or fb.get("arena_lat") or venue.lat),
            "arena_lon": float(_extra("ARENA_LON") or fb.get("arena_lon") or venue.lon),
            "is_neutral": is_neutral_flag,
            "start_time_utc": _extra("START_TIME_UTC") or str(fb.get("start_time_utc") or (f"{norm_date}T23:00:00Z" if norm_date else "")),
            "start_time_local": _extra("START_TIME_LOCAL") or str(fb.get("start_time_local") or ""),
            "start_time_et": _extra("START_TIME_ET") or str(fb.get("start_time_et") or ""),
            "gematria_mode": gematria_mode,
            "home_gem": g_deg.home_gem,
            "away_gem": g_deg.away_gem,
            "combined_gem": g_deg.combined_gem,
            "deg1": int(float(_extra("DEG1"))) if _extra("DEG1") else g_deg.deg1,
            "deg2": int(float(_extra("DEG2"))) if _extra("DEG2") else g_deg.deg2,
            "deg3": int(float(_extra("DEG3"))) if _extra("DEG3") else g_deg.deg3,
            "asc_deg": float(_extra("ASC_DEG")) if _extra("ASC_DEG") else float(fb.get("asc_deg") or 0.0),
            "mc_deg": float(_extra("MC_DEG")) if _extra("MC_DEG") else float(fb.get("mc_deg") or 0.0),
            "game_status": 3 if padded_94[92].strip().upper() in ("UP", "DOWN") else 1,
            "game_status_text": "Final" if padded_94[92].strip().upper() in ("UP", "DOWN") else "Scheduled",
        }

    return {
        "game_id": raw_gid,
        "away_tricode": away_tri,
        "home_tricode": home_tri,
        "away_full_name": away_tri,
        "home_full_name": home_tri,
        "matchup": _extra("MATCHUP") or (f"{away_tri} @ {home_tri}" if (away_tri and home_tri) else f"Game #{seq_on_day}"),
        "arena_name": _extra("ARENA_NAME") or "",
        "arena_city": _extra("ARENA_CITY") or "",
        "arena_state": _extra("ARENA_STATE") or "",
        "arena_tz": _extra("ARENA_TZ") or "America/New_York",
        "arena_lat": float(_extra("ARENA_LAT")) if _extra("ARENA_LAT") else 0.0,
        "arena_lon": float(_extra("ARENA_LON")) if _extra("ARENA_LON") else 0.0,
        "is_neutral": is_neutral_flag,
        "start_time_utc": _extra("START_TIME_UTC") or "",
        "start_time_local": _extra("START_TIME_LOCAL") or "",
        "start_time_et": _extra("START_TIME_ET") or "",
        "gematria_mode": gematria_mode,
        "home_gem": 0,
        "away_gem": 0,
        "combined_gem": 0,
        "deg1": int(float(_extra("DEG1"))) if _extra("DEG1") else 0,
        "deg2": int(float(_extra("DEG2"))) if _extra("DEG2") else 0,
        "deg3": int(float(_extra("DEG3"))) if _extra("DEG3") else 0,
        "asc_deg": float(_extra("ASC_DEG")) if _extra("ASC_DEG") else 0.0,
        "mc_deg": float(_extra("MC_DEG")) if _extra("MC_DEG") else 0.0,
        "game_status": 3 if padded_94[92].strip().upper() in ("UP", "DOWN") else 1,
        "game_status_text": "Final" if padded_94[92].strip().upper() in ("UP", "DOWN") else "Scheduled",
    }


def rows_to_parquet(
    raw_rows: List[List[str]],
    dest_parquet_path: Path,
    source_label: str = "sync",
    *,
    game_meta_list: Optional[Sequence[Mapping[str, Any]]] = None,
    dataset_mode: Optional[str] = None,
    fallback_reference_meta: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Validate 94-column table (`row 0` = headers, `rows 1..N` = single-game data rows) and write atomic
    Parquet file preserving unique 10-digit `game_id`, 4-digit `GEO-FIG`, all 94 formatted string columns `s01..s94`,
    clean numeric columns `nXX`, `norm_date` (`Game_Date_ET`), and rich NBA matchup/stadium/gematria metadata.
    """
    if not raw_rows or len(raw_rows) < 2:
        raise ValueError("داده ورودی باید حداقل شامل ۱ ردیف هدر و ۱ ردیف داده باشد.")

    full_header = [str(c).strip() for c in raw_rows[0]]
    extra_header_map: Dict[str, int] = {
        full_header[idx].upper(): idx
        for idx in range(94, len(full_header))
        if full_header[idx]
    }

    header_row = list(full_header[:94])
    while len(header_row) < 94:
        header_row.append("")
    if not header_row[3]:
        header_row[3] = "BLANK_D"
    if not header_row[8]:
        header_row[8] = "BLANK_I"
    if not header_row[13]:
        header_row[13] = "BLANK_N"

    inferred_mode = (
        normalize_dataset_mode(dataset_mode)
        if dataset_mode
        else profile_id_to_mode(dest_parquet_path.stem)
    )

    data_rows: List[List[str]] = []
    raw_kept_rows: List[List[str]] = []
    kept_explicit_meta: List[Optional[Mapping[str, Any]]] = []
    kept_fallback_meta: List[Optional[Mapping[str, Any]]] = []

    for r_idx, r in enumerate(raw_rows[1:]):
        padded = [str(c).strip() if c is not None else "" for c in r[:94]]
        if len(padded) < 94:
            padded.extend([""] * (94 - len(padded)))
        if not any(cell.strip() for cell in padded):
            continue
        # Skip legacy WEEKLY/MONTHLY summary rows so NBA datasets are 100% pure Single-Game Funnel rows
        day_tag_up = padded[0].strip().upper()
        if day_tag_up in ("WEEKLY", "MONTHLY"):
            continue
        geo_norm = normalize_geo_fig_str(padded[18])
        if geo_norm:
            padded[18] = geo_norm
        data_rows.append(padded)
        raw_kept_rows.append([str(c).strip() if c is not None else "" for c in r])
        kept_explicit_meta.append(
            game_meta_list[r_idx] if (game_meta_list is not None and r_idx < len(game_meta_list)) else None
        )
        kept_fallback_meta.append(
            fallback_reference_meta[len(data_rows) - 1]
            if (fallback_reference_meta is not None and (len(data_rows) - 1) < len(fallback_reference_meta))
            else None
        )

    num_rows = len(data_rows)
    if num_rows == 0:
        raise ValueError("هیچ ردیف بازی معتبری پس از هدر یافت نشد.")

    row_orders: List[int] = list(range(1, num_rows + 1))
    game_ids: List[str] = []
    norm_dates: List[str] = []
    is_daily_list: List[bool] = [True] * num_rows
    is_weekly_list: List[bool] = [False] * num_rows
    week_start_dates: List[str] = []
    week_end_dates: List[str] = []
    trading_days_counts: List[int] = [1] * num_rows
    actual_dir_list: List[str] = []

    away_tricodes: List[str] = []
    home_tricodes: List[str] = []
    away_full_names: List[str] = []
    home_full_names: List[str] = []
    matchups: List[str] = []
    arena_names: List[str] = []
    arena_cities: List[str] = []
    arena_states: List[str] = []
    arena_tzs: List[str] = []
    arena_lats: List[float] = []
    arena_lons: List[float] = []
    is_neutrals: List[bool] = []
    start_times_utc: List[str] = []
    start_times_local: List[str] = []
    start_times_et: List[str] = []
    deg1_list: List[int] = []
    deg2_list: List[int] = []
    deg3_list: List[int] = []
    home_gems: List[int] = []
    away_gems: List[int] = []
    combined_gems: List[int] = []
    asc_degs: List[float] = []
    mc_degs: List[float] = []
    game_statuses: List[int] = []
    game_status_texts: List[str] = []

    str_cols_data: List[List[str]] = [[] for _ in range(94)]
    num_cols_data: Dict[str, List[Optional[float]]] = {
        spec.num_col: [] for spec in COLUMNS_94 if spec.has_numeric
    }

    settled_count = 0
    pending_count = 0
    up_count = 0
    down_count = 0
    valid_score_cells = 0
    out_of_range_score_cells = 0

    per_day_seq: Dict[str, int] = {}
    seen_game_ids: set[str] = set()

    for idx_row, (r, full_r, exp_meta, fb_meta) in enumerate(
        zip(data_rows, raw_kept_rows, kept_explicit_meta, kept_fallback_meta)
    ):
        nd = normalize_date_str(r[20], r[1])
        per_day_seq[nd] = per_day_seq.get(nd, 0) + 1
        seq_on_day = per_day_seq[nd]

        raw_dir = r[92].strip().upper()
        if raw_dir in ("UP", "WIN_HOME", "HOME"):
            act_dir = "UP"
        elif raw_dir in ("DOWN", "WIN_AWAY", "AWAY"):
            act_dir = "DOWN"
        else:
            act_dir = "PENDING"

        if act_dir == "UP":
            settled_count += 1
            up_count += 1
        elif act_dir == "DOWN":
            settled_count += 1
            down_count += 1
        else:
            pending_count += 1

        if exp_meta is not None:
            meta = dict(exp_meta)
            gid = normalize_nba_game_id_str(meta.get("game_id")) or f"{nd}_G{seq_on_day:02d}"
            if gid in seen_game_ids:
                gid = f"{gid}_{idx_row + 1}"
            seen_game_ids.add(gid)
            meta["game_id"] = gid
        else:
            meta = _infer_uploaded_game_meta(
                raw_full_row=full_r,
                padded_94=r,
                extra_header_map=extra_header_map,
                norm_date=nd,
                seq_on_day=seq_on_day,
                gematria_mode=inferred_mode,
                seen_game_ids=seen_game_ids,
                fallback_meta_row=fb_meta,
            )

        norm_dates.append(nd)
        week_start_dates.append(nd)
        week_end_dates.append(nd)
        actual_dir_list.append(act_dir)

        game_ids.append(str(meta["game_id"]))
        away_tricodes.append(str(meta.get("away_tricode") or ""))
        home_tricodes.append(str(meta.get("home_tricode") or ""))
        away_full_names.append(str(meta.get("away_full_name") or ""))
        home_full_names.append(str(meta.get("home_full_name") or ""))
        matchups.append(str(meta.get("matchup") or ""))
        arena_names.append(str(meta.get("arena_name") or ""))
        arena_cities.append(str(meta.get("arena_city") or ""))
        arena_states.append(str(meta.get("arena_state") or ""))
        arena_tzs.append(str(meta.get("arena_tz") or "America/New_York"))
        arena_lats.append(float(meta.get("arena_lat") or 0.0))
        arena_lons.append(float(meta.get("arena_lon") or 0.0))
        is_neutrals.append(bool(meta.get("is_neutral", False)))
        start_times_utc.append(str(meta.get("start_time_utc") or ""))
        start_times_local.append(str(meta.get("start_time_local") or ""))
        start_times_et.append(str(meta.get("start_time_et") or ""))
        deg1_list.append(int(meta.get("deg1") or 0))
        deg2_list.append(int(meta.get("deg2") or 0))
        deg3_list.append(int(meta.get("deg3") or 0))
        home_gems.append(int(meta.get("home_gem") or 0))
        away_gems.append(int(meta.get("away_gem") or 0))
        combined_gems.append(int(meta.get("combined_gem") or 0))
        asc_degs.append(float(meta.get("asc_deg") or 0.0))
        mc_degs.append(float(meta.get("mc_deg") or 0.0))
        game_statuses.append(int(meta.get("game_status") or (3 if act_dir in ("UP", "DOWN") else 1)))
        game_status_texts.append(
            str(meta.get("game_status_text") or ("Final" if act_dir in ("UP", "DOWN") else "Scheduled"))
        )

        for idx_0, spec in enumerate(COLUMNS_94):
            val_str = r[idx_0]
            str_cols_data[idx_0].append(val_str)
            if spec.has_numeric:
                raw_num = clean_numeric_value(val_str)
                if idx_0 in (88, 89):  # Open_Price = Away_Score (89), Close_Price = Home_Score (90)
                    if raw_num is None:
                        num_cols_data[spec.num_col].append(None)
                    else:
                        valid_p = validate_nba_score(raw_num)
                        if valid_p is None:
                            out_of_range_score_cells += 1
                            num_cols_data[spec.num_col].append(None)
                        else:
                            valid_score_cells += 1
                            num_cols_data[spec.num_col].append(valid_p)
                elif idx_0 in (2, 90):  # DAILY PRIC & Price_Change = Home_Score - Away_Score
                    num_cols_data[spec.num_col].append(
                        float(round(raw_num, PRICE_DECIMALS)) if raw_num is not None else None
                    )
                else:
                    num_cols_data[spec.num_col].append(raw_num)

    if out_of_range_score_cells > 0 and valid_score_cells == 0:
        raise ValueError(
            f"امتیازهای تیم‌ها (Open_Price / Close_Price) خارج از بازه معتبر بسکتبال NBA ({int(MIN_VALID_PRICE_USD)} تا {int(MAX_VALID_PRICE_USD)}) هستند؛ "
            "لطفاً اطمینان حاصل کنید فایل اکسل ۹۴ ستونی مربوط به NBA بارگذاری شده است."
        )

    arrays: List[pa.Array] = [
        pa.array(row_orders, type=pa.int32()),
        pa.array(game_ids, type=pa.string()),
        pa.array(norm_dates, type=pa.string()),
        pa.array(is_daily_list, type=pa.bool_()),
        pa.array(is_weekly_list, type=pa.bool_()),
        pa.array(week_start_dates, type=pa.string()),
        pa.array(week_end_dates, type=pa.string()),
        pa.array(trading_days_counts, type=pa.int32()),
        pa.array(actual_dir_list, type=pa.string()),
        pa.array(away_tricodes, type=pa.string()),
        pa.array(home_tricodes, type=pa.string()),
        pa.array(away_full_names, type=pa.string()),
        pa.array(home_full_names, type=pa.string()),
        pa.array(matchups, type=pa.string()),
        pa.array(arena_names, type=pa.string()),
        pa.array(arena_cities, type=pa.string()),
        pa.array(arena_states, type=pa.string()),
        pa.array(arena_tzs, type=pa.string()),
        pa.array(arena_lats, type=pa.float64()),
        pa.array(arena_lons, type=pa.float64()),
        pa.array(is_neutrals, type=pa.bool_()),
        pa.array(start_times_utc, type=pa.string()),
        pa.array(start_times_local, type=pa.string()),
        pa.array(start_times_et, type=pa.string()),
        pa.array(deg1_list, type=pa.int32()),
        pa.array(deg2_list, type=pa.int32()),
        pa.array(deg3_list, type=pa.int32()),
        pa.array(home_gems, type=pa.int32()),
        pa.array(away_gems, type=pa.int32()),
        pa.array(combined_gems, type=pa.int32()),
        pa.array(asc_degs, type=pa.float64()),
        pa.array(mc_degs, type=pa.float64()),
        pa.array(game_statuses, type=pa.int32()),
        pa.array(game_status_texts, type=pa.string()),
    ]
    field_names: List[str] = [
        "row_order",
        "game_id",
        "norm_date",
        "is_daily",
        "is_weekly",
        "week_start_date",
        "week_end_date",
        "trading_days_count",
        "actual_dir_norm",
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
    ]

    for idx_0, spec in enumerate(COLUMNS_94):
        field_names.append(spec.str_col)
        arrays.append(pa.array(str_cols_data[idx_0], type=pa.string()))
        if spec.has_numeric:
            field_names.append(spec.num_col)
            arrays.append(pa.array(num_cols_data[spec.num_col], type=pa.float64()))

    table = pa.Table.from_arrays(arrays, names=field_names)

    dest_parquet_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest_parquet_path.with_suffix(".parquet.tmp")
    pq.write_table(table, tmp_path, compression="zstd")
    os.replace(tmp_path, dest_parquet_path)

    valid_dates = [d for d in norm_dates if d]
    return {
        "source": source_label,
        "parquet_path": str(dest_parquet_path),
        "total_rows": num_rows,
        "daily_rows": num_rows,
        "weekly_monthly_rows": 0,
        "weekly_rows": 0,
        "settled_rows": settled_count,
        "up_rows": up_count,
        "down_rows": down_count,
        "pending_rows": pending_count,
        "unique_dates": len(set(valid_dates)),
        "min_date": min(valid_dates) if valid_dates else None,
        "max_date": max(valid_dates) if valid_dates else None,
        "synced_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
