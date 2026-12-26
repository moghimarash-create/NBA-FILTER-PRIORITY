"""
94-Column NBA Season Astrological Dataset Builder (`FULL_NAME` & `TRICODE`) for NBA-FILTER-PRIORITY.

100% Verbatim Mathematical Parity with Read-Only Reference `ASTRO-DATA-PIPELINE`:
- Columns 1..19 (`A..S`, `Narrow_Search_Copy`): Step 0..4 (`ELE-P-1..4`, `ELE-FINAL-1..4`, `ELE-PRIM-1..4`,
  4-digit leading-zero string `GEO-FIG` such as `"0100"` and `"0011"`).
- Columns 20..94 (`T..CP`, `Master_75Col`): Step R0..R4 (Chaldean `Day_Ruler` & local tip-off planetary
  hour ruler `Hour17_Ruler`, 30-cell `10-planet × B/C/D` resonance matrix on `DEG1/DEG2/DEG3`,
  `Channel_B/C/D_Score`, `BCD_Phase`, `Spread_C_vs_B`, 4-state interactions, `Fast5/Outer5`, `Retro_Count`,
  leak-free `< Game_Date_ET` `Astro_Power_Pct`, and surgical 7-cell NBA Final Score mapping).
- Computed strictly at the host stadium's `(lat, lon, tz)` (with neutral-site override support) and the
  official `Scheduled Start Time UTC` converted to local stadium time, plus `ASC` & `MC` via `pyswisseph`.
"""
from __future__ import annotations

import bisect
import datetime as dt
import json
import math
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import pytz
import swisseph as swe

from .asset_config import (
    FULLNAME_PROFILE_ID,
    NBA_SCHEDULE_URL,
    NBA_SCOREBOARD_URL,
    TRICODE_PROFILE_ID,
    GematriaMode,
    mode_to_profile_id,
    normalize_gematria_mode,
    validate_nba_score,
)
from .nba_arenas_config import (
    NBA_TEAMS_BY_TRICODE,
    ResolvedGameVenue,
    resolve_game_venue,
    resolve_nba_team,
)
from .nba_gematria import compute_game_degrees
from .schema import COLUMNS_94

NY_TZ = ZoneInfo("America/New_York")
EPHE_DIR = Path(__file__).resolve().parent / "ephe"

NBA_CDN_HEADERS: Dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}


def _init_swisseph() -> None:
    if EPHE_DIR.exists() and (EPHE_DIR / "seas_18.se1").exists():
        swe.set_ephe_path(str(EPHE_DIR))
    else:
        swe.set_ephe_path(None)


def fetch_nba_cdn_json(url: str, *, timeout: float = 30.0) -> Dict[str, Any]:
    """
    Fetch official NBA CDN JSON (`cdn.nba.com`) with standard browser headers
    (`User-Agent`, `Referer: https://www.nba.com/`, `Origin: https://www.nba.com`)
    and Chrome TLS fingerprint (`curl_cffi`) to prevent Akamai HTTP 403 errors.
    """
    last_exc: Optional[Exception] = None

    try:
        from curl_cffi import requests as creq

        with creq.Session(impersonate="chrome") as sess:
            for attempt in range(1, 4):
                try:
                    resp = sess.get(url, headers=NBA_CDN_HEADERS, timeout=timeout)
                    if resp.status_code == 200:
                        return resp.json()
                    if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                        time.sleep(0.8 * attempt)
                        continue
                    resp.raise_for_status()
                except Exception as exc:
                    last_exc = exc
                    if attempt < 3:
                        time.sleep(0.8 * attempt)
                        continue
    except ImportError:
        pass

    import httpx

    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        for attempt in range(1, 4):
            try:
                resp = client.get(url, headers=NBA_CDN_HEADERS)
                if resp.status_code == 200:
                    return resp.json()
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(0.8 * attempt)
                    continue
                resp.raise_for_status()
            except Exception as exc:
                last_exc = exc
                if attempt < 3:
                    time.sleep(0.8 * attempt)
                    continue

    raise RuntimeError(f"خطا در دریافت فید رسمی NBA ({url}): {last_exc}")


# ==============================================================================
# Verbatim Mathematical Constants & Helpers from Read-Only ASTRO-DATA-PIPELINE
# ==============================================================================

SIGNS_36: List[Tuple[str, str, str, str, str]] = [
    ("Aries", "Fire", "Hot-Dry", "Cardinal", "Wands"),
    ("Taurus", "Earth", "Cold-Dry", "Fixed", "Pentacles"),
    ("Gemini", "Air", "Hot-Moist", "Mutable", "Swords"),
    ("Cancer", "Water", "Cold-Moist", "Cardinal", "Cups"),
    ("Leo", "Fire", "Hot-Dry", "Fixed", "Wands"),
    ("Virgo", "Earth", "Cold-Dry", "Mutable", "Pentacles"),
    ("Libra", "Air", "Hot-Moist", "Cardinal", "Swords"),
    ("Scorpio", "Water", "Cold-Moist", "Fixed", "Cups"),
    ("Sagittarius", "Fire", "Hot-Dry", "Mutable", "Wands"),
    ("Capricorn", "Earth", "Cold-Dry", "Cardinal", "Pentacles"),
    ("Aquarius", "Air", "Hot-Moist", "Fixed", "Swords"),
    ("Pisces", "Water", "Cold-Moist", "Mutable", "Cups"),
]

CHALDEAN_DECAN_RULERS: List[str] = ["Mars", "Sun", "Venus", "Mercury", "Moon", "Saturn", "Jupiter"]
DECAN_RULER_ELEMENT: Dict[str, str] = {
    "Mars": "Fire",
    "Sun": "Fire",
    "Venus": "Water",
    "Mercury": "Earth",
    "Moon": "Water",
    "Saturn": "Earth",
    "Jupiter": "Air",
}

WEEKDAY_NUM: Dict[str, int] = {
    "Monday": 9,
    "Tuesday": 5,
    "Wednesday": 8,
    "Thursday": 4,
    "Friday": 7,
    "Saturday": 6,
    "Sunday": 3,
}

ARCANUM_TO_CARD: Dict[int, str] = {
    1: "Scorpio - [Water]",
    2: "Leo - [Fire]",
    3: "Gemini - [Air]",
    4: "Aries - [Fire]",
    5: "Gemini - [Air]",
    6: "Gemini - [Air]",
    7: "Capricorn - [Earth]",
    8: "Libra - [Air]",
    9: "Capricorn - [Earth]",
    10: "Gemini - [Air]",
    11: "Taurus - [Earth]",
    12: "Cancer - [Water]",
    13: "Gemini - [Air]",
    14: "Leo - [Fire]",
    15: "Aries - [Fire]",
    16: "Gemini - [Air]",
    17: "Taurus - [Earth]",
    18: "Scorpio - [Water]",
    19: "Capricorn - [Earth]",
    20: "Leo - [Fire]",
    21: "Aquarius - [Air]",
    22: "Virgo - [Earth]",
}

ELEMENT_QUALITIES_UPPER: Dict[str, Tuple[str, str]] = {
    "Fire": ("HOT", "DRY"),
    "Earth": ("COLD", "DRY"),
    "Air": ("HOT", "MOIST"),
    "Water": ("COLD", "MOIST"),
}

