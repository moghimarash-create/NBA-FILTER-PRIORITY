"""
Authoritative EnglishGem Gematria & Zodiac Degree Normalizer (`DEG1`, `DEG2`, `DEG3`) for NBA-FILTER-PRIORITY.

Locked EnglishGem Mapping (case-insensitive; spaces, digits, and punctuation = 0):
  A=1, B=2, G=3, D=4, E=5, U=6, V=6, W=6, Z=7, H=8,
  I=10, J=10, Y=10, C=20, K=20, L=30, M=40, N=50,
  S=60, O=70, X=70, F=80, P=80, Q=100, R=200, T=400,
  all other characters = 0.

Zodiac Degree Normalization (matching ASTRO-DATA-PIPELINE 94-column reference):
  - `DEG1` = `english_gem(home) % 360`
  - `DEG2` = `english_gem(away) % 360`
  - `DEG3` = `(english_gem(home) + english_gem(away)) % 360`
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

ENGLISH_GEM_TABLE: Dict[str, int] = {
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

assert len(ENGLISH_GEM_TABLE) == 26, "ENGLISH_GEM_TABLE must cover all 26 English letters A..Z"


def english_gem(text: str | None) -> int:
    """Compute exact EnglishGem value of `text` (case-insensitive; digits, spaces, punctuation = 0)."""
    if not text:
        return 0
    total = 0
    for ch in str(text).upper():
        total += ENGLISH_GEM_TABLE.get(ch, 0)
    return total


def normalize_zodiac_deg(raw_gem: int) -> int:
    """Normalize raw gematria integer to zodiac degree `[0, 359]` (`mod 360`) matching ASTRO-DATA-PIPELINE."""
    return int(raw_gem) % 360


@dataclass(frozen=True)
class GameGematriaDegrees:
    mode: str
    home_label: str
    away_label: str
    home_gem: int
    away_gem: int
    combined_gem: int
    deg1: int  # Home mod 360 (Channel B)
    deg2: int  # Away mod 360 (Channel C)
    deg3: int  # (Home + Away) mod 360 (Channel D)

    def to_dict(self) -> Dict[str, object]:
        return {
            "mode": self.mode,
            "home_label": self.home_label,
            "away_label": self.away_label,
            "home_gem": self.home_gem,
            "away_gem": self.away_gem,
            "combined_gem": self.combined_gem,
            "deg1": self.deg1,
            "deg2": self.deg2,
            "deg3": self.deg3,
        }


def compute_game_degrees(
    home_label: str,
    away_label: str,
    *,
    mode: str = "FULL_NAME",
) -> GameGematriaDegrees:
    """
    Compute `(DEG1, DEG2, DEG3)` for an NBA matchup `(Home, Away)` in either `FULL_NAME` or `TRICODE` mode:
      - `DEG1 = english_gem(home_label) % 360`
      - `DEG2 = english_gem(away_label) % 360`
      - `DEG3 = (english_gem(home_label) + english_gem(away_label)) % 360`
    """
    h_clean = str(home_label or "").strip()
    a_clean = str(away_label or "").strip()
    h_gem = english_gem(h_clean)
    a_gem = english_gem(a_clean)
    c_gem = h_gem + a_gem
    return GameGematriaDegrees(
        mode=str(mode or "FULL_NAME").strip().upper(),
        home_label=h_clean,
        away_label=a_clean,
        home_gem=h_gem,
        away_gem=a_gem,
        combined_gem=c_gem,
        deg1=normalize_zodiac_deg(h_gem),
        deg2=normalize_zodiac_deg(a_gem),
        deg3=normalize_zodiac_deg(c_gem),
    )
