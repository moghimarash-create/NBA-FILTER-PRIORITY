"""
Locked 30-Team Official NBA Reference Table, Host Stadium Coordinates, IANA Timezones & Neutral-Site Overrides.

Verified directly against official NBA CDN feed (`scheduleLeagueV2_1.json` / `todaysScoreboard_00.json`):
- All 30 official 3-letter `tricode` identifiers (`ATL` through `WAS`).
- Locked `full_name` matching NBA.com official team naming standard.
- Current home arena name, geographic coordinates (`lat`, `lon`), and official IANA timezone:
  * `LAC`: Intuit Dome (Inglewood, CA) -> `(33.9451, -118.3431)`, `America/Los_Angeles`
  * `LAL`: Crypto.com Arena (Los Angeles, CA) -> `(34.0430, -118.2673)`, `America/Los_Angeles`
  * `PHX`: Mortgage Matchup Center / Footprint Center (Phoenix, AZ) -> `America/Phoenix` (no DST)
  * `IND`: Gainbridge Fieldhouse (Indianapolis, IN) -> `America/Indiana/Indianapolis`
  * `TOR`: Scotiabank Arena (Toronto, ON) -> `America/Toronto`
- Built-in Neutral-Site Venue Registry (Mexico City `Arena CDMX`, Paris `Accor Arena`, Manchester `Co-op Live`,
  Las Vegas `T-Mobile Arena`, Indianapolis `Hinkle Fieldhouse`, London `The O2`, Abu Dhabi `Etihad Arena`, etc.)
  plus per-game custom `VenueOverride` support.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from .nba_gematria import compute_game_degrees, english_gem, normalize_zodiac_deg


@dataclass(frozen=True)
class NBATeamArenaSpec:
    team_id: int
    tricode: str
    full_name: str
    city: str
    nickname: str
    conference: str
    division: str
    arena_name: str
    arena_city: str
    arena_state: str
    lat: float
    lon: float
    tz: str

    @property
    def fullname_gem(self) -> int:
        return english_gem(self.full_name)

    @property
    def fullname_deg(self) -> int:
        return normalize_zodiac_deg(self.fullname_gem)

    @property
    def tricode_gem(self) -> int:
        return english_gem(self.tricode)

    @property
    def tricode_deg(self) -> int:
        return normalize_zodiac_deg(self.tricode_gem)

    def to_audit_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["fullname_gem"] = self.fullname_gem
        d["fullname_deg"] = self.fullname_deg
        d["full_name_gem"] = self.fullname_gem
        d["full_name_deg"] = self.fullname_deg
        d["tricode_gem"] = self.tricode_gem
        d["tricode_deg"] = self.tricode_deg
        return d


@dataclass(frozen=True)
class ResolvedGameVenue:
    arena_name: str
    arena_city: str
    arena_state: str
    lat: float
    lon: float
    tz: str
    is_neutral: bool
    source: str  # 'home_arena' | 'neutral_registry' | 'custom_override'

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# Locked Official 30 NBA Teams & Current Home Stadium Coordinates
NBA_TEAMS_30_LIST: Tuple[NBATeamArenaSpec, ...] = (
    NBATeamArenaSpec(
        team_id=1610612737,
        tricode="ATL",
        full_name="Atlanta Hawks",
        city="Atlanta",
        nickname="Hawks",
        conference="East",
        division="Southeast",
        arena_name="State Farm Arena",
        arena_city="Atlanta",
        arena_state="GA",
        lat=33.7573,
        lon=-84.3963,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612738,
        tricode="BOS",
        full_name="Boston Celtics",
        city="Boston",
        nickname="Celtics",
        conference="East",
        division="Atlantic",
        arena_name="TD Garden",
        arena_city="Boston",
        arena_state="MA",
        lat=42.3662,
        lon=-71.0621,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612751,
        tricode="BKN",
        full_name="Brooklyn Nets",
        city="Brooklyn",
        nickname="Nets",
        conference="East",
        division="Atlantic",
        arena_name="Barclays Center",
        arena_city="Brooklyn",
        arena_state="NY",
        lat=40.6826,
        lon=-73.9754,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612766,
        tricode="CHA",
        full_name="Charlotte Hornets",
        city="Charlotte",
        nickname="Hornets",
        conference="East",
        division="Southeast",
        arena_name="Spectrum Center",
        arena_city="Charlotte",
        arena_state="NC",
        lat=35.2251,
        lon=-80.8392,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612741,
        tricode="CHI",
        full_name="Chicago Bulls",
        city="Chicago",
        nickname="Bulls",
        conference="East",
        division="Central",
        arena_name="United Center",
        arena_city="Chicago",
        arena_state="IL",
        lat=41.8807,
        lon=-87.6742,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612739,
        tricode="CLE",
        full_name="Cleveland Cavaliers",
        city="Cleveland",
        nickname="Cavaliers",
        conference="East",
        division="Central",
        arena_name="Rocket Arena",
        arena_city="Cleveland",
        arena_state="OH",
        lat=41.4965,
        lon=-81.6882,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612742,
        tricode="DAL",
        full_name="Dallas Mavericks",
        city="Dallas",
        nickname="Mavericks",
        conference="West",
        division="Southwest",
        arena_name="American Airlines Center",
        arena_city="Dallas",
        arena_state="TX",
        lat=32.7905,
        lon=-96.8103,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612743,
        tricode="DEN",
        full_name="Denver Nuggets",
        city="Denver",
        nickname="Nuggets",
        conference="West",
        division="Northwest",
        arena_name="Ball Arena",
        arena_city="Denver",
        arena_state="CO",
        lat=39.7487,
        lon=-105.0077,
        tz="America/Denver",
    ),
    NBATeamArenaSpec(
        team_id=1610612765,
        tricode="DET",
        full_name="Detroit Pistons",
        city="Detroit",
        nickname="Pistons",
        conference="East",
        division="Central",
        arena_name="Little Caesars Arena",
        arena_city="Detroit",
        arena_state="MI",
        lat=42.3411,
        lon=-83.0553,
        tz="America/Detroit",
    ),
    NBATeamArenaSpec(
        team_id=1610612744,
        tricode="GSW",
        full_name="Golden State Warriors",
        city="Golden State",
        nickname="Warriors",
        conference="West",
        division="Pacific",
        arena_name="Chase Center",
        arena_city="San Francisco",
        arena_state="CA",
        lat=37.7680,
        lon=-122.3877,
        tz="America/Los_Angeles",
    ),
    NBATeamArenaSpec(
        team_id=1610612745,
        tricode="HOU",
        full_name="Houston Rockets",
        city="Houston",
        nickname="Rockets",
        conference="West",
        division="Southwest",
        arena_name="Toyota Center",
        arena_city="Houston",
        arena_state="TX",
        lat=29.7508,
        lon=-95.3621,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612754,
        tricode="IND",
        full_name="Indiana Pacers",
        city="Indiana",
        nickname="Pacers",
        conference="East",
        division="Central",
        arena_name="Gainbridge Fieldhouse",
        arena_city="Indianapolis",
        arena_state="IN",
        lat=39.7640,
        lon=-86.1555,
        tz="America/Indiana/Indianapolis",
    ),
    NBATeamArenaSpec(
        team_id=1610612746,
        tricode="LAC",
        full_name="LA Clippers",
        city="LA",
        nickname="Clippers",
        conference="West",
        division="Pacific",
        arena_name="Intuit Dome",
        arena_city="Inglewood",
        arena_state="CA",
        lat=33.9451,
        lon=-118.3431,
        tz="America/Los_Angeles",
    ),
    NBATeamArenaSpec(
        team_id=1610612747,
        tricode="LAL",
        full_name="Los Angeles Lakers",
        city="Los Angeles",
        nickname="Lakers",
        conference="West",
        division="Pacific",
        arena_name="Crypto.com Arena",
        arena_city="Los Angeles",
        arena_state="CA",
        lat=34.0430,
        lon=-118.2673,
        tz="America/Los_Angeles",
    ),
    NBATeamArenaSpec(
        team_id=1610612763,
        tricode="MEM",
        full_name="Memphis Grizzlies",
        city="Memphis",
        nickname="Grizzlies",
        conference="West",
        division="Southwest",
        arena_name="FedExForum",
        arena_city="Memphis",
        arena_state="TN",
        lat=35.1382,
        lon=-90.0506,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612748,
        tricode="MIA",
        full_name="Miami Heat",
        city="Miami",
        nickname="Heat",
        conference="East",
        division="Southeast",
        arena_name="Kaseya Center",
        arena_city="Miami",
        arena_state="FL",
        lat=25.7814,
        lon=-80.1870,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612749,
        tricode="MIL",
        full_name="Milwaukee Bucks",
        city="Milwaukee",
        nickname="Bucks",
        conference="East",
        division="Central",
        arena_name="Fiserv Forum",
        arena_city="Milwaukee",
        arena_state="WI",
        lat=43.0451,
        lon=-87.9172,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612750,
        tricode="MIN",
        full_name="Minnesota Timberwolves",
        city="Minnesota",
        nickname="Timberwolves",
        conference="West",
        division="Northwest",
        arena_name="Target Center",
        arena_city="Minneapolis",
        arena_state="MN",
        lat=44.9795,
        lon=-93.2761,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612740,
        tricode="NOP",
        full_name="New Orleans Pelicans",
        city="New Orleans",
        nickname="Pelicans",
        conference="West",
        division="Southwest",
        arena_name="Smoothie King Center",
        arena_city="New Orleans",
        arena_state="LA",
        lat=29.9490,
        lon=-90.0821,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612752,
        tricode="NYK",
        full_name="New York Knicks",
        city="New York",
        nickname="Knicks",
        conference="East",
        division="Atlantic",
        arena_name="Madison Square Garden",
        arena_city="New York",
        arena_state="NY",
        lat=40.7505,
        lon=-73.9934,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612760,
        tricode="OKC",
        full_name="Oklahoma City Thunder",
        city="Oklahoma City",
        nickname="Thunder",
        conference="West",
        division="Northwest",
        arena_name="Paycom Center",
        arena_city="Oklahoma City",
        arena_state="OK",
        lat=35.4634,
        lon=-97.5151,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612753,
        tricode="ORL",
        full_name="Orlando Magic",
        city="Orlando",
        nickname="Magic",
        conference="East",
        division="Southeast",
        arena_name="Kia Center",
        arena_city="Orlando",
        arena_state="FL",
        lat=28.5392,
        lon=-81.3839,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612755,
        tricode="PHI",
        full_name="Philadelphia 76ers",
        city="Philadelphia",
        nickname="76ers",
        conference="East",
        division="Atlantic",
        arena_name="Xfinity Mobile Arena",
        arena_city="Philadelphia",
        arena_state="PA",
        lat=39.9012,
        lon=-75.1720,
        tz="America/New_York",
    ),
    NBATeamArenaSpec(
        team_id=1610612756,
        tricode="PHX",
        full_name="Phoenix Suns",
        city="Phoenix",
        nickname="Suns",
        conference="West",
        division="Pacific",
        arena_name="Mortgage Matchup Center",
        arena_city="Phoenix",
        arena_state="AZ",
        lat=33.4457,
        lon=-112.0712,
        tz="America/Phoenix",
    ),
    NBATeamArenaSpec(
        team_id=1610612757,
        tricode="POR",
        full_name="Portland Trail Blazers",
        city="Portland",
        nickname="Trail Blazers",
        conference="West",
        division="Northwest",
        arena_name="Moda Center",
        arena_city="Portland",
        arena_state="OR",
        lat=45.5316,
        lon=-122.6668,
        tz="America/Los_Angeles",
    ),
    NBATeamArenaSpec(
        team_id=1610612758,
        tricode="SAC",
        full_name="Sacramento Kings",
        city="Sacramento",
        nickname="Kings",
        conference="West",
        division="Pacific",
        arena_name="Golden 1 Center",
        arena_city="Sacramento",
        arena_state="CA",
        lat=38.5802,
        lon=-121.4997,
        tz="America/Los_Angeles",
    ),
    NBATeamArenaSpec(
        team_id=1610612759,
        tricode="SAS",
        full_name="San Antonio Spurs",
        city="San Antonio",
        nickname="Spurs",
        conference="West",
        division="Southwest",
        arena_name="Frost Bank Center",
        arena_city="San Antonio",
        arena_state="TX",
        lat=29.4270,
        lon=-98.4375,
        tz="America/Chicago",
    ),
    NBATeamArenaSpec(
        team_id=1610612761,
        tricode="TOR",
        full_name="Toronto Raptors",
        city="Toronto",
        nickname="Raptors",
        conference="East",
        division="Atlantic",
        arena_name="Scotiabank Arena",
        arena_city="Toronto",
        arena_state="ON",
        lat=43.6435,
        lon=-79.3791,
        tz="America/Toronto",
    ),
    NBATeamArenaSpec(
        team_id=1610612762,
        tricode="UTA",
        full_name="Utah Jazz",
        city="Utah",
        nickname="Jazz",
        conference="West",
        division="Northwest",
        arena_name="Delta Center",
        arena_city="Salt Lake City",
        arena_state="UT",
        lat=40.7683,
        lon=-111.9011,
        tz="America/Denver",
    ),
    NBATeamArenaSpec(
        team_id=1610612764,
        tricode="WAS",
        full_name="Washington Wizards",
        city="Washington",
        nickname="Wizards",
        conference="East",
        division="Southeast",
        arena_name="Capital One Arena",
        arena_city="Washington",
        arena_state="DC",
        lat=38.8981,
        lon=-77.0209,
        tz="America/New_York",
    ),
)

assert len(NBA_TEAMS_30_LIST) == 30, f"Expected 30 NBA teams, got {len(NBA_TEAMS_30_LIST)}"

NBA_TEAMS_BY_TRICODE: Dict[str, NBATeamArenaSpec] = {t.tricode: t for t in NBA_TEAMS_30_LIST}
NBA_TEAMS_BY_ID: Dict[int, NBATeamArenaSpec] = {t.team_id: t for t in NBA_TEAMS_30_LIST}

# Case-insensitive full-name and alias lookup -> locked NBATeamArenaSpec
_TEAM_ALIAS_LOOKUP: Dict[str, NBATeamArenaSpec] = {}
for _t in NBA_TEAMS_30_LIST:
    _TEAM_ALIAS_LOOKUP[_t.tricode.upper()] = _t
    _TEAM_ALIAS_LOOKUP[_t.full_name.upper()] = _t
    _TEAM_ALIAS_LOOKUP[f"{_t.city} {_t.nickname}".upper()] = _t
    _TEAM_ALIAS_LOOKUP[_t.nickname.upper()] = _t
_TEAM_ALIAS_LOOKUP["LOS ANGELES CLIPPERS"] = NBA_TEAMS_BY_TRICODE["LAC"]
_TEAM_ALIAS_LOOKUP["L.A. CLIPPERS"] = NBA_TEAMS_BY_TRICODE["LAC"]
_TEAM_ALIAS_LOOKUP["L.A. LAKERS"] = NBA_TEAMS_BY_TRICODE["LAL"]
_TEAM_ALIAS_LOOKUP["PHO"] = NBA_TEAMS_BY_TRICODE["PHX"]
_TEAM_ALIAS_LOOKUP["BRK"] = NBA_TEAMS_BY_TRICODE["BKN"]
_TEAM_ALIAS_LOOKUP["CHO"] = NBA_TEAMS_BY_TRICODE["CHA"]

# Verified Neutral-Site NBA Venues (NBA Global Games & NBA Cup Neutral Courts)
NEUTRAL_VENUES_REGISTRY: Dict[str, Tuple[str, str, str, float, float, str]] = {
    "ARENA CDMX": ("Arena CDMX", "Mexico City", "MX", 19.4969, -99.1756, "America/Mexico_City"),
    "MEXICO CITY": ("Arena CDMX", "Mexico City", "MX", 19.4969, -99.1756, "America/Mexico_City"),
    "ACCOR ARENA": ("Accor Arena", "Paris", "FR", 48.8386, 2.3786, "Europe/Paris"),
    "PARIS": ("Accor Arena", "Paris", "FR", 48.8386, 2.3786, "Europe/Paris"),
    "CO-OP LIVE": ("Co-op Live", "Manchester", "GB", 53.4862, -2.2002, "Europe/London"),
    "MANCHESTER": ("Co-op Live", "Manchester", "GB", 53.4862, -2.2002, "Europe/London"),
    "THE O2": ("The O2", "London", "GB", 51.5030, 0.0032, "Europe/London"),
    "O2 ARENA": ("The O2", "London", "GB", 51.5030, 0.0032, "Europe/London"),
    "LONDON": ("The O2", "London", "GB", 51.5030, 0.0032, "Europe/London"),
    "T-MOBILE ARENA": ("T-Mobile Arena", "Las Vegas", "NV", 36.1028, -115.1784, "America/Los_Angeles"),
    "LAS VEGAS": ("T-Mobile Arena", "Las Vegas", "NV", 36.1028, -115.1784, "America/Los_Angeles"),
    "HINKLE FIELDHOUSE": ("Hinkle Fieldhouse", "Indianapolis", "IN", 39.8434, -86.1667, "America/Indiana/Indianapolis"),
    "ETIHAD ARENA": ("Etihad Arena", "Abu Dhabi", "AE", 24.4585, 54.6033, "Asia/Dubai"),
    "ABU DHABI": ("Etihad Arena", "Abu Dhabi", "AE", 24.4585, 54.6033, "Asia/Dubai"),
    "MOODY CENTER": ("Moody Center", "Austin", "TX", 30.2808, -97.7302, "America/Chicago"),
    "BELL CENTRE": ("Bell Centre", "Montreal", "QC", 45.4961, -73.5693, "America/Toronto"),
    "ROGERS ARENA": ("Rogers Arena", "Vancouver", "BC", 49.2778, -123.1089, "America/Vancouver"),
    "CLIMATE PLEDGE ARENA": ("Climate Pledge Arena", "Seattle", "WA", 47.6221, -122.3540, "America/Los_Angeles"),
    "UBER ARENA": ("Uber Arena", "Berlin", "DE", 52.5065, 13.4433, "Europe/Berlin"),
}


def resolve_nba_team(identifier: str | int) -> NBATeamArenaSpec:
    """Resolve an NBA team by official `tricode`, `team_id`, or `full_name`."""
    if isinstance(identifier, int) and identifier in NBA_TEAMS_BY_ID:
        return NBA_TEAMS_BY_ID[identifier]
    key = str(identifier or "").strip().upper()
    if key.isdigit() and int(key) in NBA_TEAMS_BY_ID:
        return NBA_TEAMS_BY_ID[int(key)]
    if key in _TEAM_ALIAS_LOOKUP:
        return _TEAM_ALIAS_LOOKUP[key]
    raise KeyError(f"Unknown NBA team identifier: {identifier!r}")


def resolve_game_venue(
    home_tricode: str,
    *,
    is_neutral: bool = False,
    arena_name: Optional[str] = None,
    arena_city: Optional[str] = None,
    arena_state: Optional[str] = None,
    override: Optional[Mapping[str, Any]] = None,
) -> ResolvedGameVenue:
    """
    Resolve exact geographic coordinates (`lat`, `lon`) and IANA timezone (`tz`) for a game:
    1. If `override` provides `lat`, `lon`, and `tz`, apply custom neutral-site override directly.
    2. Else if `is_neutral` is True (or `arena_name` / `arena_city` matches a known neutral court outside the home city),
       resolve from `NEUTRAL_VENUES_REGISTRY`.
    3. Else use the locked home team stadium from `NBA_TEAMS_BY_TRICODE`.
    """
    home = resolve_nba_team(home_tricode)

    if override and override.get("lat") is not None and override.get("lon") is not None and override.get("tz"):
        return ResolvedGameVenue(
            arena_name=str(override.get("arena_name") or arena_name or home.arena_name).strip(),
            arena_city=str(override.get("arena_city") or arena_city or home.arena_city).strip(),
            arena_state=str(override.get("arena_state") or arena_state or home.arena_state).strip(),
            lat=float(override["lat"]),
            lon=float(override["lon"]),
            tz=str(override["tz"]).strip(),
            is_neutral=bool(override.get("is_neutral", True)),
            source="custom_override",
        )

    cand_arena = str(arena_name or "").strip().upper()
    cand_city = str(arena_city or "").strip().upper()
    if is_neutral or (cand_arena and cand_arena in NEUTRAL_VENUES_REGISTRY):
        for lookup_key in (cand_arena, cand_city):
            if lookup_key and lookup_key in NEUTRAL_VENUES_REGISTRY:
                n_name, n_city, n_state, n_lat, n_lon, n_tz = NEUTRAL_VENUES_REGISTRY[lookup_key]
                return ResolvedGameVenue(
                    arena_name=str(arena_name or n_name).strip() or n_name,
                    arena_city=str(arena_city or n_city).strip() or n_city,
                    arena_state=str(arena_state or n_state).strip() or n_state,
                    lat=n_lat,
                    lon=n_lon,
                    tz=n_tz,
                    is_neutral=True,
                    source="neutral_registry",
                )

    return ResolvedGameVenue(
        arena_name=home.arena_name,
        arena_city=home.arena_city,
        arena_state=home.arena_state,
        lat=home.lat,
        lon=home.lon,
        tz=home.tz,
        is_neutral=bool(is_neutral),
        source="home_arena",
    )


def get_matchup_gematria_both_modes(home_tricode: str, away_tricode: str) -> Dict[str, Dict[str, Any]]:
    """Return locked `FULL_NAME` and `TRICODE` gematria & `(DEG1, DEG2, DEG3)` degrees for `away @ home`."""
    home = resolve_nba_team(home_tricode)
    away = resolve_nba_team(away_tricode)
    full_deg = compute_game_degrees(home.full_name, away.full_name, mode="FULL_NAME")
    tri_deg = compute_game_degrees(home.tricode, away.tricode, mode="TRICODE")
    return {
        "FULL_NAME": full_deg.to_dict(),
        "TRICODE": tri_deg.to_dict(),
    }


def list_all_30_teams_audit() -> List[Dict[str, Any]]:
    """Return all 30 locked NBA teams sorted by `tricode` with `FULL_NAME` & `TRICODE` gematria and arena specs."""
    return [t.to_audit_dict() for t in sorted(NBA_TEAMS_30_LIST, key=lambda item: item.tricode)]
