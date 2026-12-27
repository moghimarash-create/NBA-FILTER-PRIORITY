"""
Persistent profile, dual-mode Parquet path (`nba_fullname.parquet` & `nba_tricode.parquet`),
and independent Priority Chain storage manager on `/app/data` for NBA-FILTER-PRIORITY.
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .asset_config import (
    ASSET_CODE,
    DEFAULT_FULLNAME_SHEET_TAB,
    DEFAULT_GOOGLE_SHEET_URL,
    DEFAULT_PROFILE_ID,
    DEFAULT_PROFILE_NAME,
    DEFAULT_SHEET_TAB,
    DEFAULT_TRICODE_SHEET_TAB,
    FULLNAME_PROFILE_ID,
    TRICODE_PROFILE_ID,
    TRICODE_PROFILE_NAME,
    mode_to_profile_id,
    normalize_gematria_mode,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEEDS_DIR = PROJECT_ROOT / "seeds"


def resolve_data_dir() -> Path:
    """
    Use DATA_DIR env var if set, else /app/data when running in container (/app writable),
    else <PROJECT_ROOT>/data for local dev/pytest.
    """
    env_dir = os.environ.get("DATA_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p
    app_dir = Path("/app")
    if app_dir.exists() and os.access(app_dir, os.W_OK):
        p = app_dir / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = PROJECT_ROOT / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


DEFAULT_NBA_FULLNAME_PROFILE: Dict[str, Any] = {
    "id": FULLNAME_PROFILE_ID,
    "name": DEFAULT_PROFILE_NAME,
    "symbol": ASSET_CODE,
    "gematria_mode": "FULL_NAME",
    "spreadsheet_url": DEFAULT_GOOGLE_SHEET_URL,
    "spreadsheet_id": "",
    "sheet_tab": DEFAULT_FULLNAME_SHEET_TAB,
    "gid": None,
    "auto_sync_sheets": False,
    "is_default": True,
    "created_at": "2026-12-26T00:00:00+00:00",
    "last_synced_at": None,
    "last_sync_source": None,
}

DEFAULT_NBA_TRICODE_PROFILE: Dict[str, Any] = {
    "id": TRICODE_PROFILE_ID,
    "name": TRICODE_PROFILE_NAME,
    "symbol": ASSET_CODE,
    "gematria_mode": "TRICODE",
    "spreadsheet_url": DEFAULT_GOOGLE_SHEET_URL,
    "spreadsheet_id": "",
    "sheet_tab": DEFAULT_TRICODE_SHEET_TAB,
    "gid": None,
    "auto_sync_sheets": False,
    "is_default": False,
    "created_at": "2026-12-26T00:00:00+00:00",
    "last_synced_at": None,
    "last_sync_source": None,
}

DEFAULT_SHEETS_CONFIG: Dict[str, Any] = {
    "spreadsheet_url": DEFAULT_GOOGLE_SHEET_URL,
    "spreadsheet_id": "",
    "fullname_tab": DEFAULT_FULLNAME_SHEET_TAB,
    "tricode_tab": DEFAULT_TRICODE_SHEET_TAB,
    "auto_sync_sheets": False,
    "last_synced_at": None,
    "last_sync_source": None,
}

DEFAULT_SAVED_FORMULAS: List[Dict[str, Any]] = [
    {
        "id": "nba-prio-1",
        "priority": 1,
        "name": "اولویت ۱ · برتری میزبان در فاز مثبت کانال B و هارمونی زوایا",
        "description": "Channel_B_Sign = + + Interaction_Regime = HARMONIC + Polarity_Lock = YANG_LOCK",
        "enabled": True,
        "expected_dir": "UP",
        "filters": [
            {"col_key": "Channel_B_Sign", "mode": "categorical", "values": ["+"], "negate": False, "enabled": True},
            {"col_key": "Interaction_Regime", "mode": "categorical", "values": ["HARMONIC"], "negate": False, "enabled": True},
            {"col_key": "Polarity_Lock", "mode": "categorical", "values": ["YANG_LOCK"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-26T00:00:00+00:00",
    },
    {
        "id": "nba-prio-2",
        "priority": 2,
        "name": "اولویت ۲ · برد میهمان در رژیم اسپرد میهمان و تضاد زوایا",
        "description": "Channel_C_Sign = + + Channel_B_Sign = - + Hard_Soft_Regime = HARD_DOMINANT",
        "enabled": True,
        "expected_dir": "DOWN",
        "filters": [
            {"col_key": "Channel_C_Sign", "mode": "categorical", "values": ["+"], "negate": False, "enabled": True},
            {"col_key": "Channel_B_Sign", "mode": "categorical", "values": ["-"], "negate": False, "enabled": True},
            {"col_key": "Hard_Soft_Regime", "mode": "categorical", "values": ["HARD_DOMINANT"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-26T00:00:00+00:00",
    },
]


class StorageManager:
    """Manages persistent JSON configs (`/app/data/sheets_config.json`, `profiles.json`, `priority_chains.json`) and dual Parquet datasets."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = data_dir or resolve_data_dir()
        self.datasets_dir = self.data_dir / "datasets"
        self.sheets_config_file = self.data_dir / "sheets_config.json"
        self.gates_config_file = self.data_dir / "signal_gates_config.json"
        self.profiles_file = self.data_dir / "profiles.json"
        self.formulas_file = self.data_dir / "saved_formulas.json"
        self.chains_file = self.data_dir / "priority_chains.json"
        self.ensure_initialized()

    def parquet_path(self, profile_id_or_mode: str) -> Path:
        """
        Store `nba_fullname.parquet` and `nba_tricode.parquet` directly on `/app/data/`
        per architectural spec, while supporting custom user profile slugs under `/app/data/datasets/`.
        """
        raw = str(profile_id_or_mode or "").strip()
        up = raw.upper().replace("-", "_")
        if up in ("FULL_NAME", "NBA_FULLNAME"):
            return self.data_dir / f"{FULLNAME_PROFILE_ID}.parquet"
        if up in ("TRICODE", "NBA_TRICODE"):
            return self.data_dir / f"{TRICODE_PROFILE_ID}.parquet"
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", raw.lower())
        if safe_id in (FULLNAME_PROFILE_ID, TRICODE_PROFILE_ID):
            return self.data_dir / f"{safe_id}.parquet"
        return self.datasets_dir / f"{safe_id}.parquet"

    def ensure_initialized(self) -> None:
        from .nba_autopsy_gates import DEFAULT_SIGNAL_GATES_CONFIG

        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.datasets_dir.mkdir(parents=True, exist_ok=True)

        # Clean initial boot for /app/data/sheets_config.json: empty spreadsheet_url and auto_sync_sheets = False
        if not self.sheets_config_file.exists():
            self._write_json_atomic(self.sheets_config_file, copy.deepcopy(DEFAULT_SHEETS_CONFIG))

        # Persistent Smart NO_TRADE & MISMATCH_VETO gate configuration (`/app/data/signal_gates_config.json`)
        if not self.gates_config_file.exists():
            self._write_json_atomic(self.gates_config_file, copy.deepcopy(DEFAULT_SIGNAL_GATES_CONFIG))

        # Clean initial boot: empty Google Sheet URL, auto_sync_sheets = False, both FULL_NAME and TRICODE profiles registered
        if not self.profiles_file.exists():
            self._write_json_atomic(
                self.profiles_file,
                {
                    "active_profile_id": DEFAULT_PROFILE_ID,
                    "auto_sync_sheets": False,
                    "profiles": [
                        copy.deepcopy(DEFAULT_NBA_FULLNAME_PROFILE),
                        copy.deepcopy(DEFAULT_NBA_TRICODE_PROFILE),
                    ],
                },
            )
        else:
            try:
                with open(self.profiles_file, "r", encoding="utf-8") as f:
                    p_state = json.load(f)
                profs = list(p_state.get("profiles") or [])
                existing_pids = {str(p.get("id") or "") for p in profs}
                changed = False
                if FULLNAME_PROFILE_ID not in existing_pids:
                    profs.insert(0, copy.deepcopy(DEFAULT_NBA_FULLNAME_PROFILE))
                    changed = True
                if TRICODE_PROFILE_ID not in existing_pids:
                    profs.append(copy.deepcopy(DEFAULT_NBA_TRICODE_PROFILE))
                    changed = True
                for p in profs:
                    if p.get("id") == FULLNAME_PROFILE_ID and not str(p.get("sheet_tab") or "").strip():
                        p["sheet_tab"] = DEFAULT_FULLNAME_SHEET_TAB
                        changed = True
                    elif p.get("id") == TRICODE_PROFILE_ID and not str(p.get("sheet_tab") or "").strip():
                        p["sheet_tab"] = DEFAULT_TRICODE_SHEET_TAB
                        changed = True
                if changed:
                    p_state["profiles"] = profs
                    p_state.setdefault("auto_sync_sheets", False)
                    self._write_json_atomic(self.profiles_file, p_state)
            except Exception:
                self._write_json_atomic(
                    self.profiles_file,
                    {
                        "active_profile_id": DEFAULT_PROFILE_ID,
                        "auto_sync_sheets": False,
                        "profiles": [
                            copy.deepcopy(DEFAULT_NBA_FULLNAME_PROFILE),
                            copy.deepcopy(DEFAULT_NBA_TRICODE_PROFILE),
                        ],
                    },
                )

        if not self.formulas_file.exists():
            seed_formulas_path = SEEDS_DIR / "saved_formulas.json"
            if seed_formulas_path.exists():
                shutil.copy2(seed_formulas_path, self.formulas_file)
            else:
                self._write_json_atomic(self.formulas_file, DEFAULT_SAVED_FORMULAS)

        from .smart_narrowing import (
            ALL_DISCOVERY_SLOT_IDS,
            PRIORITY_CHAINS_SCHEMA_VERSION,
        )

        if not self.chains_file.exists():
            seeded = self._normalize_and_order_chains([])
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_fullname_chain_id": "ens_ref3_aligned",
                    "active_tricode_chain_id": "tricode_ens_ref3_aligned",
                    "chains": seeded,
                },
            )
        else:
            try:
                with open(self.chains_file, "r", encoding="utf-8") as f:
                    c_state = json.load(f)
                cur_ver = int(c_state.get("schema_version", 1))
                raw_chains = c_state.get("chains") or []
                existing_ids = {str(c.get("id") or "") for c in raw_chains}
                missing_disc = set(ALL_DISCOVERY_SLOT_IDS.keys()) - existing_ids
                if cur_ver < PRIORITY_CHAINS_SCHEMA_VERSION or missing_disc:
                    merged = self._normalize_and_order_chains(raw_chains)
                    fn_act = str(
                        c_state.get("active_fullname_chain_id")
                        or c_state.get("active_chain_id")
                        or "ens_ref3_aligned"
                    )
                    tr_act = str(
                        c_state.get("active_tricode_chain_id")
                        or c_state.get("active_weekly_chain_id")
                        or "tricode_ens_ref3_aligned"
                    )
                    self._write_json_atomic(
                        self.chains_file,
                        {
                            "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                            "active_fullname_chain_id": fn_act,
                            "active_tricode_chain_id": tr_act,
                            "chains": merged,
                        },
                    )
            except Exception:
                seeded = self._normalize_and_order_chains([])
                self._write_json_atomic(
                    self.chains_file,
                    {
                        "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                        "active_fullname_chain_id": "ens_ref3_aligned",
                        "active_tricode_chain_id": "tricode_ens_ref3_aligned",
                        "chains": seeded,
                    },
                )

    @staticmethod
    def _write_json_atomic(target: Path, data: Any) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, target)

    # ---- Persistent 5-Season Google Sheets Config (`/app/data/sheets_config.json`) ----
    def load_sheets_config(self) -> Dict[str, Any]:
        self.ensure_initialized()
        try:
            with open(self.sheets_config_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                raw = {}
        except Exception:
            raw = {}
        url = str(raw.get("spreadsheet_url") or DEFAULT_GOOGLE_SHEET_URL).strip()
        sp_id = str(raw.get("spreadsheet_id") or "").strip()
        if url and not sp_id:
            try:
                from .ingestion import parse_spreadsheet_id_and_gid

                sp_id, _ = parse_spreadsheet_id_and_gid(url)
            except Exception:
                sp_id = ""
        fn_tab = str(raw.get("fullname_tab") or DEFAULT_FULLNAME_SHEET_TAB).strip() or DEFAULT_FULLNAME_SHEET_TAB
        tr_tab = str(raw.get("tricode_tab") or DEFAULT_TRICODE_SHEET_TAB).strip() or DEFAULT_TRICODE_SHEET_TAB
        return {
            "spreadsheet_url": url,
            "spreadsheet_id": sp_id,
            "fullname_tab": fn_tab,
            "tricode_tab": tr_tab,
            "auto_sync_sheets": False,
            "last_synced_at": raw.get("last_synced_at"),
            "last_sync_source": raw.get("last_sync_source"),
        }

    def save_sheets_config(
        self,
        spreadsheet_url: str,
        fullname_tab: Optional[str] = None,
        tricode_tab: Optional[str] = None,
    ) -> Dict[str, Any]:
        from .ingestion import parse_spreadsheet_id_and_gid

        cur = self.load_sheets_config()
        clean_url = (spreadsheet_url or "").strip()
        if clean_url:
            sp_id, _ = parse_spreadsheet_id_and_gid(clean_url)
        else:
            sp_id = ""
        fn_tab = (fullname_tab or cur.get("fullname_tab") or DEFAULT_FULLNAME_SHEET_TAB).strip() or DEFAULT_FULLNAME_SHEET_TAB
        tr_tab = (tricode_tab or cur.get("tricode_tab") or DEFAULT_TRICODE_SHEET_TAB).strip() or DEFAULT_TRICODE_SHEET_TAB

        updated_cfg = {
            "spreadsheet_url": clean_url,
            "spreadsheet_id": sp_id,
            "fullname_tab": fn_tab,
            "tricode_tab": tr_tab,
            "auto_sync_sheets": False,
            "last_synced_at": cur.get("last_synced_at"),
            "last_sync_source": cur.get("last_sync_source"),
        }
        self._write_json_atomic(self.sheets_config_file, updated_cfg)

        # Mirror onto core profiles in profiles.json so /api/profiles & /api/datasets/{id}/sync stay synchronized
        with open(self.profiles_file, "r", encoding="utf-8") as f:
            p_state = json.load(f)
        for p in p_state.get("profiles") or []:
            if p.get("id") == FULLNAME_PROFILE_ID:
                p["spreadsheet_url"] = clean_url
                p["spreadsheet_id"] = sp_id
                p["sheet_tab"] = fn_tab
                p["auto_sync_sheets"] = False
            elif p.get("id") == TRICODE_PROFILE_ID:
                p["spreadsheet_url"] = clean_url
                p["spreadsheet_id"] = sp_id
                p["sheet_tab"] = tr_tab
                p["auto_sync_sheets"] = False
        self._write_json_atomic(self.profiles_file, p_state)
        return updated_cfg

    def update_sheets_sync_meta(self, source: str) -> Dict[str, Any]:
        cfg = self.load_sheets_config()
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        cfg["last_synced_at"] = now_iso
        cfg["last_sync_source"] = source
        self._write_json_atomic(self.sheets_config_file, cfg)
        return cfg

    # ---- Persistent Smart NO_TRADE & MISMATCH_VETO Config (`/app/data/signal_gates_config.json`) ----
    def load_signal_gates_config(self) -> Dict[str, Any]:
        from .nba_autopsy_gates import normalize_signal_gates_config

        self.ensure_initialized()
        try:
            with open(self.gates_config_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                raw = {}
        except Exception:
            raw = {}
        return normalize_signal_gates_config(raw)

    def save_signal_gates_config(self, patch: Dict[str, Any]) -> Dict[str, Any]:
        from .nba_autopsy_gates import normalize_signal_gates_config

        cur = self.load_signal_gates_config()
        merged = {**cur, **(patch or {})}
        normalized = normalize_signal_gates_config(merged)
        self._write_json_atomic(self.gates_config_file, normalized)
        return normalized

    # ---- Profiles ----
    def load_profiles_state(self) -> Dict[str, Any]:
        self.ensure_initialized()
        sheets_cfg = self.load_sheets_config()
        with open(self.profiles_file, "r", encoding="utf-8") as f:
            state = json.load(f)
        profiles = state.get("profiles") or [
            copy.deepcopy(DEFAULT_NBA_FULLNAME_PROFILE),
            copy.deepcopy(DEFAULT_NBA_TRICODE_PROFILE),
        ]
        active_id = state.get("active_profile_id") or profiles[0]["id"]
        if not any(p["id"] == active_id for p in profiles):
            active_id = profiles[0]["id"]
        for p in profiles:
            if p["id"] == FULLNAME_PROFILE_ID:
                if sheets_cfg["spreadsheet_url"]:
                    p["spreadsheet_url"] = sheets_cfg["spreadsheet_url"]
                    p["spreadsheet_id"] = sheets_cfg["spreadsheet_id"]
                p["sheet_tab"] = sheets_cfg["fullname_tab"] or p.get("sheet_tab") or DEFAULT_FULLNAME_SHEET_TAB
            elif p["id"] == TRICODE_PROFILE_ID:
                if sheets_cfg["spreadsheet_url"]:
                    p["spreadsheet_url"] = sheets_cfg["spreadsheet_url"]
                    p["spreadsheet_id"] = sheets_cfg["spreadsheet_id"]
                p["sheet_tab"] = sheets_cfg["tricode_tab"] or p.get("sheet_tab") or DEFAULT_TRICODE_SHEET_TAB
            p["has_parquet"] = self.parquet_path(p["id"]).exists()
            p["auto_sync_sheets"] = False
            if not p.get("gematria_mode"):
                p["gematria_mode"] = "TRICODE" if "tricode" in p["id"].lower() else "FULL_NAME"
        return {
            "active_profile_id": active_id,
            "auto_sync_sheets": False,
            "sheets_config": sheets_cfg,
            "profiles": profiles,
        }

    def get_profile(self, profile_id: Optional[str] = None, mode: Optional[str] = None) -> Dict[str, Any]:
        state = self.load_profiles_state()
        if profile_id:
            norm_pid = profile_id.strip()
            if norm_pid.upper() in ("FULL_NAME", "TRICODE"):
                norm_pid = mode_to_profile_id(norm_pid)
            for p in state["profiles"]:
                if p["id"] == norm_pid:
                    return p
            raise KeyError(f"پروفایل داده '{profile_id}' یافت نشد.")
        if mode:
            target_pid = mode_to_profile_id(mode)
            for p in state["profiles"]:
                if p["id"] == target_pid:
                    return p
        pid = state["active_profile_id"]
        for p in state["profiles"]:
            if p["id"] == pid:
                return p
        return state["profiles"][0]

    def set_active_profile(self, profile_id: str) -> Dict[str, Any]:
        state = self.load_profiles_state()
        resolved_id = (
            mode_to_profile_id(profile_id)
            if profile_id.strip().upper() in ("FULL_NAME", "TRICODE")
            else profile_id.strip()
        )
        if not any(p["id"] == resolved_id for p in state["profiles"]):
            raise KeyError(f"پروفایل داده '{profile_id}' وجود ندارد.")
        state["active_profile_id"] = resolved_id
        self._write_json_atomic(self.profiles_file, state)
        return self.load_profiles_state()

    def upsert_profile(
        self,
        name: str,
        spreadsheet_url: str = "",
        sheet_tab: str = "",
        profile_id: Optional[str] = None,
        symbol: Optional[str] = None,
        gid: Optional[str] = None,
        gematria_mode: Optional[str] = None,
    ) -> Dict[str, Any]:
        from .ingestion import parse_spreadsheet_id_and_gid

        clean_url = (spreadsheet_url or "").strip()
        if clean_url:
            spreadsheet_id, resolved_gid = parse_spreadsheet_id_and_gid(clean_url, gid)
        else:
            spreadsheet_id, resolved_gid = "", (gid.strip() if gid else None)

        state = self.load_profiles_state()
        profiles = state["profiles"]

        if profile_id:
            slug = re.sub(r"[^a-zA-Z0-9_-]", "_", profile_id.strip().lower())
        else:
            base = re.sub(r"[^a-zA-Z0-9]+", "_", (symbol or name).strip().lower()).strip("_") or "nba_custom"
            slug = base
            counter = 2
            while any(p["id"] == slug for p in profiles):
                slug = f"{base}_{counter}"
                counter += 1

        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        existing = next((p for p in profiles if p["id"] == slug), None)
        sym_clean = (symbol or (existing.get("symbol") if existing else None) or ASSET_CODE).strip()
        g_mode = normalize_gematria_mode(
            gematria_mode or (existing.get("gematria_mode") if existing else None) or slug
        )

        if existing:
            existing["name"] = name.strip()
            existing["symbol"] = sym_clean
            existing["gematria_mode"] = g_mode
            existing["spreadsheet_url"] = clean_url
            existing["spreadsheet_id"] = spreadsheet_id
            existing["sheet_tab"] = (sheet_tab or "").strip()
            existing["gid"] = resolved_gid
            existing["auto_sync_sheets"] = False
        else:
            existing = {
                "id": slug,
                "name": name.strip(),
                "symbol": sym_clean,
                "gematria_mode": g_mode,
                "spreadsheet_url": clean_url,
                "spreadsheet_id": spreadsheet_id,
                "sheet_tab": (sheet_tab or "").strip(),
                "gid": resolved_gid,
                "auto_sync_sheets": False,
                "is_default": slug == DEFAULT_PROFILE_ID,
                "created_at": now_iso,
                "last_synced_at": None,
                "last_sync_source": None,
            }
            profiles.append(existing)

        state["active_profile_id"] = slug
        self._write_json_atomic(self.profiles_file, state)
        existing["has_parquet"] = self.parquet_path(slug).exists()
        return existing

    def update_profile_sync_meta(self, profile_id: str, source: str) -> None:
        state = self.load_profiles_state()
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for p in state["profiles"]:
            if p["id"] == profile_id:
                p["last_synced_at"] = now_iso
                p["last_sync_source"] = source
                break
        self._write_json_atomic(self.profiles_file, state)

    def delete_profile(self, profile_id: str) -> Dict[str, Any]:
        if profile_id in (FULLNAME_PROFILE_ID, TRICODE_PROFILE_ID):
            raise ValueError("پروفایل‌های اصلی FULL_NAME و TRICODE بسکتبال NBA قفل هستند و قابل حذف نمی‌باشند.")
        state = self.load_profiles_state()
        state["profiles"] = [p for p in state["profiles"] if p["id"] != profile_id]
        if state["active_profile_id"] == profile_id:
            state["active_profile_id"] = DEFAULT_PROFILE_ID
        self._write_json_atomic(self.profiles_file, state)
        pq_path = self.parquet_path(profile_id)
        if pq_path.exists():
            pq_path.unlink()
        return self.load_profiles_state()

    # ---- Priority Formula Bank ----
    def load_formulas(self) -> List[Dict[str, Any]]:
        self.ensure_initialized()
        with open(self.formulas_file, "r", encoding="utf-8") as f:
            items = json.load(f)
        items.sort(key=lambda x: int(x.get("priority", 999)))
        for idx, item in enumerate(items, start=1):
            item["priority"] = idx
        return items

    def save_formulas(self, formulas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        for idx, item in enumerate(formulas, start=1):
            item["priority"] = idx
        self._write_json_atomic(self.formulas_file, formulas)
        return formulas

    def add_formula(
        self,
        name: str,
        filters: List[Dict[str, Any]],
        description: str = "",
        expected_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        formulas = self.load_formulas()
        new_item = {
            "id": f"formula-{uuid.uuid4().hex[:8]}",
            "priority": len(formulas) + 1,
            "name": name.strip() or f"فرمول اولویت {len(formulas) + 1}",
            "description": description.strip(),
            "enabled": True,
            "expected_dir": expected_dir,
            "filters": filters,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        formulas.append(new_item)
        self.save_formulas(formulas)
        return new_item

    def update_formula(self, formula_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        formulas = self.load_formulas()
        target = next((f for f in formulas if f["id"] == formula_id), None)
        if not target:
            raise KeyError(f"فرمول '{formula_id}' یافت نشد.")
        for k in ("name", "description", "enabled", "expected_dir", "filters"):
            if k in patch and patch[k] is not None:
                target[k] = patch[k]
        self.save_formulas(formulas)
        return target

    def delete_formula(self, formula_id: str) -> List[Dict[str, Any]]:
        formulas = [f for f in self.load_formulas() if f["id"] != formula_id]
        return self.save_formulas(formulas)

    def reorder_formulas(self, ordered_ids: List[str]) -> List[Dict[str, Any]]:
        formulas = self.load_formulas()
        by_id = {f["id"]: f for f in formulas}
        reordered: List[Dict[str, Any]] = []
        for fid in ordered_ids:
            if fid in by_id:
                reordered.append(by_id.pop(fid))
        for remaining in formulas:
            if remaining["id"] in by_id:
                reordered.append(remaining)
        return self.save_formulas(reordered)

    def reset_default_formulas(self) -> List[Dict[str, Any]]:
        return self.save_formulas(copy.deepcopy(DEFAULT_SAVED_FORMULAS))

    # ---- Smart Priority Chains (Isolated by gematria_mode: 'FULL_NAME' | 'TRICODE', Single-Game min_samples=5) ----
    @staticmethod
    def _normalize_and_order_chains(raw_chains: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        from .smart_narrowing import (
            ALL_BASE1_SLOT_IDS,
            ALL_BUILTIN_CHAIN_IDS,
            ALL_DISCOVERY_SLOT_IDS,
            ALL_ENSEMBLE_CHAIN_IDS,
            DEFAULT_FULLNAME_PRIORITY_CHAINS,
            DEFAULT_TRICODE_PRIORITY_CHAINS,
            DISCOVERY_SLOT_SPECS,
            build_base1_slot_title,
            build_default_discovery_slot,
            build_discovery_slot_title,
            build_empty_discovery_slot,
        )

        base1_by_id: Dict[str, Dict[str, Any]] = {}
        disc_by_id: Dict[str, Dict[str, Any]] = {}
        custom_fullname: List[Dict[str, Any]] = []
        custom_tricode: List[Dict[str, Any]] = []
        seen_custom: set[str] = set()

        for ch in raw_chains or []:
            c_copy = copy.deepcopy(ch)
            cid = str(c_copy.get("id") or "").strip()
            if not cid or cid in ALL_ENSEMBLE_CHAIN_IDS or c_copy.get("is_ensemble"):
                continue
            if cid in ALL_BASE1_SLOT_IDS:
                steps_list = list(c_copy.get("steps") or [])
                if bool(c_copy.get("is_custom_base1", False)) and len(steps_list) > 0:
                    mode_key, _, badge_code = ALL_BASE1_SLOT_IDS[cid]
                    base1_by_id[cid] = {
                        "id": cid,
                        "timeframe": mode_key,
                        "gematria_mode": mode_key,
                        "locked_builtin": True,
                        "is_base1_slot": True,
                        "is_custom_base1": True,
                        "is_discovery_slot": False,
                        "is_empty": False,
                        "slot_type": "builtin",
                        "name": build_base1_slot_title(cid, steps_list, c_copy.get("name")),
                        "method_badge": str(c_copy.get("method_badge") or badge_code),
                        "order_mode": str(c_copy.get("order_mode") or "priority"),
                        "min_samples": int(c_copy.get("min_samples") or 5),
                        "max_cap": c_copy.get("max_cap"),
                        "steps": steps_list,
                    }
                continue
            if cid in ALL_BUILTIN_CHAIN_IDS:
                continue
            if cid in ALL_DISCOVERY_SLOT_IDS:
                mode_key, slot_num, _, badge_code = ALL_DISCOVERY_SLOT_IDS[cid]
                steps_list = list(c_copy.get("steps") or [])
                is_emp = bool(c_copy.get("is_empty", False)) or len(steps_list) == 0
                if is_emp:
                    if bool(c_copy.get("user_cleared", False)):
                        disc_by_id[cid] = build_empty_discovery_slot(cid)
                    else:
                        disc_by_id[cid] = build_default_discovery_slot(cid)
                else:
                    disc_by_id[cid] = {
                        "id": cid,
                        "timeframe": mode_key,
                        "gematria_mode": mode_key,
                        "locked_builtin": False,
                        "is_discovery_slot": True,
                        "discovery_slot": slot_num,
                        "is_empty": False,
                        "slot_type": f"discovery_{slot_num}",
                        "name": build_discovery_slot_title(cid, steps_list, c_copy.get("name")),
                        "method_badge": str(c_copy.get("method_badge") or badge_code),
                        "order_mode": str(c_copy.get("order_mode") or "priority"),
                        "min_samples": int(c_copy.get("min_samples") or 5),
                        "max_cap": c_copy.get("max_cap"),
                        "steps": steps_list,
                    }
                continue

            if cid in seen_custom:
                continue
            seen_custom.add(cid)
            ch_mode = normalize_gematria_mode(c_copy.get("gematria_mode") or c_copy.get("timeframe"))
            c_copy["timeframe"] = ch_mode
            c_copy["gematria_mode"] = ch_mode
            c_copy["locked_builtin"] = False
            c_copy["is_discovery_slot"] = False
            c_copy["is_empty"] = False
            c_copy["slot_type"] = "custom"
            c_copy["order_mode"] = str(c_copy.get("order_mode") or "priority")
            c_copy["min_samples"] = int(c_copy.get("min_samples") or 5)
            if ch_mode == "TRICODE":
                custom_tricode.append(c_copy)
            else:
                custom_fullname.append(c_copy)

        fullname_out: List[Dict[str, Any]] = copy.deepcopy(DEFAULT_FULLNAME_PRIORITY_CHAINS)
        if "nba-fullname-base-1" in base1_by_id:
            fullname_out[0] = base1_by_id["nba-fullname-base-1"]
        for slot_id, _, _, _ in DISCOVERY_SLOT_SPECS["FULL_NAME"]:
            fullname_out.append(disc_by_id.get(slot_id) or build_default_discovery_slot(slot_id))
        fullname_out.extend(custom_fullname)

        tricode_out: List[Dict[str, Any]] = copy.deepcopy(DEFAULT_TRICODE_PRIORITY_CHAINS)
        if "nba-tricode-base-1" in base1_by_id:
            tricode_out[0] = base1_by_id["nba-tricode-base-1"]
        for slot_id, _, _, _ in DISCOVERY_SLOT_SPECS["TRICODE"]:
            tricode_out.append(disc_by_id.get(slot_id) or build_default_discovery_slot(slot_id))
        tricode_out.extend(custom_tricode)

        return fullname_out + tricode_out

    def load_chains_state(self, timeframe: str = "FULL_NAME") -> Dict[str, Any]:
        from .smart_narrowing import build_virtual_ensemble_chains, resolve_ensemble_id_for_mode

        self.ensure_initialized()
        g_mode = normalize_gematria_mode(timeframe)
        with open(self.chains_file, "r", encoding="utf-8") as f:
            state = json.load(f)

        persisted_chains = self._normalize_and_order_chains(state.get("chains") or [])
        fn_chains = [c for c in persisted_chains if c["timeframe"] == "FULL_NAME"] + build_virtual_ensemble_chains("FULL_NAME")
        tr_chains = [c for c in persisted_chains if c["timeframe"] == "TRICODE"] + build_virtual_ensemble_chains("TRICODE")
        all_chains = fn_chains + tr_chains

        fn_active_raw = str(
            state.get("active_fullname_chain_id")
            or state.get("active_chain_id")
            or "ens_ref3_aligned"
        )
        fn_active_id = resolve_ensemble_id_for_mode(fn_active_raw, "FULL_NAME") or fn_active_raw
        fn_active = next((c for c in fn_chains if c["id"] == fn_active_id), fn_chains[0])

        tr_active_raw = str(
            state.get("active_tricode_chain_id")
            or state.get("active_weekly_chain_id")
            or "tricode_ens_ref3_aligned"
        )
        tr_active_id = resolve_ensemble_id_for_mode(tr_active_raw, "TRICODE") or tr_active_raw
        tr_active = next((c for c in tr_chains if c["id"] == tr_active_id), tr_chains[0])

        mode_chains = tr_chains if g_mode == "TRICODE" else fn_chains
        mode_active = tr_active if g_mode == "TRICODE" else fn_active

        return {
            "timeframe": g_mode,
            "gematria_mode": g_mode,
            "active_chain_id": mode_active["id"],
            "active_fullname_chain_id": fn_active["id"],
            "active_tricode_chain_id": tr_active["id"],
            "active_chain": mode_active,
            "chains": mode_chains,
            "all_chains": all_chains,
        }

    def save_chain_or_activate(
        self,
        chain_id: Optional[str] = None,
        name: Optional[str] = None,
        method_badge: Optional[str] = None,
        order_mode: Optional[str] = None,
        min_samples: Optional[int] = None,
        max_cap: Optional[int] = None,
        steps: Optional[List[Dict[str, Any]]] = None,
        reset_defaults: bool = False,
        delete_chain_id: Optional[str] = None,
        timeframe: str = "FULL_NAME",
    ) -> Dict[str, Any]:
        from .smart_narrowing import (
            ALL_BASE1_SLOT_IDS,
            ALL_BUILTIN_CHAIN_IDS,
            ALL_DISCOVERY_SLOT_IDS,
            ALL_ENSEMBLE_CHAIN_IDS,
            DEFAULT_FULLNAME_PRIORITY_CHAINS,
            DEFAULT_TRICODE_PRIORITY_CHAINS,
            ENSEMBLE_SPECS_BY_ID,
            PRIORITY_CHAINS_SCHEMA_VERSION,
            build_base1_slot_title,
            build_discovery_slot_title,
            build_empty_discovery_slot,
            resolve_base1_slot_for_mode,
            resolve_discovery_slot_for_mode,
            resolve_ensemble_id_for_mode,
        )

        g_mode = normalize_gematria_mode(timeframe)
        full_state = self.load_chains_state(timeframe=g_mode)
        all_chains: List[Dict[str, Any]] = list(full_state["all_chains"])
        fn_active_id = full_state["active_fullname_chain_id"]
        tr_active_id = full_state["active_tricode_chain_id"]

        if chain_id:
            ens_alias = resolve_ensemble_id_for_mode(chain_id, g_mode)
            if ens_alias:
                chain_id = ens_alias
            else:
                disc_alias = resolve_discovery_slot_for_mode(chain_id, g_mode)
                if disc_alias:
                    chain_id = disc_alias
                else:
                    base1_alias = resolve_base1_slot_for_mode(chain_id, g_mode)
                    if base1_alias:
                        chain_id = base1_alias

        if reset_defaults:
            other_mode_chains = [c for c in all_chains if c.get("timeframe") != g_mode and not c.get("is_ensemble")]
            normalized = self._normalize_and_order_chains(other_mode_chains)
            if g_mode == "TRICODE":
                tr_active_id = "tricode_ens_ref3_aligned"
            else:
                fn_active_id = "ens_ref3_aligned"
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_fullname_chain_id": fn_active_id,
                    "active_tricode_chain_id": tr_active_id,
                    "chains": normalized,
                },
            )
            return self.load_chains_state(timeframe=g_mode)

        if delete_chain_id:
            del_id = (
                resolve_discovery_slot_for_mode(delete_chain_id, g_mode)
                or resolve_base1_slot_for_mode(delete_chain_id, g_mode)
                or str(delete_chain_id).strip()
            )
            if del_id in ALL_BUILTIN_CHAIN_IDS or del_id in ALL_ENSEMBLE_CHAIN_IDS:
                raise ValueError("فرمول‌های پایه و توافقی قفل هستند و قابل حذف نمی‌باشند.")

            if del_id in ALL_DISCOVERY_SLOT_IDS:
                slot_mode, _, _, _ = ALL_DISCOVERY_SLOT_IDS[del_id]
                all_chains = [
                    build_empty_discovery_slot(del_id) if c["id"] == del_id else c
                    for c in all_chains
                ]
                if slot_mode == "TRICODE" and tr_active_id == del_id:
                    tr_active_id = DEFAULT_TRICODE_PRIORITY_CHAINS[0]["id"]
                elif slot_mode == "FULL_NAME" and fn_active_id == del_id:
                    fn_active_id = DEFAULT_FULLNAME_PRIORITY_CHAINS[0]["id"]
                eff_mode = slot_mode
            else:
                target_del = next((c for c in all_chains if c["id"] == del_id), None)
                if target_del and (target_del.get("locked_builtin") or target_del.get("is_ensemble")):
                    raise ValueError("فرمول قفل‌شده قابل حذف نمی‌باشد.")
                eff_mode = normalize_gematria_mode(target_del.get("timeframe") if target_del else g_mode)
                all_chains = [c for c in all_chains if c["id"] != del_id]

            normalized = self._normalize_and_order_chains(all_chains)
            rem_fn_ids = {c["id"] for c in normalized if c.get("timeframe") == "FULL_NAME"} | {
                eid for eid, esp in ENSEMBLE_SPECS_BY_ID.items() if esp["timeframe"] == "FULL_NAME"
            }
            rem_tr_ids = {c["id"] for c in normalized if c.get("timeframe") == "TRICODE"} | {
                eid for eid, esp in ENSEMBLE_SPECS_BY_ID.items() if esp["timeframe"] == "TRICODE"
            }
            if fn_active_id not in rem_fn_ids:
                fn_active_id = DEFAULT_FULLNAME_PRIORITY_CHAINS[0]["id"]
            if tr_active_id not in rem_tr_ids:
                tr_active_id = DEFAULT_TRICODE_PRIORITY_CHAINS[0]["id"]

            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_fullname_chain_id": fn_active_id,
                    "active_tricode_chain_id": tr_active_id,
                    "chains": normalized,
                },
            )
            return self.load_chains_state(timeframe=eff_mode)

        has_mutation = any(
            v is not None for v in (steps, name, method_badge, min_samples, order_mode, max_cap)
        )

        if chain_id and not has_mutation:
            target_ch = next((c for c in all_chains if c["id"] == chain_id), None)
            if target_ch is None:
                raise KeyError(f"فرمول اولویت '{chain_id}' یافت نشد.")
            eff_mode = normalize_gematria_mode(target_ch.get("timeframe") or g_mode)
            if eff_mode == "TRICODE":
                tr_active_id = chain_id
            else:
                fn_active_id = chain_id
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_fullname_chain_id": fn_active_id,
                    "active_tricode_chain_id": tr_active_id,
                    "chains": self._normalize_and_order_chains(all_chains),
                },
            )
            return self.load_chains_state(timeframe=eff_mode)

        # Dedicated locked Base 1 reference slot (`پایه ۱`) update with confirmation from UI / API
        if chain_id and chain_id in ALL_BASE1_SLOT_IDS:
            slot_mode, _, badge_code = ALL_BASE1_SLOT_IDS[chain_id]
            default_b1 = (
                DEFAULT_TRICODE_PRIORITY_CHAINS[0]
                if slot_mode == "TRICODE"
                else DEFAULT_FULLNAME_PRIORITY_CHAINS[0]
            )
            existing_b1 = next((c for c in all_chains if c["id"] == chain_id), None) or copy.deepcopy(default_b1)
            eff_steps = steps if steps is not None else list(existing_b1.get("steps") or [])
            if len(eff_steps) == 0:
                raise ValueError("فرمول پایه ۱ مرجع نمی‌تواند خالی باشد؛ حداقل ۱ ستون پیش‌بینی‌کننده لازم است.")
            updated_b1 = {
                "id": chain_id,
                "timeframe": slot_mode,
                "gematria_mode": slot_mode,
                "locked_builtin": True,
                "is_base1_slot": True,
                "is_custom_base1": True,
                "is_discovery_slot": False,
                "is_empty": False,
                "slot_type": "builtin",
                "name": build_base1_slot_title(chain_id, eff_steps, name),
                "method_badge": method_badge or existing_b1.get("method_badge") or badge_code,
                "order_mode": order_mode or existing_b1.get("order_mode") or "priority",
                "min_samples": int(
                    min_samples
                    if min_samples is not None
                    else (existing_b1.get("min_samples") or 5)
                ),
                "max_cap": (
                    (int(max_cap) if int(max_cap) > 0 else None)
                    if max_cap is not None
                    else existing_b1.get("max_cap")
                ),
                "steps": eff_steps,
            }
            all_chains = [updated_b1 if c["id"] == chain_id else c for c in all_chains]
            if slot_mode == "TRICODE":
                tr_active_id = chain_id
            else:
                fn_active_id = chain_id
            normalized = self._normalize_and_order_chains(all_chains)
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_fullname_chain_id": fn_active_id,
                    "active_tricode_chain_id": tr_active_id,
                    "chains": normalized,
                },
            )
            return self.load_chains_state(timeframe=slot_mode)

        if chain_id and (chain_id in ALL_BUILTIN_CHAIN_IDS or chain_id in ALL_ENSEMBLE_CHAIN_IDS):
            raise ValueError(
                "فرمول‌های پایه ۲ تا ۵ و توافقی قفل هستند؛ تغییرات را در «🔒 پایه ۱»، «فرمول کشف ۱»، «فرمول کشف ۲» یا «فرمول جدید» ذخیره کنید."
            )

        if chain_id and chain_id in ALL_DISCOVERY_SLOT_IDS:
            slot_mode, slot_num, _, badge_code = ALL_DISCOVERY_SLOT_IDS[chain_id]
            existing_slot = next((c for c in all_chains if c["id"] == chain_id), None) or build_empty_discovery_slot(chain_id)
            eff_steps = steps if steps is not None else list(existing_slot.get("steps") or [])
            if len(eff_steps) == 0:
                updated_slot = build_empty_discovery_slot(chain_id)
            else:
                updated_slot = {
                    "id": chain_id,
                    "timeframe": slot_mode,
                    "gematria_mode": slot_mode,
                    "locked_builtin": False,
                    "is_discovery_slot": True,
                    "discovery_slot": slot_num,
                    "is_empty": False,
                    "slot_type": f"discovery_{slot_num}",
                    "name": build_discovery_slot_title(chain_id, eff_steps, name),
                    "method_badge": method_badge or existing_slot.get("method_badge") or badge_code,
                    "order_mode": order_mode or existing_slot.get("order_mode") or "priority",
                    "min_samples": int(
                        min_samples
                        if min_samples is not None
                        else (existing_slot.get("min_samples") or 5)
                    ),
                    "max_cap": (
                        (int(max_cap) if int(max_cap) > 0 else None)
                        if max_cap is not None
                        else existing_slot.get("max_cap")
                    ),
                    "steps": eff_steps,
                }
            all_chains = [updated_slot if c["id"] == chain_id else c for c in all_chains]
            if slot_mode == "TRICODE":
                tr_active_id = chain_id
            else:
                fn_active_id = chain_id
            normalized = self._normalize_and_order_chains(all_chains)
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_fullname_chain_id": fn_active_id,
                    "active_tricode_chain_id": tr_active_id,
                    "chains": normalized,
                },
            )
            return self.load_chains_state(timeframe=slot_mode)

        prefix = "custom-tri" if g_mode == "TRICODE" else "custom-fn"
        cid = chain_id or f"{prefix}-{uuid.uuid4().hex[:6]}"
        existing = next((c for c in all_chains if c["id"] == cid), None)
        if existing:
            if existing.get("locked_builtin"):
                raise ValueError("فرمول پایه قفل است و قابل بازنویسی نمی‌باشد.")
            eff_mode = normalize_gematria_mode(existing.get("timeframe") or g_mode)
            if name is not None:
                existing["name"] = name
            if method_badge is not None:
                existing["method_badge"] = method_badge
            if order_mode is not None:
                existing["order_mode"] = order_mode
            if min_samples is not None:
                existing["min_samples"] = int(min_samples)
            if max_cap is not None:
                existing["max_cap"] = int(max_cap) if int(max_cap) > 0 else None
            if steps is not None:
                existing["steps"] = steps
        else:
            eff_mode = g_mode
            custom_count = sum(
                1 for c in all_chains if c.get("slot_type") == "custom" and c.get("timeframe") == eff_mode
            )
            mode_tag = "TRICODE" if eff_mode == "TRICODE" else "FULL_NAME"
            new_ch = {
                "id": cid,
                "timeframe": eff_mode,
                "gematria_mode": eff_mode,
                "locked_builtin": False,
                "is_discovery_slot": False,
                "is_empty": False,
                "slot_type": "custom",
                "name": (name or "").strip() or f"فرمول سفارشی {custom_count + 1} ({mode_tag})",
                "method_badge": method_badge or f"USER-{mode_tag}",
                "order_mode": order_mode or "priority",
                "min_samples": int(min_samples if min_samples is not None else 5),
                "max_cap": (int(max_cap) if int(max_cap) > 0 else None) if max_cap is not None else None,
                "steps": steps or [],
            }
            all_chains.append(new_ch)

        if eff_mode == "TRICODE":
            tr_active_id = cid
        else:
            fn_active_id = cid

        normalized = self._normalize_and_order_chains(all_chains)
        self._write_json_atomic(
            self.chains_file,
            {
                "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                "active_fullname_chain_id": fn_active_id,
                "active_tricode_chain_id": tr_active_id,
                "chains": normalized,
            },
        )
        return self.load_chains_state(timeframe=eff_mode)
