"""
Live Pre-Game Lineup & Injury Monitor (`backend/live_injury_monitor.py`) for NBA-FILTER-PRIORITY.

Strict Zero-Backtest-Mutation & Zero-API-Key Design:
- Operates EXCLUSIVELY as a live operational safety layer on `PENDING` games (today & tomorrow in ET).
- 100.0% read-only; NEVER mutates Parquet files, Google Sheets, `Model_Prob_UP`, `NO_TRADE = 0`,
  locked `R1234` calibration parameters, or historical `Action_Tier` backtest numbers (`5,414` settled games).
- 3-Source Waterfall Cascade (5-second HTTP timeout per request + thread-safe smart TTL cache):
    1. Source 1 (`cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json`):
       Detects official 35-minute pre-game `ACTIVE` / `INACTIVE` lists & 5 confirmed starters (`LINEUP_LOCKED`).
    2. Source 2 (`ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMAM/PM.pdf`):
       Parses latest hourly/half-hourly Official NBA Referee Injury Report PDF via `pypdf` with safe fallback
       when unpublished or unreachable.
    3. Source 3 (`site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries` & `scoreboard`):
       Fetches real-time `Out`, `Questionable`, `Day-To-Day`, `Probable`, `Active` designations, injury report
       UTC timestamps (`date`), and active team statistical leaders.
- Autonomous FastAPI `asyncio` background scheduler:
    - Polls every **5 minutes (`300s`)** when the nearest upcoming `PENDING` game tips off in `< 150` minutes.
    - Polls every **30 minutes (`1800s`)** at all other times.
- Evaluates the 3-State Kalshi Combo Safety Gate per `PENDING` game without altering `Model_Prob_UP`:
    - `READY`: Lineup confirmed (or clean official injury report) and zero key `Questionable` / fresh star `Out`
      on the selected team.
    - `HOLD_GTD`: Key/important player on the selected team is `Questionable` / `GTD`; displays the legal
      30-minute pre-tipoff deadline in both `ET` and `PST`.
    - `STAR_OUT_ALERT`: A star on the selected team was newly ruled `Out` / `Inactive` relative to the last
      Google Sheets sync timestamp (`Last Sync`), warning to re-sync the pipeline & Google Sheets.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import datetime
import io
import json
import math
import os
import re
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo

import httpx
import pyarrow.parquet as pq

from .asset_config import (
    CORE_PROFILE_IDS,
    DEFAULT_DATASET_MODE,
    PLAYER_J1_PROFILE_ID,
    mode_to_profile_id,
    normalize_dataset_mode,
)
from .kalshi_live_prices import evaluate_game_kalshi_market_gate
from .nba_arenas_config import list_all_30_teams_audit
from .nba_astro_builder import NBA_CDN_HEADERS
from .storage import StorageManager

NY_TZ = ZoneInfo("America/New_York")
LA_TZ = ZoneInfo("America/Los_Angeles")

HTTP_TIMEOUT_SEC: float = 5.0
FAST_PREGAME_WINDOW_MIN: float = 150.0
FAST_POLL_INTERVAL_SEC: int = 300       # 5 minutes when nearest PENDING game < 150 min away
STANDARD_POLL_INTERVAL_SEC: int = 1800  # 30 minutes otherwise

SMART_CACHE_TTL_FAST_SEC: int = 240     # 4 minutes TTL inside pre-game window
SMART_CACHE_TTL_STD_SEC: int = 900      # 15 minutes TTL outside pre-game window
PDF_CACHE_TTL_SEC: int = 240            # 4 minutes TTL for latest hourly NBA PDF
RECENT15_CACHE_TTL_SEC: float = 21600.0 # 6 hours TTL for recent 15 completed team games & gamelogs

# T3a: Pre-game fresh star injury logit adjustment & >5 consecutive missed games long-term threshold
FRESH_STAR_LOGIT_DELTA: float = 0.28
LONG_TERM_OUT_THRESHOLD_GAMES: int = 5  # Strictly > 5 consecutive missed games => LONG_TERM_OUT

CDN_BOXSCORE_URL_TMPL = "https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json"
NBA_PDF_BASE_URL = "https://ak-static.cms.nba.com/referee/injury"
ESPN_INJURIES_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries"
ESPN_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
ESPN_TEAM_SCHEDULE_URL_TMPL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{slug}/schedule"
ESPN_TEAM_ROSTER_URL_TMPL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{slug}/roster"
ESPN_ATHLETE_GAMELOG_URL_TMPL = (
    "https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{athlete_id}/gamelog"
)

ESPN_HEADERS: Dict[str, str] = {
    "User-Agent": NBA_CDN_HEADERS["User-Agent"],
    "Accept": "application/json, text/plain, */*",
}
NBA_PDF_HEADERS: Dict[str, str] = {
    "User-Agent": NBA_CDN_HEADERS["User-Agent"],
    "Referer": "https://official.nba.com/",
    "Accept": "application/pdf, */*",
}

ESPN_TRICODE_ALIASES: Dict[str, str] = {
    "NO": "NOP",
    "NOR": "NOP",
    "NY": "NYK",
    "GS": "GSW",
    "WSH": "WAS",
    "UTAH": "UTA",
    "SA": "SAS",
    "SAN": "SAS",
    "PHO": "PHX",
    "BRK": "BKN",
    "BK": "BKN",
    "CHA": "CHA",
    "CHO": "CHA",
}

ESPN_TRICODE_TO_SLUG: Dict[str, str] = {
    "ATL": "atl", "BOS": "bos", "BKN": "bkn", "CHA": "cha", "CHI": "chi",
    "CLE": "cle", "DAL": "dal", "DEN": "den", "DET": "det", "GSW": "gs",
    "HOU": "hou", "IND": "ind", "LAC": "lac", "LAL": "lal", "MEM": "mem",
    "MIA": "mia", "MIL": "mil", "MIN": "min", "NOP": "no", "NYK": "ny",
    "OKC": "okc", "ORL": "orl", "PHI": "phi", "PHX": "phx", "POR": "por",
    "SAC": "sac", "SAS": "sa", "TOR": "tor", "UTA": "utah", "WAS": "wsh",
}

# Build locked 30-team lookup maps (`full_name -> tricode`, token sequences for PDF parsing)
_TEAM_NAME_TO_TRICODE: Dict[str, str] = {}
_TEAM_TRICODE_TO_FULL: Dict[str, str] = {}
_TEAM_TOKEN_SEQS: List[Tuple[Tuple[str, ...], str, str]] = []
for _tm in list_all_30_teams_audit():
    _tri = str(_tm["tricode"]).upper()
    _fn = str(_tm["full_name"]).strip()
    _TEAM_TRICODE_TO_FULL[_tri] = _fn
    _TEAM_NAME_TO_TRICODE[_fn.lower()] = _tri
    _TEAM_TOKEN_SEQS.append((tuple(_fn.split()), _tri, _fn))
    if _tri == "LAC":
        _TEAM_NAME_TO_TRICODE["los angeles clippers"] = "LAC"
        _TEAM_TOKEN_SEQS.append((("Los", "Angeles", "Clippers"), "LAC", _fn))
    if _tri == "POR":
        _TEAM_NAME_TO_TRICODE["portland trailblazers"] = "POR"
_TEAM_TOKEN_SEQS.sort(key=lambda item: -len(item[0]))


def normalize_player_key(raw_name: str) -> str:
    """
    Normalize player names across CDN Boxscore, NBA Referee PDF, and ESPN JSON:
    strips diacritics (`Šengün -> sengun`, `Dončić -> doncic`, `Nurkić -> nurkic`),
    punctuation, and generational suffixes (`Jr.`, `Sr.`, `II`, `III`, `IV`).
    """
    if not raw_name:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(raw_name))
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", ascii_only).lower()
    parts = [p for p in cleaned.split() if p]
    while len(parts) > 1 and parts[-1] in ("jr", "sr", "ii", "iii", "iv", "v"):
        parts.pop()
    return " ".join(parts)


# Curated 30-Team NBA Franchise Stars & Core High-Impact Starters (normalized via `normalize_player_key`)
# Supplemented dynamically at runtime by live ESPN `scoreboard` statistical leaders & CDN `starter == "1"`.
NBA_FRANCHISE_STARS_KEYS: Set[str] = {
    normalize_player_key(nm)
    for nm in (
        # East
        "Trae Young", "Jalen Johnson", "Dyson Daniels",
        "Jayson Tatum", "Jaylen Brown", "Derrick White", "Jrue Holiday", "Kristaps Porzingis",
        "Cam Thomas", "Cameron Johnson",
        "LaMelo Ball", "Brandon Miller", "Miles Bridges",
        "Coby White", "Josh Giddey", "Nikola Vucevic", "Norman Powell",
        "Donovan Mitchell", "Darius Garland", "Evan Mobley", "Jarrett Allen",
        "Cade Cunningham", "Jalen Duren", "Ausar Thompson", "Tobias Harris",
        "Tyrese Haliburton", "Pascal Siakam", "Myles Turner", "Bennedict Mathurin",
        "Bam Adebayo", "Tyler Herro", "Jimmy Butler",
        "Giannis Antetokounmpo", "Damian Lillard", "Kyle Kuzma",
        "Jalen Brunson", "Karl-Anthony Towns", "OG Anunoby", "Mikal Bridges", "Josh Hart",
        "Paolo Banchero", "Franz Wagner", "Jalen Suggs", "Desmond Bane",
        "Joel Embiid", "Tyrese Maxey", "Paul George", "LeBron James",
        "Scottie Barnes", "Immanuel Quickley", "RJ Barrett", "Brandon Ingram", "Kawhi Leonard", "Jakob Poeltl",
        "Jordan Poole", "Alex Sarr", "Bilal Coulibaly",
        # West
        "Luka Doncic", "Kyrie Irving", "Klay Thompson", "Cooper Flagg",
        "Nikola Jokic", "Jamal Murray", "Aaron Gordon", "Michael Porter Jr.",
        "Stephen Curry", "Draymond Green", "Anthony Davis", "Andrew Wiggins",
        "Alperen Sengun", "Kevin Durant", "Amen Thompson", "Fred VanVleet", "Jabari Smith Jr.",
        "James Harden", "Ivica Zubac",
        "Anthony Edwards", "Julius Randle", "Rudy Gobert", "Naz Reid",
        "Ja Morant", "Jaren Jackson Jr.",
        "Zion Williamson", "Dejounte Murray", "Trey Murphy III", "CJ McCollum", "Herb Jones",
        "Shai Gilgeous-Alexander", "Jalen Williams", "Chet Holmgren", "Isaiah Hartenstein",
        "Devin Booker", "Jalen Green", "Bradley Beal",
        "Anfernee Simons", "Scoot Henderson", "Shaedon Sharpe", "Deni Avdija", "Deandre Ayton",
        "Domantas Sabonis", "De'Aaron Fox", "Zach LaVine", "DeMar DeRozan", "Keegan Murray",
        "Victor Wembanyama", "Devin Vassell", "Stephon Castle",
        "Lauri Markkanen", "Collin Sexton", "Walker Kessler", "Keyonte George",
    )
}

NBA_KEY_ROTATION_KEYS: Set[str] = NBA_FRANCHISE_STARS_KEYS | {
    normalize_player_key(nm)
    for nm in (
        "Onyeka Okongwu", "Nic Claxton", "John Collins", "Duncan Robinson", "Jaden Ivey",
        "Tari Eason", "Dillon Brooks", "Jusuf Nurkic", "Saddiq Bey", "Yves Missi",
        "Payton Pritchard", "Al Horford", "Malik Monk", "Austin Reaves", "Rui Hachimura",
        "Donte DiVincenzo", "Mike Conley", "Brook Lopez", "Bobby Portis", "Luguentz Dort",
        "Alex Caruso", "Aaron Wiggins", "Khris Middleton", "Marcus Smart", "Grayson Allen",
        "Mark Williams", "Kelly Oubre Jr.", "Quentin Grimes", "Mitchell Robinson",
        "Jonathan Kuminga", "Brandin Podziemski", "Gary Payton II", "De'Anthony Melton",
    )
}

RawHttpResponse = Tuple[int, bytes, Optional[str]]  # (status_code, content_bytes, error_msg)
HttpFetcherFn = Callable[[str, Mapping[str, str], float], RawHttpResponse]


def _default_http_fetcher(url: str, headers: Mapping[str, str], timeout_sec: float = HTTP_TIMEOUT_SEC) -> RawHttpResponse:
    """
    Fast 5-second HTTP GET without API keys.
    Uses `curl_cffi` Chrome TLS session for `nba.com` and `espn.com` (preventing Akamai/CloudFront WAF 403s
    on cloud datacenter IPs) with automatic `httpx` fallback.
    """
    cffi_err: Optional[str] = None
    try:
        from curl_cffi import requests as creq

        with creq.Session(impersonate="chrome") as sess:
            resp = sess.get(url, headers=dict(headers), timeout=timeout_sec)
            st_code = int(resp.status_code)
            if st_code != 403 or "nba.com" in url:
                return st_code, bytes(resp.content), None
    except ImportError:
        pass
    except Exception as exc:
        cffi_err = f"{type(exc).__name__}: {exc}"

    try:
        with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
            resp = client.get(url, headers=dict(headers))
            return int(resp.status_code), bytes(resp.content), None
    except Exception as exc:
        return 0, b"", cffi_err or f"{type(exc).__name__}: {exc}"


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


def parse_iso_utc(raw_ts: Optional[str]) -> Optional[datetime.datetime]:
    if not raw_ts:
        return None
    s = str(raw_ts).strip()
    if not s:
        return None
    try:
        if s.endswith(("Z", "z")):
            s = s[:-1] + "+00:00"
        dt_obj = datetime.datetime.fromisoformat(s)
        if dt_obj.tzinfo is None:
            dt_obj = dt_obj.replace(tzinfo=datetime.timezone.utc)
        return dt_obj.astimezone(datetime.timezone.utc)
    except ValueError:
        return None


def resolve_espn_team_tricode(abbr: str = "", display_name: str = "") -> str:
    ab = str(abbr or "").strip().upper()
    if ab in _TEAM_TRICODE_TO_FULL:
        return ab
    if ab in ESPN_TRICODE_ALIASES:
        return ESPN_TRICODE_ALIASES[ab]
    dn = str(display_name or "").strip().lower()
    if dn in _TEAM_NAME_TO_TRICODE:
        return _TEAM_NAME_TO_TRICODE[dn]
    for full_low, tri in _TEAM_NAME_TO_TRICODE.items():
        if full_low and full_low in dn:
            return tri
    return ab


def is_two_way_or_gleague_text(text: str) -> bool:
    low = str(text or "").lower()
    return any(
        kw in low
        for kw in (
            "g league",
            "two-way",
            "two way",
            "twoway",
            "on assignment",
            "inactive_gleague",
        )
    )


# ---------------------------------------------------------------------------
# Source 1 Parser: Official `cdn.nba.com` Live Boxscore (`boxscore_{game_id}.json`)
# ---------------------------------------------------------------------------
def parse_cdn_boxscore_payload(payload: Mapping[str, Any]) -> Dict[str, Any]:
    """
    Parse `cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json`.
    When teams submit their official active/inactive lists (~35 min before tip-off),
    `homeTeam.players` and `awayTeam.players` are populated with `status` (`ACTIVE` | `INACTIVE`)
    and `starter` (`"1"` | `"0"`).
    """
    game = payload.get("game") or {}
    away_tm = game.get("awayTeam") or {}
    home_tm = game.get("homeTeam") or {}
    away_players_raw = away_tm.get("players") or []
    home_players_raw = home_tm.get("players") or []

    def _extract_side(tm_obj: Mapping[str, Any], raw_list: Sequence[Any]) -> Dict[str, Any]:
        tri = str(tm_obj.get("teamTricode") or "").strip().upper()
        players_out: List[Dict[str, Any]] = []
        starters: List[str] = []
        active_count = 0
        inactive_count = 0
        for p in raw_list:
            if not isinstance(p, Mapping):
                continue
            nm = str(
                p.get("name")
                or f"{p.get('firstName', '')} {p.get('familyName', '')}"
            ).strip()
            if not nm:
                continue
            raw_st = str(p.get("status") or "").strip().upper()
            is_st = str(p.get("starter") or "0").strip() in ("1", "True", "true")
            reason_code = str(p.get("notPlayingReason") or "").strip()
            reason_desc = str(p.get("notPlayingDescription") or "").strip()
            reason_full = " - ".join(x for x in (reason_code, reason_desc) if x)
            two_way = is_two_way_or_gleague_text(reason_full)

            if raw_st == "ACTIVE" or is_st:
                norm_status = "ACTIVE"
                active_count += 1
                if is_st:
                    starters.append(nm)
            else:
                norm_status = "OUT"
                inactive_count += 1

            players_out.append(
                {
                    "player_name": nm,
                    "player_key": normalize_player_key(nm),
                    "team_tricode": tri,
                    "status_code": norm_status,
                    "raw_status": "STARTER" if is_st else (raw_st or "INACTIVE"),
                    "is_starter": is_st,
                    "position": str(p.get("position") or "").strip(),
                    "reason": reason_desc or reason_code or ("Active Starter" if is_st else "Active Roster"),
                    "is_two_way_gleague": two_way,
                    "source": "NBA_CDN_BOXSCORE",
                }
            )
        return {
            "team_tricode": tri,
            "players": players_out,
            "starters": starters,
            "active_count": active_count,
            "inactive_count": inactive_count,
        }

    away_parsed = _extract_side(away_tm, away_players_raw)
    home_parsed = _extract_side(home_tm, home_players_raw)
    lineup_locked = bool(
        away_parsed["active_count"] >= 5 and home_parsed["active_count"] >= 5
    )
    return {
        "game_id": str(game.get("gameId") or ""),
        "game_status": int(game.get("gameStatus") or 0),
        "game_status_text": str(game.get("gameStatusText") or ""),
        "lineup_locked": lineup_locked,
        "away": away_parsed,
        "home": home_parsed,
    }


# ---------------------------------------------------------------------------
# Source 2 Parser: Official NBA Hourly Referee Injury Report PDF (`pypdf`)
# ---------------------------------------------------------------------------
_PDF_STATUS_TOKENS: Set[str] = {"Out", "Questionable", "Doubtful", "Probable", "Available"}
_PDF_SUFFIX_COMMA_RE = re.compile(r"^(Jr\.|Sr\.|II|III|IV|V),")
_PDF_MULTI_SURNAME_PREFIXES: Set[str] = {"Van", "De", "Da", "Le", "La", "Mc", "St.", "Del", "Di", "Von"}
_PDF_DATE_RE = re.compile(r"^(\d{2})/(\d{2})/(\d{4})$")
_PDF_TIME_RE = re.compile(r"^\d{1,2}:\d{2}$")
_PDF_MATCHUP_RE = re.compile(r"^([A-Z]{3})@([A-Z]{3})$")


def parse_nba_official_injury_pdf_bytes(pdf_bytes: bytes) -> Dict[str, Any]:
    """
    Parse Official NBA Referee Injury Report PDF bytes using `pypdf`.
    Returns structured records keyed by `(date_iso, team_tricode)` and `submitted_teams`.
    Never raises on malformed PDFs — returns clean fallback diagnostics on error.
    """
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
    tokens: List[str] = []
    report_header_label = ""

    for page in reader.pages:
        lines = [w for w in (page.extract_text() or "").split() if w]
        i = 0
        while i < len(lines):
            if i + 6 < len(lines) and lines[i] == "Injury" and lines[i + 1] == "Report:":
                if not report_header_label:
                    hdr_parts = lines[i + 2 : min(len(lines), i + 5)]
                    report_header_label = " ".join(hdr_parts)
                j = i + 2
                while j < min(len(lines), i + 15):
                    if lines[j] == "Page" and j + 3 < len(lines) and lines[j + 2] == "of":
                        j += 4
                        break
                    j += 1
                i = j
                if (
                    i + 9 <= len(lines)
                    and lines[i : i + 9]
                    == ["Game", "Date", "Game", "Time", "Matchup", "Team", "Player", "Name", "Current"]
                ):
                    i += 9
                    if i < len(lines) and lines[i] == "Status":
                        i += 1
                    if i < len(lines) and lines[i] == "Reason":
                        i += 1
                continue
            tokens.append(lines[i])
            i += 1

    def _match_team_at(idx: int) -> Tuple[int, str]:
        for seq, tri, _ in _TEAM_TOKEN_SEQS:
            ln = len(seq)
            if idx + ln <= len(tokens) and tuple(tokens[idx : idx + ln]) == seq:
                return ln, tri
        return 0, ""

    def _match_player_at(idx: int) -> Tuple[int, str, str]:
        if idx >= len(tokens) or _match_team_at(idx)[0] > 0:
            return 0, "", ""
        t0 = tokens[idx]
        if (
            _PDF_DATE_RE.match(t0)
            or _PDF_MATCHUP_RE.match(t0)
            or t0 in _PDF_STATUS_TOKENS
            or t0 in ("(ET)", "Injury/Illness", "G", "League", "Not", "Rest", "-")
        ):
            return 0, "", ""

        comma_ok = "," in t0
        if not comma_ok and idx + 1 < len(tokens):
            t1 = tokens[idx + 1]
            if "," in t1 and (
                t0.endswith("-")
                or _PDF_SUFFIX_COMMA_RE.match(t1)
                or t0 in _PDF_MULTI_SURNAME_PREFIXES
            ):
                comma_ok = True
        if not comma_ok:
            return 0, "", ""

        for k in range(1, 5):
            s_idx = idx + k
            if s_idx >= len(tokens):
                break
            if tokens[s_idx] in _PDF_STATUS_TOKENS:
                name_slice = tokens[idx:s_idx]
                if any(_match_team_at(idx + off)[0] > 0 for off in range(len(name_slice))):
                    return 0, "", ""
                joined = " ".join(name_slice)
                if joined.count(",") != 1:
                    continue
                last_part, first_part = joined.split(",", 1)
                last_clean = last_part.replace("- ", "-").strip()
                first_clean = first_part.replace("- ", "-").strip()
                if not last_clean or not first_clean:
                    continue
                return s_idx - idx + 1, f"{first_clean} {last_clean}", tokens[s_idx]
        return 0, "", ""

    by_date_team: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    submitted_by_date_team: Dict[Tuple[str, str], bool] = {}

    cur_date = ""
    cur_team = ""
    idx = 0
    while idx < len(tokens):
        tk = tokens[idx]
        m_dt = _PDF_DATE_RE.match(tk)
        if m_dt:
            cur_date = f"{m_dt.group(3)}-{m_dt.group(1)}-{m_dt.group(2)}"
            idx += 1
            continue
        if _PDF_TIME_RE.match(tk) and idx + 1 < len(tokens) and tokens[idx + 1] == "(ET)":
            idx += 2
            continue
        if _PDF_MATCHUP_RE.match(tk):
            idx += 1
            continue
        t_len, t_tri = _match_team_at(idx)
        if t_len > 0:
            cur_team = t_tri
            idx += t_len
            if idx + 3 <= len(tokens) and tokens[idx : idx + 3] == ["NOT", "YET", "SUBMITTED"]:
                if cur_date and cur_team:
                    submitted_by_date_team[(cur_date, cur_team)] = False
                idx += 3
            else:
                if cur_date and cur_team:
                    submitted_by_date_team.setdefault((cur_date, cur_team), True)
            continue

        p_len, p_name, p_raw_status = _match_player_at(idx)
        if p_len > 0:
            idx += p_len
            reason_toks: List[str] = []
            while idx < len(tokens):
                if _PDF_DATE_RE.match(tokens[idx]):
                    break
                if _PDF_TIME_RE.match(tokens[idx]) and idx + 1 < len(tokens) and tokens[idx + 1] == "(ET)":
                    break
                if _PDF_MATCHUP_RE.match(tokens[idx]):
                    break
                if _match_team_at(idx)[0] > 0:
                    break
                if _match_player_at(idx)[0] > 0:
                    break
                reason_toks.append(tokens[idx])
                idx += 1
            reason_str = " ".join(reason_toks).replace("- ", "-").strip()
            st_map = {
                "Out": "OUT",
                "Doubtful": "DOUBTFUL",
                "Questionable": "GTD",
                "Probable": "PROBABLE",
                "Available": "ACTIVE",
            }
            if cur_date and cur_team:
                submitted_by_date_team[(cur_date, cur_team)] = True
                by_date_team.setdefault((cur_date, cur_team), []).append(
                    {
                        "player_name": p_name,
                        "player_key": normalize_player_key(p_name),
                        "team_tricode": cur_team,
                        "status_code": st_map.get(p_raw_status, "GTD"),
                        "raw_status": p_raw_status,
                        "reason": reason_str,
                        "is_two_way_gleague": is_two_way_or_gleague_text(reason_str),
                        "source": "NBA_OFFICIAL_PDF",
                    }
                )
            continue
        idx += 1

    return {
        "pages_count": len(reader.pages),
        "report_header_label": report_header_label,
        "records_count": sum(len(v) for v in by_date_team.values()),
        "by_date_team": by_date_team,
        "submitted_by_date_team": submitted_by_date_team,
    }


def build_candidate_nba_pdf_urls(now_et: datetime.datetime, hours_back: int = 8) -> List[Tuple[str, datetime.datetime]]:
    """
    Generate reverse-chronological candidate official NBA hourly/half-hourly PDF URLs
    starting from `now_et` rounded down to the nearest 30-minute boundary.
    """
    floored_min = 30 if now_et.minute >= 30 else 0
    cursor = now_et.replace(minute=floored_min, second=0, microsecond=0)
    candidates: List[Tuple[str, datetime.datetime]] = []
    seen: Set[str] = set()
    total_half_hours = max(2, hours_back * 2)
    for step in range(total_half_hours):
        dt_slot = cursor - datetime.timedelta(minutes=30 * step)
        d_str = dt_slot.strftime("%Y-%m-%d")
        hh = dt_slot.strftime("%I")
        mm = dt_slot.strftime("%M")
        ampm = dt_slot.strftime("%p")
        u_modern = f"{NBA_PDF_BASE_URL}/Injury-Report_{d_str}_{hh}_{mm}{ampm}.pdf"
        if u_modern not in seen:
            seen.add(u_modern)
            candidates.append((u_modern, dt_slot))
        if mm == "00":
            u_legacy = f"{NBA_PDF_BASE_URL}/Injury-Report_{d_str}_{hh}{ampm}.pdf"
            if u_legacy not in seen:
                seen.add(u_legacy)
                candidates.append((u_legacy, dt_slot))
    return candidates


# ---------------------------------------------------------------------------
# Source 3 Parser: ESPN Public JSON (`injuries` + `scoreboard`)
# ---------------------------------------------------------------------------
def parse_espn_injuries_payload(payload: Mapping[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Parse `site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries` indexed by NBA tricode."""
    by_team: Dict[str, List[Dict[str, Any]]] = {}
    for team_block in payload.get("injuries") or []:
        if not isinstance(team_block, Mapping):
            continue
        t_disp = str(team_block.get("displayName") or "")
        items = team_block.get("injuries") or []
        for item in items:
            if not isinstance(item, Mapping):
                continue
            ath = item.get("athlete") or {}
            nm = str(ath.get("displayName") or "").strip()
            if not nm:
                continue
            ath_team = ath.get("team") or {}
            tri = resolve_espn_team_tricode(
                abbr=str(ath_team.get("abbreviation") or ""),
                display_name=str(ath_team.get("displayName") or t_disp),
            )
            if not tri:
                continue
            raw_status = str(item.get("status") or "").strip()
            short_c = str(item.get("shortComment") or "").strip()
            long_c = str(item.get("longComment") or "").strip()
            det = item.get("details") or {}
            inj_type = str(det.get("type") or "").strip()
            inj_detail = str(det.get("detail") or "").strip()
            reason_short = " / ".join(x for x in (inj_type, inj_detail) if x and x.lower() != "none")
            pos_abbr = str((ath.get("position") or {}).get("abbreviation") or "").strip()
            rep_date = str(item.get("date") or "").strip()

            low_st = raw_status.lower()
            low_sc = short_c.lower()
            if low_st in ("out", "suspension"):
                status_code = "OUT"
            elif low_st == "doubtful":
                status_code = "DOUBTFUL"
            elif low_st == "questionable":
                status_code = "GTD"
            elif low_st == "probable":
                status_code = "PROBABLE"
            elif low_st in ("active", "available"):
                status_code = "ACTIVE"
            else:
                # ESPN frequently groups game-day designations under `status == "Day-To-Day"`
                if any(p in low_sc for p in ("ruled out", "is out for", "will not play", "out indefinitely", "undergo surgery", "underwent surgery")):
                    status_code = "OUT"
                elif "doubtful" in low_sc:
                    status_code = "DOUBTFUL"
                elif "probable" in low_sc:
                    status_code = "PROBABLE"
                elif any(p in low_sc for p in ("is available", "will play", "cleared to play")):
                    status_code = "ACTIVE"
                else:
                    status_code = "GTD"

            eff_raw = (
                "Questionable"
                if (status_code == "GTD" and "questionable" in low_sc)
                else ("Probable" if status_code == "PROBABLE" else (raw_status or status_code))
            )
            two_way = is_two_way_or_gleague_text(f"{short_c} {long_c} {reason_short}")
            aid = str(ath.get("id") or "").strip()
            if not aid:
                for lk in ath.get("links") or []:
                    if isinstance(lk, Mapping):
                        m_aid = re.search(r"/id/(\d+)", str(lk.get("href") or ""))
                        if m_aid:
                            aid = m_aid.group(1)
                            break
            by_team.setdefault(tri, []).append(
                {
                    "player_name": nm,
                    "player_key": normalize_player_key(nm),
                    "athlete_id": aid or None,
                    "team_tricode": tri,
                    "position": pos_abbr,
                    "status_code": status_code,
                    "raw_status": eff_raw,
                    "reason": reason_short or short_c[:120],
                    "short_comment": short_c,
                    "reported_at_utc": rep_date or None,
                    "is_two_way_gleague": two_way,
                    "source": "ESPN_INJURIES_JSON",
                }
            )
    return by_team


