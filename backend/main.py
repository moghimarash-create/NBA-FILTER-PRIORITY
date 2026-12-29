"""FastAPI Application for NBA-FILTER-PRIORITY (100% Database-Driven 94-Column Multi-Game DuckDB/Parquet Engine for NBA Basketball — Zero Kalshi Coupling)."""
from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import duckdb
from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .asset_config import (
    ANALYTICS_REPORTS_XLSX_PREFIX,
    ASSET_CODE,
    ASSET_NAME_EN,
    ASSET_NAME_FA,
    AUTH_COOKIE_NAME,
    CORE_PROFILE_IDS,
    DATASET_MODE_SPECS,
    DATASET_MODES,
    DECISION_ENGINE_MODES,
    DECISION_ENGINE_SPECS,
    DEFAULT_DATASET_MODE,
    DEFAULT_DECISION_ENGINE_MODE,
    EXPORT_XLSX_FILENAME,
    FULLNAME_PROFILE_ID,
    GEMATRIA_MODES,
    KALSHI_ENABLED,
    PLAYER_J1_PROFILE_ID,
    SCENARIO_B_PROFILE_ID,
    SCENARIO_C_PROFILE_ID,
    SERVICE_CODE,
    SERVICE_TITLE,
    TRAIN_CUTOFF_DATE,
    TRICODE_PROFILE_ID,
    mode_to_profile_id,
    normalize_dataset_mode,
    normalize_decision_engine_mode,
    normalize_gematria_mode,
    profile_id_to_mode,
)
from .engine import DuckDBEngine
from .ingestion import (
    extract_parquet_game_meta,
    fetch_google_sheet_readonly,
    parse_csv_text,
    parse_xlsx_bytes,
    rows_to_parquet,
)
from .nba_analytics import (
    build_gematria_analytics_report,
    build_nightly_signal_board,
    export_analytics_report_xlsx,
)
from .nba_arenas_config import list_all_30_teams_audit
from .nba_results_updater import NBAResultsUpdater
from .pregame_form_engine import PregameDecisionCoordinator
from .safe_json import SafeJSONResponse
from .schema import (
    COLUMNS_94,
    CORE_3X3_COLUMNS,
    DERIVED_COLUMNS,
    DRAWER_TITLES,
    GROUP_TITLES,
    KEY_GRID_COLUMNS,
)
from .smart_narrowing import SmartNarrowingEngine
from .storage import StorageManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

AUTH_COOKIE_MAX_AGE = 2592000  # 30 days in seconds
_AUTH_HMAC_CONTEXT = b"nba-filter-priority:auth-cookie:v1"


def _get_app_password() -> str:
    """Dynamically read APP_PASSWORD on every request without caching or hardcoding."""
    return os.environ.get("APP_PASSWORD", "").strip()


def _derive_auth_cookie_token(app_password: str) -> str:
    """Derive deterministic HMAC-SHA256 session token from APP_PASSWORD."""
    return hmac.new(
        app_password.encode("utf-8"),
        _AUTH_HMAC_CONTEXT,
        hashlib.sha256,
    ).hexdigest()


def _is_https_request(req: Request) -> bool:
    """Detect direct HTTPS or reverse-proxy HTTPS (e.g., Railway X-Forwarded-Proto)."""
    if req.url.scheme.lower() == "https":
        return True
    forwarded_proto = req.headers.get("x-forwarded-proto", "")
    first_proto = forwarded_proto.split(",")[0].strip().lower()
    return first_proto == "https"


def _is_request_authenticated(req: Request, app_password: str) -> bool:
    """Validate nba_fp_auth HMAC cookie or Authorization: Bearer <APP_PASSWORD> header."""
    if not app_password:
        return True

    expected_token = _derive_auth_cookie_token(app_password)
    cookie_val = req.cookies.get(AUTH_COOKIE_NAME, "")
    if cookie_val and hmac.compare_digest(
        cookie_val.encode("utf-8"), expected_token.encode("utf-8")
    ):
        return True

    auth_header = req.headers.get("authorization", "")
    if len(auth_header) > 7 and auth_header[:7].lower() == "bearer ":
        bearer_val = auth_header[7:].strip()
        if bearer_val and hmac.compare_digest(
            bearer_val.encode("utf-8"), app_password.encode("utf-8")
        ):
            return True

    return False