ASPECTS_24: List[Tuple[str, float, float]] = [
    ("\u2609", 0, 9),
    ("\u260D", 180, 9),
    ("\u25B3", 120, 9),
    ("\u25A1", 90, 9),
    ("\u2217", 60, 6),
    ("\u26BB", 150, 3),
    ("\u26BA", 30, 2),
    ("\u2220", 45, 2.5),
    ("\u26BC", 135, 2.5),
    ("Q", 72, 2.5),
    ("bQ", 144, 2.5),
    ("D", 36, 2),
    ("D3", 108, 2),
    ("S", 51.428571, 2),
    ("S2", 102.857143, 2),
    ("S3", 154.285714, 2),
    ("N", 40, 2),
    ("N2", 80, 2),
    ("N4", 160, 2),
    ("U", 32.727273, 2),
    ("U2", 65.454545, 2),
    ("U3", 98.181818, 2),
    ("U4", 130.909091, 2),
    ("U5", 163.636363, 2),
]

TEN_PLANETS_SWE: Tuple[Tuple[str, int], ...] = (
    ("Sun", swe.SUN),
    ("Moon", swe.MOON),
    ("Mercury", swe.MERCURY),
    ("Venus", swe.VENUS),
    ("Mars", swe.MARS),
    ("Jupiter", swe.JUPITER),
    ("Saturn", swe.SATURN),
    ("Uranus", swe.URANUS),
    ("Neptune", swe.NEPTUNE),
    ("Pluto", swe.PLUTO),
)

TEN_PLANETS: Tuple[str, ...] = tuple(p[0] for p in TEN_PLANETS_SWE)
SUN_MOON = {"Sun", "Moon"}

ELEMENTS_UPPER_4: Tuple[str, ...] = ("FIRE", "AIR", "WATER", "EARTH")
ELEMENTS_4: Tuple[str, ...] = ("Fire", "Earth", "Air", "Water")

BALANCED_5X5_PLANET_ELEMENTS: Dict[str, str] = {
    "Sun": "Fire",
    "Moon": "Water",
    "Mercury": "Air",
    "Venus": "Earth",
    "Mars": "Fire",
    "Jupiter": "Fire",
    "Saturn": "Earth",
    "Uranus": "Air",
    "Neptune": "Water",
    "Pluto": "Water",
}

YANG_ELEMENTS = frozenset({"Fire", "Air"})
YANG_PLANETS_5 = frozenset({"Sun", "Mars", "Jupiter", "Mercury", "Uranus"})

CHALDEAN_ORDER: Tuple[str, ...] = (
    "Saturn",
    "Jupiter",
    "Mars",
    "Sun",
    "Venus",
    "Mercury",
    "Moon",
)

WEEKDAY_RULERS: Dict[str, str] = {
    "SUNDAY": "Sun",
    "MONDAY": "Moon",
    "TUESDAY": "Mars",
    "WEDNESDAY": "Mercury",
    "THURSDAY": "Jupiter",
    "FRIDAY": "Venus",
    "SATURDAY": "Saturn",
}

WEEKDAY_FULL_TO_3: Dict[str, str] = {
    "MONDAY": "MON",
    "TUESDAY": "TUE",
    "WEDNESDAY": "WED",
    "THURSDAY": "THU",
    "FRIDAY": "FRI",
    "SATURDAY": "SAT",
    "SUNDAY": "SUN",
}

ASPECT_ANGLE_WEIGHTS: Dict[int, int] = {
    0: 8,
    360: 8,
    180: 8,
    120: 6,
    90: 6,
    60: 4,
    150: 4,
    72: 4,
    144: 4,
    45: 3,
    135: 3,
    30: 3,
    36: 3,
    108: 3,
    40: 3,
    80: 3,
    160: 3,
    51: 2,
    103: 2,
    154: 2,
    33: 2,
    65: 2,
    98: 2,
    131: 2,
    164: 2,
}

HARD_ASPECT_ANGLES = frozenset({45, 90, 135, 150, 180, 51, 103, 154, 33, 65, 98, 131, 164})
SOFT_ASPECT_ANGLES = frozenset({30, 60, 120, 72, 144, 36, 108, 40, 80, 160})

_SWE_RETRO_PLANETS: Tuple[int, ...] = (
    swe.MERCURY,
    swe.VENUS,
    swe.MARS,
    swe.JUPITER,
    swe.SATURN,
    swe.URANUS,
    swe.NEPTUNE,
    swe.PLUTO,
)

_FAST_MEAN_SPEEDS: Tuple[Tuple[int, float], ...] = (
    (swe.MOON, 13.176),
    (swe.MERCURY, 1.200),
    (swe.VENUS, 1.100),
    (swe.MARS, 0.524),
)

_GEO_BITS_4: Dict[int, Tuple[int, int, int, int]] = {
    0: (0, 0, 0, 0),
    1: (0, 0, 0, 1),
    2: (0, 0, 1, 0),
    3: (0, 0, 1, 1),
    4: (0, 1, 0, 0),
    5: (0, 1, 0, 1),
    6: (0, 1, 1, 0),
    7: (0, 1, 1, 1),
    8: (1, 0, 0, 0),
    9: (1, 0, 0, 1),
    10: (1, 0, 1, 0),
    11: (1, 0, 1, 1),
    12: (1, 1, 0, 0),
    13: (1, 1, 0, 1),
    14: (1, 1, 1, 0),
    15: (1, 1, 1, 1),
}

_DAY_CODE_MAP: Dict[str, str] = {
    "SUNDAY": "0011",
    "MONDAY": "1111",
    "TUESDAY": "1101",
    "WEDNESDAY": "0110",
    "THURSDAY": "0101",
    "FRIDAY": "1011",
    "SATURDAY": "0001",
}

_ARCANUM_22_ELEM: Dict[int, str] = {
    1: "Water",
    2: "Fire",
    3: "Air",
    4: "Fire",
    5: "Air",
    6: "Air",
    7: "Earth",
    8: "Air",
    9: "Earth",
    10: "Air",
    11: "Earth",
    12: "Water",
    13: "Air",
    14: "Fire",
    15: "Fire",
    16: "Air",
    17: "Earth",
    18: "Water",
    19: "Earth",
    20: "Fire",
    21: "Air",
    22: "Earth",
}
_ELEM_QUAL_VEC: Dict[str, Tuple[int, int]] = {
    "Fire": (1, -1),
    "Earth": (-1, -1),
    "Air": (1, 1),
    "Water": (-1, 1),
}
_ARC_HC: Dict[int, int] = {k: k * _ELEM_QUAL_VEC[v][0] for k, v in _ARCANUM_22_ELEM.items()}
_ARC_MD: Dict[int, int] = {k: k * _ELEM_QUAL_VEC[v][1] for k, v in _ARCANUM_22_ELEM.items()}

_ELEM_BRACKET_RE = re.compile(r"\[(\w+)\]")
_LEADING_NUM_RE = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)")
_NEAREST_TARGETS = [
    0, 30, 33, 36, 40, 45, 51, 60, 65, 72, 80, 90, 98, 103, 108,
    120, 131, 135, 144, 150, 154, 160, 164, 180, 360,
]


def _arcanum_mod22_step1(value: int) -> int:
    r = int(value) % 22
    return 22 if r == 0 else r


def _mod_arcanum_step3(n: float | int) -> int:
    return ((int(n) - 1) % 22) + 1


def _arcanum_element(arc: int) -> str:
    card = ARCANUM_TO_CARD.get(arc, "")
    m = _ELEM_BRACKET_RE.search(card)
    return m.group(1) if m else ""


def _net_step1(values: Sequence[Tuple[int, str]], pos_lbl: str, neg_lbl: str) -> str:
    pos = sum(n for n, t in values if t == pos_lbl)
    neg = sum(n for n, t in values if t == neg_lbl)
    diff = pos - neg
    if diff > 0:
        return f"{diff} {pos_lbl}"
    if diff < 0:
        return f"{abs(diff)} {neg_lbl}"
    return "0 NEUTRAL"