def parse_espn_scoreboard_payload(payload: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    """
    Extract active team statistical leaders (`pointsPerGame`, `reboundsPerGame`, `assistsPerGame`, `rating`)
    from `site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=YYYYMMDD`.
    """
    by_team: Dict[str, Dict[str, Any]] = {}
    for ev in payload.get("events") or []:
        if not isinstance(ev, Mapping):
            continue
        for comp in ev.get("competitions") or []:
            if not isinstance(comp, Mapping):
                continue
            for competitor in comp.get("competitors") or []:
                if not isinstance(competitor, Mapping):
                    continue
                tm = competitor.get("team") or {}
                tri = resolve_espn_team_tricode(
                    abbr=str(tm.get("abbreviation") or ""),
                    display_name=str(tm.get("displayName") or ""),
                )
                if not tri:
                    continue
                leaders_list: List[Dict[str, str]] = []
                leader_keys: Set[str] = set()
                for ldr_cat in competitor.get("leaders") or []:
                    if not isinstance(ldr_cat, Mapping):
                        continue
                    cat_name = str(ldr_cat.get("name") or "")
                    for entry in ldr_cat.get("leaders") or []:
                        ath = (entry or {}).get("athlete") or {}
                        disp_nm = str(ath.get("displayName") or "").strip()
                        disp_val = str((entry or {}).get("displayValue") or "").strip()
                        if disp_nm:
                            pk = normalize_player_key(disp_nm)
                            if pk not in leader_keys:
                                leader_keys.add(pk)
                                leaders_list.append(
                                    {
                                        "player_name": disp_nm,
                                        "player_key": pk,
                                        "category": cat_name,
                                        "stat_label": disp_val,
                                    }
                                )
                by_team[tri] = {
                    "team_tricode": tri,
                    "leaders": leaders_list,
                    "leader_keys": leader_keys,
                }
    return by_team


# ---------------------------------------------------------------------------
# T3a Helpers: 15-Game Participation (`FRESH_STAR_OUT` vs `LONG_TERM_OUT`) & `Injury-Adjusted Fair ¢`
# ---------------------------------------------------------------------------
def _default_participation_http_fetcher(
    url: str,
    headers: Mapping[str, str],
    timeout_sec: float = HTTP_TIMEOUT_SEC,
) -> RawHttpResponse:
    """Fast 5-second HTTP GET using `httpx` first with automatic `curl_cffi` Chrome TLS fallback on 403 or error."""
    err_primary: Optional[str] = None
    st_primary: int = 0
    raw_primary: bytes = b""
    try:
        with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
            resp = client.get(url, headers=dict(headers))
            st_primary = int(resp.status_code)
            raw_primary = bytes(resp.content)
            if st_primary != 403:
                return st_primary, raw_primary, None
    except Exception as httpx_exc:
        err_primary = f"{type(httpx_exc).__name__}: {httpx_exc}"

    try:
        from curl_cffi import requests as creq

        with creq.Session(impersonate="chrome") as sess:
            resp = sess.get(url, headers=dict(headers), timeout=timeout_sec)
            return int(resp.status_code), bytes(resp.content), None
    except Exception as cffi_exc:
        if st_primary:
            return st_primary, raw_primary, None
        return 0, b"", err_primary or f"{type(cffi_exc).__name__}: {cffi_exc}"


def parse_cdn_boxscore_played_players(payload: Mapping[str, Any]) -> Optional[Dict[str, List[str]]]:
    """
    Extract `{team_tricode: [played_player_keys]}` from an Official NBA completed boxscore
    (`cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json`).
    Counts a player as having played iff `played == "1"` or (`status == "ACTIVE"` with non-zero minutes).
    """
    game = payload.get("game") or {}
    if not isinstance(game, Mapping):
        return None
    out: Dict[str, List[str]] = {}
    for side_k in ("awayTeam", "homeTeam"):
        tm = game.get(side_k) or {}
        tri = str(tm.get("teamTricode") or "").strip().upper()
        raw_players = tm.get("players") or []
        if not tri or not raw_players:
            continue
        played_keys: List[str] = []
        for p in raw_players:
            if not isinstance(p, Mapping):
                continue
            nm = str(p.get("name") or f"{p.get('firstName', '')} {p.get('familyName', '')}").strip()
            pk = normalize_player_key(nm)
            if not pk:
                continue
            played_flag = p.get("played")
            if played_flag is not None and str(played_flag).strip() != "":
                did_play = str(played_flag).strip() in ("1", "True", "true")
            else:
                st = str(p.get("status") or "").strip().upper()
                mins = str((p.get("statistics") or {}).get("minutes") or "").strip()
                not_play = str(p.get("notPlayingReason") or "").strip()
                did_play = (st == "ACTIVE") and (not not_play) and mins not in ("", "PT00M00.00S", "0:00", "0")
            if did_play:
                played_keys.append(pk)
        out[tri] = played_keys
    return out if len(out) == 2 else None


def parse_espn_team_recent15_completed(payload: Mapping[str, Any]) -> List[Tuple[str, str]]:
    """
    Extract chronological last 15 completed regular-season/playoff games `[(event_id, date_iso), ...]`
    from `site.api.espn.com/apis/site/v2/sports/basketball/nba/teams/{slug}/schedule`.
    """
    completed: List[Tuple[str, str]] = []
    for ev in payload.get("events") or []:
        if not isinstance(ev, Mapping):
            continue
        eid = str(ev.get("id") or "").strip()
        if not eid:
            continue
        s_type = (ev.get("seasonType") or {}).get("type")
        if s_type is not None and int(s_type) == 1:  # Skip preseason games
            continue
        comps = ev.get("competitions") or []
        c0 = comps[0] if (comps and isinstance(comps[0], Mapping)) else {}
        is_done = bool((((c0.get("status") or {}).get("type") or {}).get("completed")))
        if not is_done:
            continue
        dt_iso = str(ev.get("date") or "")[:10]
        completed.append((eid, dt_iso))
    completed.sort(key=lambda pair: (pair[1], pair[0]))
    return completed[-15:]


def parse_espn_team_roster_ids(payload: Mapping[str, Any]) -> Dict[str, str]:
    """Extract `{player_key: athlete_id}` from ESPN team roster endpoint."""
    out: Dict[str, str] = {}
    for ath in payload.get("athletes") or []:
        if not isinstance(ath, Mapping):
            continue
        aid = str(ath.get("id") or "").strip()
        nm = str(ath.get("displayName") or ath.get("fullName") or "").strip()
        if aid and nm:
            pk = normalize_player_key(nm)
            if pk:
                out[pk] = aid
    return out


def parse_espn_athlete_gamelog_played(payload: Mapping[str, Any]) -> Tuple[Set[str], Optional[str]]:
    """
    Extract `(played_event_ids, last_played_date_iso)` from ESPN athlete gamelog endpoint.
    Only counts games where the athlete recorded an actual appearance (`stats` list non-empty).
    """
    played_eids: Set[str] = set()
    for st in payload.get("seasonTypes") or []:
        if not isinstance(st, Mapping):
            continue
        for cat in st.get("categories") or []:
            if not isinstance(cat, Mapping):
                continue
            for ev_stat in cat.get("events") or []:
                if not isinstance(ev_stat, Mapping):
                    continue
                eid = str(ev_stat.get("eventId") or "").strip()
                stats = ev_stat.get("stats") or []
                if eid and stats:
                    played_eids.add(eid)

    events_meta = payload.get("events") or {}
    played_dates: List[str] = []
    if isinstance(events_meta, Mapping):
        for eid in played_eids:
            ev_obj = events_meta.get(eid)
            if isinstance(ev_obj, Mapping):
                gd = str(ev_obj.get("gameDate") or "")[:10]
                if len(gd) == 10:
                    played_dates.append(gd)
    last_played_dt = max(played_dates) if played_dates else None
    return played_eids, last_played_dt


def count_consecutive_missed_games(
    last15_team_games: Sequence[Tuple[str, str]],
    played_event_ids: Set[str],
    last_played_date: Optional[str] = None,
) -> Tuple[int, int]:
    """
    Count `(consecutive_missed_games, played_in_last_15)` walking backwards from the team's most
    recent completed game across up to 15 games. Also respects `last_played_date >= g_date` so
    mid-season traded stars who played recently for their prior team are not misclassified as long-term out.
    """
    if not last15_team_games:
        return 0, 0
    consec_missed = 0
    for eid, g_date in reversed(last15_team_games):
        if eid in played_event_ids:
            break
        if last_played_date and g_date and last_played_date >= g_date:
            break
        consec_missed += 1
    played_15 = sum(
        1
        for eid, g_date in last15_team_games
        if (eid in played_event_ids)
    )
    return consec_missed, played_15


def compute_pending_card_injury_adjusted_fair(
    card: Dict[str, Any],
    *,
    home_fresh_star_outs: Sequence[str] = (),
    away_fresh_star_outs: Sequence[str] = (),
    home_long_term_star_outs: Sequence[str] = (),
    away_long_term_star_outs: Sequence[str] = (),
) -> None:
    """
    T3a: Compute `Injury-Adjusted Fair ¢` (`fair_adj_cents`, `fair_adj_prob_pct`) ONLY on `PENDING` cards
    without mutating `model_prob_up_pct`, `fair_prob_pct`, `fair_cents`, `tier_key`, or historical stats:
      - `-0.28` logit per `FRESH_STAR_OUT` on the team
      - `+0.28` logit per `FRESH_STAR_OUT` on the opponent
      - `0.00` logit for `LONG_TERM_OUT` (`> 5` consecutive missed games, already baked into Rolling-15 Form).
    """
    if not isinstance(card, dict) or card.get("actual_dir") != "PENDING":
        return

    base_p_up = max(1e-6, min(1.0 - 1e-6, float(card.get("model_prob_up_pct") or 50.0) / 100.0))
    rec_dir = str(card.get("predicted_dir") or "UP")
    n_home_fresh = len(home_fresh_star_outs)
    n_away_fresh = len(away_fresh_star_outs)
    delta_logit_up = round(
        (-FRESH_STAR_LOGIT_DELTA * n_home_fresh) + (FRESH_STAR_LOGIT_DELTA * n_away_fresh),
        4,
    )

    if n_home_fresh == 0 and n_away_fresh == 0:
        p_up_adj = base_p_up
        fair_adj_prob_pct = float(card.get("fair_prob_pct") or 50.0)
        fair_adj_cents = int(card.get("fair_cents") or 50)
        fair_adj_up_cents = int(card.get("fair_up_cents") or 50)
        fair_adj_down_cents = int(card.get("fair_down_cents") or 50)
    else:
        z_base = math.log(base_p_up / (1.0 - base_p_up))
        z_adj = max(-30.0, min(30.0, z_base + delta_logit_up))
        p_up_adj = 1.0 / (1.0 + math.exp(-z_adj))
        fair_side_adj = p_up_adj if rec_dir == "UP" else (1.0 - p_up_adj)
        fair_adj_prob_pct = round(fair_side_adj * 100.0, 1)
        fair_adj_cents = max(1, min(99, int(round(fair_side_adj * 100.0))))
        fair_adj_up_cents = max(1, min(99, int(round(p_up_adj * 100.0))))
        fair_adj_down_cents = 100 - fair_adj_up_cents

    delta_selected = delta_logit_up if rec_dir == "UP" else -delta_logit_up
    card["fair_adj_prob_up_pct"] = round(p_up_adj * 100.0, 2)
    card["fair_adj_prob_pct"] = fair_adj_prob_pct
    card["fair_adj_cents"] = fair_adj_cents
    card["fair_adj_up_cents"] = fair_adj_up_cents
    card["fair_adj_down_cents"] = fair_adj_down_cents
    card["injury_logit_delta_up"] = delta_logit_up
    card["injury_logit_delta_selected"] = round(delta_selected, 4)
    card["has_injury_adjustment"] = bool(n_home_fresh > 0 or n_away_fresh > 0)
    card["home_fresh_star_outs"] = list(home_fresh_star_outs)
    card["away_fresh_star_outs"] = list(away_fresh_star_outs)
    card["home_long_term_star_outs"] = list(home_long_term_star_outs)
    card["away_long_term_star_outs"] = list(away_long_term_star_outs)


# ---------------------------------------------------------------------------
# Main Live Pre-Game Lineup & Injury Monitor Coordinator
# ---------------------------------------------------------------------------
class LiveInjuryMonitor:
    """
    Thread-safe + Asyncio-scheduled 3-source waterfall injury & 30-min lineup monitor
    for today's and tomorrow's `PENDING` NBA games.
    """

    def __init__(
        self,
        storage: StorageManager,
        decision_coordinator: Any = None,
        smart_engine: Any = None,
        http_fetcher: Optional[HttpFetcherFn] = None,
        participation_http_fetcher: Optional[HttpFetcherFn] = None,
        now_fn: Optional[Callable[[], datetime.datetime]] = None,
    ) -> None:
        self.storage = storage
        self.decision_coordinator = decision_coordinator
        self.smart_engine = smart_engine
        self.http_fetcher: HttpFetcherFn = http_fetcher or _default_http_fetcher
        self._custom_participation_fetcher_injected = participation_http_fetcher is not None
        self.participation_http_fetcher: HttpFetcherFn = (
            participation_http_fetcher or _default_participation_http_fetcher
        )
        self._now_fn: Callable[[], datetime.datetime] = now_fn or (
            lambda: datetime.datetime.now(datetime.timezone.utc)
        )

        self.cache_file = self.storage.data_dir / "live_injury_monitor_cache.json"
        self.participation_cache_file = self.storage.data_dir / "recent15_participation_cache.json"
        self._lock = threading.RLock()
        self._memory_snapshot: Optional[Dict[str, Any]] = None
        self._last_refresh_monotonic: float = 0.0
        self._pdf_cache: Optional[Tuple[float, Dict[str, Any]]] = None
        self._participation_cache: Dict[str, Any] = {
            "cdn_boxscores": {},
            "teams": {},
            "rosters": {},
            "athletes": {},
        }

        self._bg_task: Optional[asyncio.Task[None]] = None
        self._stop_event: Optional[asyncio.Event] = None

        if self.cache_file.exists():
            try:
                loaded = json.loads(self.cache_file.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded.get("ok"):
                    self._memory_snapshot = loaded
            except Exception:
                self._memory_snapshot = None

        if self.participation_cache_file.exists():
            try:
                loaded_p = json.loads(self.participation_cache_file.read_text(encoding="utf-8"))
                if isinstance(loaded_p, dict):
                    self._participation_cache = {
                        "cdn_boxscores": dict(loaded_p.get("cdn_boxscores") or {}),
                        "teams": dict(loaded_p.get("teams") or {}),
                        "rosters": dict(loaded_p.get("rosters") or {}),
                        "athletes": dict(loaded_p.get("athletes") or {}),
                    }
            except Exception:
                pass

    def set_participation_http_fetcher(self, fetcher: Optional[HttpFetcherFn]) -> None:
        with self._lock:
            self._custom_participation_fetcher_injected = fetcher is not None
            self.participation_http_fetcher = fetcher or _default_participation_http_fetcher
            self._participation_cache = {
                "cdn_boxscores": {},
                "teams": {},
                "rosters": {},
                "athletes": {},
            }

    def _now_utc(self) -> datetime.datetime:
        dt_val = self._now_fn()
        if dt_val.tzinfo is None:
            return dt_val.replace(tzinfo=datetime.timezone.utc)
        return dt_val.astimezone(datetime.timezone.utc)

    def _find_reference_parquet(self, preferred_mode: Optional[str] = None) -> Tuple[str, Optional[Path]]:
        mode = normalize_dataset_mode(preferred_mode or DEFAULT_DATASET_MODE)
        pid = mode_to_profile_id(mode)
        pq_p = self.storage.parquet_path(pid)
        if pq_p.exists():
            return mode, pq_p
        pj1_p = self.storage.parquet_path(PLAYER_J1_PROFILE_ID)
        if pj1_p.exists():
            return DEFAULT_DATASET_MODE, pj1_p
        for cpid in CORE_PROFILE_IDS:
            cp = self.storage.parquet_path(cpid)
            if cp.exists():
                return mode, cp
        return mode, None

    def _extract_pending_games_window(
        self,
        *,
        dataset_mode: Optional[str] = None,
        target_date: Optional[str] = None,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Tuple[str, List[Dict[str, Any]], Optional[float], Optional[Dict[str, Any]]]:
        """
        Read ONLY `PENDING` games for today & tomorrow (in `America/New_York` ET),
        plus `target_date` if explicitly requested, without modifying any Parquet data.
        Also computes `min_minutes_to_tipoff` across all upcoming `PENDING` games to drive
        the adaptive `5-minute (< 150m)` vs `30-minute` scheduler cadence.
        """
        dt_now = now_utc or self._now_utc()
        today_et = dt_now.astimezone(NY_TZ).date()
        tomorrow_et = today_et + datetime.timedelta(days=1)
        monitored_dates: Set[str] = {today_et.isoformat(), tomorrow_et.isoformat()}
        if target_date and len(str(target_date).strip()) == 10:
            monitored_dates.add(str(target_date).strip())

        mode, pq_path = self._find_reference_parquet(dataset_mode)
        if pq_path is None or not pq_path.exists():
            return mode, [], None, None

        wanted_cols = [
            "game_id",
            "norm_date",
            "s93",
            "away_tricode",
            "home_tricode",
            "away_full_name",
            "home_full_name",
            "matchup",
            "arena_name",
            "start_time_utc",
            "start_time_et",
            "start_time_local",
        ]
        schema_names = set(pq.read_schema(pq_path).names)
        read_cols = [c for c in wanted_cols if c in schema_names]
        tbl = pq.read_table(pq_path, columns=read_cols)
        n_rows = tbl.num_rows
        cols_py = {c: tbl[c].to_pylist() for c in read_cols}

        pending_window: List[Dict[str, Any]] = []
        nearest_min: Optional[float] = None
        nearest_meta: Optional[Dict[str, Any]] = None

        for i in range(n_rows):
            act_dir = str(cols_py.get("s93", [""])[i] or "").strip().upper()
            if act_dir in ("UP", "DOWN"):
                continue
            nd = str(cols_py.get("norm_date", [""])[i] or "").strip()
            gid = str(cols_py.get("game_id", [""])[i] or "").strip()
            st_utc_str = str(cols_py.get("start_time_utc", [""])[i] or "").strip()
            tip_dt = parse_iso_utc(st_utc_str)

            if tip_dt is not None:
                mins_away = (tip_dt - dt_now).total_seconds() / 60.0
                # Count upcoming games (or games within 15 minutes past scheduled tip-off awaiting lock/tip)
                if mins_away >= -15.0 and (nearest_min is None or mins_away < nearest_min):
                    nearest_min = round(mins_away, 1)
                    nearest_meta = {
                        "game_id": gid,
                        "date": nd,
                        "matchup": str(cols_py.get("matchup", [""])[i] or ""),
                        "start_time_utc": st_utc_str,
                        "start_time_et": str(cols_py.get("start_time_et", [""])[i] or ""),
                        "minutes_to_tipoff": round(mins_away, 1),
                    }

            if nd not in monitored_dates:
                continue

            away_tri = str(cols_py.get("away_tricode", [""])[i] or "").strip().upper()
            home_tri = str(cols_py.get("home_tricode", [""])[i] or "").strip().upper()
            pending_window.append(
                {
                    "game_id": gid,
                    "date": nd,
                    "away_tricode": away_tri,
                    "home_tricode": home_tri,
                    "away_full_name": str(
                        cols_py.get("away_full_name", [""])[i]
                        or _TEAM_TRICODE_TO_FULL.get(away_tri, away_tri)
                    ),
                    "home_full_name": str(
                        cols_py.get("home_full_name", [""])[i]
                        or _TEAM_TRICODE_TO_FULL.get(home_tri, home_tri)
                    ),
                    "matchup": str(cols_py.get("matchup", [""])[i] or f"{away_tri} @ {home_tri}"),
                    "arena_name": str(cols_py.get("arena_name", [""])[i] or ""),
                    "start_time_utc": st_utc_str,
                    "start_time_et": str(cols_py.get("start_time_et", [""])[i] or ""),
                    "start_time_local": str(cols_py.get("start_time_local", [""])[i] or ""),
                }
            )

        pending_window.sort(key=lambda g: (g["date"], g["start_time_utc"] or "9999", g["game_id"]))
        return mode, pending_window, nearest_min, nearest_meta

    def compute_adaptive_poll_interval(
        self, now_utc: Optional[datetime.datetime] = None
    ) -> Tuple[int, str, Optional[float], Optional[Dict[str, Any]]]:
        """
        Return `(poll_interval_sec, poll_mode, nearest_minutes, nearest_game_meta)`:
        - `< 150` minutes to nearest `PENDING` tip-off -> `(300, "FAST_5M_PREGAME", ...)`
        - Otherwise -> `(1800, "STANDARD_30M", ...)`
        """
        _, _, nearest_min, nearest_meta = self._extract_pending_games_window(now_utc=now_utc)
        if nearest_min is not None and -15.0 <= nearest_min <= FAST_PREGAME_WINDOW_MIN:
            return FAST_POLL_INTERVAL_SEC, "FAST_5M_PREGAME", nearest_min, nearest_meta
        return STANDARD_POLL_INTERVAL_SEC, "STANDARD_30M", nearest_min, nearest_meta

    # ---- Individual Source Fetchers (5-second timeout, resilient fallback) ----
    def _fetch_source1_cdn_boxscores(
        self, games: Sequence[Mapping[str, Any]], now_utc: datetime.datetime
    ) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """
        Query `cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json` for today's
        `PENDING` games (or any game within 6 hours of tip-off).
        """
        today_et_iso = now_utc.astimezone(NY_TZ).date().isoformat()
        targets: List[str] = []
        for g in games:
            gid = str(g.get("game_id") or "").strip()
            if not gid:
                continue
            tip_dt = parse_iso_utc(str(g.get("start_time_utc") or ""))
            mins_away = ((tip_dt - now_utc).total_seconds() / 60.0) if tip_dt else None
            if g.get("date") == today_et_iso or (mins_away is not None and mins_away <= 360.0):
                targets.append(gid)

        results: Dict[str, Dict[str, Any]] = {}
        locked_count = 0
        prelock_403_count = 0
        errors: List[str] = []

        def _fetch_one(gid: str) -> Tuple[str, int, bytes, Optional[str]]:
            url = CDN_BOXSCORE_URL_TMPL.format(game_id=gid)
            code, raw, err = self.http_fetcher(url, NBA_CDN_HEADERS, HTTP_TIMEOUT_SEC)
            return gid, code, raw, err

        if targets:
            max_w = min(6, len(targets))
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_w) as pool:
                for gid, code, raw, err in pool.map(_fetch_one, targets):
                    if code == 200 and raw:
                        try:
                            parsed = parse_cdn_boxscore_payload(json.loads(raw.decode("utf-8")))
                            results[gid] = parsed
                            if parsed.get("lineup_locked"):
                                locked_count += 1
                        except Exception as exc:
                            errors.append(f"{gid}: {exc}")
                    elif code in (403, 404):
                        prelock_403_count += 1
                    elif err:
                        errors.append(f"{gid}: {err}")

        meta = {
            "source": "cdn.nba.com/boxscore",
            "checked_games": len(targets),
            "lineup_locked_games": locked_count,
            "awaiting_35m_unlock_games": prelock_403_count,
            "status": (
                "LINEUP_LOCKED_AVAILABLE"
                if locked_count > 0
                else ("AWAITING_35M_WINDOW" if prelock_403_count > 0 or not targets else "DEGRADED")
            ),
            "error": errors[0] if (errors and locked_count == 0 and prelock_403_count == 0) else None,
        }
        return results, meta

    def _fetch_source2_nba_official_pdf(
        self, now_utc: datetime.datetime, *, force: bool = False
    ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """
        Discover and parse the latest hourly/half-hourly Official NBA Referee Injury Report PDF
        on `ak-static.cms.nba.com` with `pypdf`, falling back safely if unpublished or unreachable.
        """
        mono_now = time.monotonic()
        if not force and self._pdf_cache is not None:
            ts_cached, cached_bundle = self._pdf_cache
            if (mono_now - ts_cached) < PDF_CACHE_TTL_SEC:
                return cached_bundle["parsed"], cached_bundle["meta"]

        now_et = now_utc.astimezone(NY_TZ)
        candidates = build_candidate_nba_pdf_urls(now_et, hours_back=8)
        batch_size = 4

        for start_i in range(0, len(candidates), batch_size):
            batch = candidates[start_i : start_i + batch_size]

            def _probe(item: Tuple[str, datetime.datetime]) -> Tuple[str, datetime.datetime, int, bytes, Optional[str]]:
                u, slot_dt = item
                code, raw, err = self.http_fetcher(u, NBA_PDF_HEADERS, HTTP_TIMEOUT_SEC)
                return u, slot_dt, code, raw, err

            with concurrent.futures.ThreadPoolExecutor(max_workers=len(batch)) as pool:
                batch_res = list(pool.map(_probe, batch))

            for u, slot_dt, code, raw, _ in batch_res:
                if code == 200 and raw and raw[:4] == b"%PDF":
                    try:
                        parsed = parse_nba_official_injury_pdf_bytes(raw)
                        slot_utc = slot_dt.astimezone(datetime.timezone.utc).isoformat()
                        meta = {
                            "source": "ak-static.cms.nba.com (pypdf)",
                            "status": "OK",
                            "pdf_url": u,
                            "report_slot_et": slot_dt.strftime("%Y-%m-%d %I:%M %p ET"),
                            "report_slot_utc": slot_utc,
                            "pages_count": parsed["pages_count"],
                            "records_count": parsed["records_count"],
                            "error": None,
                        }
                        self._pdf_cache = (mono_now, {"parsed": parsed, "meta": meta})
                        return parsed, meta
                    except Exception as exc:
                        meta_err = {
                            "source": "ak-static.cms.nba.com (pypdf)",
                            "status": "FALLBACK_PARSE_ERROR",
                            "pdf_url": u,
                            "report_slot_et": slot_dt.strftime("%Y-%m-%d %I:%M %p ET"),
                            "report_slot_utc": None,
                            "pages_count": 0,
                            "records_count": 0,
                            "error": str(exc),
                        }
                        return {"by_date_team": {}, "submitted_by_date_team": {}}, meta_err

        meta_fallback = {
            "source": "ak-static.cms.nba.com (pypdf)",
            "status": "FALLBACK_UNPUBLISHED",
            "pdf_url": None,
            "report_slot_et": None,
            "report_slot_utc": None,
            "pages_count": 0,
            "records_count": 0,
            "error": None,
        }
        return {"by_date_team": {}, "submitted_by_date_team": {}}, meta_fallback

    def _fetch_source3_espn_feeds(
        self, dates_iso: Sequence[str]
    ) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, Dict[str, Any]], Dict[str, Any]]:
        """
        Fetch ESPN `injuries` and `scoreboard` JSON feeds concurrently with a 5-second timeout.
        """
        unique_dates = sorted({d.replace("-", "") for d in dates_iso if len(d) == 10})[:2]
        urls_to_fetch: List[Tuple[str, str]] = [("injuries", ESPN_INJURIES_URL)]
        for ymd in unique_dates:
            urls_to_fetch.append((f"scoreboard_{ymd}", f"{ESPN_SCOREBOARD_URL}?dates={ymd}"))

        def _get(item: Tuple[str, str]) -> Tuple[str, int, bytes, Optional[str]]:
            tag, u = item
            code, raw, err = self.http_fetcher(u, ESPN_HEADERS, HTTP_TIMEOUT_SEC)
            return tag, code, raw, err

        injuries_by_team: Dict[str, List[Dict[str, Any]]] = {}
        leaders_by_team: Dict[str, Dict[str, Any]] = {}
        errors: List[str] = []
        inj_ok = False
        sb_ok = False

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(urls_to_fetch)) as pool:
            for tag, code, raw, err in pool.map(_get, urls_to_fetch):
                if code == 200 and raw:
                    try:
                        payload = json.loads(raw.decode("utf-8"))
                        if tag == "injuries":
                            injuries_by_team = parse_espn_injuries_payload(payload)
                            inj_ok = True
                        else:
                            parsed_sb = parse_espn_scoreboard_payload(payload)
                            for tri, info in parsed_sb.items():
                                if tri not in leaders_by_team:
                                    leaders_by_team[tri] = info
                            sb_ok = True
                    except Exception as exc:
                        errors.append(f"{tag}: {exc}")
                else:
                    errors.append(f"{tag}: HTTP {code} {err or ''}".strip())

        meta = {
            "source": "site.api.espn.com (injuries + scoreboard)",
            "status": "OK" if (inj_ok or sb_ok) else "FALLBACK_UNAVAILABLE",
            "injuries_ok": inj_ok,
            "scoreboard_ok": sb_ok,
            "teams_with_injuries": len(injuries_by_team),
            "teams_with_leaders": len(leaders_by_team),
            "error": errors[0] if (errors and not inj_ok) else None,
        }
        return injuries_by_team, leaders_by_team, meta

    def _resolve_recent15_participation(
        self,
        *,
        pending_games: Sequence[Mapping[str, Any]],
        cdn_by_gid: Mapping[str, Mapping[str, Any]],
        pdf_parsed: Mapping[str, Any],
        espn_inj_by_team: Mapping[str, Sequence[Mapping[str, Any]]],
        now_utc: datetime.datetime,
    ) -> Dict[Tuple[str, str], Dict[str, Any]]:
        """
        Resolve `(consecutive_missed_games, played_in_last_15)` across each team's last 15 completed
        games for all `OUT` / `DOUBTFUL` rotation players on monitored `PENDING` games.
        Cached for 6 hours on `/app/data/recent15_participation_cache.json` and invalidated automatically
        whenever a team completes a new game (`last_completed_event_id` changes).
        """
        if os.environ.get("PYTEST_CURRENT_TEST") and not self._custom_participation_fetcher_injected:
            return {}

        # Collect `(team_tricode, player_key) -> optional_athlete_id` for OUT / DOUBTFUL rotation players
        candidates: Dict[Tuple[str, str], Optional[str]] = {}
        active_teams: Set[str] = set()
        for g in pending_games:
            active_teams.add(str(g["away_tricode"]))
            active_teams.add(str(g["home_tricode"]))
            g_dt = str(g["date"])
            gid = str(g["game_id"])

            cdn_g = cdn_by_gid.get(gid) or {}
            for side_k, tri in (("away", str(g["away_tricode"])), ("home", str(g["home_tricode"]))):
                c_side = cdn_g.get(side_k) or {}
                for p in c_side.get("players") or []:
                    if p.get("status_code") in ("OUT", "DOUBTFUL") and not p.get("is_two_way_gleague"):
                        pk = str(p.get("player_key") or "")
                        if pk:
                            candidates.setdefault((tri, pk), None)

            for tri in (str(g["away_tricode"]), str(g["home_tricode"])):
                for pdf_p in (pdf_parsed.get("by_date_team") or {}).get((g_dt, tri), []):
                    if pdf_p.get("status_code") in ("OUT", "DOUBTFUL") and not pdf_p.get("is_two_way_gleague"):
                        pk = str(pdf_p.get("player_key") or "")
                        if pk:
                            candidates.setdefault((tri, pk), None)

        for tri in active_teams:
            for espn_p in espn_inj_by_team.get(tri, []):
                if espn_p.get("status_code") in ("OUT", "DOUBTFUL") and not espn_p.get("is_two_way_gleague"):
                    pk = str(espn_p.get("player_key") or "")
                    aid = str(espn_p.get("athlete_id") or "").strip() or None
                    if pk:
                        if aid or (tri, pk) not in candidates:
                            candidates[(tri, pk)] = aid

        if not candidates:
            return {}

        now_ts = now_utc.timestamp()
        cdn_bs_cache: Dict[str, Any] = self._participation_cache.setdefault("cdn_boxscores", {})
        teams_cache: Dict[str, Any] = self._participation_cache.setdefault("teams", {})
        rosters_cache: Dict[str, Any] = self._participation_cache.setdefault("rosters", {})
        athletes_cache: Dict[str, Any] = self._participation_cache.setdefault("athletes", {})
        cache_dirty = False
        resolved: Dict[Tuple[str, str], Dict[str, Any]] = {}

        # --- Primary Path: Official `cdn.nba.com` Completed Boxscores for Team's Last 15 Settled Games from Parquet ---
        teams_needed_all = sorted({tri for (tri, _) in candidates.keys()})
        parquet_last15_by_team: Dict[str, List[Tuple[str, str]]] = {}
        _, ref_pq = self._find_reference_parquet()
        if ref_pq is not None and ref_pq.exists():
            try:
                sch_names = set(pq.read_schema(ref_pq).names)
                req_c = ["game_id", "norm_date", "s93", "away_tricode", "home_tricode"]
                if all(c in sch_names for c in req_c):
                    tbl = pq.read_table(ref_pq, columns=req_c)
                    gids_col = tbl["game_id"].to_pylist()
                    dates_col = tbl["norm_date"].to_pylist()
                    s93_col = tbl["s93"].to_pylist()
                    away_col = tbl["away_tricode"].to_pylist()
                    home_col = tbl["home_tricode"].to_pylist()
                    needed_set = set(teams_needed_all)
                    per_t: Dict[str, List[Tuple[str, str]]] = {t: [] for t in teams_needed_all}
                    for i in range(tbl.num_rows):
                        act = str(s93_col[i] or "").strip().upper()
                        if act not in ("UP", "DOWN"):
                            continue
                        gid_v = str(gids_col[i] or "").strip()
                        nd_v = str(dates_col[i] or "").strip()
                        if len(gid_v) != 10 or not gid_v.isdigit() or len(nd_v) != 10:
                            continue
                        a_t = str(away_col[i] or "").strip().upper()
                        h_t = str(home_col[i] or "").strip().upper()
                        if a_t in needed_set:
                            per_t[a_t].append((gid_v, nd_v))
                        if h_t in needed_set:
                            per_t[h_t].append((gid_v, nd_v))
                    for t_code, g_list in per_t.items():
                        if g_list:
                            g_list.sort(key=lambda pair: (pair[1], pair[0]))
                            parquet_last15_by_team[t_code] = g_list[-15:]
            except Exception:
                parquet_last15_by_team = {}

        if parquet_last15_by_team:
            gids_to_date: Dict[str, str] = {}
            for g_list in parquet_last15_by_team.values():
                for gid_v, nd_v in g_list:
                    if gid_v not in cdn_bs_cache:
                        gids_to_date[gid_v] = nd_v

            if gids_to_date:
                def _fetch_settled_cdn_bs(item: Tuple[str, str]) -> Tuple[str, str, Optional[Dict[str, List[str]]]]:
                    g_id, g_dt_iso = item
                    url = CDN_BOXSCORE_URL_TMPL.format(game_id=g_id)
                    st, raw, _ = self.participation_http_fetcher(url, NBA_CDN_HEADERS, HTTP_TIMEOUT_SEC)
                    if st == 200 and raw:
                        try:
                            return g_id, g_dt_iso, parse_cdn_boxscore_played_players(json.loads(raw.decode("utf-8")))
                        except Exception:
                            return g_id, g_dt_iso, None
                    return g_id, g_dt_iso, None

                items_bs = list(gids_to_date.items())
                # Probe 1 boxscore first so environments where cdn.nba.com is 403-blocked fail fast in 1 request
                first_gid, first_dt, first_parsed = _fetch_settled_cdn_bs(items_bs[0])
                if first_parsed is not None:
                    cdn_bs_cache[first_gid] = {"date": first_dt, "teams": first_parsed}
                    cache_dirty = True
                    rest_items = items_bs[1:]
                    if rest_items:
                        with concurrent.futures.ThreadPoolExecutor(max_workers=min(10, len(rest_items))) as pool:
                            for g_id, g_dt_iso, parsed_teams in pool.map(_fetch_settled_cdn_bs, rest_items):
                                if parsed_teams is not None:
                                    cdn_bs_cache[g_id] = {"date": g_dt_iso, "teams": parsed_teams}
                                    cache_dirty = True

            # Build last played date across ANY cached boxscore (protects mid-season traded stars)
            any_team_last_played: Dict[str, str] = {}
            for bs_entry in cdn_bs_cache.values():
                if not isinstance(bs_entry, Mapping):
                    continue
                b_dt = str(bs_entry.get("date") or "")
                t_map = bs_entry.get("teams") or {}
                if len(b_dt) == 10 and isinstance(t_map, Mapping):
                    for p_list in t_map.values():
                        for pk_item in p_list or []:
                            prev = any_team_last_played.get(pk_item)
                            if prev is None or b_dt > prev:
                                any_team_last_played[pk_item] = b_dt

            for (tri, pk), aid in candidates.items():
                t_glist = parquet_last15_by_team.get(tri) or []
                avail_games = [
                    (gid_v, nd_v)
                    for (gid_v, nd_v) in t_glist
                    if isinstance(cdn_bs_cache.get(gid_v), Mapping)
                    and tri in ((cdn_bs_cache[gid_v].get("teams") or {}))
                ]
                if len(avail_games) >= 6:
                    played_gids = {
                        gid_v
                        for (gid_v, _nd) in avail_games
                        if pk in set(((cdn_bs_cache[gid_v].get("teams") or {}).get(tri) or []))
                    }
                    last_dt_any = any_team_last_played.get(pk)
                    consec_missed, played_15 = count_consecutive_missed_games(
                        avail_games, played_gids, last_dt_any
                    )
                    resolved[(tri, pk)] = {
                        "athlete_id": aid,
                        "consecutive_missed_games": consec_missed,
                        "played_in_last_15": played_15,
                        "team_recent_games_checked": len(avail_games),
                        "last_played_date": last_dt_any,
                        "source": "NBA_CDN_RECENT15_BOXSCORES",
                    }

        # --- Secondary Fallback Path: ESPN `teams/{slug}/schedule` + `athletes/{id}/gamelog` ---
        unresolved_candidates: Dict[Tuple[str, str], Optional[str]] = {
            k: v for k, v in candidates.items() if k not in resolved
        }
        if not unresolved_candidates:
            if cache_dirty:
                try:
                    _atomic_write_json(self.participation_cache_file, self._participation_cache)
                except Exception:
                    pass
            return resolved

        teams_needed = sorted({tri for (tri, _) in unresolved_candidates.keys() if tri in ESPN_TRICODE_TO_SLUG})
        teams_to_fetch = [
            tri
            for tri in teams_needed
            if not (
                isinstance(teams_cache.get(tri), Mapping)
                and (now_ts - float(teams_cache[tri].get("ts") or 0.0)) < RECENT15_CACHE_TTL_SEC
                and teams_cache[tri].get("last15")
            )
        ]

        if teams_to_fetch:
            def _fetch_team_sched(tri_code: str) -> Tuple[str, Optional[List[Tuple[str, str]]]]:
                slug = ESPN_TRICODE_TO_SLUG[tri_code]
                url = ESPN_TEAM_SCHEDULE_URL_TMPL.format(slug=slug)
                st, raw, _ = self.participation_http_fetcher(url, ESPN_HEADERS, HTTP_TIMEOUT_SEC)
                if st == 200 and raw:
                    try:
                        return tri_code, parse_espn_team_recent15_completed(json.loads(raw.decode("utf-8")))
                    except Exception:
                        return tri_code, None
                return tri_code, None

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(teams_to_fetch))) as pool:
                for tri_code, last15 in pool.map(_fetch_team_sched, teams_to_fetch):
                    if last15 is not None:
                        teams_cache[tri_code] = {
                            "ts": now_ts,
                            "last15": [[eid, dt_s] for eid, dt_s in last15],
                        }
                        cache_dirty = True

        # Resolve missing athlete_ids via cached ESPN team roster endpoint
        teams_missing_aid = sorted(
            {
                tri
                for (tri, _pk), aid in unresolved_candidates.items()
                if not aid and tri in ESPN_TRICODE_TO_SLUG
            }
        )
        rosters_to_fetch = [
            tri
            for tri in teams_missing_aid
            if not (
                isinstance(rosters_cache.get(tri), Mapping)
                and (now_ts - float(rosters_cache[tri].get("ts") or 0.0)) < RECENT15_CACHE_TTL_SEC
                and rosters_cache[tri].get("ids")
            )
        ]
        if rosters_to_fetch:
            def _fetch_roster(tri_code: str) -> Tuple[str, Optional[Dict[str, str]]]:
                slug = ESPN_TRICODE_TO_SLUG[tri_code]
                url = ESPN_TEAM_ROSTER_URL_TMPL.format(slug=slug)
                st, raw, _ = self.participation_http_fetcher(url, ESPN_HEADERS, HTTP_TIMEOUT_SEC)
                if st == 200 and raw:
                    try:
                        return tri_code, parse_espn_team_roster_ids(json.loads(raw.decode("utf-8")))
                    except Exception:
                        return tri_code, None
                return tri_code, None

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(rosters_to_fetch))) as pool:
                for tri_code, id_map in pool.map(_fetch_roster, rosters_to_fetch):
                    if id_map is not None:
                        rosters_cache[tri_code] = {"ts": now_ts, "ids": id_map}
                        cache_dirty = True

        for (tri, pk), aid in list(unresolved_candidates.items()):
            if not aid:
                r_ids = (rosters_cache.get(tri) or {}).get("ids") or {}
                if pk in r_ids:
                    unresolved_candidates[(tri, pk)] = str(r_ids[pk])

        # Determine which athlete gamelogs need fetching
        aids_to_fetch: Dict[str, str] = {}  # aid -> latest_team_eid
        for (tri, pk), aid in unresolved_candidates.items():
            if not aid:
                continue
            t_last15 = (teams_cache.get(tri) or {}).get("last15") or []
            if not t_last15:
                continue
            latest_eid = str(t_last15[-1][0])
            cached_ath = athletes_cache.get(aid)
            if (
                isinstance(cached_ath, Mapping)
                and (now_ts - float(cached_ath.get("ts") or 0.0)) < RECENT15_CACHE_TTL_SEC
                and cached_ath.get("team_latest_eid") == latest_eid
            ):
                continue
            aids_to_fetch[aid] = latest_eid

        if aids_to_fetch:
            def _fetch_gamelog(item: Tuple[str, str]) -> Tuple[str, str, Optional[Set[str]], Optional[str]]:
                a_id, l_eid = item
                url = ESPN_ATHLETE_GAMELOG_URL_TMPL.format(athlete_id=a_id)
                st, raw, _ = self.participation_http_fetcher(url, ESPN_HEADERS, HTTP_TIMEOUT_SEC)
                if st == 200 and raw:
                    try:
                        p_eids, l_dt = parse_espn_athlete_gamelog_played(json.loads(raw.decode("utf-8")))
                        return a_id, l_eid, p_eids, l_dt
                    except Exception:
                        return a_id, l_eid, None, None
                return a_id, l_eid, None, None

            with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(aids_to_fetch))) as pool:
                for a_id, l_eid, p_eids, l_dt in pool.map(_fetch_gamelog, list(aids_to_fetch.items())):
                    if p_eids is not None:
                        athletes_cache[a_id] = {
                            "ts": now_ts,
                            "team_latest_eid": l_eid,
                            "played_eids": sorted(p_eids),
                            "last_played_date": l_dt,
                        }
                        cache_dirty = True

        if cache_dirty:
            try:
                _atomic_write_json(self.participation_cache_file, self._participation_cache)
            except Exception:
                pass

        for (tri, pk), aid in unresolved_candidates.items():
            if not aid:
                continue
            raw_last15 = (teams_cache.get(tri) or {}).get("last15") or []
            cached_ath = athletes_cache.get(aid)
            if not raw_last15 or not isinstance(cached_ath, Mapping):
                continue
            last15_tuples = [(str(pair[0]), str(pair[1])) for pair in raw_last15 if len(pair) >= 2]
            played_set = set(str(x) for x in (cached_ath.get("played_eids") or []))
            last_dt = str(cached_ath.get("last_played_date") or "") or None
            consec_missed, played_15 = count_consecutive_missed_games(last15_tuples, played_set, last_dt)
            resolved[(tri, pk)] = {
                "athlete_id": aid,
                "consecutive_missed_games": consec_missed,
                "played_in_last_15": played_15,
                "team_recent_games_checked": len(last15_tuples),
                "last_played_date": last_dt,
                "source": "ESPN_GAMELOG_FALLBACK",
            }
        return resolved

    # ---- Merge 3-Source Waterfall & Compute Kalshi Combo Safety Gate ----
    def _merge_team_roster_status(
        self,
        *,
        game_date: str,
        team_tricode: str,
        cdn_side: Optional[Mapping[str, Any]],
        lineup_locked: bool,
        pdf_parsed: Mapping[str, Any],
        pdf_meta: Mapping[str, Any],
        espn_injuries_team: Sequence[Mapping[str, Any]],
        espn_leaders_team: Optional[Mapping[str, Any]],
        last_sheet_sync_dt: Optional[datetime.datetime],
        now_utc: datetime.datetime,
        team_participation_by_key: Optional[Mapping[str, Mapping[str, Any]]] = None,
    ) -> Dict[str, Any]:
        leader_keys: Set[str] = set((espn_leaders_team or {}).get("leader_keys") or set())
        leaders_list: List[Dict[str, str]] = list((espn_leaders_team or {}).get("leaders") or [])
        part_map: Mapping[str, Mapping[str, Any]] = team_participation_by_key or {}

        espn_by_key: Dict[str, Mapping[str, Any]] = {
            str(it["player_key"]): it for it in espn_injuries_team if it.get("player_key")
        }
        pdf_entries: List[Mapping[str, Any]] = list(
            (pdf_parsed.get("by_date_team") or {}).get((game_date, team_tricode), [])
        )
        pdf_by_key: Dict[str, Mapping[str, Any]] = {
            str(it["player_key"]): it for it in pdf_entries if it.get("player_key")
        }
        pdf_submitted_map: Mapping[Tuple[str, str], bool] = pdf_parsed.get("submitted_by_date_team") or {}
        has_pdf_submission = pdf_submitted_map.get((game_date, team_tricode))
        pdf_slot_dt = parse_iso_utc(str(pdf_meta.get("report_slot_utc") or ""))

        merged_players: Dict[str, Dict[str, Any]] = {}

        def _classify_importance(pk: str, is_starter: bool, two_way: bool) -> Tuple[bool, bool]:
            if two_way:
                return False, False
            is_star = (pk in NBA_FRANCHISE_STARS_KEYS) or (pk in leader_keys)
            is_key = is_star or is_starter or (pk in NBA_KEY_ROTATION_KEYS)
            return is_star, is_key

        def _is_fresh_absence(
            status_code: str,
            reported_at_iso: Optional[str],
            from_locked_boxscore: bool,
        ) -> bool:
            if status_code not in ("OUT", "DOUBTFUL"):
                return False
            rep_dt = parse_iso_utc(reported_at_iso)
            if last_sheet_sync_dt is not None:
                if rep_dt is not None:
                    return rep_dt > last_sheet_sync_dt
                if from_locked_boxscore:
                    return True
                if pdf_slot_dt is not None:
                    return pdf_slot_dt > last_sheet_sync_dt
                return True
            if rep_dt is not None:
                return (now_utc - rep_dt).total_seconds() <= 86400.0
            return from_locked_boxscore

        def _classify_15g_absence(
            pk: str,
            status_code: str,
            is_star: bool,
            two_way: bool,
            base_fresh_sync: bool,
            reported_at_iso: Optional[str],
        ) -> Dict[str, Any]:
            part = part_map.get(pk)
            consec_missed: Optional[int] = (
                int(part["consecutive_missed_games"])
                if (part and part.get("consecutive_missed_games") is not None)
                else None
            )
            played_15: Optional[int] = (
                int(part["played_in_last_15"])
                if (part and part.get("played_in_last_15") is not None)
                else None
            )
            last_played_dt: Optional[str] = str(part.get("last_played_date") or "") or None if part else None

            if status_code not in ("OUT", "DOUBTFUL") or two_way:
                return {
                    "consecutive_missed_games": consec_missed,
                    "played_in_last_15": played_15,
                    "last_played_date": last_played_dt,
                    "absence_type": None,
                    "is_long_term_out": False,
                    "is_fresh_star_out": False,
                    "absence_label_fa": None,
                    "is_fresh_since_sheet_sync": False if two_way else base_fresh_sync,
                }

            # T3a Rule: > 5 consecutive missed games => LONG_TERM_OUT (already baked into Rolling-15 Form)
            is_long_term = False
            if consec_missed is not None:
                is_long_term = consec_missed > LONG_TERM_OUT_THRESHOLD_GAMES
            else:
                # Offline fallback when 15-game schedule was not queried: > 12 days since report => long-term
                rep_dt = parse_iso_utc(reported_at_iso)
                if rep_dt is not None and (now_utc - rep_dt).total_seconds() > (12 * 86400.0):
                    is_long_term = True

            if is_long_term:
                missed_txt = f"{consec_missed} بازی پیاپی غایب · " if consec_missed is not None else ""
                return {
                    "consecutive_missed_games": consec_missed,
                    "played_in_last_15": played_15,
                    "last_played_date": last_played_dt,
                    "absence_type": "LONG_TERM_OUT",
                    "is_long_term_out": True,
                    "is_fresh_star_out": False,
                    "absence_label_fa": f"LONG_TERM_OUT ({missed_txt}لحاظ‌شده در فرم)",
                    # Suppress false STAR_OUT_ALERT for long-term absent stars!
                    "is_fresh_since_sheet_sync": False,
                }

            if is_star:
                missed_txt = f" · غایب {consec_missed} بازی اخیر" if consec_missed is not None else ""
                return {
                    "consecutive_missed_games": consec_missed,
                    "played_in_last_15": played_15,
                    "last_played_date": last_played_dt,
                    "absence_type": "FRESH_STAR_OUT",
                    "is_long_term_out": False,
                    "is_fresh_star_out": True,
                    "absence_label_fa": f"FRESH_STAR_OUT (غیبت تازه ستاره{missed_txt})",
                    "is_fresh_since_sheet_sync": base_fresh_sync,
                }

            return {
                "consecutive_missed_games": consec_missed,
                "played_in_last_15": played_15,
                "last_played_date": last_played_dt,
                "absence_type": "ROTATION_OUT",
                "is_long_term_out": False,
                "is_fresh_star_out": False,
                "absence_label_fa": "غایب چرخشی",
                "is_fresh_since_sheet_sync": base_fresh_sync,
            }

        # 1. Source 1 (Highest Priority when LINEUP_LOCKED): Official CDN 35-min Boxscore
        if lineup_locked and cdn_side:
            for p in cdn_side.get("players") or []:
                pk = str(p["player_key"])
                if not pk:
                    continue
                espn_ref = espn_by_key.get(pk)
                pdf_ref = pdf_by_key.get(pk)
                two_way = bool(
                    p.get("is_two_way_gleague")
                    or (pdf_ref and pdf_ref.get("is_two_way_gleague"))
                    or (espn_ref and espn_ref.get("is_two_way_gleague"))
                )
                is_st = bool(p.get("is_starter"))
                is_star, is_key = _classify_importance(pk, is_st, two_way)
                espn_was_already_out = bool(espn_ref and espn_ref.get("status_code") == "OUT")
                rep_iso = (
                    str(espn_ref.get("reported_at_utc"))
                    if (espn_was_already_out and espn_ref and espn_ref.get("reported_at_utc"))
                    else (now_utc.isoformat() if p["status_code"] == "OUT" else None)
                )
                reason_txt = (
                    str(p.get("reason") or "")
                    or str((pdf_ref or {}).get("reason") or "")
                    or str((espn_ref or {}).get("reason") or "")
                )
                abs_meta = _classify_15g_absence(
                    pk,
                    str(p["status_code"]),
                    is_star,
                    two_way,
                    _is_fresh_absence(p["status_code"], rep_iso, True),
                    rep_iso,
                )
                merged_players[pk] = {
                    "player_name": p["player_name"],
                    "player_key": pk,
                    "team_tricode": team_tricode,
                    "position": p.get("position") or (espn_ref or {}).get("position") or "",
                    "status_code": p["status_code"],  # strictly ACTIVE or OUT
                    "raw_status": p["raw_status"],
                    "is_starter": is_st,
                    "is_star_player": is_star,
                    "is_key_player": is_key,
                    "is_two_way_gleague": two_way,
                    "reason": reason_txt,
                    "reported_at_utc": rep_iso,
                    **abs_meta,
                    "source": "NBA_CDN_BOXSCORE",
                }
        else:
            # 2. Source 2: Official NBA Referee PDF
            for pk, pdf_p in pdf_by_key.items():
                espn_ref = espn_by_key.get(pk)
                two_way = bool(pdf_p.get("is_two_way_gleague") or (espn_ref and espn_ref.get("is_two_way_gleague")))
                is_star, is_key = _classify_importance(pk, False, two_way)

                status_code = str(pdf_p["status_code"])
                raw_status = str(pdf_p["raw_status"])
                source_used = "NBA_OFFICIAL_PDF"
                rep_iso = str(espn_ref.get("reported_at_utc")) if (espn_ref and espn_ref.get("reported_at_utc")) else (
                    pdf_slot_dt.isoformat() if pdf_slot_dt else None
                )

                if espn_ref and espn_ref.get("status_code") == "OUT" and status_code != "OUT":
                    espn_dt = parse_iso_utc(str(espn_ref.get("reported_at_utc") or ""))
                    if espn_dt and pdf_slot_dt and espn_dt > pdf_slot_dt:
                        status_code = "OUT"
                        raw_status = "Out (Breaking ESPN)"
                        source_used = "ESPN_BREAKING_AFTER_PDF"

                abs_meta = _classify_15g_absence(
                    pk,
                    status_code,
                    is_star,
                    two_way,
                    _is_fresh_absence(status_code, rep_iso, False),
                    rep_iso,
                )
                merged_players[pk] = {
                    "player_name": pdf_p["player_name"],
                    "player_key": pk,
                    "team_tricode": team_tricode,
                    "position": (espn_ref or {}).get("position") or "",
                    "status_code": status_code,
                    "raw_status": raw_status,
                    "is_starter": False,
                    "is_star_player": is_star,
                    "is_key_player": is_key,
                    "is_two_way_gleague": two_way,
                    "reason": str(pdf_p.get("reason") or (espn_ref or {}).get("reason") or ""),
                    "reported_at_utc": rep_iso,
                    **abs_meta,
                    "source": source_used,
                }

            # 3. Source 3: ESPN JSON fallback / breaking additions
            for pk, espn_p in espn_by_key.items():
                if pk in merged_players:
                    continue
                espn_dt = parse_iso_utc(str(espn_p.get("reported_at_utc") or ""))
                if has_pdf_submission is True and pdf_slot_dt is not None:
                    if espn_dt is None or espn_dt <= pdf_slot_dt:
                        continue

                two_way = bool(espn_p.get("is_two_way_gleague"))
                is_star, is_key = _classify_importance(pk, False, two_way)
                rep_iso = str(espn_p.get("reported_at_utc") or "") or None
                st_code = str(espn_p["status_code"])
                abs_meta = _classify_15g_absence(
                    pk,
                    st_code,
                    is_star,
                    two_way,
                    _is_fresh_absence(st_code, rep_iso, False),
                    rep_iso,
                )
                merged_players[pk] = {
                    "player_name": espn_p["player_name"],
                    "player_key": pk,
                    "team_tricode": team_tricode,
                    "position": espn_p.get("position") or "",
                    "status_code": st_code,
                    "raw_status": espn_p["raw_status"],
                    "is_starter": False,
                    "is_star_player": is_star,
                    "is_key_player": is_key,
                    "is_two_way_gleague": two_way,
                    "reason": str(espn_p.get("reason") or ""),
                    "reported_at_utc": rep_iso,
                    **abs_meta,
                    "source": "ESPN_INJURIES_JSON",
                }

            # Add active ESPN team statistical leaders not on any injury list as confirmed ACTIVE key players
            for ldr in leaders_list:
                pk = ldr["player_key"]
                if pk and pk not in merged_players:
                    merged_players[pk] = {
                        "player_name": ldr["player_name"],
                        "player_key": pk,
                        "team_tricode": team_tricode,
                        "position": "",
                        "status_code": "ACTIVE",
                        "raw_status": "Active Leader",
                        "is_starter": False,
                        "is_star_player": True,
                        "is_key_player": True,
                        "is_two_way_gleague": False,
                        "reason": f"Leader ({ldr['stat_label']})",
                        "reported_at_utc": None,
                        "consecutive_missed_games": 0,
                        "played_in_last_15": None,
                        "last_played_date": None,
                        "absence_type": None,
                        "is_long_term_out": False,
                        "is_fresh_star_out": False,
                        "absence_label_fa": None,
                        "is_fresh_since_sheet_sync": False,
                        "source": "ESPN_SCOREBOARD_LEADERS",
                    }

        all_players = list(merged_players.values())
        status_rank = {"OUT": 0, "DOUBTFUL": 1, "GTD": 2, "PROBABLE": 3, "ACTIVE": 4}
        all_players.sort(
            key=lambda p: (
                1 if p["is_two_way_gleague"] else 0,
                status_rank.get(p["status_code"], 5),
                0 if p.get("is_fresh_star_out") else (1 if p["is_star_player"] else (2 if p["is_key_player"] else 3)),
                0 if p["is_starter"] else 1,
                p["player_name"],
            )
        )

        rotation_players = [p for p in all_players if not p["is_two_way_gleague"]]
        two_way_out_count = sum(
            1 for p in all_players if p["is_two_way_gleague"] and p["status_code"] in ("OUT", "DOUBTFUL")
        )

        # Compact UI chips: Key/Rotation OUT, GTD/DOUBTFUL, PROBABLE, and top ACTIVE starters/leaders
        chips: List[Dict[str, Any]] = []
        for p in rotation_players:
            sc = p["status_code"]
            if sc in ("OUT", "DOUBTFUL", "GTD", "PROBABLE"):
                chips.append(
                    {
                        "player_name": p["player_name"],
                        "team_tricode": team_tricode,
                        "chip_type": "OUT" if sc == "OUT" else ("GTD" if sc in ("GTD", "DOUBTFUL") else "PROBABLE"),
                        "raw_status": p["raw_status"],
                        "is_star_player": p["is_star_player"],
                        "is_key_player": p["is_key_player"],
                        "is_fresh_since_sheet_sync": p["is_fresh_since_sheet_sync"],
                        "absence_type": p.get("absence_type"),
                        "is_long_term_out": bool(p.get("is_long_term_out")),
                        "is_fresh_star_out": bool(p.get("is_fresh_star_out")),
                        "consecutive_missed_games": p.get("consecutive_missed_games"),
                        "absence_label_fa": p.get("absence_label_fa"),
                        "reason": p["reason"],
                        "source": p["source"],
                    }
                )
        active_highlights = [
            p for p in rotation_players if p["status_code"] == "ACTIVE" and (p["is_starter"] or p["is_key_player"])
        ][:3]
        for p in active_highlights:
            chips.append(
                {
                    "player_name": p["player_name"],
                    "team_tricode": team_tricode,
                    "chip_type": "ACTIVE",
                    "raw_status": "Starter ✓" if p["is_starter"] else "Active ✓",
                    "is_star_player": p["is_star_player"],
                    "is_key_player": p["is_key_player"],
                    "is_fresh_since_sheet_sync": False,
                    "absence_type": None,
                    "is_long_term_out": False,
                    "is_fresh_star_out": False,
                    "consecutive_missed_games": 0,
                    "absence_label_fa": None,
                    "reason": p["reason"],
                    "source": p["source"],
                }
            )

        return {
            "team_tricode": team_tricode,
            "lineup_locked": lineup_locked,
            "official_pdf_submitted": has_pdf_submission,
            "starters": list((cdn_side or {}).get("starters") or []),
            "two_way_gleague_out_count": two_way_out_count,
            "players": rotation_players,
            "chips": chips[:8],
        }

    def _evaluate_combo_safety_gate(
        self,
        *,
        game: Mapping[str, Any],
        away_roster: Mapping[str, Any],
        home_roster: Mapping[str, Any],
        selected_team_tricode: str,
        action_tier_key: str,
        lineup_locked: bool,
        last_sheet_synced_at: Optional[str],
        now_utc: datetime.datetime,
    ) -> Dict[str, Any]:
        tip_dt = parse_iso_utc(str(game.get("start_time_utc") or ""))
        if tip_dt is not None:
            deadline_dt = tip_dt - datetime.timedelta(minutes=30)
            deadline_utc = deadline_dt.isoformat()
            deadline_et = deadline_dt.astimezone(NY_TZ).strftime("%H:%M ET")
            deadline_pst = deadline_dt.astimezone(LA_TZ).strftime("%H:%M %Z")
            tipoff_et = tip_dt.astimezone(NY_TZ).strftime("%H:%M ET")
            tipoff_pst = tip_dt.astimezone(LA_TZ).strftime("%H:%M %Z")
            mins_to_deadline = round((deadline_dt - now_utc).total_seconds() / 60.0, 1)
            mins_to_tipoff = round((tip_dt - now_utc).total_seconds() / 60.0, 1)
        else:
            deadline_utc = None
            deadline_et = "30m Pre-Tip ET"
            deadline_pst = "30m Pre-Tip PST"
            tipoff_et = str(game.get("start_time_et") or "")
            tipoff_pst = ""
            mins_to_deadline = None
            mins_to_tipoff = None

        is_home_selected = selected_team_tricode == game["home_tricode"]
        sel_roster = home_roster if is_home_selected else away_roster
        opp_roster = away_roster if is_home_selected else home_roster
        opp_tricode = game["away_tricode"] if is_home_selected else game["home_tricode"]

        home_players: Sequence[Mapping[str, Any]] = home_roster.get("players") or []
        away_players: Sequence[Mapping[str, Any]] = away_roster.get("players") or []
        sel_players: Sequence[Mapping[str, Any]] = sel_roster.get("players") or []
        opp_players: Sequence[Mapping[str, Any]] = opp_roster.get("players") or []
        sync_dt_cur = parse_iso_utc(last_sheet_synced_at)

        def _is_player_fresh_out(p: Mapping[str, Any]) -> bool:
            if p.get("status_code") not in ("OUT", "DOUBTFUL"):
                return False
            # T3a: Long-term absent stars (>5 consecutive missed games) are already baked into Form & roster
            if p.get("is_long_term_out"):
                return False
            rep_dt = parse_iso_utc(str(p.get("reported_at_utc") or ""))
            if sync_dt_cur is not None and rep_dt is not None:
                return rep_dt > sync_dt_cur
            return bool(p.get("is_fresh_since_sheet_sync"))

        # 15-game rolling form fresh vs long-term star absence lists (for Fair_Adj ¢ & T1/T2 combo gate)
        home_fresh_15g = [p["player_name"] for p in home_players if p.get("is_fresh_star_out")]
        away_fresh_15g = [p["player_name"] for p in away_players if p.get("is_fresh_star_out")]
        home_long_term_15g = [
            p["player_name"] for p in home_players if p.get("is_star_player") and p.get("is_long_term_out")
        ]
        away_long_term_15g = [
            p["player_name"] for p in away_players if p.get("is_star_player") and p.get("is_long_term_out")
        ]
        sel_fresh_15g = home_fresh_15g if is_home_selected else away_fresh_15g
        opp_fresh_15g = away_fresh_15g if is_home_selected else home_fresh_15g
        sel_long_term_15g = home_long_term_15g if is_home_selected else away_long_term_15g
        opp_long_term_15g = away_long_term_15g if is_home_selected else home_long_term_15g

        sel_fresh_star_outs = [
            p["player_name"]
            for p in sel_players
            if p.get("is_star_player") and _is_player_fresh_out(p)
        ]
        sel_key_gtds = [
            p["player_name"]
            for p in sel_players
            if (p.get("is_key_player") or p.get("is_star_player"))
            and p.get("status_code") in ("GTD", "DOUBTFUL")
            and p["player_name"] not in sel_fresh_star_outs
            and not p.get("is_long_term_out")
        ]
        opp_fresh_star_outs = [
            p["player_name"]
            for p in opp_players
            if p.get("is_star_player") and _is_player_fresh_out(p)
        ]
        opp_key_gtds = [
            p["player_name"]
            for p in opp_players
            if (p.get("is_key_player") or p.get("is_star_player"))
            and p.get("status_code") in ("GTD", "DOUBTFUL")
            and not p.get("is_long_term_out")
        ]

        not_yet_submitted = sel_roster.get("official_pdf_submitted") is False and not lineup_locked

        if sel_fresh_star_outs:
            gate_status = "STAR_OUT_ALERT"
            names_str = "، ".join(sel_fresh_star_outs)
            badge_fa = f"🚨 STAR_OUT_ALERT · غیبت تازه ستاره ({selected_team_tricode})"
            reason_fa = (
                f"غیبت تازه ستاره تیم منتخب {selected_team_tricode} ({names_str} · FRESH_STAR_OUT) نسبت به آخرین سینک شیت "
                f"({(last_sheet_synced_at or 'ثبت‌نشده')[:16].replace('T', ' ')})! "
                f"پیش از ورود در Kalshi، راستر پایپ‌لاین را بروزرسانی و شیت را مجدداً همگام‌سازی کنید."
            )
            needs_sheet_resync = True
        elif (not lineup_locked) and (sel_key_gtds or not_yet_submitted):
            gate_status = "HOLD_GTD"
            if sel_key_gtds:
                names_str = "، ".join(sel_key_gtds)
                badge_fa = f"⏳ HOLD_GTD · صبر تا {deadline_et} / {deadline_pst}"
                reason_fa = (
                    f"بازیکن کلیدی تیم منتخب {selected_team_tricode} ({names_str}) در وضعیت Questionable (GTD) است؛ "
                    f"ورود به کمبو را تا ددلاین قانونی لیست ۳۰ دقیقه‌ای ({deadline_et} / {deadline_pst}) نگه دارید."
                )
            else:
                badge_fa = f"⏳ HOLD_GTD · در انتظار ثبت گزارش رسمی ({deadline_et} / {deadline_pst})"
                reason_fa = (
                    f"گزارش رسمی مصدومان {selected_team_tricode} هنوز ثبت نهایی نشده است؛ "
                    f"تا ددلاین قانونی ۳۰ دقیقه پیش از بازی ({deadline_et} / {deadline_pst}) صبر کنید."
                )
            needs_sheet_resync = False
        else:
            gate_status = "READY"
            needs_sheet_resync = False
            lt_note = (
                f" (غایب قدیمی لحاظ‌شده در فرم: {'، '.join(sel_long_term_15g)})"
                if sel_long_term_15g
                else ""
            )
            if lineup_locked:
                badge_fa = f"✅ READY · ترکیب نهایی ۳۰ دقیقه‌ای {selected_team_tricode} قفل شد"
                reason_fa = (
                    f"ترکیب نهایی و استارترهای {selected_team_tricode} در باکس‌اسکور رسمی NBA تایید شد "
                    f"و هیچ بازیکن کلیدی Questionable یا غیبت تازه ستاره ندارد{lt_note}."
                )
            else:
                badge_fa = f"✅ READY · گزارش تمیز (قفل نهایی {deadline_et} / {deadline_pst})"
                reason_fa = (
                    f"تیم منتخب {selected_team_tricode} هیچ بازیکن کلیدی Questionable یا غیبت تازه ستاره ندارد{lt_note} "
                    f"(ساعت لیست نهایی ۳۰ دقیقه‌ای: {deadline_et} / {deadline_pst})."
                )

        return {
            "gate_status": gate_status,  # Strictly READY | HOLD_GTD | STAR_OUT_ALERT
            "badge_fa": badge_fa,
            "reason_fa": reason_fa,
            "selected_team_tricode": selected_team_tricode,
            "opponent_team_tricode": opp_tricode,
            "action_tier_key": action_tier_key,
            "lineup_locked": lineup_locked,
            "needs_sheet_resync": needs_sheet_resync,
            "opponent_resync_advisory": bool(opp_fresh_star_outs),
            "tipoff_et": tipoff_et,
            "tipoff_pst": tipoff_pst,
            "deadline_utc": deadline_utc,
            "deadline_et": deadline_et,
            "deadline_pst": deadline_pst,
            "minutes_to_deadline": mins_to_deadline,
            "minutes_to_tipoff": mins_to_tipoff,
            "selected_team_fresh_star_outs": sel_fresh_star_outs,
            "selected_team_key_gtds": sel_key_gtds,
            "opponent_fresh_star_outs": opp_fresh_star_outs,
            "opponent_key_gtds": opp_key_gtds,
            "home_fresh_star_outs_15g": home_fresh_15g,
            "away_fresh_star_outs_15g": away_fresh_15g,
            "home_long_term_star_outs_15g": home_long_term_15g,
            "away_long_term_star_outs_15g": away_long_term_15g,
            "selected_team_fresh_star_outs_15g": sel_fresh_15g,
            "opponent_fresh_star_outs_15g": opp_fresh_15g,
            "selected_team_long_term_star_outs_15g": sel_long_term_15g,
            "opponent_long_term_star_outs_15g": opp_long_term_15g,
        }

    def _resolve_decisions_map_for_pending(
        self, dataset_mode: str, pending_games: Sequence[Mapping[str, Any]]
    ) -> Dict[str, Dict[str, Any]]:
        """
        Look up each `PENDING` game's locked `R1234` `Action_Tier` and `recommended_team_tricode`
        read-only from `PregameDecisionCoordinator` (without mutating `Model_Prob_UP` or historical stats).
        """
        out: Dict[str, Dict[str, Any]] = {}
        if self.decision_coordinator is None or self.smart_engine is None:
            return out
        dates_needed = sorted({str(g["date"]) for g in pending_games if g.get("date")})
        for dt_iso in dates_needed:
            try:
                view = self.decision_coordinator.build_slate_operational_view_for_date(
                    storage=self.storage,
                    smart_engine=self.smart_engine,
                    dataset_mode=dataset_mode,
                    target_date=dt_iso,
                )
                for card in (view or {}).get("games") or []:
                    gid = str(card.get("game_id") or "")
                    if gid:
                        out[gid] = card
            except Exception:
                continue
        return out

    def refresh(
        self,
        *,
        dataset_mode: Optional[str] = None,
        target_date: Optional[str] = None,
        trigger: str = "MANUAL_REFRESH",
        force: bool = True,
    ) -> Dict[str, Any]:
        """
        Execute the 3-Source Waterfall Cascade + 15-Game Participation Tracker across today's & tomorrow's
        `PENDING` games, update thread-safe memory + `/app/data/live_injury_monitor_cache.json`,
        and return the complete live monitor snapshot.
        """
        with self._lock:
            dt_now = self._now_utc()
            poll_sec, poll_mode, nearest_min, nearest_meta = self.compute_adaptive_poll_interval(now_utc=dt_now)
            ttl_sec = SMART_CACHE_TTL_FAST_SEC if poll_mode == "FAST_5M_PREGAME" else SMART_CACHE_TTL_STD_SEC

            if (
                not force
                and self._memory_snapshot is not None
                and (time.monotonic() - self._last_refresh_monotonic) < ttl_sec
            ):
                return self.build_view(
                    dataset_mode=dataset_mode,
                    target_date=target_date,
                    allow_network_if_cold=False,
                )

            eff_mode, pending_games, _, _ = self._extract_pending_games_window(
                dataset_mode=dataset_mode,
                target_date=target_date,
                now_utc=dt_now,
            )
            sync_meta = self.storage.get_mode_sync_freshness(eff_mode)
            last_synced_at_str = sync_meta.get("last_synced_at")
            last_sync_dt = parse_iso_utc(last_synced_at_str)

            dates_list = sorted({g["date"] for g in pending_games})
            # Execute the 3 sources concurrently (each strictly bounded by 5-second timeout)
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as top_pool:
                fut_s1 = top_pool.submit(self._fetch_source1_cdn_boxscores, pending_games, dt_now)
                fut_s2 = top_pool.submit(self._fetch_source2_nba_official_pdf, dt_now, force=force)
                fut_s3 = top_pool.submit(self._fetch_source3_espn_feeds, dates_list)

                cdn_by_gid, s1_meta = fut_s1.result()
                pdf_parsed, s2_meta = fut_s2.result()
                espn_inj_by_team, espn_ldr_by_team, s3_meta = fut_s3.result()

            participation_by_team_player = self._resolve_recent15_participation(
                pending_games=pending_games,
                cdn_by_gid=cdn_by_gid,
                pdf_parsed=pdf_parsed,
                espn_inj_by_team=espn_inj_by_team,
                now_utc=dt_now,
            )
            part_by_team: Dict[str, Dict[str, Dict[str, Any]]] = {}
            for (tri_k, p_key), p_info in participation_by_team_player.items():
                part_by_team.setdefault(tri_k, {})[p_key] = p_info

            decisions_by_gid = self._resolve_decisions_map_for_pending(eff_mode, pending_games)

            games_payload: List[Dict[str, Any]] = []
            games_by_id: Dict[str, Dict[str, Any]] = {}

            for g in pending_games:
                gid = g["game_id"]
                away_tri = g["away_tricode"]
                home_tri = g["home_tricode"]
                cdn_g = cdn_by_gid.get(gid)
                is_locked = bool(cdn_g and cdn_g.get("lineup_locked"))

                away_roster = self._merge_team_roster_status(
                    game_date=g["date"],
                    team_tricode=away_tri,
                    cdn_side=(cdn_g or {}).get("away"),
                    lineup_locked=is_locked,
                    pdf_parsed=pdf_parsed,
                    pdf_meta=s2_meta,
                    espn_injuries_team=espn_inj_by_team.get(away_tri, []),
                    espn_leaders_team=espn_ldr_by_team.get(away_tri),
                    last_sheet_sync_dt=last_sync_dt,
                    now_utc=dt_now,
                    team_participation_by_key=part_by_team.get(away_tri),
                )
                home_roster = self._merge_team_roster_status(
                    game_date=g["date"],
                    team_tricode=home_tri,
                    cdn_side=(cdn_g or {}).get("home"),
                    lineup_locked=is_locked,
                    pdf_parsed=pdf_parsed,
                    pdf_meta=s2_meta,
                    espn_injuries_team=espn_inj_by_team.get(home_tri, []),
                    espn_leaders_team=espn_ldr_by_team.get(home_tri),
                    last_sheet_sync_dt=last_sync_dt,
                    now_utc=dt_now,
                    team_participation_by_key=part_by_team.get(home_tri),
                )

                card = decisions_by_gid.get(gid) or {}
                at = card.get("action_tier") or {}
                at_key = str(at.get("action_tier_key") or "TIER_X")
                sel_team = str(
                    at.get("contrarian_team_tricode")
                    if at_key == "TIER_U" and at.get("contrarian_team_tricode")
                    else (at.get("recommended_team_tricode") or card.get("predicted_team_tricode") or home_tri)
                )

                safety_gate = self._evaluate_combo_safety_gate(
                    game=g,
                    away_roster=away_roster,
                    home_roster=home_roster,
                    selected_team_tricode=sel_team,
                    action_tier_key=at_key,
                    lineup_locked=is_locked,
                    last_sheet_synced_at=last_synced_at_str,
                    now_utc=dt_now,
                )

                card_adj_probe = dict(card) if card else {}
                if card_adj_probe.get("actual_dir") == "PENDING":
                    compute_pending_card_injury_adjusted_fair(
                        card_adj_probe,
                        home_fresh_star_outs=safety_gate.get("home_fresh_star_outs_15g") or (),
                        away_fresh_star_outs=safety_gate.get("away_fresh_star_outs_15g") or (),
                        home_long_term_star_outs=safety_gate.get("home_long_term_star_outs_15g") or (),
                        away_long_term_star_outs=safety_gate.get("away_long_term_star_outs_15g") or (),
                    )

                game_entry = {
                    "game_id": gid,
                    "date": g["date"],
                    "matchup": g["matchup"],
                    "away_tricode": away_tri,
                    "home_tricode": home_tri,
                    "away_full_name": g["away_full_name"],
                    "home_full_name": g["home_full_name"],
                    "arena_name": g["arena_name"],
                    "start_time_utc": g["start_time_utc"],
                    "start_time_et": g["start_time_et"],
                    "lineup_locked": is_locked,
                    "lineup_stage": "LINEUP_LOCKED" if is_locked else "PRE_LOCK_INJURY_REPORT",
                    "action_tier_key": at_key,
                    "action_tier_short_fa": at.get("short_fa") or at_key,
                    "model_predicted_dir": card.get("predicted_dir"),
                    "model_predicted_team": card.get("predicted_team_tricode"),
                    "fair_prob_pct": card.get("fair_prob_pct"),
                    "fair_cents": card.get("fair_cents"),
                    "fair_adj_prob_pct": card_adj_probe.get("fair_adj_prob_pct", card.get("fair_prob_pct")),
                    "fair_adj_cents": card_adj_probe.get("fair_adj_cents", card.get("fair_cents")),
                    "injury_logit_delta_up": card_adj_probe.get("injury_logit_delta_up", 0.0),
                    "combo_safety_gate": safety_gate,
                    "away_team_report": away_roster,
                    "home_team_report": home_roster,
                }
                games_payload.append(game_entry)
                games_by_id[gid] = game_entry

            next_check_dt = dt_now + datetime.timedelta(seconds=poll_sec)
            today_et_iso = dt_now.astimezone(NY_TZ).date().isoformat()
            tomorrow_et_iso = (dt_now.astimezone(NY_TZ).date() + datetime.timedelta(days=1)).isoformat()

            counts = {"READY": 0, "HOLD_GTD": 0, "STAR_OUT_ALERT": 0, "LINEUP_LOCKED": 0}
            for ge in games_payload:
                gs_key = ge["combo_safety_gate"]["gate_status"]
                if gs_key in counts:
                    counts[gs_key] += 1
                if ge["lineup_locked"]:
                    counts["LINEUP_LOCKED"] += 1

            snapshot = {
                "ok": True,
                "dataset_mode": eff_mode,
                "trigger": trigger,
                "today_et": today_et_iso,
                "tomorrow_et": tomorrow_et_iso,
                "last_checked_at_utc": dt_now.isoformat(),
                "last_checked_at_et": dt_now.astimezone(NY_TZ).strftime("%Y-%m-%d %H:%M:%S %Z"),
                "last_checked_at_pst": dt_now.astimezone(LA_TZ).strftime("%Y-%m-%d %H:%M:%S %Z"),
                "next_auto_check_at_utc": next_check_dt.isoformat(),
                "poll_interval_sec": poll_sec,
                "poll_mode": poll_mode,
                "poll_mode_label_fa": (
                    "پایش سریع ۵ دقیقه‌ای (کمتر از ۱۵۰ دقیقه تا شروع بازی)"
                    if poll_mode == "FAST_5M_PREGAME"
                    else "پایش استاندارد ۳۰ دقیقه‌ای"
                ),
                "nearest_pending_game": nearest_meta,
                "last_sheet_synced_at": last_synced_at_str,
                "sources": {
                    "cdn_boxscore": s1_meta,
                    "nba_official_pdf": s2_meta,
                    "espn_json": s3_meta,
                },
                "summary": {
                    "monitored_pending_games": len(games_payload),
                    "ready_count": counts["READY"],
                    "hold_gtd_count": counts["HOLD_GTD"],
                    "star_out_alert_count": counts["STAR_OUT_ALERT"],
                    "lineup_locked_count": counts["LINEUP_LOCKED"],
                },
                "games": games_payload,
                "games_by_id": games_by_id,
            }

            self._memory_snapshot = snapshot
            self._last_refresh_monotonic = time.monotonic()
            _atomic_write_json(self.cache_file, snapshot)
            return snapshot

    def build_view(
        self,
        *,
        dataset_mode: Optional[str] = None,
        target_date: Optional[str] = None,
        allow_network_if_cold: bool = True,
    ) -> Dict[str, Any]:
        """
        Return the live injury monitor view for `target_date` (or today + tomorrow `PENDING` games).
        Re-evaluates `combo_safety_gate` dynamically against the active `dataset_mode`'s `Action_Tier`
        and `Last Sync Timestamp` so switching tabs (`PLAYER_J1` vs `SCENARIO_C` vs `FULL_NAME`) is instant!
        """
        dt_now = self._now_utc()
        eff_mode = normalize_dataset_mode(dataset_mode or DEFAULT_DATASET_MODE)

        if self._memory_snapshot is None:
            if allow_network_if_cold and not os.environ.get("PYTEST_CURRENT_TEST"):
                return self.refresh(
                    dataset_mode=eff_mode,
                    target_date=target_date,
                    trigger="AUTO_COLD_START",
                    force=True,
                )
            poll_sec, poll_mode, _, nearest_meta = self.compute_adaptive_poll_interval(now_utc=dt_now)
            return {
                "ok": True,
                "is_cold_cache": True,
                "dataset_mode": eff_mode,
                "trigger": "COLD_CACHE",
                "today_et": dt_now.astimezone(NY_TZ).date().isoformat(),
                "tomorrow_et": (dt_now.astimezone(NY_TZ).date() + datetime.timedelta(days=1)).isoformat(),
                "last_checked_at_utc": None,
                "last_checked_at_et": None,
                "last_checked_at_pst": None,
                "next_auto_check_at_utc": (dt_now + datetime.timedelta(seconds=poll_sec)).isoformat(),
                "poll_interval_sec": poll_sec,
                "poll_mode": poll_mode,
                "poll_mode_label_fa": (
                    "پایش سریع ۵ دقیقه‌ای (کمتر از ۱۵۰ دقیقه تا شروع بازی)"
                    if poll_mode == "FAST_5M_PREGAME"
                    else "پایش استاندارد ۳۰ دقیقه‌ای"
                ),
                "nearest_pending_game": nearest_meta,
                "last_sheet_synced_at": self.storage.get_mode_sync_freshness(eff_mode).get("last_synced_at"),
                "sources": {},
                "summary": {
                    "monitored_pending_games": 0,
                    "ready_count": 0,
                    "hold_gtd_count": 0,
                    "star_out_alert_count": 0,
                    "lineup_locked_count": 0,
                },
                "games": [],
                "games_by_id": {},
            }

        snap = self._memory_snapshot
        poll_sec, poll_mode, _, nearest_meta = self.compute_adaptive_poll_interval(now_utc=dt_now)
        sync_meta = self.storage.get_mode_sync_freshness(eff_mode)
        last_synced_at_str = sync_meta.get("last_synced_at")

        raw_games: List[Dict[str, Any]] = list(snap.get("games") or [])
        if target_date and target_date != "ALL":
            filtered_games = [g for g in raw_games if g.get("date") == target_date]
        else:
            filtered_games = raw_games

        decisions_by_gid = self._resolve_decisions_map_for_pending(eff_mode, filtered_games)
        adapted_games: List[Dict[str, Any]] = []
        adapted_by_id: Dict[str, Dict[str, Any]] = {}
        counts = {"READY": 0, "HOLD_GTD": 0, "STAR_OUT_ALERT": 0, "LINEUP_LOCKED": 0}

        for ge in filtered_games:
            gid = ge["game_id"]
            card = decisions_by_gid.get(gid)
            if card:
                at = card.get("action_tier") or {}
                at_key = str(at.get("action_tier_key") or "TIER_X")
                sel_team = str(
                    at.get("contrarian_team_tricode")
                    if at_key == "TIER_U" and at.get("contrarian_team_tricode")
                    else (at.get("recommended_team_tricode") or card.get("predicted_team_tricode") or ge["home_tricode"])
                )
                gate = self._evaluate_combo_safety_gate(
                    game=ge,
                    away_roster=ge["away_team_report"],
                    home_roster=ge["home_team_report"],
                    selected_team_tricode=sel_team,
                    action_tier_key=at_key,
                    lineup_locked=bool(ge["lineup_locked"]),
                    last_sheet_synced_at=last_synced_at_str,
                    now_utc=dt_now,
                )
                card_adj_probe = dict(card)
                compute_pending_card_injury_adjusted_fair(
                    card_adj_probe,
                    home_fresh_star_outs=gate.get("home_fresh_star_outs_15g") or (),
                    away_fresh_star_outs=gate.get("away_fresh_star_outs_15g") or (),
                    home_long_term_star_outs=gate.get("home_long_term_star_outs_15g") or (),
                    away_long_term_star_outs=gate.get("away_long_term_star_outs_15g") or (),
                )
                entry_copy = {
                    **ge,
                    "action_tier_key": at_key,
                    "action_tier_short_fa": at.get("short_fa") or at_key,
                    "model_predicted_dir": card.get("predicted_dir"),
                    "model_predicted_team": card.get("predicted_team_tricode"),
                    "fair_prob_pct": card.get("fair_prob_pct"),
                    "fair_cents": card.get("fair_cents"),
                    "fair_adj_prob_pct": card_adj_probe.get("fair_adj_prob_pct", card.get("fair_prob_pct")),
                    "fair_adj_cents": card_adj_probe.get("fair_adj_cents", card.get("fair_cents")),
                    "injury_logit_delta_up": card_adj_probe.get("injury_logit_delta_up", 0.0),
                    "combo_safety_gate": gate,
                }
            else:
                entry_copy = dict(ge)

            gs_k = entry_copy["combo_safety_gate"]["gate_status"]
            if gs_k in counts:
                counts[gs_k] += 1
            if entry_copy.get("lineup_locked"):
                counts["LINEUP_LOCKED"] += 1
            adapted_games.append(entry_copy)
            adapted_by_id[gid] = entry_copy

        last_chk_dt = parse_iso_utc(snap.get("last_checked_at_utc"))
        next_chk_dt = (last_chk_dt + datetime.timedelta(seconds=poll_sec)) if last_chk_dt else (
            dt_now + datetime.timedelta(seconds=poll_sec)
        )
        if next_chk_dt < dt_now:
            next_chk_dt = dt_now + datetime.timedelta(seconds=15)

        return {
            **snap,
            "dataset_mode": eff_mode,
            "target_date_filter": target_date,
            "poll_interval_sec": poll_sec,
            "poll_mode": poll_mode,
            "poll_mode_label_fa": (
                "پایش سریع ۵ دقیقه‌ای (کمتر از ۱۵۰ دقیقه تا شروع بازی)"
                if poll_mode == "FAST_5M_PREGAME"
                else "پایش استاندارد ۳۰ دقیقه‌ای"
            ),
            "next_auto_check_at_utc": next_chk_dt.isoformat(),
            "nearest_pending_game": nearest_meta,
            "last_sheet_synced_at": last_synced_at_str,
            "summary": {
                "monitored_pending_games": len(adapted_games),
                "ready_count": counts["READY"],
                "hold_gtd_count": counts["HOLD_GTD"],
                "star_out_alert_count": counts["STAR_OUT_ALERT"],
                "lineup_locked_count": counts["LINEUP_LOCKED"],
            },
            "games": adapted_games,
            "games_by_id": adapted_by_id,
        }

    def enrich_operational_cards_in_place(
        self,
        payload: Optional[Dict[str, Any]],
        *,
        dataset_mode: str,
        target_date: Optional[str] = None,
        allow_network_if_cold: bool = True,
        kalshi_price_feed: Optional[Any] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Attach `live_injury_monitor`, `Injury-Adjusted Fair ¢` (`Fair_Adj ¢`), `kalshi_market`
        (`Kalshi Live ¢`, `Edge ¢`, `Market Sanity Veto`), and rebuild `slate_operational_baskets`
        with `T1 (ANCHOR_H ★)`, `T2 (VALUE_PLUS ★)`, and balanced `2+2`/`3+2` split combos
        WITHOUT mutating `Model_Prob_UP`, `fair_cents`, `Tier 1/2/3`, or settled historical numbers.
        """
        if not payload:
            return None
        from .pregame_form_engine import build_slate_operational_baskets

        view = self.build_view(
            dataset_mode=dataset_mode,
            target_date=target_date,
            allow_network_if_cold=allow_network_if_cold,
        )
        by_id: Mapping[str, Dict[str, Any]] = view.get("games_by_id") or {}

        kalshi_snap: Optional[Dict[str, Any]] = None
        if kalshi_price_feed is not None:
            try:
                kalshi_snap = kalshi_price_feed.get_snapshot(force_refresh=False)
            except Exception:
                kalshi_snap = None

        def _enrich_single_card(c: Dict[str, Any]) -> None:
            gid = str(c.get("game_id") or "")
            is_pending = c.get("actual_dir") == "PENDING"
            home_fresh: Sequence[str] = ()
            away_fresh: Sequence[str] = ()
            home_lt: Sequence[str] = ()
            away_lt: Sequence[str] = ()

            if gid and gid in by_id:
                ge = by_id[gid]
                gate_obj = ge["combo_safety_gate"]
                c["live_injury"] = {
                    "lineup_locked": ge["lineup_locked"],
                    "lineup_stage": ge["lineup_stage"],
                    "combo_safety_gate": gate_obj,
                    "away_chips": ge["away_team_report"]["chips"],
                    "home_chips": ge["home_team_report"]["chips"],
                    "away_starters": ge["away_team_report"]["starters"],
                    "home_starters": ge["home_team_report"]["starters"],
                }
                home_fresh = gate_obj.get("home_fresh_star_outs_15g") or ()
                away_fresh = gate_obj.get("away_fresh_star_outs_15g") or ()
                home_lt = gate_obj.get("home_long_term_star_outs_15g") or ()
                away_lt = gate_obj.get("away_long_term_star_outs_15g") or ()

            if is_pending:
                compute_pending_card_injury_adjusted_fair(
                    c,
                    home_fresh_star_outs=home_fresh,
                    away_fresh_star_outs=away_fresh,
                    home_long_term_star_outs=home_lt,
                    away_long_term_star_outs=away_lt,
                )
                at = c.get("action_tier") or {}
                at_key = str(at.get("action_tier_key") or "TIER_X")
                if at_key == "TIER_U" and at.get("contrarian_team_tricode"):
                    rec_team = str(at["contrarian_team_tricode"])
                    base_fc = int(at.get("upset_fair_cents") or (100 - int(c.get("fair_cents") or 50)))
                    adj_up_c = int(c.get("fair_adj_up_cents") or c.get("fair_up_cents") or 50)
                    adj_fc = adj_up_c if at.get("contrarian_dir") == "UP" else (100 - adj_up_c)
                else:
                    rec_team = str(at.get("recommended_team_tricode") or c.get("predicted_team_tricode") or c.get("home_tricode") or "")
                    base_fc = int(c.get("fair_cents") or 50)
                    adj_fc = int(c.get("fair_adj_cents") or base_fc)

                matchup_q = None
                feed_st = "DISABLED"
                fetched_utc = None
                if kalshi_price_feed is not None and kalshi_snap is not None:
                    feed_st = str(kalshi_snap.get("status") or "OK")
                    fetched_utc = kalshi_snap.get("fetched_at_utc")
                    matchup_q = kalshi_price_feed.lookup_matchup_quotes(
                        game_date=str(c.get("date") or ""),
                        away_tricode=str(c.get("away_tricode") or ""),
                        home_tricode=str(c.get("home_tricode") or ""),
                        snapshot=kalshi_snap,
                    )
                c["kalshi_market"] = evaluate_game_kalshi_market_gate(
                    away_tricode=str(c.get("away_tricode") or ""),
                    home_tricode=str(c.get("home_tricode") or ""),
                    recommended_team_tricode=rec_team,
                    base_fair_cents=base_fc,
                    fair_adj_cents=adj_fc,
                    matchup_quotes=matchup_q,
                    feed_status=feed_st,
                    fetched_at_utc=fetched_utc,
                )

        def _attach_list(cards: Optional[Sequence[Dict[str, Any]]]) -> None:
            if not cards:
                return
            for c in cards:
                if isinstance(c, dict):
                    _enrich_single_card(c)

        _attach_list(payload.get("pending_games"))
        _attach_list(payload.get("tonight_games"))
        _attach_list(payload.get("games"))

        baskets = payload.get("slate_operational_baskets")
        if isinstance(baskets, dict):
            cb = baskets.get("combo_basket") or {}
            seen_gids: Set[str] = set()
            ordered_basket_cards: List[Dict[str, Any]] = []
            for grp in (
                cb.get("core_games") or [],
                cb.get("plus_games") or [],
                (baskets.get("tier_h_basket") or {}).get("games") or [],
                (baskets.get("tier_u_basket") or {}).get("games") or [],
                (baskets.get("tier_x_basket") or {}).get("games") or [],
            ):
                for c in grp:
                    if isinstance(c, dict):
                        gid = str(c.get("game_id") or "")
                        if gid not in seen_gids:
                            seen_gids.add(gid)
                            _enrich_single_card(c)
                            ordered_basket_cards.append(c)
            ordered_basket_cards.sort(
                key=lambda x: (str(x.get("start_time_utc") or ""), str(x.get("game_id") or ""))
            )
            if ordered_basket_cards and any(x.get("actual_dir") == "PENDING" for x in ordered_basket_cards):
                payload["slate_operational_baskets"] = build_slate_operational_baskets(
                    baskets.get("slate_date"),
                    ordered_basket_cards,
                    payload.get("tier_u_train_guard") or {},
                )
                role_by_gid = {
                    str(bc.get("game_id") or ""): (
                        bc.get("combo_leg_role"),
                        bc.get("combo_hold_reason_fa"),
                    )
                    for bc in ordered_basket_cards
                    if bc.get("game_id")
                }
                for list_key in ("pending_games", "tonight_games", "games"):
                    for row_c in payload.get(list_key) or []:
                        if isinstance(row_c, dict):
                            r_gid = str(row_c.get("game_id") or "")
                            if r_gid in role_by_gid:
                                row_c["combo_leg_role"], row_c["combo_hold_reason_fa"] = role_by_gid[r_gid]

        if kalshi_snap is not None:
            payload["kalshi_live_feed"] = {
                k: v for k, v in kalshi_snap.items() if k != "quotes_by_matchup"
            }

        monitor_header = {k: v for k, v in view.items() if k != "games_by_id"}
        payload["live_injury_monitor"] = monitor_header
        return monitor_header

    async def start_background_loop(self) -> None:
        """
        Autonomous background `asyncio` scheduler in FastAPI lifespan:
        - Every 5 minutes (`300s`) when nearest `PENDING` game tips off in `< 150` minutes.
        - Every 30 minutes (`1800s`) at all other times.
        Disabled automatically during `pytest`.
        """
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        if self._bg_task is not None and not self._bg_task.done():
            return
        self._stop_event = asyncio.Event()

        async def _runner() -> None:
            assert self._stop_event is not None
            while not self._stop_event.is_set():
                sleep_sec = STANDARD_POLL_INTERVAL_SEC
                try:
                    has_any = any(
                        self.storage.parquet_path(pid_c).exists()
                        for pid_c in CORE_PROFILE_IDS
                    )
                    if has_any:
                        snap = await asyncio.to_thread(
                            self.refresh,
                            trigger="AUTO_SCHEDULER",
                            force=True,
                        )
                        sleep_sec = int(snap.get("poll_interval_sec") or STANDARD_POLL_INTERVAL_SEC)
                    else:
                        sleep_sec, _, _, _ = self.compute_adaptive_poll_interval()
                except Exception:
                    sleep_sec = FAST_POLL_INTERVAL_SEC
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=float(sleep_sec))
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