_LOGIN_PAGE_HTML = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>ورود امن · NBA-FILTER-PRIORITY</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100dvh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 1.25rem;
      font-family: system-ui, -apple-system, "Segoe UI", Tahoma, sans-serif;
      background:
        radial-gradient(circle at 18% 15%, rgba(234, 88, 12, 0.16), transparent 42%),
        radial-gradient(circle at 85% 82%, rgba(29, 78, 216, 0.14), transparent 45%),
        linear-gradient(180deg, #FFF7ED 0%, #F8FAFC 55%, #E2E8F0 100%);
      color: #0F172A;
    }
    .card {
      width: 100%;
      max-width: 430px;
      background: #FFFFFF;
      border: 1px solid #FDBA74;
      border-radius: 18px;
      box-shadow: 0 18px 42px -14px rgba(234, 88, 12, 0.18), 0 4px 14px -4px rgba(15, 23, 42, 0.06);
      overflow: hidden;
    }
    .nba-bar {
      height: 5px;
      background: linear-gradient(90deg, #1D4ED8 0%, #EA580C 55%, #DC2626 100%);
    }
    .card-body { padding: 1.75rem 1.6rem 1.6rem; }
    .brand-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      margin-bottom: 1rem;
    }
    .brand-left { display: flex; align-items: center; gap: 0.6rem; direction: ltr; }
    .brand-title {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-weight: 800;
      font-size: 0.98rem;
      color: #0F172A;
    }
    .lock-pill {
      display: inline-flex;
      align-items: center;
      gap: 0.3rem;
      padding: 0.25rem 0.6rem;
      border-radius: 999px;
      background: #FFF7ED;
      border: 1px solid #FB923C;
      color: #9A3412;
      font-size: 0.72rem;
      font-weight: 700;
    }
    h1 { margin: 0 0 0.4rem; font-size: 1.15rem; font-weight: 800; color: #0F172A; }
    .subtitle { margin: 0 0 1.25rem; font-size: 0.8rem; line-height: 1.65; color: #475569; }
    label { display: block; font-size: 0.78rem; font-weight: 700; color: #334155; margin-bottom: 0.45rem; }
    .pw-wrap { position: relative; display: flex; align-items: center; }
    .pw-input {
      width: 100%;
      height: 44px;
      border-radius: 10px;
      border: 1.5px solid #CBD5E1;
      background: #F8FAFC;
      padding: 0 0.85rem 0 4.6rem;
      font-size: 0.92rem;
      color: #0F172A;
      direction: ltr;
    }
    .pw-input:focus {
      outline: none;
      background: #FFFFFF;
      border-color: #EA580C;
      box-shadow: 0 0 0 3px rgba(234, 88, 12, 0.2);
    }
    .toggle-btn {
      position: absolute;
      left: 6px;
      height: 32px;
      padding: 0 0.6rem;
      border-radius: 7px;
      border: 1px solid #E2E8F0;
      background: #FFFFFF;
      color: #475569;
      font-size: 0.72rem;
      font-weight: 700;
      cursor: pointer;
    }
    .error-box {
      display: none;
      margin-top: 0.85rem;
      padding: 0.65rem 0.8rem;
      border-radius: 10px;
      background: #FFF1F2;
      border: 1px solid #FDA4AF;
      color: #9F1239;
      font-size: 0.78rem;
      font-weight: 700;
    }
    .error-box.visible { display: block; }
    .submit-btn {
      margin-top: 1.1rem;
      width: 100%;
      height: 44px;
      border: 1px solid #C2410C;
      border-radius: 10px;
      background: linear-gradient(135deg, #EA580C 0%, #C2410C 100%);
      color: #FFFFFF;
      font-size: 0.9rem;
      font-weight: 800;
      cursor: pointer;
    }
    .footer-note {
      margin-top: 1.1rem;
      padding-top: 0.85rem;
      border-top: 1px solid #F1F5F9;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.7rem;
      color: #64748B;
    }
  </style>
</head>
<body>
  <main class="card">
    <div class="nba-bar"></div>
    <div class="card-body">
      <div class="brand-row">
        <span class="lock-pill">🔒 قفل امنیتی فعال</span>
        <div class="brand-left">
          <span class="brand-title">NBA-FILTER-PRIORITY</span>
        </div>
      </div>
      <h1>ورود به سامانه تحقیقاتی بسکتبال NBA</h1>
      <p class="subtitle">
        موتور ۹۴ ستونی مقایسه جمتریا FULL_NAME در برابر TRICODE با قیف اولویت تک‌بازی و توافق مرجع ۳تایی. برای ادامه، رمز عبور برنامه را وارد کنید.
      </p>
      <form id="gfp-login-form" autocomplete="on">
        <label for="gfp-password-input">رمز عبور برنامه</label>
        <div class="pw-wrap">
          <input id="gfp-password-input" name="password" type="password" class="pw-input" placeholder="••••••••••••" required autofocus />
          <button id="gfp-toggle-pw-btn" type="button" class="toggle-btn">نمایش</button>
        </div>
        <div id="gfp-login-error" class="error-box" role="alert"></div>
        <button id="gfp-login-submit" type="submit" class="submit-btn">ورود به داشبورد</button>
      </form>
      <div class="footer-note">
        <span>نشست امن ۳۰ روزه (HttpOnly · HMAC-SHA256)</span>
        <span dir="ltr">Phase 1 · Zero Kalshi</span>
      </div>
    </div>
  </main>
  <script>
    (function () {
      var form = document.getElementById('gfp-login-form');
      var input = document.getElementById('gfp-password-input');
      var toggleBtn = document.getElementById('gfp-toggle-pw-btn');
      var errBox = document.getElementById('gfp-login-error');
      var submitBtn = document.getElementById('gfp-login-submit');
      toggleBtn.addEventListener('click', function () {
        var isHidden = input.type === 'password';
        input.type = isHidden ? 'text' : 'password';
        toggleBtn.textContent = isHidden ? 'مخفی' : 'نمایش';
        input.focus();
      });
      function showError(msg) { errBox.textContent = msg; errBox.classList.add('visible'); }
      form.addEventListener('submit', async function (e) {
        e.preventDefault();
        errBox.classList.remove('visible');
        var password = input.value || '';
        if (!password) { showError('لطفاً رمز عبور را وارد کنید.'); input.focus(); return; }
        submitBtn.disabled = true;
        submitBtn.textContent = 'در حال بررسی رمز عبور...';
        try {
          var res = await fetch('/api/auth/login', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'same-origin',
            body: JSON.stringify({ password: password })
          });
          var data = null;
          try { data = await res.json(); } catch (_) {}
          if (res.ok && data && data.ok !== false) {
            window.location.replace(window.location.pathname + window.location.search);
            return;
          }
          showError((data && data.detail) || 'رمز عبور واردشده اشتباه است.');
          input.select();
        } catch (_) {
          showError('خطا در برقراری ارتباط با سرور.');
        } finally {
          submitBtn.disabled = false;
          submitBtn.textContent = 'ورود به داشبورد';
        }
      });
    })();
  </script>
</body>
</html>
"""


# ---- Pydantic Request Models ----
class FilterStepModel(BaseModel):
    id: Optional[str] = None
    col_key: str
    mode: str = "categorical"
    values: List[str] = Field(default_factory=list)
    min: Optional[float | str] = None
    max: Optional[float | str] = None
    tolerance: Optional[float | str] = None
    lock_target: bool = False
    negate: bool = False
    enabled: bool = True


class ChainStepModel(BaseModel):
    col_key: str
    mode: str = "exact"
    tolerance: float = 0.0
    enabled: bool = True
    label: Optional[str] = None


class ChainSaveRequest(BaseModel):
    chain_id: Optional[str] = None
    active_chain_id: Optional[str] = None
    name: Optional[str] = None
    method_badge: Optional[str] = None
    order_mode: Optional[str] = None
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    steps: Optional[List[ChainStepModel]] = None
    reset_defaults: bool = False
    delete_chain_id: Optional[str] = None
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None


class AutoFilterFacetRequest(BaseModel):
    profile_id: Optional[str] = None
    col_key: str
    target_date: Optional[str] = None
    target_game_id: Optional[str] = None
    day_filter: str = "TARGET_DAY"
    include_today: bool = False
    filters: List[FilterStepModel] = Field(default_factory=list)
    search: str = ""
    limit: int = 250
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None


class ManualDayQueryRequest(BaseModel):
    profile_id: Optional[str] = None
    target_date: Optional[str] = None
    target_game_id: Optional[str] = None
    day_filter: str = "TARGET_DAY"
    include_today: bool = False
    filters: List[FilterStepModel] = Field(default_factory=list)
    date_search: str = ""
    page: int = 1
    page_size: int = 20
    full_columns: bool = False
    extra_dropdown_cols: List[str] = Field(default_factory=list)
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None
    consensus_sizing_enabled: bool = True


class AutoRunRequest(BaseModel):
    profile_id: Optional[str] = None
    chain_id: Optional[str] = None
    target_date: Optional[str] = None
    target_game_id: Optional[str] = None
    include_today: bool = False
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    order_mode: Optional[str] = None
    method_badge: Optional[str] = None
    steps: Optional[List[ChainStepModel]] = None
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None
    consensus_sizing_enabled: bool = True


class WeeklyScheduleRequest(BaseModel):
    profile_id: Optional[str] = None
    chain_id: Optional[str] = None
    window: str = "1m"
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    order_mode: Optional[str] = None
    include_pending_52: bool = True
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    steps: Optional[List[ChainStepModel]] = None
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None


class OptimizerRequest(BaseModel):
    profile_id: Optional[str] = None
    min_samples: int = 5
    max_steps: int = 6
    require_day_first: bool = False
    enforce_matchup_early: bool = True
    target_window: str = "train_2022_26"
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None


class WorkbenchQueryRequest(BaseModel):
    profile_id: Optional[str] = None
    chain_id: Optional[str] = None
    filters: List[FilterStepModel] = Field(default_factory=list)
    target_date: Optional[str] = None
    target_game_id: Optional[str] = None
    walk_forward: bool = True
    daily_only: bool = True
    include_pending_in_grid: bool = True
    page: int = 1
    page_size: int = 50
    sort_by: str = "Date"
    sort_dir: str = "DESC"
    search_text: str = ""
    full_columns: bool = False
    day_filter: Optional[str] = None
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None
    consensus_sizing_enabled: bool = True


class ScannerRequest(BaseModel):
    profile_id: Optional[str] = None
    target_date: Optional[str] = None
    target_game_id: Optional[str] = None
    min_win_rate: float = 80.0
    min_samples: int = 5
    max_combo_size: int = 3
    walk_forward: bool = True
    daily_only: bool = True
    direction_filter: str = "ALL"
    limit: int = 60
    timeframe: str = "FULL_NAME"
    gematria_mode: Optional[str] = None


class ProfileCreateRequest(BaseModel):
    profile_id: Optional[str] = None
    name: str
    symbol: Optional[str] = None
    spreadsheet_url: str = ""
    sheet_tab: str = ""
    gid: Optional[str] = None
    gematria_mode: Optional[str] = None
    auto_sync: bool = False


class ProfileActivateRequest(BaseModel):
    profile_id: str


class FormulaCreateRequest(BaseModel):
    name: str
    description: str = ""
    expected_dir: Optional[str] = None
    filters: List[FilterStepModel]


class FormulaUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    enabled: Optional[bool] = None
    expected_dir: Optional[str] = None
    filters: Optional[List[FilterStepModel]] = None


class FormulaReorderRequest(BaseModel):
    ordered_ids: List[str]


class PriceSyncRequest(BaseModel):
    profile_id: Optional[str] = None


class SheetsConfigRequest(BaseModel):
    spreadsheet_url: str = ""
    player_j1_tab: Optional[str] = None
    scenario_c_tab: Optional[str] = None
    scenario_b_tab: Optional[str] = None
    fullname_tab: Optional[str] = None
    tricode_tab: Optional[str] = None
    sync_now: bool = False


class SheetsSyncRequest(BaseModel):
    spreadsheet_url: Optional[str] = None
    player_j1_tab: Optional[str] = None
    scenario_c_tab: Optional[str] = None
    scenario_b_tab: Optional[str] = None
    fullname_tab: Optional[str] = None
    tricode_tab: Optional[str] = None
    modes: Optional[List[str]] = None
    reconcile_nba_cdn: bool = True


class DecisionEngineConfigRequest(BaseModel):
    decision_engine_mode: str


class DiscoverLockRequest(BaseModel):
    mode: str = "ALL"
    min_samples: int = 5
    max_steps: int = 6


class SignalGatesConfigRequest(BaseModel):
    quality_gate_enabled: Optional[bool] = None
    require_3of3: Optional[bool] = None
    min_purity_pct: Optional[float] = None
    mismatch_veto_enabled: Optional[bool] = None
    mismatch_min_team_games: Optional[int] = None
    mismatch_threshold_pct: Optional[float] = None


def create_app(data_dir: Optional[Path] = None) -> FastAPI:
    storage = StorageManager(data_dir=data_dir)
    engine = DuckDBEngine()
    smart_engine = SmartNarrowingEngine()
    decision_coordinator = PregameDecisionCoordinator()
    results_updater = NBAResultsUpdater(
        storage=storage,
        engine=engine,
        smart_engine=smart_engine,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await results_updater.start_background_loop()
        try:
            yield
        finally:
            await results_updater.stop_background_loop()

    app = FastAPI(
        title=SERVICE_TITLE,
        version=__version__,
        description=(
            "100% Database-Driven 5-Mode NBA Basketball (PLAYER_J1 ★ · SCENARIO_C · SCENARIO_B · FULL_NAME · TRICODE) "
            "Symmetric Priority Funnel, IDX_5_FORM Hybrid Decision Engine & 100% Coverage 3-Tier Desk"
        ),
        default_response_class=SafeJSONResponse,
        lifespan=lifespan,
    )
    app.state.storage = storage
    app.state.engine = engine
    app.state.smart_engine = smart_engine
    app.state.decision_coordinator = decision_coordinator
    app.state.results_updater = results_updater

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def app_password_auth_middleware(req: Request, call_next):
        app_password = _get_app_password()
        if not app_password:
            return await call_next(req)

        norm_path = req.url.path.rstrip("/") or "/"
        is_open_health = norm_path == "/api/health" and req.method in ("GET", "HEAD")
        is_open_auth = norm_path in ("/api/auth/login", "/api/auth/logout", "/api/auth/status")

        if is_open_health or is_open_auth:
            return await call_next(req)

        if _is_request_authenticated(req, app_password):
            resp = await call_next(req)
            if norm_path in ("/", "/index.html"):
                resp.headers["Cache-Control"] = "no-store"
            return resp

        if norm_path == "/api" or norm_path.startswith("/api/"):
            return SafeJSONResponse(
                status_code=401,
                content={
                    "ok": False,
                    "auth_locked": True,
                    "authenticated": False,
                    "detail": "دسترسی غیرمجاز — لطفاً ابتدا رمز عبور برنامه را وارد کنید.",
                },
                headers={"Cache-Control": "no-store"},
            )

        return HTMLResponse(
            content=_LOGIN_PAGE_HTML,
            status_code=200,
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(Exception)
    async def global_exception_handler(_req: Request, exc: Exception) -> SafeJSONResponse:
        if isinstance(exc, HTTPException):
            return SafeJSONResponse(status_code=exc.status_code, content={"ok": False, "detail": exc.detail})
        return SafeJSONResponse(
            status_code=500,
            content={"ok": False, "detail": f"خطای داخلی سرور: {str(exc)}"},
        )

    def _invalidate_profile_caches(pid: Optional[str] = None) -> None:
        if pid:
            engine.invalidate(pid)
            smart_engine.invalidate(pid)
            decision_coordinator.invalidate(pid)
        else:
            for cpid in CORE_PROFILE_IDS:
                engine.invalidate(cpid)
                smart_engine.invalidate(cpid)
            decision_coordinator.invalidate(None)

    def _eff_mode(timeframe: Optional[str] = None, gematria_mode: Optional[str] = None) -> str:
        return normalize_gematria_mode(gematria_mode or timeframe)

    def _resolve_active_parquet(
        profile_id: Optional[str] = None,
        timeframe: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], Path]:
        req_pid = (profile_id or "").strip()
        req_up = req_pid.upper().replace("-", "_")
        if timeframe and (
            not req_pid
            or req_pid in CORE_PROFILE_IDS
            or req_up in DATASET_MODES
        ):
            target_pid = mode_to_profile_id(timeframe)
        else:
            target_pid = req_pid or None
        try:
            prof = storage.get_profile(target_pid)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        pq_path = storage.parquet_path(prof["id"])
        if not pq_path.exists():
            raise HTTPException(
                status_code=404,
                detail=(
                    f"جدول ۹۴/۱۱۳ ستونی Parquet برای حالت '{prof['name']}' هنوز ساخته نشده است. "
                    "لطفاً روی «همگام‌سازی هر ۵ تب از Google Sheets + نتایج زنده NBA CDN» یا «آپلود اکسل (.xlsx)» کلیک کنید."
                ),
            )
        return prof, pq_path

    def _fetch_tab_readonly_with_fallback(
        sheet_url: str,
        primary_tab: str,
        primary_gid: Optional[str],
        fallback_tab: Optional[str],
        fallback_gid: Optional[str],
    ) -> Tuple[List[List[str]], str, str]:
        p_tab = (primary_tab or "").strip()
        f_tab = (fallback_tab or "").strip()
        first_err: Optional[Exception] = None
        if p_tab:
            try:
                rows, auth_src = fetch_google_sheet_readonly(
                    spreadsheet_url_or_id=sheet_url,
                    sheet_tab=p_tab,
                    gid=primary_gid,
                )
                return rows, auth_src, p_tab
            except Exception as exc:
                first_err = exc
                if not f_tab or f_tab == p_tab:
                    raise
        if f_tab:
            try:
                rows, auth_src = fetch_google_sheet_readonly(
                    spreadsheet_url_or_id=sheet_url,
                    sheet_tab=f_tab,
                    gid=fallback_gid,
                )
                return rows, f"{auth_src}_fallback", f_tab
            except Exception as fb_exc:
                if first_err is not None:
                    raise RuntimeError(
                        f"Primary tab '{p_tab}' failed ({first_err}); Fallback tab '{f_tab}' failed ({fb_exc})"
                    ) from fb_exc
                raise
        if first_err is not None:
            raise first_err
        raise ValueError("نام تب Google Sheet مشخص نشده است.")

    def _find_existing_reference_meta() -> List[Dict[str, Any]]:
        for cpid in (FULLNAME_PROFILE_ID, TRICODE_PROFILE_ID, PLAYER_J1_PROFILE_ID, SCENARIO_C_PROFILE_ID, SCENARIO_B_PROFILE_ID):
            p = storage.parquet_path(cpid)
            if p.exists():
                meta = extract_parquet_game_meta(p)
                if meta and any(m.get("away_tricode") and m.get("home_tricode") for m in meta[:10]):
                    return meta
        return []

    def _sync_5modes_from_sheets(
        override_url: Optional[str] = None,
        override_pj1_tab: Optional[str] = None,
        override_sc_tab: Optional[str] = None,
        override_sb_tab: Optional[str] = None,
        override_fn_tab: Optional[str] = None,
        override_tr_tab: Optional[str] = None,
        target_modes: Optional[List[str]] = None,
        strict_all_requested: bool = False,
        reconcile_nba_cdn: bool = True,
    ) -> Dict[str, Any]:
        cfg = storage.load_sheets_config()
        if override_url is not None and override_url.strip():
            cfg = storage.save_sheets_config(
                spreadsheet_url=override_url.strip(),
                player_j1_tab=override_pj1_tab,
                scenario_c_tab=override_sc_tab,
                scenario_b_tab=override_sb_tab,
                fullname_tab=override_fn_tab,
                tricode_tab=override_tr_tab,
            )
        sheet_url = str(cfg.get("spreadsheet_url") or "").strip()
        if not sheet_url:
            raise ValueError(
                "آدرس Google Sheet در /app/data/sheets_config.json تنظیم نشده است؛ لطفاً ابتدا لینک شیت ۵ فصله را در پنجره «تنظیمات شیت‌ها» ذخیره کنید."
            )

        modes_to_run = (
            [normalize_dataset_mode(m) for m in target_modes if str(m).strip()]
            if target_modes
            else list(DATASET_MODES)
        )
        explicit_tab_overrides = {
            "PLAYER_J1": override_pj1_tab,
            "SCENARIO_C": override_sc_tab,
            "SCENARIO_B": override_sb_tab,
            "FULL_NAME": override_fn_tab,
            "TRICODE": override_tr_tab,
        }

        ref_meta = _find_existing_reference_meta()
        per_mode_summaries: Dict[str, Dict[str, Any]] = {}
        per_mode_audits: Dict[str, Dict[str, Any]] = {}
        per_mode_errors: Dict[str, str] = {}
        last_auth_mode = "service_account_readonly"

        for m in modes_to_run:
            spec = DATASET_MODE_SPECS[m]
            pid = str(spec["profile_id"])
            tab_info = (cfg.get("tabs") or {}).get(m) or {}
            p_tab = str(explicit_tab_overrides.get(m) or tab_info.get("primary_tab") or spec["primary_tab"]).strip()
            p_gid = str(tab_info.get("primary_gid") or spec["primary_gid"]).strip()
            fb_tab = str(tab_info.get("fallback_tab") or spec["fallback_tab"]).strip()
            fb_gid = str(tab_info.get("fallback_gid") or spec["fallback_gid"]).strip()

            try:
                rows_m, auth_m, used_tab = _fetch_tab_readonly_with_fallback(
                    sheet_url=sheet_url,
                    primary_tab=p_tab,
                    primary_gid=p_gid,
                    fallback_tab=fb_tab,
                    fallback_gid=fb_gid,
                )
                last_auth_mode = auth_m
                pq_m = storage.parquet_path(pid)
                sum_m = rows_to_parquet(
                    rows_m,
                    pq_m,
                    source_label=f"gsheet:{auth_m}:{used_tab}",
                    dataset_mode=m,
                    fallback_reference_meta=ref_meta if ref_meta else None,
                )
                sum_m["used_tab"] = used_tab
                sum_m["auth_mode"] = auth_m
                if not ref_meta and len(rows_m[0]) >= 100:
                    ref_meta = extract_parquet_game_meta(pq_m)

                storage.update_profile_sync_meta(pid, f"gsheet:{auth_m}:{used_tab}")
                storage.update_sheets_sync_meta(
                    f"gsheet:{auth_m}:{used_tab}",
                    mode=m,
                    mode_summary={
                        "used_tab": used_tab,
                        "total_rows": sum_m["total_rows"],
                        "settled_rows": sum_m["settled_rows"],
                        "pending_rows": sum_m["pending_rows"],
                    },
                )
                _invalidate_profile_caches(pid)
                per_mode_summaries[m] = sum_m
                per_mode_audits[m] = engine.get_dataset_audit(pid, pq_m)
            except Exception as exc:
                per_mode_errors[m] = str(exc)
                if strict_all_requested:
                    raise

        if not per_mode_summaries:
            err_detail = " | ".join(f"{k}: {v}" for k, v in per_mode_errors.items())
            raise RuntimeError(f"همگام‌سازی تب‌های Google Sheets ناموفق بود: {err_detail}")

        nba_cdn_sync: Optional[Dict[str, Any]] = None
        if reconcile_nba_cdn:
            try:
                nba_cdn_sync = results_updater.sync_prices(trigger="SHEETS_SYNC_ALL")
                if nba_cdn_sync and nba_cdn_sync.get("updated"):
                    _invalidate_profile_caches(None)
                    for m in list(per_mode_summaries.keys()):
                        pid = mode_to_profile_id(m)
                        pq_m = storage.parquet_path(pid)
                        if pq_m.exists():
                            per_mode_audits[m] = engine.get_dataset_audit(pid, pq_m)
                            per_mode_summaries[m]["settled_rows"] = per_mode_audits[m]["settled_rows"]
                            per_mode_summaries[m]["pending_rows"] = per_mode_audits[m]["pending_rows"]
            except Exception as cdn_exc:
                nba_cdn_sync = {"ok": False, "updated": False, "error": str(cdn_exc)}

        updated_cfg = storage.load_sheets_config()
        parts_msg = [
            f"{m} ({s['total_rows']} بازی = {s['settled_rows']} تسویه + {s['pending_rows']} PENDING · تب {s.get('used_tab', '')})"
            for m, s in per_mode_summaries.items()
        ]
        cdn_note = ""
        if nba_cdn_sync and nba_cdn_sync.get("newly_settled_count"):
            cdn_note = f" + آشتی زنده NBA CDN ({nba_cdn_sync['newly_settled_count']} بازی جدید تسویه شد)"
        msg = f"همگام‌سازی Read-Only از Google Sheets انجام شد ({len(per_mode_summaries)} تب): " + " | ".join(parts_msg) + cdn_note

        return {
            "ok": True,
            "synced": True,
            "synced_modes": list(per_mode_summaries.keys()),
            "synced_count": len(per_mode_summaries),
            "message": msg,
            "auth_mode": last_auth_mode,
            "per_mode_summaries": per_mode_summaries,
            "per_mode_audits": per_mode_audits,
            "per_mode_errors": per_mode_errors,
            "nba_cdn_sync": nba_cdn_sync,
            "player_j1_summary": per_mode_summaries.get("PLAYER_J1"),
            "scenario_c_summary": per_mode_summaries.get("SCENARIO_C"),
            "scenario_b_summary": per_mode_summaries.get("SCENARIO_B"),
            "fullname_summary": per_mode_summaries.get("FULL_NAME"),
            "tricode_summary": per_mode_summaries.get("TRICODE"),
            "player_j1_audit": per_mode_audits.get("PLAYER_J1"),
            "scenario_c_audit": per_mode_audits.get("SCENARIO_C"),
            "scenario_b_audit": per_mode_audits.get("SCENARIO_B"),
            "fullname_audit": per_mode_audits.get("FULL_NAME"),
            "tricode_audit": per_mode_audits.get("TRICODE"),
            "sheets_config": updated_cfg,
            "profiles_state": storage.load_profiles_state(),
        }

    # ---- App Password Auth Lock Endpoints ----
    @app.get("/api/auth/status")
    def api_auth_status(req: Request) -> SafeJSONResponse:
        app_password = _get_app_password()
        return SafeJSONResponse(
            content={
                "auth_enabled": bool(app_password),
                "authenticated": _is_request_authenticated(req, app_password),
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/auth/login")
    async def api_auth_login(req: Request) -> SafeJSONResponse:
        app_password = _get_app_password()
        if not app_password:
            return SafeJSONResponse(
                content={"ok": True, "auth_enabled": False, "authenticated": True},
                headers={"Cache-Control": "no-store"},
            )

        submitted_password = ""
        ctype = (req.headers.get("content-type") or "").lower()
        try:
            if "application/x-www-form-urlencoded" in ctype or "multipart/form-data" in ctype:
                form_data = await req.form()
                raw_pw = form_data.get("password")
                submitted_password = str(raw_pw) if raw_pw is not None else ""
            else:
                body = await req.json()
                if isinstance(body, dict) and body.get("password") is not None:
                    submitted_password = str(body.get("password"))
        except Exception:
            submitted_password = ""

        is_valid = bool(submitted_password) and hmac.compare_digest(
            submitted_password.encode("utf-8"),
            app_password.encode("utf-8"),
        )
        if not is_valid:
            return SafeJSONResponse(
                status_code=401,
                content={
                    "ok": False,
                    "authenticated": False,
                    "detail": "رمز عبور واردشده اشتباه است. لطفاً دوباره تلاش کنید.",
                },
                headers={"Cache-Control": "no-store"},
            )

        token = _derive_auth_cookie_token(app_password)
        is_https = _is_https_request(req)
        resp = SafeJSONResponse(
            content={
                "ok": True,
                "auth_enabled": True,
                "authenticated": True,
                "message": "ورود با موفقیت انجام شد.",
            },
            headers={"Cache-Control": "no-store"},
        )
        resp.set_cookie(
            key=AUTH_COOKIE_NAME,
            value=token,
            max_age=AUTH_COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=is_https,
            path="/",
        )
        return resp

    @app.post("/api/auth/logout")
    def api_auth_logout(req: Request) -> SafeJSONResponse:
        is_https = _is_https_request(req)
        resp = SafeJSONResponse(
            content={
                "ok": True,
                "authenticated": False,
                "message": "خروج با موفقیت انجام شد.",
            },
            headers={"Cache-Control": "no-store"},
        )
        resp.delete_cookie(
            key=AUTH_COOKIE_NAME,
            path="/",
            httponly=True,
            samesite="lax",
            secure=is_https,
        )
        return resp

    # ---- Health & Schema ----
    @app.get("/api/health")
    def api_health() -> Dict[str, Any]:
        state = storage.load_profiles_state()
        sheets_cfg = storage.load_sheets_config()
        active_id = state["active_profile_id"]
        fn_pq = storage.parquet_path(FULLNAME_PROFILE_ID)
        tr_pq = storage.parquet_path(TRICODE_PROFILE_ID)
        pj1_pq = storage.parquet_path(PLAYER_J1_PROFILE_ID)
        pq_path = storage.parquet_path(active_id)
        audit: Optional[Dict[str, Any]] = None
        if pq_path.exists():
            full_audit = engine.get_dataset_audit(active_id, pq_path)
            audit = {k: v for k, v in full_audit.items() if k not in ("dates", "weekly_dates", "games_by_date")}
        per_mode_has_pq = {
            m: storage.parquet_path(mode_to_profile_id(m)).exists()
            for m in DATASET_MODES
        }
        return {
            "ok": True,
            "asset": ASSET_CODE,
            "asset_name_en": ASSET_NAME_EN,
            "asset_name_fa": ASSET_NAME_FA,
            "service": SERVICE_CODE,
            "title": SERVICE_TITLE,
            "kalshi_enabled": KALSHI_ENABLED,
            "dataset_modes": list(DATASET_MODES),
            "default_dataset_mode": DEFAULT_DATASET_MODE,
            "gematria_modes": list(GEMATRIA_MODES),
            "decision_engine_modes": list(DECISION_ENGINE_MODES),
            "decision_engine_mode": storage.load_decision_engine_mode(),
            "train_cutoff_date": TRAIN_CUTOFF_DATE,
            "no_trade_policy": "ZERO_NO_TRADE_100PCT_COVERAGE",
            "version": __version__,
            "architecture": "100% Database-Driven · 5-Mode Symmetric Priority Funnel + IDX_5_FORM Hybrid · Zero NO_TRADE",
            "duckdb_version": duckdb.__version__,
            "data_dir": str(storage.data_dir),
            "active_profile_id": active_id,
            "per_mode_has_parquet": per_mode_has_pq,
            "player_j1_has_parquet": pj1_pq.exists(),
            "fullname_has_parquet": fn_pq.exists(),
            "tricode_has_parquet": tr_pq.exists(),
            "has_service_account_env": bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()),
            "sheets_configured": bool(sheets_cfg.get("spreadsheet_url")),
            "sheets_tabs": {
                "player_j1_tab": sheets_cfg.get("player_j1_tab"),
                "scenario_c_tab": sheets_cfg.get("scenario_c_tab"),
                "scenario_b_tab": sheets_cfg.get("scenario_b_tab"),
                "fullname_tab": sheets_cfg.get("fullname_tab"),
                "tricode_tab": sheets_cfg.get("tricode_tab"),
                "last_synced_at": sheets_cfg.get("last_synced_at"),
            },
            "dataset": audit,
            "price_sync": results_updater.get_status(),
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    # ---- Official NBA CDN Final Results Updater (`gameStatus == 3`, surgical 7-cell mutation) ----
    @app.get("/api/prices/status")
    def api_prices_status() -> Dict[str, Any]:
        return {"ok": True, "price_sync": results_updater.get_status()}

    @app.post("/api/prices/sync")
    def api_prices_sync(
        payload: Optional[PriceSyncRequest] = Body(default=None),
    ) -> Dict[str, Any]:
        req_pid = payload.profile_id if payload is not None else None
        try:
            sync_res = results_updater.sync_prices(
                profile_id=req_pid,
                trigger="MANUAL_API",
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"خطا در همگام‌سازی نتایج رسمی NBA (cdn.nba.com): {exc}")

        if not sync_res.get("ok"):
            raise HTTPException(
                status_code=502,
                detail=str(sync_res.get("error") or sync_res.get("message") or "خطا در دریافت نتایج رسمی NBA"),
            )

        _invalidate_profile_caches(req_pid)
        pid_resolved = str(sync_res.get("profile_id") or storage.load_profiles_state()["active_profile_id"])
        pq_path = storage.parquet_path(pid_resolved)
        audit = engine.get_dataset_audit(pid_resolved, pq_path) if pq_path.exists() else None
        return {
            "ok": True,
            **sync_res,
            "price_sync": results_updater.get_status(),
            "audit": audit,
        }

    # ---- 5-Mode 113-Column Google Sheets Config (`/app/data/sheets_config.json`) & Unified Sync ----
    @app.get("/api/sheets/config")
    def api_get_sheets_config() -> Dict[str, Any]:
        return {
            "ok": True,
            "sheets_config": storage.load_sheets_config(),
            "has_service_account_env": bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()),
        }

    @app.post("/api/sheets/config")
    def api_save_sheets_config(payload: SheetsConfigRequest) -> Dict[str, Any]:
        try:
            cfg = storage.save_sheets_config(
                spreadsheet_url=payload.spreadsheet_url,
                player_j1_tab=payload.player_j1_tab,
                scenario_c_tab=payload.scenario_c_tab,
                scenario_b_tab=payload.scenario_b_tab,
                fullname_tab=payload.fullname_tab,
                tricode_tab=payload.tricode_tab,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        sync_bundle = None
        if payload.sync_now and str(cfg.get("spreadsheet_url") or "").strip():
            try:
                sync_bundle = _sync_5modes_from_sheets(
                    strict_all_requested=False,
                    reconcile_nba_cdn=False,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc))

        return {
            "ok": True,
            "sheets_config": storage.load_sheets_config(),
            "profiles_state": storage.load_profiles_state(),
            "sync_result": sync_bundle,
            "has_service_account_env": bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()),
        }

    @app.post("/api/sheets/sync")
    def api_sync_sheets(
        payload: Optional[SheetsSyncRequest] = Body(default=None),
    ) -> Dict[str, Any]:
        try:
            res = _sync_5modes_from_sheets(
                override_url=payload.spreadsheet_url if payload else None,
                override_pj1_tab=payload.player_j1_tab if payload else None,
                override_sc_tab=payload.scenario_c_tab if payload else None,
                override_sb_tab=payload.scenario_b_tab if payload else None,
                override_fn_tab=payload.fullname_tab if payload else None,
                override_tr_tab=payload.tricode_tab if payload else None,
                target_modes=payload.modes if payload else None,
                strict_all_requested=False,
                reconcile_nba_cdn=bool(payload.reconcile_nba_cdn) if payload else True,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {
            **res,
            "price_sync": results_updater.get_status(),
        }

    @app.post("/api/sheets/sync-all")
    def api_sync_all_5_sheets_and_nba_cdn(
        payload: Optional[SheetsSyncRequest] = Body(default=None),
    ) -> Dict[str, Any]:
        """
        Top-Bar Unified Sync Button:
        Read-Only sync of all 5 Google Sheet tabs (`PLAYER_J1`, `SCENARIO_C`, `SCENARIO_B`, `FULL_NAME`, `TRICODE`
        with automatic `113COL -> 94COL` fallback) into 5 isolated Parquet caches + live `cdn.nba.com` `Final` settlement.
        """
        try:
            res = _sync_5modes_from_sheets(
                override_url=payload.spreadsheet_url if payload else None,
                override_pj1_tab=payload.player_j1_tab if payload else None,
                override_sc_tab=payload.scenario_c_tab if payload else None,
                override_sb_tab=payload.scenario_b_tab if payload else None,
                override_fn_tab=payload.fullname_tab if payload else None,
                override_tr_tab=payload.tricode_tab if payload else None,
                target_modes=payload.modes if (payload and payload.modes) else list(DATASET_MODES),
                strict_all_requested=True,
                reconcile_nba_cdn=bool(payload.reconcile_nba_cdn) if payload else True,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {
            **res,
            "price_sync": results_updater.get_status(),
        }

    # ---- 3-Way Decision Engine Mode Switch (`HYBRID_ASTRO_FORM`, `PURE_ASTRO_94`, `CONTROL_FORM_ONLY`) ----
    @app.get("/api/decision-engine")
    def api_get_decision_engine() -> Dict[str, Any]:
        cur = storage.load_decision_engine_mode()
        return {
            "ok": True,
            "decision_engine_mode": cur,
            "spec": DECISION_ENGINE_SPECS[cur],
            "available_modes": list(DECISION_ENGINE_SPECS.values()),
        }

    @app.post("/api/decision-engine")
    def api_set_decision_engine(payload: DecisionEngineConfigRequest) -> Dict[str, Any]:
        saved = storage.save_decision_engine_mode(payload.decision_engine_mode)
        cur = saved["decision_engine_mode"]
        return {
            "ok": True,
            "decision_engine_mode": cur,
            "updated_at": saved["updated_at"],
            "spec": DECISION_ENGINE_SPECS[cur],
            "available_modes": list(DECISION_ENGINE_SPECS.values()),
        }

    # ---- Top Dashboard: 100% Coverage (`NO_TRADE = 0`) 3-Tier Walk-Forward & PENDING Decision Desk ----
    @app.get("/api/nba/walkforward-dashboard")
    def api_nba_walkforward_dashboard(
        timeframe: Optional[str] = Query(default=None),
        dataset_mode: Optional[str] = Query(default=None),
        profile_id: Optional[str] = Query(default=None),
        decision_engine_mode: Optional[str] = Query(default=None),
        pending_date: Optional[str] = Query(default=None),
        pending_limit: int = Query(default=80),
    ) -> Dict[str, Any]:
        eff_m = dataset_mode or timeframe
        return decision_coordinator.build_walkforward_dashboard_payload(
            storage=storage,
            smart_engine=smart_engine,
            dataset_mode=eff_m,
            profile_id=profile_id,
            decision_engine_mode=decision_engine_mode,
            pending_date=pending_date,
            pending_limit=pending_limit,
        )

    # ---- Analytical Metadata Gate Config (Non-blocking; NO_TRADE = 0 always) ----
    @app.get("/api/gates/config")
    def api_get_signal_gates_config() -> Dict[str, Any]:
        return {
            "ok": True,
            "gates_config": storage.load_signal_gates_config(),
        }

    @app.post("/api/gates/config")
    def api_save_signal_gates_config(payload: SignalGatesConfigRequest) -> Dict[str, Any]:
        patch = payload.model_dump(exclude_unset=True)
        updated = storage.save_signal_gates_config(patch)
        return {
            "ok": True,
            "gates_config": updated,
        }

    # ---- 30-Team Locked Reference & Gematria Audit Endpoint ----
    @app.get("/api/nba/teams")
    def api_nba_teams() -> Dict[str, Any]:
        teams = list_all_30_teams_audit()
        return {"ok": True, "count": len(teams), "teams": teams}

    # ---- Tab 2: Nightly Signal Board & Suggested `3/3` Combo Basket ----
    @app.get("/api/nba/nightly-board")
    def api_nba_nightly_board(
        target_date: Optional[str] = Query(default=None),
        fullname_chain_id: Optional[str] = Query(default=None),
        tricode_chain_id: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        return build_nightly_signal_board(
            storage=storage,
            smart_engine=smart_engine,
            target_date=target_date,
            fullname_chain_id=fullname_chain_id,
            tricode_chain_id=tricode_chain_id,
        )

    # ---- Tab 5: Direct `FULL_NAME` vs `TRICODE` Statistical Comparison + 2/3-Leg `3/3` Combo Simulator ----
    @app.get("/api/nba/analytics-report")
    def api_nba_analytics_report(
        window: str = Query(default="all"),
        fullname_chain_id: Optional[str] = Query(default=None),
        tricode_chain_id: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        res = build_gematria_analytics_report(
            storage=storage,
            smart_engine=smart_engine,
            window=window,
            fullname_chain_id=fullname_chain_id,
            tricode_chain_id=tricode_chain_id,
        )
        res.pop("all_games_for_export", None)
        return res

    @app.get("/api/reports/export.xlsx")
    def api_export_analytics_reports_xlsx(
        window: str = Query(default="all"),
        fullname_chain_id: Optional[str] = Query(default=None),
        tricode_chain_id: Optional[str] = Query(default=None),
    ) -> Response:
        rep = build_gematria_analytics_report(
            storage=storage,
            smart_engine=smart_engine,
            window=window,
            fullname_chain_id=fullname_chain_id,
            tricode_chain_id=tricode_chain_id,
        )
        xlsx_bytes = export_analytics_report_xlsx(rep)
        date_tag = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
        filename = f"{ANALYTICS_REPORTS_XLSX_PREFIX}_{date_tag}.xlsx"
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/schema")
    def api_schema() -> Dict[str, Any]:
        return {
            "ok": True,
            "columns_count": len(COLUMNS_94),
            "derived_columns_count": len(DERIVED_COLUMNS),
            "train_cutoff_date": TRAIN_CUTOFF_DATE,
            "dataset_modes": list(DATASET_MODE_SPECS.values()),
            "decision_engine_modes": list(DECISION_ENGINE_SPECS.values()),
            "groups": [{"id": gid, "title": title} for gid, title in GROUP_TITLES.items()],
            "drawers": [{"id": did, "title": title} for did, title in DRAWER_TITLES.items()],
            "key_grid_columns": KEY_GRID_COLUMNS,
            "columns": [c.to_dict() for c in COLUMNS_94],
            "derived_columns": [c.to_dict() for c in DERIVED_COLUMNS],
        }

    # ---- Profiles & Isolated 5-Mode Read-Only Google Sheet Sync / 94 & 113-Col XLSX & CSV Upload ----
    @app.get("/api/profiles")
    def api_list_profiles(timeframe: Optional[str] = Query(default=None)) -> Dict[str, Any]:
        state = storage.load_profiles_state()
        target_id = mode_to_profile_id(timeframe) if timeframe else state["active_profile_id"]
        pq_path = storage.parquet_path(target_id)
        audit = engine.get_dataset_audit(target_id, pq_path) if pq_path.exists() else None
        return {
            "ok": True,
            **state,
            "active_audit": audit,
            "has_service_account_env": bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()),
        }

    @app.post("/api/profiles")
    def api_upsert_profile(payload: ProfileCreateRequest) -> Dict[str, Any]:
        try:
            prof = storage.upsert_profile(
                name=payload.name,
                spreadsheet_url=payload.spreadsheet_url,
                sheet_tab=payload.sheet_tab,
                profile_id=payload.profile_id,
                symbol=payload.symbol,
                gid=payload.gid,
                gematria_mode=payload.gematria_mode,
            )
            if prof["id"] in CORE_PROFILE_IDS and payload.spreadsheet_url.strip():
                m_core = profile_id_to_mode(prof["id"])
                storage.save_sheets_config(
                    spreadsheet_url=payload.spreadsheet_url.strip(),
                    tab_overrides={m_core: payload.sheet_tab} if payload.sheet_tab else None,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        sync_result = None
        sync_error = None
        if payload.auto_sync and str(prof.get("spreadsheet_url") or "").strip():
            try:
                if prof["id"] in CORE_PROFILE_IDS:
                    m_core = profile_id_to_mode(prof["id"])
                    single = _sync_5modes_from_sheets(
                        target_modes=[m_core],
                        strict_all_requested=True,
                        reconcile_nba_cdn=False,
                    )
                    sync_result = single["per_mode_summaries"].get(m_core)
                else:
                    raw_rows, auth_mode = fetch_google_sheet_readonly(
                        spreadsheet_url_or_id=prof["spreadsheet_url"],
                        sheet_tab=prof["sheet_tab"],
                        gid=prof.get("gid"),
                    )
                    pq_path = storage.parquet_path(prof["id"])
                    sync_result = rows_to_parquet(raw_rows, pq_path, source_label=f"gsheet:{auth_mode}")
                    storage.update_profile_sync_meta(prof["id"], f"gsheet:{auth_mode}")
                    _invalidate_profile_caches(prof["id"])
            except Exception as exc:
                sync_error = str(exc)

        state = storage.load_profiles_state()
        return {
            "ok": True,
            "profile": storage.get_profile(prof["id"]),
            "sync_result": sync_result,
            "sync_error": sync_error,
            **state,
        }

    @app.post("/api/profiles/activate")
    def api_activate_profile(payload: ProfileActivateRequest) -> Dict[str, Any]:
        try:
            state = storage.set_active_profile(payload.profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        pq_path = storage.parquet_path(state["active_profile_id"])
        audit = engine.get_dataset_audit(state["active_profile_id"], pq_path) if pq_path.exists() else None
        return {"ok": True, **state, "active_audit": audit}

    @app.delete("/api/profiles/{profile_id}")
    def api_delete_profile(profile_id: str) -> Dict[str, Any]:
        try:
            state = storage.delete_profile(profile_id)
            _invalidate_profile_caches(profile_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, **state}

    @app.post("/api/datasets/{profile_id}/sync")
    def api_sync_dataset(profile_id: str) -> Dict[str, Any]:
        try:
            prof = storage.get_profile(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

        if prof["id"] in CORE_PROFILE_IDS:
            m_core = profile_id_to_mode(prof["id"])
            try:
                single = _sync_5modes_from_sheets(
                    target_modes=[m_core],
                    strict_all_requested=True,
                    reconcile_nba_cdn=True,
                )
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            return {
                "ok": True,
                "message": single["message"],
                "summary": single["per_mode_summaries"].get(m_core),
                "audit": single["per_mode_audits"].get(m_core),
                "per_mode_audits": single["per_mode_audits"],
                "sheets_config": single["sheets_config"],
                "profile": storage.get_profile(prof["id"]),
            }

        if not str(prof.get("spreadsheet_url") or "").strip():
            raise HTTPException(
                status_code=400,
                detail="آدرس Google Sheet تنظیم نشده است؛ از پنجره «تنظیمات شیت‌ها» یا «آپلود اکسل ۹۴/۱۱۳ ستونی» استفاده کنید.",
            )

        try:
            raw_rows, auth_mode = fetch_google_sheet_readonly(
                spreadsheet_url_or_id=prof["spreadsheet_url"],
                sheet_tab=prof["sheet_tab"],
                gid=prof.get("gid"),
            )
            pq_path = storage.parquet_path(prof["id"])
            summary = rows_to_parquet(raw_rows, pq_path, source_label=f"gsheet:{auth_mode}")
            storage.update_profile_sync_meta(prof["id"], f"gsheet:{auth_mode}")
            _invalidate_profile_caches(prof["id"])
            audit = engine.get_dataset_audit(prof["id"], pq_path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        return {
            "ok": True,
            "message": f"همگام‌سازی Read-Only از تب '{prof['sheet_tab']}' با موفقیت در Parquet ذخیره شد.",
            "summary": summary,
            "audit": audit,
            "profile": storage.get_profile(prof["id"]),
        }

    @app.post("/api/datasets/{profile_id}/upload")
    async def api_upload_dataset(
        profile_id: str,
        file: UploadFile = File(...),
        sheet_tab: Optional[str] = Form(default=None),
    ) -> Dict[str, Any]:
        try:
            prof = storage.get_profile(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

        fname = (file.filename or "").lower()
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="فایل آپلودشده خالی است.")

        try:
            if fname.endswith(".csv") or fname.endswith(".tsv"):
                text = raw_bytes.decode("utf-8-sig", errors="replace")
                raw_rows = parse_csv_text(text)
                used_sheet = file.filename or "CSV"
            elif fname.endswith(".xlsx") or fname.endswith(".xlsm"):
                preferred = (sheet_tab or "").strip() or prof.get("sheet_tab")
                raw_rows, used_sheet = parse_xlsx_bytes(raw_bytes, preferred_sheet=preferred)
            else:
                raise ValueError("فرمت فایل باید .xlsx یا .csv باشد.")

            pq_path = storage.parquet_path(prof["id"])
            ref_meta = _find_existing_reference_meta() if len(raw_rows[0]) < 100 else []
            summary = rows_to_parquet(
                raw_rows,
                pq_path,
                source_label=f"upload:{used_sheet}",
                dataset_mode=prof.get("dataset_mode"),
                fallback_reference_meta=ref_meta if ref_meta else None,
            )
            storage.update_profile_sync_meta(prof["id"], f"upload:{used_sheet}")
            _invalidate_profile_caches(prof["id"])
            audit = engine.get_dataset_audit(prof["id"], pq_path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"خطا در پردازش فایل آپلودشده: {exc}")

        return {
            "ok": True,
            "message": f"فایل '{file.filename}' (تب '{used_sheet}') با موفقیت در اسلات ایزوله '{prof['id']}' ذخیره شد.",
            "summary": summary,
            "audit": audit,
            "profile": storage.get_profile(prof["id"]),
        }

    # ---- Audit & Workbench Metadata ----
    @app.get("/api/audit")
    def api_audit(
        profile_id: Optional[str] = Query(default=None),
        timeframe: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id, timeframe=timeframe)
        audit = engine.get_dataset_audit(prof["id"], pq_path)
        return {"ok": True, "profile": prof, "audit": audit}

    @app.get("/api/workbench/columns")
    def api_workbench_columns(
        profile_id: Optional[str] = Query(default=None),
        target_date: Optional[str] = Query(default=None),
        target_game_id: Optional[str] = Query(default=None),
        timeframe: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id, timeframe=timeframe)
        res = engine.get_columns_workbench(
            profile_id=prof["id"],
            parquet_path=pq_path,
            target_date=target_date,
            daily_only=True,
            target_game_id=target_game_id,
        )
        return {"ok": True, "profile": prof, **res}

    # ---- Core Filter Query (Funnel + 4 KPIs + Target Game Verdict + Grid) ----
    @app.post("/api/workbench/query")
    def api_workbench_query(payload: WorkbenchQueryRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        try:
            res = engine.query_workbench(
                profile_id=prof["id"],
                parquet_path=pq_path,
                filters=[f.model_dump() for f in payload.filters],
                target_date=payload.target_date,
                walk_forward=payload.walk_forward,
                daily_only=True,
                include_pending_in_grid=payload.include_pending_in_grid,
                page=payload.page,
                page_size=payload.page_size,
                sort_by=payload.sort_by,
                sort_dir=payload.sort_dir,
                search_text=payload.search_text,
                full_columns=payload.full_columns,
                target_game_id=payload.target_game_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "profile_id": prof["id"], "gematria_mode": mode, **res}

    @app.get("/api/workbench/query")
    def api_workbench_query_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = WorkbenchQueryRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid query payload: {exc}")
        return api_workbench_query(parsed)

    # ---- Auto-Rule Scanner 80%+ ----
    @app.post("/api/scanner/scan")
    def api_scanner_scan(payload: ScannerRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        res = engine.scan_target_rules(
            profile_id=prof["id"],
            parquet_path=pq_path,
            target_date=payload.target_date,
            min_win_rate=payload.min_win_rate,
            min_samples=payload.min_samples,
            max_combo_size=payload.max_combo_size,
            walk_forward=payload.walk_forward,
            daily_only=True,
            direction_filter=payload.direction_filter,
            limit=payload.limit,
            target_game_id=payload.target_game_id,
        )
        return {"ok": True, "profile_id": prof["id"], "gematria_mode": mode, **res}

    @app.get("/api/scanner/scan")
    def api_scanner_scan_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = ScannerRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid scanner payload: {exc}")
        return api_scanner_scan(parsed)

    # ---- Priority Formula Bank & Upcoming PENDING NBA Games Radar ----
    @app.get("/api/formulas")
    def api_get_formulas_and_radar(
        profile_id: Optional[str] = Query(default=None),
        timeframe: Optional[str] = Query(default=None),
        walk_forward: bool = Query(default=False),
        target_date: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id, timeframe=timeframe)
        formulas = storage.load_formulas()
        res = engine.evaluate_formulas_and_radar(
            profile_id=prof["id"],
            parquet_path=pq_path,
            formulas=formulas,
            walk_forward=walk_forward,
            target_date=target_date,
            daily_only=True,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.post("/api/formulas")
    def api_create_formula(payload: FormulaCreateRequest) -> Dict[str, Any]:
        if not payload.filters:
            raise HTTPException(status_code=400, detail="حداقل یک فیلتر فعال برای ذخیره فرمول لازم است.")
        created = storage.add_formula(
            name=payload.name,
            description=payload.description,
            expected_dir=payload.expected_dir,
            filters=[f.model_dump() for f in payload.filters],
        )
        return {"ok": True, "formula": created}

    @app.put("/api/formulas/reorder")
    def api_reorder_formulas(payload: FormulaReorderRequest) -> Dict[str, Any]:
        formulas = storage.reorder_formulas(payload.ordered_ids)
        return {"ok": True, "formulas": formulas}

    @app.post("/api/formulas/reset-defaults")
    def api_reset_default_formulas() -> Dict[str, Any]:
        formulas = storage.reset_default_formulas()
        return {"ok": True, "formulas": formulas}

    @app.put("/api/formulas/{formula_id}")
    def api_update_formula(formula_id: str, payload: FormulaUpdateRequest) -> Dict[str, Any]:
        patch = payload.model_dump(exclude_unset=True)
        if "filters" in patch and patch["filters"] is not None:
            patch["filters"] = [
                f.model_dump() if hasattr(f, "model_dump") else f for f in patch["filters"]
            ]
        try:
            updated = storage.update_formula(formula_id, patch)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {"ok": True, "formula": updated}

    @app.delete("/api/formulas/{formula_id}")
    def api_delete_formula(formula_id: str) -> Dict[str, Any]:
        formulas = storage.delete_formula(formula_id)
        return {"ok": True, "formulas": formulas}

    # ---- 4-Sheet Excel (.xlsx) Export (Kalshi-Free NBA 94-Column Export) ----
    @app.post("/api/export/xlsx")
    def api_export_xlsx(payload: WorkbenchQueryRequest) -> Response:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        formulas = storage.load_formulas()
        dumped_filters = [f.model_dump() for f in payload.filters]

        chains_state = storage.load_chains_state(timeframe=mode)
        req_chain = (
            next((c for c in chains_state["all_chains"] if c["id"] == payload.chain_id), None)
            if payload.chain_id
            else chains_state["active_chain"]
        )
        override_orders: Optional[List[int]] = None
        if not dumped_filters and req_chain and (req_chain.get("is_ensemble") or payload.chain_id):
            fallback_b = next(
                (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
                req_chain,
            )
            exp_steps = (
                []
                if req_chain.get("is_ensemble")
                else (
                    fallback_b.get("steps") or []
                    if (req_chain.get("is_empty") and not req_chain.get("steps"))
                    else (req_chain.get("steps") or [])
                )
            )
            auto_exp = smart_engine.run_auto_for_target(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=payload.target_date,
                target_game_id=payload.target_game_id,
                chain_steps=exp_steps,
                min_samples=int(req_chain.get("min_samples", 5)),
                max_cap=req_chain.get("max_cap"),
                order_mode=str(req_chain.get("order_mode") or "priority"),
                include_today=False,
                timeframe=mode,
                reference_chains=chains_state["chains"],
                ensemble_id=req_chain["id"] if req_chain.get("is_ensemble") else None,
            )
            export_proj = auto_exp.get("score_projections")
            override_orders = auto_exp.get("matched_row_orders")
        else:
            export_proj = smart_engine.query_manual_day(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=payload.target_date,
                target_game_id=payload.target_game_id,
                day_filter=payload.day_filter or "ALL",
                include_today=not payload.walk_forward,
                filters=dumped_filters,
                timeframe=mode,
            ).get("score_projections")

        xlsx_bytes = engine.export_filtered_xlsx(
            profile=prof,
            parquet_path=pq_path,
            filters=dumped_filters,
            formulas=formulas,
            target_date=payload.target_date,
            walk_forward=payload.walk_forward,
            daily_only=True,
            score_projections=export_proj,
            override_row_orders=override_orders,
            target_game_id=payload.target_game_id,
        )
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{EXPORT_XLSX_FILENAME}"'},
        )

    @app.get("/api/export/xlsx")
    def api_export_xlsx_get(q: str = Query(default="{}")) -> Response:
        try:
            parsed = WorkbenchQueryRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid export payload: {exc}")
        return api_export_xlsx(parsed)

    # ---- Smart Priority Chains (`FULL_NAME` vs `TRICODE`), 94-Col AutoFilter, Manual, Auto, Schedule & Optimizer ----
    def _build_chains_response(timeframe: str, profile_id: Optional[str] = None) -> Dict[str, Any]:
        mode = normalize_gematria_mode(timeframe)
        st = storage.load_chains_state(timeframe=mode)
        col_defaults: Dict[str, Dict[str, Any]] = {}
        try:
            prof, pq_path = _resolve_active_parquet(profile_id, timeframe=mode)
            col_defaults = smart_engine.get_column_default_tolerances(
                profile_id=prof["id"],
                parquet_path=pq_path,
                timeframe=mode,
            )
        except Exception:
            col_defaults = {}
        return {
            "ok": True,
            "core_3x3_columns": CORE_3X3_COLUMNS,
            "column_defaults": col_defaults,
            **st,
        }

    def _resolve_target_chain_for_run(
        chains_state: Dict[str, Any],
        requested_chain_id: Optional[str],
        explicit_steps: Optional[List[Any]],
    ) -> Tuple[Dict[str, Any], Optional[str]]:
        from .smart_narrowing import resolve_ensemble_id_for_mode

        active_ch = chains_state["active_chain"]
        mode = chains_state["timeframe"]
        if requested_chain_id:
            mapped_ens = resolve_ensemble_id_for_mode(requested_chain_id, mode)
            lookup_id = mapped_ens or requested_chain_id
            found = next(
                (c for c in chains_state["chains"] if c["id"] == lookup_id),
                None,
            ) or next(
                (c for c in chains_state["all_chains"] if c["id"] == lookup_id),
                None,
            )
            target_ch = found or active_ch
        else:
            target_ch = active_ch

        if target_ch.get("is_ensemble") and (
            requested_chain_id in (None, target_ch["id"]) or not explicit_steps
        ):
            return target_ch, str(target_ch["id"])
        return target_ch, None

    @app.get("/api/priority-chains")
    @app.get("/api/chains")
    def api_get_priority_chains(
        timeframe: str = Query(default=DEFAULT_DATASET_MODE),
        gematria_mode: Optional[str] = Query(default=None),
        profile_id: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        mode = _eff_mode(timeframe, gematria_mode)
        return _build_chains_response(timeframe=mode, profile_id=profile_id)

    @app.post("/api/priority-chains")
    @app.post("/api/chains")
    def api_save_priority_chain(payload: ChainSaveRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        steps_dumped = [s.model_dump() for s in payload.steps] if payload.steps is not None else None
        eff_chain_id = payload.chain_id or payload.active_chain_id
        try:
            state = storage.save_chain_or_activate(
                chain_id=eff_chain_id,
                name=payload.name,
                method_badge=payload.method_badge,
                order_mode=payload.order_mode,
                min_samples=payload.min_samples,
                max_cap=payload.max_cap,
                steps=steps_dumped,
                reset_defaults=payload.reset_defaults,
                delete_chain_id=payload.delete_chain_id,
                timeframe=mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

        decision_coordinator.invalidate(mode_to_profile_id(mode))

        col_defaults: Dict[str, Dict[str, Any]] = {}
        try:
            prof, pq_path = _resolve_active_parquet(None, timeframe=state["timeframe"])
            col_defaults = smart_engine.get_column_default_tolerances(
                profile_id=prof["id"],
                parquet_path=pq_path,
                timeframe=state["timeframe"],
            )
        except Exception:
            col_defaults = {}
        return {"ok": True, "column_defaults": col_defaults, **state}

    @app.put("/api/priority-chains")
    @app.put("/api/chains")
    def api_put_priority_chain_root(payload: ChainSaveRequest) -> Dict[str, Any]:
        from .smart_narrowing import ALL_BUILTIN_CHAIN_IDS, ALL_ENSEMBLE_CHAIN_IDS

        eff_chain_id = payload.chain_id or payload.active_chain_id
        if eff_chain_id and (
            eff_chain_id in ALL_BUILTIN_CHAIN_IDS or eff_chain_id in ALL_ENSEMBLE_CHAIN_IDS
        ):
            raise HTTPException(
                status_code=400,
                detail="فرمول‌های پایه و توافقی قفل هستند و قابل بازنویسی در PUT نمی‌باشند.",
            )
        return api_save_priority_chain(payload)

    @app.put("/api/priority-chains/{chain_id}")
    @app.put("/api/chains/{chain_id}")
    def api_put_priority_chain_by_id(
        chain_id: str,
        payload: Optional[ChainSaveRequest] = None,
    ) -> Dict[str, Any]:
        from .smart_narrowing import ALL_BUILTIN_CHAIN_IDS, ALL_ENSEMBLE_CHAIN_IDS

        if chain_id in ALL_BUILTIN_CHAIN_IDS or chain_id in ALL_ENSEMBLE_CHAIN_IDS:
            raise HTTPException(
                status_code=400,
                detail="فرمول‌های پایه و توافقی قفل هستند و قابل بازنویسی در PUT نمی‌باشند.",
            )
        eff_payload = payload or ChainSaveRequest(chain_id=chain_id)
        eff_payload.chain_id = chain_id
        return api_save_priority_chain(eff_payload)

    @app.delete("/api/priority-chains/{chain_id}")
    @app.delete("/api/chains/{chain_id}")
    def api_delete_priority_chain_by_id(
        chain_id: str,
        timeframe: str = Query(default=DEFAULT_DATASET_MODE),
    ) -> Dict[str, Any]:
        return api_save_priority_chain(
            ChainSaveRequest(delete_chain_id=chain_id, timeframe=timeframe)
        )

    @app.get("/api/priority-chains/consensus")
    @app.get("/api/chains/consensus")
    def api_get_formula_consensus(
        timeframe: str = Query(default=DEFAULT_DATASET_MODE),
        gematria_mode: Optional[str] = Query(default=None),
        target_date: Optional[str] = Query(default=None),
        target_game_id: Optional[str] = Query(default=None),
        profile_id: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        mode = _eff_mode(timeframe, gematria_mode)
        prof, pq_path = _resolve_active_parquet(profile_id, timeframe=mode)
        chains_state = storage.load_chains_state(timeframe=mode)
        res = smart_engine.compute_formula_consensus(
            profile_id=prof["id"],
            parquet_path=pq_path,
            chains_for_tf=chains_state["chains"],
            target_date=target_date,
            timeframe=mode,
            target_game_id=target_game_id,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/ensemble-leaderboard")
    def api_get_ensemble_leaderboard(
        profile_id: Optional[str] = Query(default=None),
        timeframe: str = Query(default=DEFAULT_DATASET_MODE),
        gematria_mode: Optional[str] = Query(default=None),
        target_date: Optional[str] = Query(default=None),
        target_game_id: Optional[str] = Query(default=None),
        include_self: bool = Query(default=False),
    ) -> Dict[str, Any]:
        mode = _eff_mode(timeframe, gematria_mode)
        prof, pq_path = _resolve_active_parquet(profile_id, timeframe=mode)
        chains_state = storage.load_chains_state(timeframe=mode)
        res = smart_engine.compute_ensemble_leaderboard(
            profile_id=prof["id"],
            parquet_path=pq_path,
            chains_for_tf=chains_state["chains"],
            timeframe=mode,
            target_date=target_date,
            include_self=include_self,
            target_game_id=target_game_id,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.post("/api/autofilter/facet")
    def api_autofilter_facet(payload: AutoFilterFacetRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        try:
            res = smart_engine.get_autofilter_column_facet(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                col_key=payload.col_key,
                target_date=payload.target_date,
                day_filter=payload.day_filter,
                include_today=payload.include_today,
                filters=[f.model_dump() for f in payload.filters],
                search=payload.search,
                limit=payload.limit,
                timeframe=mode,
                target_game_id=payload.target_game_id,
            )
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/autofilter/facet")
    def api_autofilter_facet_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = AutoFilterFacetRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid autofilter facet payload: {exc}")
        return api_autofilter_facet(parsed)

    @app.post("/api/manual/query")
    def api_manual_day_query(payload: ManualDayQueryRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        chains_state = storage.load_chains_state(timeframe=mode)
        res = smart_engine.query_manual_day(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            target_date=payload.target_date,
            target_game_id=payload.target_game_id,
            day_filter=payload.day_filter,
            include_today=payload.include_today,
            filters=[f.model_dump() for f in payload.filters],
            date_search=payload.date_search,
            page=payload.page,
            page_size=payload.page_size,
            full_columns=payload.full_columns,
            extra_dropdown_cols=payload.extra_dropdown_cols,
            timeframe=mode,
            reference_chains=chains_state["chains"],
            consensus_sizing_enabled=payload.consensus_sizing_enabled,
            gates_config=storage.load_signal_gates_config(),
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/manual/query")
    def api_manual_day_query_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = ManualDayQueryRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid manual query payload: {exc}")
        return api_manual_day_query(parsed)

    @app.post("/api/auto/run")
    def api_auto_run(payload: AutoRunRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        chains_state = storage.load_chains_state(timeframe=mode)
        target_chain, ens_id = _resolve_target_chain_for_run(
            chains_state, payload.chain_id, payload.steps
        )
        fallback_builtin = next(
            (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
            target_chain,
        )
        default_steps = (
            fallback_builtin["steps"]
            if (target_chain.get("is_empty") and not target_chain.get("steps"))
            else target_chain["steps"]
        )
        steps = [s.model_dump() for s in payload.steps] if payload.steps is not None else default_steps
        min_s = payload.min_samples if payload.min_samples is not None else target_chain.get("min_samples", 5)
        max_c = payload.max_cap if payload.max_cap is not None else target_chain.get("max_cap")
        ord_m = payload.order_mode or target_chain.get("order_mode", "priority")
        badge = payload.method_badge or target_chain.get("method_badge", "NBA-PLAYERJ1-BASE1")

        res = smart_engine.run_auto_for_target(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            target_date=payload.target_date,
            target_game_id=payload.target_game_id,
            chain_steps=steps,
            min_samples=min_s,
            max_cap=max_c,
            include_today=payload.include_today,
            method_badge=badge,
            order_mode=ord_m,
            timeframe=mode,
            reference_chains=chains_state["chains"],
            ensemble_id=ens_id,
            consensus_sizing_enabled=payload.consensus_sizing_enabled,
            gates_config=storage.load_signal_gates_config(),
        )
        try:
            idx_ds = smart_engine._get_indexed(prof["id"], pq_path, timeframe=mode)
            _, _, t_pos = idx_ds.resolve_target_pos(payload.target_date, payload.target_game_id)
            res["decision_engine"] = decision_coordinator.get_single_game_decision_summary(
                storage=storage,
                smart_engine=smart_engine,
                mode=mode,
                profile_id=prof["id"],
                parquet_path=pq_path,
                target_pos=t_pos,
            )
        except Exception:
            res["decision_engine"] = None
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/auto/run")
    def api_auto_run_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = AutoRunRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid auto run payload: {exc}")
        return api_auto_run(parsed)

    @app.post("/api/weekly/schedule")
    def api_weekly_schedule(payload: WeeklyScheduleRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        chains_state = storage.load_chains_state(timeframe=mode)
        target_chain, ens_id = _resolve_target_chain_for_run(
            chains_state, payload.chain_id, payload.steps
        )
        fallback_builtin = next(
            (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
            target_chain,
        )
        default_steps = (
            fallback_builtin["steps"]
            if (target_chain.get("is_empty") and not target_chain.get("steps"))
            else target_chain["steps"]
        )
        steps = [s.model_dump() for s in payload.steps] if payload.steps is not None else default_steps
        min_s = payload.min_samples if payload.min_samples is not None else target_chain.get("min_samples", 5)
        max_c = payload.max_cap if payload.max_cap is not None else target_chain.get("max_cap")
        ord_m = payload.order_mode or target_chain.get("order_mode", "priority")

        res = smart_engine.run_weekly_schedule(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            chain_steps=steps,
            window=payload.window,
            min_samples=min_s,
            max_cap=max_c,
            order_mode=ord_m,
            include_pending_52=payload.include_pending_52,
            start_date=payload.start_date,
            end_date=payload.end_date,
            timeframe=mode,
            ensemble_id=ens_id,
            reference_chains=chains_state["chains"],
            gates_config=storage.load_signal_gates_config(),
        )
        return {"ok": True, "profile_id": prof["id"], "chain_name": target_chain["name"], **res}

    @app.get("/api/weekly/schedule")
    def api_weekly_schedule_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = WeeklyScheduleRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid weekly schedule payload: {exc}")
        return api_weekly_schedule(parsed)

    @app.post("/api/optimizer/optimize")
    def api_optimizer_optimize(payload: OptimizerRequest) -> Dict[str, Any]:
        mode = _eff_mode(payload.timeframe, payload.gematria_mode)
        prof, pq_path = _resolve_active_parquet(payload.profile_id, timeframe=mode)
        res = smart_engine.optimize_priority_columns(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            min_samples=payload.min_samples,
            max_steps=payload.max_steps,
            require_day_first=payload.require_day_first,
            target_window=payload.target_window,
            timeframe=mode,
            enforce_matchup_early=payload.enforce_matchup_early,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/optimizer/optimize")
    def api_optimizer_optimize_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = OptimizerRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid optimizer payload: {exc}")
        return api_optimizer_optimize(parsed)

    @app.post("/api/optimizer/discover-lock")
    def api_optimizer_discover_and_lock(
        payload: Optional[DiscoverLockRequest] = Body(default=None),
    ) -> Dict[str, Any]:
        """
        Out-of-Sample (`Train < 2026-10-01`, `Selection Bias = 0`) Priority Chain Discovery & Lock:
        Discovers and locks top 3 diverse chains into isolated `پایه ۱`, `کشف ۱`, `کشف ۲` slots
        for a single mode or all 5 modes (`mode="ALL"`).
        """
        req = payload or DiscoverLockRequest()
        raw_m = (req.mode or "ALL").strip().upper()
        if raw_m == "ALL":
            modes_target = [
                m for m in DATASET_MODES if storage.parquet_path(mode_to_profile_id(m)).exists()
            ]
            if not modes_target:
                raise HTTPException(
                    status_code=400,
                    detail="هیچ تب داده‌ای همگام‌سازی نشده است؛ ابتدا ۵ تب را از Google Sheets همگام‌سازی کنید.",
                )
        else:
            modes_target = [normalize_dataset_mode(raw_m)]

        results_by_mode: Dict[str, Any] = {}
        for m in modes_target:
            try:
                res_m = smart_engine.discover_and_lock_mode_chains(
                    storage=storage,
                    mode=m,
                    min_samples=req.min_samples,
                    max_steps=req.max_steps,
                )
                decision_coordinator.invalidate(mode_to_profile_id(m))
                results_by_mode[m] = res_m
            except Exception as exc:
                if raw_m != "ALL":
                    raise HTTPException(status_code=400, detail=str(exc))
                results_by_mode[m] = {"ok": False, "dataset_mode": m, "error": str(exc)}

        return {
            "ok": True,
            "train_cutoff_date": TRAIN_CUTOFF_DATE,
            "selection_bias": 0,
            "locked_modes": [m for m, r in results_by_mode.items() if r.get("ok")],
            "results_by_mode": results_by_mode,
        }

    # ---- Serve Compiled React SPA in Single-Container Production Mode ----
    if FRONTEND_DIST.exists():
        assets_dir = FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> Response:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (FRONTEND_DIST / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST.resolve())):
                return FileResponse(str(candidate))
            index_html = FRONTEND_DIST / "index.html"
            if index_html.exists():
                return FileResponse(str(index_html))
            return SafeJSONResponse({"ok": True, "service": f"{SERVICE_CODE} API"})

    return app


app = create_app()