def _calc_el1_el2(p_digs: Tuple[int, int, int]) -> Tuple[str, str]:
    main_pairs: List[Tuple[int, str]] = []
    sub_pairs: List[Tuple[int, str]] = []
    for p in p_digs:
        arc = _arcanum_mod22_step1(int(p))
        elem = _arcanum_element(arc)
        if not elem:
            continue
        primary, secondary = ELEMENT_QUALITIES_UPPER[elem]
        main_pairs.append((arc, primary))
        sub_pairs.append((arc, secondary))
    return _net_step1(main_pairs, "HOT", "COLD"), _net_step1(sub_pairs, "MOIST", "DRY")


def _get_qualities(sign_card: str) -> str:
    s = str(sign_card or "").lower()
    for key, val in (
        ("aries", "Hot-Dry"),
        ("taurus", "Cold-Dry"),
        ("gemini", "Hot-Moist"),
        ("cancer", "Cold-Moist"),
        ("leo", "Hot-Dry"),
        ("virgo", "Cold-Dry"),
        ("libra", "Hot-Moist"),
        ("scorpio", "Cold-Moist"),
        ("sagittarius", "Hot-Dry"),
        ("capricorn", "Cold-Dry"),
        ("aquarius", "Hot-Moist"),
        ("pisces", "Cold-Moist"),
    ):
        if key in s:
            return val
    return ""


def _elem_main(sign_card: str, num: int) -> str:
    if not sign_card:
        return ""
    q = _get_qualities(sign_card)
    return f"{num}{q.split('-')[0]}" if q else ""


def _elem_sub(sign_card: str, num: int) -> str:
    if not sign_card:
        return ""
    q = _get_qualities(sign_card)
    return f"{num}{q.split('-')[1]}" if q else ""


def _net_pair_step3(values: Sequence[str], pos_label: str, neg_label: str) -> str:
    pos = neg = 0.0
    for txt in values:
        if not txt:
            continue
        s = str(txt).strip().upper()
        if not s:
            continue
        m = _LEADING_NUM_RE.match(s)
        if not m:
            continue
        n = float(m.group(0))
        if s.endswith(pos_label):
            pos += n
        elif s.endswith(neg_label):
            neg += n
    net = pos - neg
    if net > 0:
        fmt = str(int(net)) if net == int(net) else str(net)
        return f"{fmt} {pos_label}"
    if net < 0:
        an = abs(net)
        fmt = str(int(an)) if an == int(an) else str(an)
        return f"{fmt} {neg_label}"
    return "0 NEUTRAL"


def _best_aspect(label_deg: float, planet_deg: float, planet_name: str) -> str:
    orb_bonus = 1.0 if planet_name in SUN_MOON else 0.0
    diff = abs(label_deg - planet_deg)
    if diff > 180.0:
        diff = 360.0 - diff
    best_sym: Optional[str] = None
    best_d: Optional[float] = None
    for sym, ang, orb in ASPECTS_24:
        d = abs(diff - ang)
        if d <= orb + orb_bonus:
            if best_d is None or d < best_d:
                best_d = d
                best_sym = sym
    return best_sym or ""


def _zod_aspect_deg(aspect_sym: str, conjunction_deg: int = 0) -> Optional[int]:
    s = (aspect_sym or "").strip()
    if not s:
        return None
    if "\u2609" in s or "\u260c" in s:
        return conjunction_deg
    if "\u260d" in s:
        return 180
    if "\u25b3" in s:
        return 120
    if "\u25a1" in s:
        return 90
    if "\u2220" in s:
        return 45
    if "\u26ba" in s.lower():
        return 30
    if "\u26bb" in s.lower():
        return 150
    if "\u26bc" in s.lower():
        return 135
    if "\u2217" in s or "*" in s:
        return 60
    code_map = {
        "S": 51,
        "S2": 103,
        "S3": 154,
        "N": 40,
        "N2": 80,
        "N4": 160,
        "U": 33,
        "U2": 65,
        "U3": 98,
        "U4": 131,
        "U5": 164,
        "Q": 72,
        "Q2": 144,
        "BQ": 144,
        "D": 36,
        "D3": 108,
    }
    return code_map.get(s.upper())


def _nearest_angle(deg: float) -> int:
    return min(_NEAREST_TARGETS, key=lambda t: abs(deg - t))


def _aspect_element(angle_val: int) -> str:
    a = _nearest_angle(float(angle_val))
    if a in (0, 360, 36, 72, 108, 120, 144):
        return "Fire"
    if a in (33, 51, 60, 65, 98, 103, 131, 154, 164):
        return "Air"
    if a in (40, 80, 160):
        return "Water"
    if a in (30, 45, 90, 135, 150, 180):
        return "Earth"
    return ""


