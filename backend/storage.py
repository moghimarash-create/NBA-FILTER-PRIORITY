"""
Persistent profile, 5-mode isolated Parquet caches (`/app/data/nba_*.parquet`),
and 5-mode isolated Priority Chain JSON slots (`/app/data/priority_chains_*.json`)
storage manager on `/app/data` for NBA-FILTER-PRIORITY.
"""
from __future__ import annotations

import copy
import datetime
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .asset_config import (
    ASSET_CODE,
    CORE_PROFILE_IDS,
    DATASET_MODE_SPECS,
    DATASET_MODES,
    DEFAULT_DATASET_MODE,
    DEFAULT_DECISION_ENGINE_MODE,
    DEFAULT_FULLNAME_SHEET_TAB,
    DEFAULT_GOOGLE_SHEET_URL,
    DEFAULT_PLAYER_J1_SHEET_TAB,
    DEFAULT_PROFILE_ID,
    DEFAULT_SCENARIO_B_SHEET_TAB,
    DEFAULT_SCENARIO_C_SHEET_TAB,
    DEFAULT_TRICODE_SHEET_TAB,
    DatasetMode,
    DecisionEngineMode,
    is_differential_mode,
    mode_to_profile_id,
    normalize_dataset_mode,
    normalize_decision_engine_mode,
    normalize_gematria_mode,
    profile_id_to_mode,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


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


def _build_default_profile_for_mode(mode: DatasetMode) -> Dict[str, Any]:
    spec = DATASET_MODE_SPECS[mode]
    return {
        "id": spec["profile_id"],
        "name": spec["name"],
        "symbol": ASSET_CODE,
        "dataset_mode": mode,
        "gematria_mode": mode,
        "is_differential": bool(spec["is_differential"]),
        "spreadsheet_url": DEFAULT_GOOGLE_SHEET_URL,
        "spreadsheet_id": "",
        "sheet_tab": spec["primary_tab"],
        "gid": spec["primary_gid"],
        "fallback_tab": spec["fallback_tab"],
        "fallback_gid": spec["fallback_gid"],
        "auto_sync_sheets": False,
        "is_default": bool(spec["is_default"]),
        "created_at": "2026-12-26T00:00:00+00:00",
        "last_synced_at": None,
        "last_sync_source": None,
    }


DEFAULT_CORE_PROFILES: Dict[DatasetMode, Dict[str, Any]] = {
    m: _build_default_profile_for_mode(m) for m in DATASET_MODES
}

DEFAULT_SHEETS_CONFIG: Dict[str, Any] = {
    "spreadsheet_url": DEFAULT_GOOGLE_SHEET_URL,
    "spreadsheet_id": "",
    "player_j1_tab": DEFAULT_PLAYER_J1_SHEET_TAB,
    "scenario_c_tab": DEFAULT_SCENARIO_C_SHEET_TAB,
    "scenario_b_tab": DEFAULT_SCENARIO_B_SHEET_TAB,
    "fullname_tab": DEFAULT_FULLNAME_SHEET_TAB,
    "tricode_tab": DEFAULT_TRICODE_SHEET_TAB,
    "tabs": {
        m: {
            "primary_tab": DATASET_MODE_SPECS[m]["primary_tab"],
            "primary_gid": DATASET_MODE_SPECS[m]["primary_gid"],
            "fallback_tab": DATASET_MODE_SPECS[m]["fallback_tab"],
            "fallback_gid": DATASET_MODE_SPECS[m]["fallback_gid"],
        }
        for m in DATASET_MODES
    },
    "auto_sync_sheets": False,
    "last_synced_at": None,
    "last_sync_source": None,
    "per_mode_sync": {},
}

_MODE_TAB_KEY_MAP: Dict[DatasetMode, str] = {
    "PLAYER_J1": "player_j1_tab",
    "SCENARIO_C": "scenario_c_tab",
    "SCENARIO_B": "scenario_b_tab",
    "FULL_NAME": "fullname_tab",
    "TRICODE": "tricode_tab",
}


class StorageManager:
    """
    Manages persistent JSON configs (`/app/data/sheets_config.json`, `profiles.json`,
    5 isolated `priority_chains_<mode>.json` files, `decision_engine_config.json`) and
    5 isolated Parquet datasets (`/app/data/nba_<mode>.parquet`).
    """

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = data_dir or resolve_data_dir()
        self.datasets_dir = self.data_dir / "datasets"
        self.sheets_config_file = self.data_dir / "sheets_config.json"
        self.gates_config_file = self.data_dir / "signal_gates_config.json"
        self.decision_engine_file = self.data_dir / "decision_engine_config.json"
        self.profiles_file = self.data_dir / "profiles.json"
        self.last_orphan_cleanup: Dict[str, Any] = {
            "removed_files": [],
            "protected_active_files": [],
        }
        self.ensure_initialized()

    def mode_chains_file(self, mode: str) -> Path:
        """Return isolated formula slots JSON path on `/app/data/` for a single DatasetMode."""
        m = normalize_dataset_mode(mode)
        slug = DATASET_MODE_SPECS[m]["slug"]
        return self.data_dir / f"priority_chains_{slug}.json"

    def parquet_path(self, profile_id_or_mode: str) -> Path:
        """
        Store each of the 5 core DatasetModes in its own isolated Parquet file on `/app/data/`:
          - `nba_player_j1.parquet`
          - `nba_scenario_c.parquet`
          - `nba_scenario_b.parquet`
          - `nba_fullname.parquet`
          - `nba_tricode.parquet`
        Custom user-created profiles are stored under `/app/data/datasets/<slug>.parquet`.
        """
        raw = str(profile_id_or_mode or "").strip()
        up = raw.upper().replace("-", "_")
        if up in DATASET_MODES:
            pid = mode_to_profile_id(up)
            return self.data_dir / f"{pid}.parquet"
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", raw.lower())
        if safe_id in CORE_PROFILE_IDS:
            return self.data_dir / f"{safe_id}.parquet"
        for m, spec in DATASET_MODE_SPECS.items():
            if safe_id in (spec["slug"], f"nba_{spec['slug']}"):
                return self.data_dir / f"{spec['profile_id']}.parquet"
        return self.datasets_dir / f"{safe_id}.parquet"

    def ensure_initialized(self) -> None:
        from .nba_autopsy_gates import DEFAULT_SIGNAL_GATES_CONFIG
        from .smart_narrowing import (
            DISCOVERY_SLOT_SPECS,
            PRIORITY_CHAINS_SCHEMA_VERSION,
        )

        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.datasets_dir.mkdir(parents=True, exist_ok=True)

        if not self.sheets_config_file.exists():
            self._write_json_atomic(self.sheets_config_file, copy.deepcopy(DEFAULT_SHEETS_CONFIG))

        if not self.gates_config_file.exists():
            self._write_json_atomic(self.gates_config_file, copy.deepcopy(DEFAULT_SIGNAL_GATES_CONFIG))

        if not self.decision_engine_file.exists():
            self._write_json_atomic(
                self.decision_engine_file,
                {
                    "decision_engine_mode": DEFAULT_DECISION_ENGINE_MODE,
                    "updated_at": "2026-12-29T00:00:00+00:00",
                },
            )

        if not self.profiles_file.exists():
            self._write_json_atomic(
                self.profiles_file,
                {
                    "active_profile_id": DEFAULT_PROFILE_ID,
                    "auto_sync_sheets": False,
                    "profiles": [copy.deepcopy(DEFAULT_CORE_PROFILES[m]) for m in DATASET_MODES],
                },
            )
        else:
            try:
                with open(self.profiles_file, "r", encoding="utf-8") as f:
                    p_state = json.load(f)
                profs = list(p_state.get("profiles") or [])
                by_id: Dict[str, Dict[str, Any]] = {str(p.get("id") or ""): p for p in profs if p.get("id")}
                had_player_j1 = DATASET_MODE_SPECS["PLAYER_J1"]["profile_id"] in by_id
                changed = False

                ordered_core: List[Dict[str, Any]] = []
                for m in DATASET_MODES:
                    spec = DATASET_MODE_SPECS[m]
                    pid = spec["profile_id"]
                    if pid in by_id:
                        p_obj = by_id.pop(pid)
                        if not str(p_obj.get("sheet_tab") or "").strip():
                            p_obj["sheet_tab"] = spec["primary_tab"]
                            changed = True
                        if p_obj.get("dataset_mode") != m or p_obj.get("gematria_mode") != m:
                            p_obj["dataset_mode"] = m
                            p_obj["gematria_mode"] = m
                            changed = True
                        p_obj["is_differential"] = bool(spec["is_differential"])
                        p_obj["is_default"] = bool(spec["is_default"])
                        p_obj.setdefault("gid", spec["primary_gid"])
                        p_obj.setdefault("fallback_tab", spec["fallback_tab"])
                        p_obj.setdefault("fallback_gid", spec["fallback_gid"])
                        ordered_core.append(p_obj)
                    else:
                        ordered_core.append(copy.deepcopy(DEFAULT_CORE_PROFILES[m]))
                        changed = True

                custom_rest = [p for p in profs if str(p.get("id") or "") in by_id]
                merged_profs = ordered_core + custom_rest
                if [p.get("id") for p in merged_profs] != [p.get("id") for p in profs]:
                    changed = True

                if not had_player_j1:
                    p_state["active_profile_id"] = DEFAULT_PROFILE_ID
                    changed = True

                if changed:
                    p_state["profiles"] = merged_profs
                    p_state.setdefault("auto_sync_sheets", False)
                    self._write_json_atomic(self.profiles_file, p_state)
            except Exception:
                self._write_json_atomic(
                    self.profiles_file,
                    {
                        "active_profile_id": DEFAULT_PROFILE_ID,
                        "auto_sync_sheets": False,
                        "profiles": [copy.deepcopy(DEFAULT_CORE_PROFILES[m]) for m in DATASET_MODES],
                    },
                )

        for m in DATASET_MODES:
            spec = DATASET_MODE_SPECS[m]
            m_file = self.mode_chains_file(m)
            default_ens = spec["default_ensemble_id"]
            if not m_file.exists():
                seeded_m = self._normalize_and_order_mode_chains(m, [])
                self._write_json_atomic(
                    m_file,
                    {
                        "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                        "dataset_mode": m,
                        "active_chain_id": default_ens,
                        "chains": seeded_m,
                    },
                )
            else:
                try:
                    with open(m_file, "r", encoding="utf-8") as f:
                        c_state = json.load(f)
                    cur_ver = int(c_state.get("schema_version", 1))
                    raw_chains = c_state.get("chains") or []
                    existing_ids = {str(c.get("id") or "") for c in raw_chains}
                    req_disc_ids = {sid for (sid, _, _, _) in DISCOVERY_SLOT_SPECS[m]}
                    missing_disc = req_disc_ids - existing_ids
                    if cur_ver < PRIORITY_CHAINS_SCHEMA_VERSION or missing_disc:
                        merged = self._normalize_and_order_mode_chains(m, raw_chains)
                        act_id = str(c_state.get("active_chain_id") or default_ens)
                        self._write_json_atomic(
                            m_file,
                            {
                                "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                                "dataset_mode": m,
                                "active_chain_id": act_id,
                                "chains": merged,
                            },
                        )
                except Exception:
                    seeded_m = self._normalize_and_order_mode_chains(m, [])
                    self._write_json_atomic(
                        m_file,
                        {
                            "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                            "dataset_mode": m,
                            "active_chain_id": default_ens,
                            "chains": seeded_m,
                        },
                    )

        self.cleanup_orphan_legacy_files()

    def cleanup_orphan_legacy_files(self) -> Dict[str, Any]:
        """
        Safely remove ONLY verified pre-5-tab orphan single-slot cache/formula files
        (`priority_chains.json`, `saved_formulas.json`, orphan unreferenced single-slot parquets,
        and `/tmp/readonly_*` temp files) while strictly protecting:
          - All 5 active Parquet datasets (`nba_<slug>.parquet`) + any active custom profile Parquet
          - All 5 active formula chain files (`priority_chains_<slug>.json`)
          - All active config/state/credential files (`sheets_config.json`, `profiles.json`,
            `decision_engine_config.json`, `signal_gates_config.json`, `nba_results_sync_status.json`,
            and any service-account / credential / secret file).
        """
        protected_names: set[str] = {
            "sheets_config.json",
            "profiles.json",
            "decision_engine_config.json",
            "signal_gates_config.json",
            "nba_results_sync_status.json",
        }
        all_5_chains_ready = True
        for m in DATASET_MODES:
            cf = self.mode_chains_file(m)
            protected_names.add(cf.name)
            if not cf.exists():
                all_5_chains_ready = False
            protected_names.add(f"{DATASET_MODE_SPECS[m]['profile_id']}.parquet")

        active_custom_parquets: set[str] = set()
        if self.profiles_file.exists():
            try:
                with open(self.profiles_file, "r", encoding="utf-8") as f:
                    p_state = json.load(f)
                for p in p_state.get("profiles") or []:
                    pid = str(p.get("id") or "").strip()
                    if pid and pid not in CORE_PROFILE_IDS:
                        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", pid.lower())
                        active_custom_parquets.add(f"{safe_id}.parquet")
            except Exception:
                pass

        removed: List[str] = list(self.last_orphan_cleanup.get("removed_files") or [])

        def _is_credential_like(fname: str) -> bool:
            low = fname.lower()
            return low.startswith(".") or any(
                kw in low for kw in ("service_account", "credential", "secret", "token", "auth", "key")
            )

        # 1. Explicit legacy single-slot JSON files in data_dir
        legacy_json_candidates = ["saved_formulas.json"]
        if all_5_chains_ready:
            legacy_json_candidates.append("priority_chains.json")
        for leg_name in legacy_json_candidates:
            p_leg = self.data_dir / leg_name
            if p_leg.exists() and p_leg.is_file() and leg_name not in protected_names and not _is_credential_like(leg_name):
                try:
                    p_leg.unlink()
                    if leg_name not in removed:
                        removed.append(leg_name)
                except OSError:
                    pass

        # 2. Orphan legacy single-slot .parquet files in data_dir or datasets_dir
        for pq_cand in list(self.data_dir.glob("*.parquet")):
            if (
                pq_cand.name not in protected_names
                and pq_cand.name not in active_custom_parquets
                and not _is_credential_like(pq_cand.name)
            ):
                try:
                    pq_cand.unlink()
                    if pq_cand.name not in removed:
                        removed.append(pq_cand.name)
                except OSError:
                    pass

        if self.datasets_dir.exists():
            for ds_pq in list(self.datasets_dir.glob("*.parquet")):
                if ds_pq.name not in active_custom_parquets and ds_pq.name not in protected_names:
                    try:
                        ds_pq.unlink()
                        rel_n = f"datasets/{ds_pq.name}"
                        if rel_n not in removed:
                            removed.append(rel_n)
                    except OSError:
                        pass

        # 3. Clean temporary research `/tmp/readonly_*` artifacts if any exist
        tmp_dir = Path("/tmp")
        if tmp_dir.exists():
            for tmp_ro in list(tmp_dir.glob("readonly_*")):
                if tmp_ro.is_file():
                    try:
                        tmp_ro.unlink()
                        t_name = f"/tmp/{tmp_ro.name}"
                        if t_name not in removed:
                            removed.append(t_name)
                    except OSError:
                        pass

        present_protected = sorted(
            p.name for p in self.data_dir.iterdir() if p.is_file() and (p.name in protected_names or _is_credential_like(p.name))
        )
        self.last_orphan_cleanup = {
            "removed_files": removed,
            "protected_active_files": present_protected,
        }
        return self.last_orphan_cleanup

    @staticmethod
    def _write_json_atomic(target: Path, data: Any) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, target)

    # ---- Persistent 5-Mode Google Sheets Config (`/app/data/sheets_config.json`) ----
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
        if not url and not sp_id:
            env_sheet = (
                os.environ.get("GOOGLE_SHEET_URL", "").strip()
                or os.environ.get("GOOGLE_SPREADSHEET_ID", "").strip()
                or os.environ.get("NBA_SPREADSHEET_ID", "").strip()
            )
            if env_sheet:
                url = env_sheet

        if url and not sp_id:
            try:
                from .ingestion import parse_spreadsheet_id_and_gid

                sp_id, _ = parse_spreadsheet_id_and_gid(url)
            except Exception:
                sp_id = ""
        elif sp_id and not url:
            url = f"https://docs.google.com/spreadsheets/d/{sp_id}/edit"

        raw_tabs = raw.get("tabs") if isinstance(raw.get("tabs"), dict) else {}
        tabs_out: Dict[str, Dict[str, str]] = {}
        flat_tab_fields: Dict[str, str] = {}
        for m in DATASET_MODES:
            spec = DATASET_MODE_SPECS[m]
            t_key = _MODE_TAB_KEY_MAP[m]
            m_ov = raw_tabs.get(m) if isinstance(raw_tabs.get(m), dict) else {}
            p_tab = (
                str(raw.get(t_key) or m_ov.get("primary_tab") or spec["primary_tab"]).strip()
                or spec["primary_tab"]
            )
            p_gid = str(m_ov.get("primary_gid") or spec["primary_gid"]).strip() or spec["primary_gid"]
            fb_tab = str(m_ov.get("fallback_tab") or spec["fallback_tab"]).strip() or spec["fallback_tab"]
            fb_gid = str(m_ov.get("fallback_gid") or spec["fallback_gid"]).strip() or spec["fallback_gid"]
            flat_tab_fields[t_key] = p_tab
            tabs_out[m] = {
                "primary_tab": p_tab,
                "primary_gid": p_gid,
                "fallback_tab": fb_tab,
                "fallback_gid": fb_gid,
            }

        return {
            "spreadsheet_url": url,
            "spreadsheet_id": sp_id,
            **flat_tab_fields,
            "tabs": tabs_out,
            "auto_sync_sheets": False,
            "last_synced_at": raw.get("last_synced_at"),
            "last_sync_source": raw.get("last_sync_source"),
            "per_mode_sync": raw.get("per_mode_sync") if isinstance(raw.get("per_mode_sync"), dict) else {},
        }

    def save_sheets_config(
        self,
        spreadsheet_url: str,
        fullname_tab: Optional[str] = None,
        tricode_tab: Optional[str] = None,
        player_j1_tab: Optional[str] = None,
        scenario_c_tab: Optional[str] = None,
        scenario_b_tab: Optional[str] = None,
        tab_overrides: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        from .ingestion import parse_spreadsheet_id_and_gid

        cur = self.load_sheets_config()
        clean_url = (spreadsheet_url or "").strip()
        if clean_url:
            sp_id, _ = parse_spreadsheet_id_and_gid(clean_url)
        else:
            sp_id = ""

        explicit_by_mode: Dict[DatasetMode, Optional[str]] = {
            "PLAYER_J1": player_j1_tab,
            "SCENARIO_C": scenario_c_tab,
            "SCENARIO_B": scenario_b_tab,
            "FULL_NAME": fullname_tab,
            "TRICODE": tricode_tab,
        }
        if tab_overrides:
            for k, v in tab_overrides.items():
                if v and str(v).strip():
                    explicit_by_mode[normalize_dataset_mode(k)] = str(v).strip()

        tabs_out = copy.deepcopy(cur.get("tabs") or {})
        flat_fields: Dict[str, str] = {}
        for m in DATASET_MODES:
            spec = DATASET_MODE_SPECS[m]
            t_key = _MODE_TAB_KEY_MAP[m]
            chosen = (explicit_by_mode.get(m) or cur.get(t_key) or spec["primary_tab"]).strip() or spec["primary_tab"]
            flat_fields[t_key] = chosen
            tabs_out[m] = {
                "primary_tab": chosen,
                "primary_gid": spec["primary_gid"],
                "fallback_tab": spec["fallback_tab"],
                "fallback_gid": spec["fallback_gid"],
            }

        updated_cfg = {
            "spreadsheet_url": clean_url,
            "spreadsheet_id": sp_id,
            **flat_fields,
            "tabs": tabs_out,
            "auto_sync_sheets": False,
            "last_synced_at": cur.get("last_synced_at"),
            "last_sync_source": cur.get("last_sync_source"),
            "per_mode_sync": cur.get("per_mode_sync") or {},
        }
        self._write_json_atomic(self.sheets_config_file, updated_cfg)

        with open(self.profiles_file, "r", encoding="utf-8") as f:
            p_state = json.load(f)
        for p in p_state.get("profiles") or []:
            pid = str(p.get("id") or "")
            if pid in CORE_PROFILE_IDS:
                m = profile_id_to_mode(pid)
                t_key = _MODE_TAB_KEY_MAP[m]
                p["spreadsheet_url"] = clean_url
                p["spreadsheet_id"] = sp_id
                p["sheet_tab"] = flat_fields[t_key]
                p["auto_sync_sheets"] = False
        self._write_json_atomic(self.profiles_file, p_state)
        return updated_cfg

    def update_sheets_sync_meta(
        self,
        source: str,
        mode: Optional[str] = None,
        mode_summary: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        cfg = self.load_sheets_config()
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        cfg["last_synced_at"] = now_iso
        cfg["last_sync_source"] = source
        if mode:
            m = normalize_dataset_mode(mode)
            per_mode = dict(cfg.get("per_mode_sync") or {})
            per_mode[m] = {
                "last_synced_at": now_iso,
                "source": source,
                **(mode_summary or {}),
            }
            cfg["per_mode_sync"] = per_mode
        self._write_json_atomic(self.sheets_config_file, cfg)
        return cfg

    # ---- Persistent Decision Engine Mode (`/app/data/decision_engine_config.json`) ----
    def load_decision_engine_mode(self) -> DecisionEngineMode:
        self.ensure_initialized()
        try:
            with open(self.decision_engine_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                return normalize_decision_engine_mode(raw.get("decision_engine_mode"))
        except Exception:
            pass
        return DEFAULT_DECISION_ENGINE_MODE

    def save_decision_engine_mode(self, raw_mode: Optional[str]) -> Dict[str, Any]:
        mode = normalize_decision_engine_mode(raw_mode)
        payload = {
            "decision_engine_mode": mode,
            "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self._write_json_atomic(self.decision_engine_file, payload)
        return payload

    # ---- Persistent Signal Gates Config (`/app/data/signal_gates_config.json`) ----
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

    # ---- Profiles (All 5 Core Modes + Optional User Custom Profiles) ----
    def load_profiles_state(self) -> Dict[str, Any]:
        self.ensure_initialized()
        sheets_cfg = self.load_sheets_config()
        with open(self.profiles_file, "r", encoding="utf-8") as f:
            state = json.load(f)
        profiles = state.get("profiles") or [copy.deepcopy(DEFAULT_CORE_PROFILES[m]) for m in DATASET_MODES]
        active_id = state.get("active_profile_id") or DEFAULT_PROFILE_ID
        if not any(p["id"] == active_id for p in profiles):
            active_id = profiles[0]["id"]
        for p in profiles:
            pid = str(p.get("id") or "")
            if pid in CORE_PROFILE_IDS:
                m = profile_id_to_mode(pid)
                spec = DATASET_MODE_SPECS[m]
                t_key = _MODE_TAB_KEY_MAP[m]
                if sheets_cfg["spreadsheet_url"]:
                    p["spreadsheet_url"] = sheets_cfg["spreadsheet_url"]
                    p["spreadsheet_id"] = sheets_cfg["spreadsheet_id"]
                p["sheet_tab"] = sheets_cfg.get(t_key) or p.get("sheet_tab") or spec["primary_tab"]
                p["gid"] = p.get("gid") or spec["primary_gid"]
                p["fallback_tab"] = spec["fallback_tab"]
                p["fallback_gid"] = spec["fallback_gid"]
                p["dataset_mode"] = m
                p["gematria_mode"] = m
                p["is_differential"] = bool(spec["is_differential"])
                p["short_label_fa"] = spec["short_label_fa"]
            else:
                inferred_m = normalize_gematria_mode(p.get("dataset_mode") or p.get("gematria_mode") or pid)
                p["dataset_mode"] = inferred_m
                p["gematria_mode"] = inferred_m
                p["is_differential"] = bool(DATASET_MODE_SPECS[inferred_m]["is_differential"])
            p["has_parquet"] = self.parquet_path(pid).exists()
            p["auto_sync_sheets"] = False
        return {
            "active_profile_id": active_id,
            "decision_engine_mode": self.load_decision_engine_mode(),
            "auto_sync_sheets": False,
            "sheets_config": sheets_cfg,
            "profiles": profiles,
        }

    def get_profile(self, profile_id: Optional[str] = None, mode: Optional[str] = None) -> Dict[str, Any]:
        state = self.load_profiles_state()
        if profile_id:
            norm_pid = profile_id.strip()
            up_pid = norm_pid.upper().replace("-", "_")
            if up_pid in DATASET_MODES:
                norm_pid = mode_to_profile_id(up_pid)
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
        raw = profile_id.strip()
        up = raw.upper().replace("-", "_")
        resolved_id = mode_to_profile_id(up) if up in DATASET_MODES else raw
        if not any(p["id"] == resolved_id for p in state["profiles"]):
            raise KeyError(f"پروفایل داده '{profile_id}' وجود ندارد.")
        with open(self.profiles_file, "r", encoding="utf-8") as f:
            disk_state = json.load(f)
        disk_state["active_profile_id"] = resolved_id
        self._write_json_atomic(self.profiles_file, disk_state)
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

        with open(self.profiles_file, "r", encoding="utf-8") as f:
            disk_state = json.load(f)
        profiles = disk_state.get("profiles") or [copy.deepcopy(DEFAULT_CORE_PROFILES[m]) for m in DATASET_MODES]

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
            gematria_mode
            or (existing.get("gematria_mode") if existing else None)
            or (profile_id_to_mode(slug) if slug in CORE_PROFILE_IDS else DEFAULT_DATASET_MODE)
        )

        if existing:
            existing["name"] = name.strip()
            existing["symbol"] = sym_clean
            existing["dataset_mode"] = g_mode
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
                "dataset_mode": g_mode,
                "gematria_mode": g_mode,
                "is_differential": bool(DATASET_MODE_SPECS[g_mode]["is_differential"]),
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

        disk_state["profiles"] = profiles
        disk_state["active_profile_id"] = slug
        self._write_json_atomic(self.profiles_file, disk_state)
        existing["has_parquet"] = self.parquet_path(slug).exists()
        return existing

    def update_profile_sync_meta(self, profile_id: str, source: str) -> None:
        with open(self.profiles_file, "r", encoding="utf-8") as f:
            disk_state = json.load(f)
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for p in disk_state.get("profiles") or []:
            if p["id"] == profile_id:
                p["last_synced_at"] = now_iso
                p["last_sync_source"] = source
                break
        self._write_json_atomic(self.profiles_file, disk_state)

    def delete_profile(self, profile_id: str) -> Dict[str, Any]:
        if profile_id in CORE_PROFILE_IDS:
            raise ValueError("۵ پروفایل اصلی بسکتبال NBA قفل هستند و قابل حذف نمی‌باشند.")
        with open(self.profiles_file, "r", encoding="utf-8") as f:
            disk_state = json.load(f)
        disk_state["profiles"] = [p for p in (disk_state.get("profiles") or []) if p["id"] != profile_id]
        if disk_state.get("active_profile_id") == profile_id:
            disk_state["active_profile_id"] = DEFAULT_PROFILE_ID
        self._write_json_atomic(self.profiles_file, disk_state)
        pq_path = self.parquet_path(profile_id)
        if pq_path.exists():
            pq_path.unlink()
        return self.load_profiles_state()

    # ---- Smart Priority Chains (Physically Isolated across 5 Mode JSON Files on `/app/data/`) ----
    @staticmethod
    def _sanitize_steps_for_mode(
        mode: DatasetMode,
        raw_steps: Optional[List[Dict[str, Any]]],
        *,
        strict_reject_blacklisted: bool = False,
    ) -> List[Dict[str, Any]]:
        from .schema import (
            DIFFERENTIAL_EXCLUDED_COL_KEYS,
            EXCLUDED_DISCOVERY_COLUMNS,
            resolve_column,
        )

        is_diff = is_differential_mode(mode)
        cleaned: List[Dict[str, Any]] = []
        for st in raw_steps or []:
            raw_ck = st.get("col_key")
            try:
                sp = resolve_column(raw_ck)
                ck = sp.col_key
            except Exception:
                ck = str(raw_ck or "").strip()
            if ck in EXCLUDED_DISCOVERY_COLUMNS:
                if strict_reject_blacklisted:
                    raise ValueError(
                        f"ستون مشتق پسینی '{ck}' (Step 4) در لیست سیاه دائمی قرار دارد و مجاز به ورود به هیچ زنجیره‌ای نیست."
                    )
                continue
            if is_diff and ck in DIFFERENTIAL_EXCLUDED_COL_KEYS:
                if strict_reject_blacklisted:
                    raise ValueError(
                        f"ستون '{ck}' در حالت تفاضلی '{mode}' مجاز نیست؛ از Net_BCD_Total استفاده کنید."
                    )
                continue
            cleaned.append(st)
        return cleaned

    @classmethod
    def _normalize_and_order_mode_chains(
        cls,
        mode: DatasetMode,
        raw_chains: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        from .smart_narrowing import (
            ALL_BASE1_SLOT_IDS,
            ALL_BUILTIN_CHAIN_IDS,
            ALL_DISCOVERY_SLOT_IDS,
            ALL_ENSEMBLE_CHAIN_IDS,
            DEFAULT_PRIORITY_CHAINS_BY_MODE,
            DISCOVERY_SLOT_SPECS,
            build_base1_slot_title,
            build_default_discovery_slot,
            build_discovery_slot_title,
            build_empty_discovery_slot,
        )

        m = normalize_dataset_mode(mode)
        spec_m = DATASET_MODE_SPECS[m]
        base1_slot_id = spec_m["base1_id"]

        base1_custom: Optional[Dict[str, Any]] = None
        disc_by_id: Dict[str, Dict[str, Any]] = {}
        custom_list: List[Dict[str, Any]] = []
        seen_custom: set[str] = set()

        for ch in raw_chains or []:
            c_copy = copy.deepcopy(ch)
            cid = str(c_copy.get("id") or "").strip()
            if not cid or cid in ALL_ENSEMBLE_CHAIN_IDS or c_copy.get("is_ensemble"):
                continue
            if cid in ALL_BASE1_SLOT_IDS:
                slot_mode, _, badge_code = ALL_BASE1_SLOT_IDS[cid]
                if slot_mode != m:
                    continue
                steps_list = cls._sanitize_steps_for_mode(m, list(c_copy.get("steps") or []))
                if bool(c_copy.get("is_custom_base1", False)) and len(steps_list) > 0:
                    base1_custom = {
                        "id": cid,
                        "timeframe": m,
                        "gematria_mode": m,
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
                slot_mode, slot_num, _, badge_code = ALL_DISCOVERY_SLOT_IDS[cid]
                if slot_mode != m:
                    continue
                steps_list = cls._sanitize_steps_for_mode(m, list(c_copy.get("steps") or []))
                is_emp = bool(c_copy.get("is_empty", False)) or len(steps_list) == 0
                if is_emp:
                    if bool(c_copy.get("user_cleared", False)):
                        disc_by_id[cid] = build_empty_discovery_slot(cid)
                    else:
                        disc_by_id[cid] = build_default_discovery_slot(cid)
                else:
                    disc_by_id[cid] = {
                        "id": cid,
                        "timeframe": m,
                        "gematria_mode": m,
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
            c_copy["timeframe"] = m
            c_copy["gematria_mode"] = m
            c_copy["locked_builtin"] = False
            c_copy["is_discovery_slot"] = False
            c_copy["is_empty"] = False
            c_copy["slot_type"] = "custom"
            c_copy["order_mode"] = str(c_copy.get("order_mode") or "priority")
            c_copy["min_samples"] = int(c_copy.get("min_samples") or 5)
            c_copy["steps"] = cls._sanitize_steps_for_mode(m, list(c_copy.get("steps") or []))
            custom_list.append(c_copy)

        mode_out: List[Dict[str, Any]] = copy.deepcopy(DEFAULT_PRIORITY_CHAINS_BY_MODE[m])
        if base1_custom is not None and mode_out and mode_out[0]["id"] == base1_slot_id:
            mode_out[0] = base1_custom
        for slot_id, _, _, _ in DISCOVERY_SLOT_SPECS[m]:
            mode_out.append(disc_by_id.get(slot_id) or build_default_discovery_slot(slot_id))
        mode_out.extend(custom_list)
        return mode_out

    def _load_single_mode_chains_bundle(self, mode: DatasetMode) -> Dict[str, Any]:
        from .smart_narrowing import build_virtual_ensemble_chains, resolve_ensemble_id_for_mode

        m = normalize_dataset_mode(mode)
        spec_m = DATASET_MODE_SPECS[m]
        m_file = self.mode_chains_file(m)
        try:
            with open(m_file, "r", encoding="utf-8") as f:
                state = json.load(f)
            if not isinstance(state, dict):
                state = {}
        except Exception:
            state = {}

        persisted = self._normalize_and_order_mode_chains(m, state.get("chains") or [])
        full_chains = persisted + build_virtual_ensemble_chains(m)
        raw_active = str(state.get("active_chain_id") or spec_m["default_ensemble_id"])
        resolved_active = resolve_ensemble_id_for_mode(raw_active, m) or raw_active
        active_obj = next(
            (c for c in full_chains if c["id"] == resolved_active),
            next((c for c in full_chains if c["id"] == spec_m["default_ensemble_id"]), full_chains[0]),
        )
        return {
            "mode": m,
            "persisted": persisted,
            "chains": full_chains,
            "active_chain_id": active_obj["id"],
            "active_chain": active_obj,
            "r1234_calibration": state.get("r1234_calibration") if isinstance(state.get("r1234_calibration"), dict) else None,
        }

    def load_mode_r1234_calibration(self, mode: str) -> Optional[Dict[str, Any]]:
        """Load cached Train-locked R1234 calibration parameters for `mode` from `/app/data/priority_chains_<slug>.json`."""
        m = normalize_dataset_mode(mode)
        m_file = self.mode_chains_file(m)
        try:
            with open(m_file, "r", encoding="utf-8") as f:
                state = json.load(f)
            if isinstance(state, dict) and isinstance(state.get("r1234_calibration"), dict):
                return copy.deepcopy(state["r1234_calibration"])
        except Exception:
            pass
        return None

    def save_mode_r1234_calibration(self, mode: str, calibration_payload: Dict[str, Any]) -> None:
        """Atomically persist Train-locked (`Game_Date_ET < 2026-10-01`) R1234 calibration & Tier U guard on `/app/data/`."""
        from .smart_narrowing import PRIORITY_CHAINS_SCHEMA_VERSION

        m = normalize_dataset_mode(mode)
        m_file = self.mode_chains_file(m)
        try:
            with open(m_file, "r", encoding="utf-8") as f:
                state = json.load(f)
            if not isinstance(state, dict):
                state = {}
        except Exception:
            state = {}
        state.setdefault("schema_version", PRIORITY_CHAINS_SCHEMA_VERSION)
        state["dataset_mode"] = m
        state["r1234_calibration"] = copy.deepcopy(calibration_payload)
        self._write_json_atomic(m_file, state)

    def get_mode_sync_freshness(self, mode: str, profile_id: Optional[str] = None) -> Dict[str, Any]:
        """Return exact last Google Sheets sync timestamp & tab metadata for `mode`."""
        m = normalize_dataset_mode(mode)
        sheets_cfg = self.load_sheets_config()
        per_mode = dict(sheets_cfg.get("per_mode_sync") or {})
        m_sync = dict(per_mode.get(m) or {})
        last_ts = m_sync.get("last_synced_at") or sheets_cfg.get("last_synced_at")
        last_src = m_sync.get("source") or sheets_cfg.get("last_sync_source")
        used_tab = m_sync.get("used_tab") or sheets_cfg.get(_MODE_TAB_KEY_MAP[m]) or DATASET_MODE_SPECS[m]["primary_tab"]
        if not last_ts:
            try:
                prof = self.get_profile(profile_id=profile_id, mode=m)
                last_ts = prof.get("last_synced_at")
                last_src = last_src or prof.get("last_sync_source")
            except Exception:
                pass
        return {
            "dataset_mode": m,
            "last_synced_at": last_ts,
            "last_sync_source": last_src,
            "sheet_tab": used_tab,
            "pre_tipoff_reminder_fa": (
                "۳۰ تا ۴۵ دقیقه پیش از شروع مسابقات، ابتدا راستر/مصدومان را در پایپ‌لاین بروزرسانی و سپس سینک شیت را بزنید"
            ),
        }

    def load_chains_state(self, timeframe: str = DEFAULT_DATASET_MODE) -> Dict[str, Any]:
        self.ensure_initialized()
        g_mode = normalize_dataset_mode(timeframe)

        bundles: Dict[DatasetMode, Dict[str, Any]] = {
            m: self._load_single_mode_chains_bundle(m) for m in DATASET_MODES
        }
        all_chains: List[Dict[str, Any]] = []
        active_by_mode: Dict[str, str] = {}
        for m in DATASET_MODES:
            all_chains.extend(bundles[m]["chains"])
            active_by_mode[m] = bundles[m]["active_chain_id"]

        cur_bundle = bundles[g_mode]
        return {
            "timeframe": g_mode,
            "dataset_mode": g_mode,
            "gematria_mode": g_mode,
            "active_chain_id": cur_bundle["active_chain_id"],
            "active_by_mode": active_by_mode,
            "active_player_j1_chain_id": bundles["PLAYER_J1"]["active_chain_id"],
            "active_scenario_c_chain_id": bundles["SCENARIO_C"]["active_chain_id"],
            "active_scenario_b_chain_id": bundles["SCENARIO_B"]["active_chain_id"],
            "active_fullname_chain_id": bundles["FULL_NAME"]["active_chain_id"],
            "active_tricode_chain_id": bundles["TRICODE"]["active_chain_id"],
            "active_chain": cur_bundle["active_chain"],
            "chains": cur_bundle["chains"],
            "all_chains": all_chains,
            "r1234_calibration": cur_bundle.get("r1234_calibration"),
        }

    def _save_single_mode_chains_file(
        self,
        mode: DatasetMode,
        active_chain_id: str,
        chains: List[Dict[str, Any]],
        r1234_calibration: Optional[Dict[str, Any]] = None,
    ) -> None:
        from .smart_narrowing import PRIORITY_CHAINS_SCHEMA_VERSION

        m = normalize_dataset_mode(mode)
        normalized = self._normalize_and_order_mode_chains(m, chains)
        payload: Dict[str, Any] = {
            "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
            "dataset_mode": m,
            "active_chain_id": active_chain_id,
            "chains": normalized,
        }
        if r1234_calibration is not None:
            payload["r1234_calibration"] = copy.deepcopy(r1234_calibration)
        self._write_json_atomic(self.mode_chains_file(m), payload)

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
        timeframe: str = DEFAULT_DATASET_MODE,
    ) -> Dict[str, Any]:
        from .smart_narrowing import (
            ALL_BASE1_SLOT_IDS,
            ALL_BUILTIN_CHAIN_IDS,
            ALL_DISCOVERY_SLOT_IDS,
            ALL_ENSEMBLE_CHAIN_IDS,
            DEFAULT_PRIORITY_CHAINS_BY_MODE,
            ENSEMBLE_SPECS_BY_ID,
            build_base1_slot_title,
            build_discovery_slot_title,
            build_empty_discovery_slot,
            resolve_base1_slot_for_mode,
            resolve_discovery_slot_for_mode,
            resolve_ensemble_id_for_mode,
        )

        self.ensure_initialized()
        g_mode = normalize_dataset_mode(timeframe)

        if chain_id:
            # Determine if chain_id explicitly belongs to a known mode slot/ensemble
            if chain_id in ENSEMBLE_SPECS_BY_ID:
                g_mode = normalize_dataset_mode(ENSEMBLE_SPECS_BY_ID[chain_id]["timeframe"])
            elif chain_id in ALL_DISCOVERY_SLOT_IDS:
                g_mode = normalize_dataset_mode(ALL_DISCOVERY_SLOT_IDS[chain_id][0])
            elif chain_id in ALL_BASE1_SLOT_IDS:
                g_mode = normalize_dataset_mode(ALL_BASE1_SLOT_IDS[chain_id][0])
            else:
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

        spec_m = DATASET_MODE_SPECS[g_mode]
        if steps is not None:
            steps = self._sanitize_steps_for_mode(g_mode, steps, strict_reject_blacklisted=True)
        bundle = self._load_single_mode_chains_bundle(g_mode)
        mode_chains: List[Dict[str, Any]] = list(bundle["chains"])
        mode_active_id: str = str(bundle["active_chain_id"])

        if reset_defaults:
            self._save_single_mode_chains_file(
                g_mode,
                active_chain_id=spec_m["default_ensemble_id"],
                chains=[],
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
                slot_mode_str, _, _, _ = ALL_DISCOVERY_SLOT_IDS[del_id]
                eff_mode = normalize_dataset_mode(slot_mode_str)
                b_eff = self._load_single_mode_chains_bundle(eff_mode)
                upd_chains = [
                    build_empty_discovery_slot(del_id) if c["id"] == del_id else c
                    for c in b_eff["persisted"]
                ]
                act_eff = b_eff["active_chain_id"]
                if act_eff == del_id:
                    act_eff = DEFAULT_PRIORITY_CHAINS_BY_MODE[eff_mode][0]["id"]
                self._save_single_mode_chains_file(eff_mode, act_eff, upd_chains)
                return self.load_chains_state(timeframe=eff_mode)

            # Custom chain deletion: locate which mode owns it (starting with g_mode)
            target_mode = g_mode
            target_bundle = bundle
            target_del = next((c for c in bundle["chains"] if c["id"] == del_id), None)
            if target_del is None:
                for m_cand in DATASET_MODES:
                    b_cand = self._load_single_mode_chains_bundle(m_cand)
                    found = next((c for c in b_cand["chains"] if c["id"] == del_id), None)
                    if found is not None:
                        target_mode = m_cand
                        target_bundle = b_cand
                        target_del = found
                        break
            if target_del and (target_del.get("locked_builtin") or target_del.get("is_ensemble")):
                raise ValueError("فرمول قفل‌شده قابل حذف نمی‌باشد.")

            rem_persisted = [c for c in target_bundle["persisted"] if c["id"] != del_id]
            valid_ids = {c["id"] for c in self._normalize_and_order_mode_chains(target_mode, rem_persisted)} | {
                eid for eid, esp in ENSEMBLE_SPECS_BY_ID.items() if esp["timeframe"] == target_mode
            }
            act_eff = target_bundle["active_chain_id"]
            if act_eff not in valid_ids:
                act_eff = DEFAULT_PRIORITY_CHAINS_BY_MODE[target_mode][0]["id"]
            self._save_single_mode_chains_file(target_mode, act_eff, rem_persisted)
            return self.load_chains_state(timeframe=target_mode)

        has_mutation = any(
            v is not None for v in (steps, name, method_badge, min_samples, order_mode, max_cap)
        )

        if chain_id and not has_mutation:
            target_ch = next((c for c in mode_chains if c["id"] == chain_id), None)
            eff_mode = g_mode
            eff_bundle = bundle
            if target_ch is None:
                for m_cand in DATASET_MODES:
                    b_cand = self._load_single_mode_chains_bundle(m_cand)
                    found = next((c for c in b_cand["chains"] if c["id"] == chain_id), None)
                    if found is not None:
                        target_ch = found
                        eff_mode = m_cand
                        eff_bundle = b_cand
                        break
            if target_ch is None:
                raise KeyError(f"فرمول اولویت '{chain_id}' یافت نشد.")
            self._save_single_mode_chains_file(eff_mode, chain_id, eff_bundle["persisted"])
            return self.load_chains_state(timeframe=eff_mode)

        if chain_id and chain_id in ALL_BASE1_SLOT_IDS:
            slot_mode_str, _, badge_code = ALL_BASE1_SLOT_IDS[chain_id]
            slot_mode = normalize_dataset_mode(slot_mode_str)
            b_slot = self._load_single_mode_chains_bundle(slot_mode)
            default_b1 = DEFAULT_PRIORITY_CHAINS_BY_MODE[slot_mode][0]
            existing_b1 = next((c for c in b_slot["persisted"] if c["id"] == chain_id), None) or copy.deepcopy(default_b1)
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
            upd_chains = [updated_b1 if c["id"] == chain_id else c for c in b_slot["persisted"]]
            self._save_single_mode_chains_file(slot_mode, chain_id, upd_chains)
            return self.load_chains_state(timeframe=slot_mode)

        if chain_id and (chain_id in ALL_BUILTIN_CHAIN_IDS or chain_id in ALL_ENSEMBLE_CHAIN_IDS):
            raise ValueError(
                "فرمول‌های پایه ۲ تا ۵ و توافقی قفل هستند؛ تغییرات را در «🔒 پایه ۱»، «فرمول کشف ۱»، «فرمول کشف ۲» یا «فرمول جدید» ذخیره کنید."
            )

        if chain_id and chain_id in ALL_DISCOVERY_SLOT_IDS:
            slot_mode_str, slot_num, _, badge_code = ALL_DISCOVERY_SLOT_IDS[chain_id]
            slot_mode = normalize_dataset_mode(slot_mode_str)
            b_slot = self._load_single_mode_chains_bundle(slot_mode)
            existing_slot = next((c for c in b_slot["persisted"] if c["id"] == chain_id), None) or build_empty_discovery_slot(chain_id)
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
            upd_chains = [updated_slot if c["id"] == chain_id else c for c in b_slot["persisted"]]
            self._save_single_mode_chains_file(slot_mode, chain_id, upd_chains)
            return self.load_chains_state(timeframe=slot_mode)

        slug = spec_m["slug"]
        cid = chain_id or f"custom-{slug}-{uuid.uuid4().hex[:6]}"
        persisted_list = list(bundle["persisted"])
        existing = next((c for c in persisted_list if c["id"] == cid), None)
        if existing:
            if existing.get("locked_builtin"):
                raise ValueError("فرمول پایه قفل است و قابل بازنویسی نمی‌باشد.")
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
            custom_count = sum(1 for c in persisted_list if c.get("slot_type") == "custom")
            new_ch = {
                "id": cid,
                "timeframe": g_mode,
                "gematria_mode": g_mode,
                "locked_builtin": False,
                "is_discovery_slot": False,
                "is_empty": False,
                "slot_type": "custom",
                "name": (name or "").strip() or f"فرمول سفارشی {custom_count + 1} ({g_mode})",
                "method_badge": method_badge or f"USER-{g_mode}",
                "order_mode": order_mode or "priority",
                "min_samples": int(min_samples if min_samples is not None else 5),
                "max_cap": (int(max_cap) if int(max_cap) > 0 else None) if max_cap is not None else None,
                "steps": steps or [],
            }
            persisted_list.append(new_ch)

        mode_active_id = cid
        self._save_single_mode_chains_file(g_mode, mode_active_id, persisted_list)
        return self.load_chains_state(timeframe=g_mode)