def _t22_geomantic_counts(hc_cell: str, md_cell: str) -> List[int]:
    m_hc = re.search(r"(\d+)", str(hc_cell or ""))
    m_md = re.search(r"(\d+)", str(md_cell or ""))
    ih = int(m_hc.group(1)) if m_hc else 0
    im = int(m_md.group(1)) if m_md else 0
    digits = (ih // 10, ih % 10, im // 10, im % 10)
    out = [0, 0, 0, 0]
    for d in digits:
        bits = _GEO_BITS_4.get(min(15, max(0, d)), (0, 0, 0, 0))
        for k in range(4):
            out[k] += bits[k]
    return out


def _ele_date_sum(dt_obj: dt.date, wd_upper: str) -> List[int]:
    m, d, y = dt_obj.month, dt_obj.day, dt_obj.year
    x2 = sum(int(c) for c in f"{m}{d}{y}")
    b1, b2 = _GEO_BITS_4[min(15, x2 // 10)], _GEO_BITS_4[min(15, x2 % 10)]
    ele_dig = [b1[j] + b2[j] for j in range(4)]

    ap = ((m - 1) % 22) + 1
    aq = ((d - 1) % 22) + 1
    ar = ((y - 1) % 22) + 1
    hc = abs(_ARC_HC[ap] + _ARC_HC[aq] + _ARC_HC[ar])
    md = abs(_ARC_MD[ap] + _ARC_MD[aq] + _ARC_MD[ar])
    b_dt = [_GEO_BITS_4[min(15, x)] for x in (hc // 10, hc % 10, md // 10, md % 10)]
    ele_dt = [sum(b[j] for b in b_dt) for j in range(4)]

    dw_code = _DAY_CODE_MAP.get(wd_upper.strip().upper(), "0101")
    ele_dw = [int(ch) for ch in dw_code]
    return [ele_dig[j] + ele_dt[j] + ele_dw[j] for j in range(4)]


def _get_element_pole(elem: str) -> str:
    return "YANG" if elem in YANG_ELEMENTS else "YIN"


def _get_planet_pole(planet_name: str) -> int:
    return 1 if planet_name in YANG_PLANETS_5 else -1


def _get_element_interaction(planet_elem: str, aspect_elem: str) -> str:
    if not planet_elem or not aspect_elem:
        return "NEUTRAL"
    if planet_elem == aspect_elem:
        return "SAME"
    pair = {planet_elem, aspect_elem}
    if pair in ({"Fire", "Air"}, {"Earth", "Water"}):
        return "FRIEND"
    if pair in ({"Fire", "Water"}, {"Air", "Earth"}):
        return "OPPOSITE"
    return "NEUTRAL"


def _interaction_multiplier(inter: str) -> float:
    if inter == "SAME":
        return 1.50
    if inter == "FRIEND":
        return 1.20
    if inter == "OPPOSITE":
        return 0.65
    return 0.85


def _interaction_signed_factor(inter: str) -> float:
    if inter == "SAME":
        return 1.50
    if inter == "FRIEND":
        return 1.00
    if inter == "OPPOSITE":
        return -1.25
    return 0.25


def _jd_to_iso_utc(jd_val: float) -> str:
    y, m, d, ut = swe.revjul(jd_val)
    total_sec = int(round(ut * 3600.0))
    if total_sec >= 86400:
        total_sec = 86399
    hh = total_sec // 3600
    mm = (total_sec % 3600) // 60
    ss = total_sec % 60
    return f"{y:04d}-{m:02d}-{d:02d}T{hh:02d}:{mm:02d}:{ss:02d}Z"


def compute_local_sunrise_sunset(
    year: int,
    month: int,
    day: int,
    lat: float,
    lon: float,
) -> Tuple[str, str, float]:
    """Exact port of `step0_planetary_hours.sun_rise_set` at host stadium `(lat, lon)`."""
    jd0 = swe.julday(year, month, day, 0.0)
    geopos = (lon, lat, 0.0)
    sr_res = swe.rise_trans(jd0, swe.SUN, swe.CALC_RISE, geopos)
    ss_res = swe.rise_trans(jd0, swe.SUN, swe.CALC_SET, geopos)
    sr_jd = sr_res[1][0]
    ss_jd = ss_res[1][0]
    if ss_jd < sr_jd:
        ss_res2 = swe.rise_trans(sr_jd, swe.SUN, swe.CALC_SET, geopos)
        ss_jd = ss_res2[1][0]
    day_hour_len_min = ((ss_jd - sr_jd) * 24.0 * 60.0) / 12.0
    return _jd_to_iso_utc(sr_jd), _jd_to_iso_utc(ss_jd), round(day_hour_len_min, 4)


def compute_local_planetary_hour_rulers(
    local_date: dt.date,
    day_upper: str,
    local_hms: Tuple[int, int, int],
    tz_iana: str,
    lat: float,
    lon: float,
) -> Tuple[str, str, int]:
    """Exact port of `resonance.engine.compute_day_and_hour_rulers` at host stadium local tip-off time."""
    day_ruler = WEEKDAY_RULERS.get(day_upper) or WEEKDAY_RULERS[local_date.strftime("%A").upper()]
    tz_obj = pytz.timezone(tz_iana)
    hh, mm, ss = local_hms

    try:
        sr_iso, ss_iso, _ = compute_local_sunrise_sunset(
            local_date.year, local_date.month, local_date.day, lat, lon
        )
        sr_dt = dt.datetime.fromisoformat(sr_iso[:-1] + "+00:00").astimezone(tz_obj)
        ss_dt = dt.datetime.fromisoformat(ss_iso[:-1] + "+00:00").astimezone(tz_obj)
    except Exception:
        ch_idx = (CHALDEAN_ORDER.index(day_ruler) + 10) % 7
        return day_ruler, CHALDEAN_ORDER[ch_idx], 10

    if ss_dt <= sr_dt:
        ss_dt = ss_dt + dt.timedelta(days=1)

    day_seconds = (ss_dt - sr_dt).total_seconds()
    if day_seconds <= 60.0 or day_seconds >= 86340.0:
        ch_idx = (CHALDEAN_ORDER.index(day_ruler) + 10) % 7
        return day_ruler, CHALDEAN_ORDER[ch_idx], 10

    t_local = tz_obj.localize(dt.datetime(local_date.year, local_date.month, local_date.day, hh, mm, ss))
    while (sr_dt - t_local).total_seconds() > 86400.0 - day_seconds:
        sr_dt -= dt.timedelta(days=1)
        ss_dt -= dt.timedelta(days=1)
    while (t_local - ss_dt).total_seconds() >= 86400.0 - day_seconds:
        sr_dt += dt.timedelta(days=1)
        ss_dt += dt.timedelta(days=1)

    if sr_dt <= t_local < ss_dt:
        day_hour_seconds = day_seconds / 12.0
        hour_index = min(11, max(0, int((t_local - sr_dt).total_seconds() // day_hour_seconds)))
    else:
        night_seconds = max(1.0, 86400.0 - day_seconds)
        night_hour_seconds = night_seconds / 12.0
        if t_local >= ss_dt:
            elapsed_night = (t_local - ss_dt).total_seconds()
        else:
            elapsed_night = max(0.0, night_seconds - (sr_dt - t_local).total_seconds())
        hour_index = 12 + min(11, max(0, int(elapsed_night // night_hour_seconds)))

    ch_idx = (CHALDEAN_ORDER.index(day_ruler) + hour_index) % 7
    return day_ruler, CHALDEAN_ORDER[ch_idx], hour_index


def compute_retro_and_velocity_at_jd(jd_ut: float) -> Tuple[int, float, str]:
    """Exact port of `compute_daily_retro_and_velocity` evaluated at the game's tip-off `jd_ut`."""
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED
    retro_count = 0
    inner_retro = 0
    for idx_p, ipl in enumerate(_SWE_RETRO_PLANETS):
        xx, _ = swe.calc_ut(jd_ut, ipl, flags)
        if float(xx[3]) < 0.0:
            retro_count += 1
            if idx_p < 3:
                inner_retro += 1

    ratios: List[float] = []
    for ipl, mean_spd in _FAST_MEAN_SPEEDS:
        xx, _ = swe.calc_ut(jd_ut, ipl, flags)
        ratios.append(abs(float(xx[3])) / mean_spd)
    speed_ratio = round(sum(ratios) / len(ratios), 3)

    if retro_count >= 4 or (retro_count >= 3 and inner_retro >= 1):
        vel_regime = "RETRO_HEAVY"
    elif retro_count <= 1 and speed_ratio >= 0.98:
        vel_regime = "FAST_DIRECT"
    else:
        vel_regime = "NORMAL"
    return retro_count, speed_ratio, vel_regime


def compute_asc_mc_degrees(jd_ut: float, lat: float, lon: float) -> Tuple[float, float]:
    """Compute host stadium Ascendant (`ASC`) and Midheaven (`MC`) degrees (`0..360`) via `pyswisseph`."""
    _cusps, ascmc = swe.houses(jd_ut, float(lat), float(lon), b"P")
    asc_deg = round(float(ascmc[0]) % 360.0, 2)
    mc_deg = round(float(ascmc[1]) % 360.0, 2)
    return asc_deg, mc_deg


@dataclass
class NBAScheduledGameInput:
    game_id: str
    home_tricode: str
    away_tricode: str
    start_time_utc: dt.datetime
    game_date_et: dt.date
    game_status: int = 1  # 1 = Scheduled, 2 = In Progress, 3 = Final
    game_status_text: str = "Scheduled"
    home_score: Optional[int] = None
    away_score: Optional[int] = None
    is_neutral: bool = False
    arena_name: Optional[str] = None
    arena_city: Optional[str] = None
    arena_state: Optional[str] = None
    venue_override: Optional[Mapping[str, Any]] = None


def _fmt_num_cell(v: float | int) -> str:
    if isinstance(v, int):
        return str(v)
    if float(v).is_integer():
        return str(int(v))
    return str(v)


def build_94col_dataset_for_games(
    games: Sequence[NBAScheduledGameInput],
    *,
    mode: GematriaMode | str = "FULL_NAME",
    conjunction_deg: int = 0,
) -> Tuple[List[List[str]], List[Dict[str, Any]]]:
    """
    Build the complete 94-column (`A..CP`) string table `[header_row, *data_rows]` plus rich per-game
    metadata list for all `games` in either `FULL_NAME` or `TRICODE` gematria mode.

    Enforces strict zero-leakage `< Game_Date_ET` ordering on `Astro_Power_Pct` so games on the same
    slate date never leak into one another.
    """
    _init_swisseph()
    canon_mode = normalize_gematria_mode(mode)
    cdeg = 360 if int(conjunction_deg) == 360 else 0
    flags = swe.FLG_SWIEPH | swe.FLG_SPEED

    ordered_games = sorted(
        games,
        key=lambda g: (g.game_date_et.isoformat(), g.start_time_utc.isoformat(), g.game_id),
    )

    header_94 = [c.name for c in COLUMNS_94]
    rows_out: List[List[str]] = [header_94]
    meta_out: List[Dict[str, Any]] = []

    el_to_idx = {"Fire": 0, "Earth": 1, "Air": 2, "Water": 3}
    inter_to_id = {"SAME": 0, "FRIEND": 1, "NEUTRAL": 2, "OPPOSITE": 3}
    p_el_indices = [el_to_idx[BALANCED_5X5_PLANET_ELEMENTS[p]] for p in TEN_PLANETS]
    p_poles = [_get_planet_pole(p) for p in TEN_PLANETS]

    prior_powers_sorted: List[float] = []
    pending_same_day_powers: List[float] = []
    prev_et_date: Optional[dt.date] = None

    for seq_idx, g in enumerate(ordered_games, start=1):
        if prev_et_date is not None and g.game_date_et > prev_et_date:
            for pw in pending_same_day_powers:
                bisect.insort(prior_powers_sorted, pw)
            pending_same_day_powers.clear()
        prev_et_date = g.game_date_et

        home_spec = resolve_nba_team(g.home_tricode)
        away_spec = resolve_nba_team(g.away_tricode)
        venue: ResolvedGameVenue = resolve_game_venue(
            home_spec.tricode,
            is_neutral=g.is_neutral,
            arena_name=g.arena_name,
            arena_city=g.arena_city,
            arena_state=g.arena_state,
            override=g.venue_override,
        )

        start_utc = (
            g.start_time_utc.replace(tzinfo=dt.timezone.utc)
            if g.start_time_utc.tzinfo is None
            else g.start_time_utc.astimezone(dt.timezone.utc)
        )
        local_tz = ZoneInfo(venue.tz)
        local_dt = start_utc.astimezone(local_tz)
        et_dt = start_utc.astimezone(NY_TZ)

        local_date = local_dt.date()
        local_weekday_title = local_date.strftime("%A")
        local_day_upper = local_weekday_title.upper()
        local_weekday_3 = WEEKDAY_FULL_TO_3[local_day_upper]

        ut_hours = start_utc.hour + start_utc.minute / 60.0 + start_utc.second / 3600.0
        jd_ut = swe.julday(start_utc.year, start_utc.month, start_utc.day, ut_hours)
        asc_deg, mc_deg = compute_asc_mc_degrees(jd_ut, venue.lat, venue.lon)

        home_label = home_spec.full_name if canon_mode == "FULL_NAME" else home_spec.tricode
        away_label = away_spec.full_name if canon_mode == "FULL_NAME" else away_spec.tricode
        gem_deg = compute_game_degrees(home_label, away_label, mode=canon_mode)
        deg1, deg2, deg3 = gem_deg.deg1, gem_deg.deg2, gem_deg.deg3

        # ---- Step 1: F / F2 / F3 & EL1 / EL2 ----
        day_num = WEEKDAY_NUM[local_weekday_title]
        d_sum = sum(int(c) for c in f"{local_date.year:04d}{local_date.month:02d}{local_date.day:02d}")
        f_helper = day_num + d_sum
        p1 = deg1 + f_helper
        p2 = deg2 + f_helper
        p3 = deg3 + f_helper
        labels_mod360 = (float(p1 % 360), float(p2 % 360), float(p3 % 360))
        el1, el2 = _calc_el1_el2((p1, p2, p3))

        # ---- Step 2: 10 Canonical Planets longitudes & 24-aspect matching at tip-off jd_ut ----
        planet_syms: List[Tuple[str, str, str]] = []
        sum_g = 0
        sum_h = 0
        sum_i = 0

        for pname, pid in TEN_PLANETS_SWE:
            calc_res, _ = swe.calc_ut(jd_ut, pid, flags)
            p_lon = float(calc_res[0]) % 360.0
            sb = _best_aspect(labels_mod360[0], p_lon, pname)
            sc = _best_aspect(labels_mod360[1], p_lon, pname)
            sd = _best_aspect(labels_mod360[2], p_lon, pname)
            planet_syms.append((sb, sc, sd))

            db = _zod_aspect_deg(sb, conjunction_deg=cdeg)
            dc = _zod_aspect_deg(sc, conjunction_deg=cdeg)
            dd = _zod_aspect_deg(sd, conjunction_deg=cdeg)
            if db is not None:
                sum_g += db
            if dc is not None:
                sum_h += dc
            if dd is not None:
                sum_i += dd

        # ---- Step 3 & Step 4: ELE-P, ELE-FINAL, ELE-PRIM & 4-digit leading-zero GEO-FIG ----
        mod_g = _mod_arcanum_step3(sum_g)
        mod_h = _mod_arcanum_step3(sum_h)
        mod_i = _mod_arcanum_step3(sum_i)
        zod_r = ARCANUM_TO_CARD.get(mod_g, "")
        zod_s = ARCANUM_TO_CARD.get(mod_h, "")
        zod_t = ARCANUM_TO_CARD.get(mod_i, "")

        elem_u = _elem_main(zod_r, mod_g)
        elem_v = _elem_main(zod_s, mod_h)
        elem_w = _elem_main(zod_t, mod_i)
        elem_x = _elem_sub(zod_r, mod_g)
        elem_y = _elem_sub(zod_s, mod_h)
        elem_z = _elem_sub(zod_t, mod_i)

        hc_aa = _net_pair_step3((elem_u, elem_v, elem_w), "HOT", "COLD")
        md_ab = _net_pair_step3((elem_x, elem_y, elem_z), "MOIST", "DRY")
        t22_final_hc = _net_pair_step3((hc_aa, md_ab, el1, el2), "HOT", "COLD")
        t22_final_md = _net_pair_step3((hc_aa, md_ab, el1, el2), "MOIST", "DRY")

        ele_p = _t22_geomantic_counts(t22_final_hc, t22_final_md)
        eds = _ele_date_sum(local_date, local_day_upper)
        ele_final = [ele_p[k] + eds[k] for k in range(4)]
        ele_prim = [ele_p[k] + ele_final[k] for k in range(4)]
        geo_fig = "".join(str(cnt % 2) for cnt in ele_prim).zfill(4)

        # ---- Step R0: Chaldean Day & Local Tip-Off Planetary Hour Rulers ----
        day_ruler, hour_ruler, hour_idx = compute_local_planetary_hour_rulers(
            local_date=local_date,
            day_upper=local_day_upper,
            local_hms=(local_dt.hour, local_dt.minute, local_dt.second),
            tz_iana=venue.tz,
            lat=venue.lat,
            lon=venue.lon,
        )
        r_elem = BALANCED_5X5_PLANET_ELEMENTS[hour_ruler]
        r_pol = _get_element_pole(r_elem)
        day_r_pol = _get_element_pole(BALANCED_5X5_PLANET_ELEMENTS[day_ruler])
        r_sync = "SAME_POLE" if r_pol == day_r_pol else "CROSS_POLE"

        # ---- Steps R1, R2, R3: 30-Cell (10 Planets × 3 Channels B/C/D) Resonance Matrix ----
        el_scores = [0.0, 0.0, 0.0, 0.0]
        el_counts = [0, 0, 0, 0]
        ch_scores = [0.0, 0.0, 0.0]
        ch_yang_cnt = [0, 0, 0]
        ch_yin_cnt = [0, 0, 0]

        inter_cnt = [0, 0, 0, 0]
        inter_wt = [0, 0, 0, 0]
        hard_cnt = 0
        soft_cnt = 0

        fast_el_scores = [0.0, 0.0, 0.0, 0.0]
        fast_yang = 0.0
        fast_yin = 0.0
        outer_yang = 0.0
        outer_yin = 0.0
        fast_planet_pol = ["0", "0", "0", "0", "0"]
        active_fast_cells = 0

        for p_idx, p_name in enumerate(TEN_PLANETS):
            p_el = BALANCED_5X5_PLANET_ELEMENTS[p_name]
            p_e_idx = p_el_indices[p_idx]
            p_pole = p_poles[p_idx]
            p_active = 0
            p_signed_sum = 0.0

            for col_i in range(3):
                raw_sym = planet_syms[p_idx][col_i]
                if not raw_sym:
                    continue
                raw_deg = _zod_aspect_deg(raw_sym, conjunction_deg=cdeg)
                if raw_deg is None:
                    continue
                lookup_ang = _nearest_angle(float(raw_deg))
                a_el = _aspect_element(raw_deg)
                if a_el not in el_to_idx:
                    continue

                a_idx = el_to_idx[a_el]
                w = int(ASPECT_ANGLE_WEIGHTS.get(lookup_ang, ASPECT_ANGLE_WEIGHTS.get(raw_deg, 2)))
                is_conj = "\u2609" in raw_sym or "\u260c" in raw_sym or lookup_ang in (0, 360)
                if is_conj:
                    nat = "CONJ"
                elif lookup_ang in HARD_ASPECT_ANGLES:
                    nat = "HARD"
                elif lookup_ang in SOFT_ASPECT_ANGLES:
                    nat = "SOFT"
                else:
                    nat = "MINOR"

                inter = _get_element_interaction(p_el, a_el)
                i_id = inter_to_id[inter]
                mult = _interaction_multiplier(inter)
                p_sc = 0.60 * w * mult
                a_sc = 0.40 * w * mult
                signed_c = w * p_pole * _interaction_signed_factor(inter)
                is_hard = (inter not in ("SAME", "FRIEND")) if nat in ("CONJ", "MINOR") else (nat == "HARD")

                # R1 accumulations
                el_scores[p_e_idx] += p_sc
                el_scores[a_idx] += a_sc
                el_counts[p_e_idx] += 1
                el_counts[a_idx] += 1
                ch_scores[col_i] += signed_c
                if signed_c >= 0:
                    ch_yang_cnt[col_i] += 1
                else:
                    ch_yin_cnt[col_i] += 1

                # R2 accumulations
                inter_cnt[i_id] += 1
                inter_wt[i_id] += w
                if is_hard:
                    hard_cnt += 1
                else:
                    soft_cnt += 1

                # R3 accumulations
                p_active += 1
                p_signed_sum += signed_c
                if p_idx < 5:
                    active_fast_cells += 1
                    fast_el_scores[p_e_idx] += p_sc
                    fast_el_scores[a_idx] += a_sc
                    if p_e_idx in (0, 2):
                        fast_yang += p_sc
                    else:
                        fast_yin += p_sc
                    if a_idx in (0, 2):
                        fast_yang += a_sc
                    else:
                        fast_yin += a_sc
                else:
                    if p_e_idx in (0, 2):
                        outer_yang += p_sc
                    else:
                        outer_yin += p_sc
                    if a_idx in (0, 2):
                        outer_yang += a_sc
                    else:
                        outer_yin += a_sc

            if p_idx < 5:
                fast_planet_pol[p_idx] = "0" if p_active == 0 else ("+" if p_signed_sum >= 0 else "-")

        fire_sc = round(el_scores[0], 2)
        earth_sc = round(el_scores[1], 2)
        air_sc = round(el_scores[2], 2)
        water_sc = round(el_scores[3], 2)

        ranked_elems = sorted(range(4), key=lambda k: (el_scores[k], el_counts[k], -k), reverse=True)
        dom_el_1 = ELEMENTS_4[ranked_elems[0]]
        dom_el_2 = ELEMENTS_4[ranked_elems[1]]
        elem_pair = f"{dom_el_1}+{dom_el_2}"

        yang_sc = round(fire_sc + air_sc, 2)
        yin_sc = round(earth_sc + water_sc, 2)
        net_pol = round(yang_sc - yin_sc, 2)
        tot_pol = yang_sc + yin_sc
        yang_share = (yang_sc / tot_pol) if tot_pol > 1e-6 else 0.50
        if yang_share >= 0.55:
            pol_lock = "YANG_LOCK"
        elif yang_share <= 0.45:
            pol_lock = "YIN_LOCK"
        else:
            pol_lock = "BALANCED"

        ch_b_sc = round(ch_scores[0], 2)
        ch_c_sc = round(ch_scores[1], 2)
        ch_d_sc = round(ch_scores[2], 2)
        ch_b_sign = "+" if (ch_b_sc > 0 or (ch_b_sc == 0 and ch_yang_cnt[0] >= ch_yin_cnt[0])) else "-"
        ch_c_sign = "+" if (ch_c_sc > 0 or (ch_c_sc == 0 and ch_yang_cnt[1] >= ch_yin_cnt[1])) else "-"
        ch_d_sign = "+" if (ch_d_sc > 0 or (ch_d_sc == 0 and ch_yang_cnt[2] >= ch_yin_cnt[2])) else "-"
        bcd_phase = f"{ch_b_sign}{ch_c_sign}{ch_d_sign}"

        spread_cb = round(ch_c_sc - ch_b_sc, 2)
        if spread_cb > 4.0:
            spread_reg = "ASSET_DOMINANT"
        elif spread_cb < -4.0:
            spread_reg = "USD_DOMINANT"
        else:
            spread_reg = "NEUTRAL_SPREAD"

        same_w, friend_w, neutral_w, opp_w = inter_wt
        tot_inter_w = max(1, same_w + friend_w + neutral_w + opp_w)
        same_pct = round((same_w * 100.0) / tot_inter_w, 2)
        friend_pct = round((friend_w * 100.0) / tot_inter_w, 2)
        opp_pct = round((opp_w * 100.0) / tot_inter_w, 2)
        harm_denom = max(1, same_w + friend_w + opp_w)
        harmony_ratio = round((same_w + friend_w) / float(harm_denom), 4)

        if harmony_ratio >= 0.62 and opp_pct <= 25.0:
            inter_regime = "HARMONIC"
        elif opp_pct >= 34.0 or harmony_ratio <= 0.42:
            inter_regime = "CLASH"
        else:
            inter_regime = "MIXED"

        tot_hs = max(1, hard_cnt + soft_cnt)
        hard_pct = round((hard_cnt * 100.0) / tot_hs, 2)
        if hard_pct >= 58.0:
            hs_regime = "HARD_DOMINANT"
        elif hard_pct <= 42.0:
            hs_regime = "SOFT_DOMINANT"
        else:
            hs_regime = "BALANCED"

        f5_yang = round(fast_yang, 2)
        f5_yin = round(fast_yin, 2)
        f5_net = round(f5_yang - f5_yin, 2)
        f5_pol = "YANG" if f5_net > 2.5 else ("YIN" if f5_net < -2.5 else "BALANCED")
        f5_dom_idx = max(range(4), key=lambda k: (fast_el_scores[k], -k))
        f5_dom_el = ELEMENTS_4[f5_dom_idx]

        o5_net = round(outer_yang - outer_yin, 2)
        o5_pol = "YANG" if o5_net > 2.5 else ("YIN" if o5_net < -2.5 else "BALANCED")
        fo_sync = (
            "ALIGNED"
            if (f5_net * o5_net > 0) or (f5_pol == o5_pol and f5_pol != "BALANCED")
            else "DIVERGENT"
        )

        retro_cnt, _spd_ratio, vel_reg = compute_retro_and_velocity_at_jd(jd_ut)
        astro_power_raw = round(
            same_w * 1.35 + friend_w * 1.10 + opp_w * 1.25 + neutral_w * 0.75 + 2.0 * active_fast_cells,
            2,
        )
        if prior_powers_sorted:
            pos_lt = bisect.bisect_left(prior_powers_sorted, astro_power_raw)
            pos_le = bisect.bisect_right(prior_powers_sorted, astro_power_raw)
            astro_power_pct = round(((pos_lt + pos_le) * 50.0) / len(prior_powers_sorted), 2)
        else:
            astro_power_pct = 50.0
        pending_same_day_powers.append(astro_power_raw)

        if astro_power_pct >= 85.0:
            power_tier = "EXTREME"
        elif astro_power_pct >= 60.0:
            power_tier = "HIGH"
        elif astro_power_pct >= 25.0:
            power_tier = "MEDIUM"
        else:
            power_tier = "LOW"

        # ---- Outcome Cells (Strictly `gameStatus == 3` Final with OT; all others `PENDING`) ----
        is_final = (
            int(g.game_status) == 3
            and g.home_score is not None
            and g.away_score is not None
            and validate_nba_score(g.home_score) is not None
            and validate_nba_score(g.away_score) is not None
            and int(g.home_score) != int(g.away_score)
        )
        if is_final:
            h_sc = int(g.home_score or 0)
            a_sc = int(g.away_score or 0)
            diff_sc = h_sc - a_sc
            tot_sc = h_sc + a_sc
            act_dir = "UP" if h_sc > a_sc else "DOWN"
            daily_pric_cell = str(diff_sc)
            open_cell = str(a_sc)
            close_cell = str(h_sc)
            chg_cell = str(diff_sc)
            ret_cell = str(tot_sc)
        else:
            act_dir = "PENDING"
            daily_pric_cell = ""
            open_cell = "PENDING"
            close_cell = "PENDING"
            chg_cell = "PENDING"
            ret_cell = "PENDING"

        et_iso = g.game_date_et.isoformat()
        et_mdy = f"{g.game_date_et.month}/{g.game_date_et.day}/{g.game_date_et.year}"

        row_94: List[str] = [
            # Group 1: A..S (1..19)
            local_day_upper,
            et_mdy,
            daily_pric_cell,
            "",
            *(f"{int(ele_p[k])} {ELEMENTS_UPPER_4[k]}" for k in range(4)),
            "",
            *(f"{int(ele_final[k])} {ELEMENTS_UPPER_4[k]}" for k in range(4)),
            "",
            *(f"{int(ele_prim[k])} {ELEMENTS_UPPER_4[k]}" for k in range(4)),
            geo_fig,
            # Group 2: T..AB (20..28)
            str(seq_idx),
            et_iso,
            local_weekday_3,
            "N/A",
            day_ruler,
            hour_ruler,
            r_elem,
            r_pol,
            r_sync,
            # Group 3: AC..AQ (29..43)
            _fmt_num_cell(fire_sc),
            _fmt_num_cell(earth_sc),
            _fmt_num_cell(air_sc),
            _fmt_num_cell(water_sc),
            str(el_counts[0]),
            str(el_counts[1]),
            str(el_counts[2]),
            str(el_counts[3]),
            dom_el_1,
            dom_el_2,
            elem_pair,
            _fmt_num_cell(yang_sc),
            _fmt_num_cell(yin_sc),
            _fmt_num_cell(net_pol),
            pol_lock,
            # Group 4: AR..AZ (44..52)
            _fmt_num_cell(ch_b_sc),
            ch_b_sign,
            _fmt_num_cell(ch_c_sc),
            ch_c_sign,
            _fmt_num_cell(ch_d_sc),
            ch_d_sign,
            bcd_phase,
            _fmt_num_cell(spread_cb),
            spread_reg,
            # Group 5: BA..BQ (53..69)
            str(inter_cnt[0]),
            str(inter_cnt[1]),
            str(inter_cnt[2]),
            str(inter_cnt[3]),
            str(same_w),
            str(friend_w),
            str(neutral_w),
            str(opp_w),
            _fmt_num_cell(same_pct),
            _fmt_num_cell(friend_pct),
            _fmt_num_cell(opp_pct),
            _fmt_num_cell(harmony_ratio),
            inter_regime,
            str(hard_cnt),
            str(soft_cnt),
            _fmt_num_cell(hard_pct),
            hs_regime,
            # Group 6: BR..CI (70..87)
            _fmt_num_cell(f5_yang),
            _fmt_num_cell(f5_yin),
            _fmt_num_cell(f5_net),
            f5_pol,
            f5_dom_el,
            _fmt_num_cell(o5_net),
            o5_pol,
            fo_sync,
            fast_planet_pol[0],
            fast_planet_pol[1],
            fast_planet_pol[2],
            fast_planet_pol[3],
            fast_planet_pol[4],
            str(retro_cnt),
            vel_reg,
            _fmt_num_cell(astro_power_raw),
            _fmt_num_cell(astro_power_pct),
            power_tier,
            # Group 7: CJ..CP (88..94)
            "N/A",
            open_cell,
            close_cell,
            chg_cell,
            ret_cell,
            act_dir,
            "N/A",
        ]
        assert len(row_94) == 94, f"Expected 94 columns, built {len(row_94)}"
        rows_out.append(row_94)

        meta_out.append(
            {
                "game_id": str(g.game_id),
                "norm_date": et_iso,
                "away_tricode": away_spec.tricode,
                "home_tricode": home_spec.tricode,
                "away_full_name": away_spec.full_name,
                "home_full_name": home_spec.full_name,
                "matchup": f"{away_spec.tricode} @ {home_spec.tricode}",
                "arena_name": venue.arena_name,
                "arena_city": venue.arena_city,
                "arena_state": venue.arena_state,
                "arena_tz": venue.tz,
                "arena_lat": venue.lat,
                "arena_lon": venue.lon,
                "is_neutral": venue.is_neutral,
                "start_time_utc": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "start_time_local": local_dt.strftime("%Y-%m-%d %H:%M ") + (local_dt.tzname() or venue.tz),
                "start_time_et": et_dt.strftime("%H:%M ET"),
                "gematria_mode": canon_mode,
                "home_gem": gem_deg.home_gem,
                "away_gem": gem_deg.away_gem,
                "combined_gem": gem_deg.combined_gem,
                "deg1": deg1,
                "deg2": deg2,
                "deg3": deg3,
                "asc_deg": asc_deg,
                "mc_deg": mc_deg,
                "planetary_hour_index": hour_idx,
                "game_status": int(g.game_status),
                "game_status_text": str(g.game_status_text or ("Final" if is_final else "Scheduled")),
            }
        )

    return rows_out, meta_out


def parse_nba_cdn_schedule_games(
    schedule_payload: Mapping[str, Any],
    scoreboard_payload: Optional[Mapping[str, Any]] = None,
    *,
    include_preseason: bool = False,
    venue_overrides: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Tuple[str, List[NBAScheduledGameInput]]:
    """
    Parse official `scheduleLeagueV2_1.json` (overlaid with live `todaysScoreboard_00.json` Final scores)
    into clean `NBAScheduledGameInput` items for all official 30-team NBA games (`002*`, `004*`, `005*`, `006*`).
    """
    ls = schedule_payload.get("leagueSchedule") or {}
    season_year = str(ls.get("seasonYear") or "NBA-Season").strip()

    live_by_id: Dict[str, Mapping[str, Any]] = {}
    if scoreboard_payload:
        sb = scoreboard_payload.get("scoreboard") or {}
        for sg in sb.get("games") or []:
            gid_s = str(sg.get("gameId") or "").strip()
            if gid_s:
                live_by_id[gid_s] = sg

    seen_ids: set[str] = set()
    games_out: List[NBAScheduledGameInput] = []

    for gd in ls.get("gameDates") or []:
        for raw_g in gd.get("games") or []:
            gid = str(raw_g.get("gameId") or "").strip()
            if not gid or gid in seen_ids:
                continue
            prefix = gid[:3]
            if prefix == "003":  # Skip All-Star exhibition games
                continue
            if prefix == "001" and not include_preseason:
                continue

            ht = raw_g.get("homeTeam") or {}
            at = raw_g.get("awayTeam") or {}
            h_tri = str(ht.get("teamTricode") or "").strip().upper()
            a_tri = str(at.get("teamTricode") or "").strip().upper()
            if h_tri not in NBA_TEAMS_BY_TRICODE or a_tri not in NBA_TEAMS_BY_TRICODE:
                continue

            if str(raw_g.get("postponedStatus") or "N").strip().upper() == "Y" and int(raw_g.get("gameStatus") or 1) != 3:
                continue

            utc_raw = str(raw_g.get("gameDateTimeUTC") or "").strip()
            if not utc_raw:
                continue
            iso_utc = utc_raw[:-1] + "+00:00" if utc_raw.endswith(("Z", "z")) else utc_raw
            try:
                start_utc = dt.datetime.fromisoformat(iso_utc).astimezone(dt.timezone.utc)
            except ValueError:
                continue

            est_raw = str(raw_g.get("gameDateEst") or "").strip()
            et_date: Optional[dt.date] = None
            if len(est_raw) >= 10:
                try:
                    et_date = dt.date.fromisoformat(est_raw[:10])
                except ValueError:
                    et_date = None
            if et_date is None:
                et_date = start_utc.astimezone(NY_TZ).date()

            status_num = int(raw_g.get("gameStatus") or 1)
            status_txt = str(raw_g.get("gameStatusText") or "").strip()
            h_score = ht.get("score")
            a_score = at.get("score")

            # Overlay fresher status / Final OT scores from todaysScoreboard_00.json if available
            live_g = live_by_id.get(gid)
            if live_g:
                l_status = int(live_g.get("gameStatus") or status_num)
                if l_status >= status_num:
                    status_num = l_status
                    status_txt = str(live_g.get("gameStatusText") or status_txt).strip()
                    l_ht = live_g.get("homeTeam") or {}
                    l_at = live_g.get("awayTeam") or {}
                    if l_ht.get("score") is not None:
                        h_score = l_ht.get("score")
                    if l_at.get("score") is not None:
                        a_score = l_at.get("score")

            h_sc_int = int(h_score) if (status_num == 3 and h_score is not None) else None
            a_sc_int = int(a_score) if (status_num == 3 and a_score is not None) else None

            seen_ids.add(gid)
            games_out.append(
                NBAScheduledGameInput(
                    game_id=gid,
                    home_tricode=h_tri,
                    away_tricode=a_tri,
                    start_time_utc=start_utc,
                    game_date_et=et_date,
                    game_status=status_num,
                    game_status_text=status_txt,
                    home_score=h_sc_int,
                    away_score=a_sc_int,
                    is_neutral=bool(raw_g.get("isNeutral", False)),
                    arena_name=str(raw_g.get("arenaName") or "").strip() or None,
                    arena_city=str(raw_g.get("arenaCity") or "").strip() or None,
                    arena_state=str(raw_g.get("arenaState") or "").strip() or None,
                    venue_override=(venue_overrides or {}).get(gid),
                )
            )

    return season_year, games_out


def sync_nba_season_both_modes(
    storage: Any,
    engine: Any = None,
    smart_engine: Any = None,
    *,
    schedule_fetcher: Optional[Callable[[], Dict[str, Any]]] = None,
    scoreboard_fetcher: Optional[Callable[[], Dict[str, Any]]] = None,
    include_preseason: bool = False,
    venue_overrides: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Fetch official NBA season schedule & live scoreboard from `cdn.nba.com` and build/write BOTH
    94-column Parquet datasets (`nba_fullname.parquet` & `nba_tricode.parquet`) atomically on `/app/data`.
    """
    from .ingestion import rows_to_parquet

    sched_payload = (
        schedule_fetcher()
        if schedule_fetcher is not None
        else fetch_nba_cdn_json(NBA_SCHEDULE_URL, timeout=40.0)
    )
    try:
        sb_payload = (
            scoreboard_fetcher()
            if scoreboard_fetcher is not None
            else fetch_nba_cdn_json(NBA_SCOREBOARD_URL, timeout=20.0)
        )
    except Exception:
        sb_payload = None

    season_year, games = parse_nba_cdn_schedule_games(
        sched_payload,
        sb_payload,
        include_preseason=include_preseason,
        venue_overrides=venue_overrides,
    )
    if not games:
        raise RuntimeError("هیچ بازی معتبری در فید برنامه فصل NBA یافت نشد.")

    mode_summaries: Dict[str, Any] = {}
    for g_mode in ("FULL_NAME", "TRICODE"):
        pid = mode_to_profile_id(g_mode)
        rows_94, game_meta = build_94col_dataset_for_games(games, mode=g_mode)
        pq_path = storage.parquet_path(pid)
        summary = rows_to_parquet(
            rows_94,
            pq_path,
            source_label=f"nba_cdn:{season_year}:{g_mode}",
            game_meta_list=game_meta,
        )
        storage.update_profile_sync_meta(pid, f"nba_cdn:{season_year}:{g_mode}")
        if engine is not None:
            engine.invalidate(pid)
        if smart_engine is not None:
            smart_engine.invalidate(pid)
        mode_summaries[g_mode] = summary

    fn_sum = mode_summaries["FULL_NAME"]
    return {
        "ok": True,
        "season_year": season_year,
        "total_games": fn_sum["total_rows"],
        "settled_games": fn_sum["settled_rows"],
        "pending_games": fn_sum["pending_rows"],
        "home_wins_up": fn_sum["up_rows"],
        "away_wins_down": fn_sum["down_rows"],
        "min_date": fn_sum["min_date"],
        "max_date": fn_sum["max_date"],
        "modes": mode_summaries,
        "message": (
            f"فصل {season_year} NBA از فید رسمی cdn.nba.com با موفقیت ساخته شد: "
            f"{fn_sum['total_rows']} بازی ({fn_sum['settled_rows']} پایان‌یافته Final + "
            f"{fn_sum['pending_rows']} پیش‌رو PENDING) در هر دو جدول ۹۴ ستونی FULL_NAME و TRICODE."
        ),
    }
