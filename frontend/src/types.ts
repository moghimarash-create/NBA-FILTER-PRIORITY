export type ActiveTab = 'manual' | 'auto' | 'weekly' | 'optimizer' | 'daily_report';
export type DatasetMode = 'PLAYER_J1' | 'SCENARIO_C' | 'SCENARIO_B' | 'FULL_NAME' | 'TRICODE';
export type GematriaMode = DatasetMode;
export type TimeframeMode = DatasetMode;
export type DecisionEngineMode = 'HYBRID_ASTRO_FORM' | 'PURE_ASTRO_94' | 'CONTROL_FORM_ONLY';

export interface DatasetModeMetaItem {
  mode: DatasetMode;
  profile_id: string;
  base1_id: string;
  disc1_id: string;
  disc2_id: string;
  default_ensemble_id: string;
  short_fa: string;
  subtitle_fa: string;
  primary_tab: string;
  fallback_tab: string;
  badge_prefix: string;
  is_differential: boolean;
  is_default: boolean;
}

export const DATASET_MODES_ORDER: readonly DatasetMode[] = [
  'PLAYER_J1',
  'SCENARIO_C',
  'SCENARIO_B',
  'FULL_NAME',
  'TRICODE',
];

export const DATASET_MODE_META: Record<DatasetMode, DatasetModeMetaItem> = {
  PLAYER_J1: {
    mode: 'PLAYER_J1',
    profile_id: 'nba_player_j1',
    base1_id: 'nba-player-j1-base-1',
    disc1_id: 'player_j1_discovery_1',
    disc2_id: 'player_j1_discovery_2',
    default_ensemble_id: 'player_j1_ens_ref3_aligned',
    short_fa: 'PLAYER_J1 ★',
    subtitle_fa: '۱۲+۱ بازیکن با فرمول J1 (تفاضلی)',
    primary_tab: 'NBA_113COL_UPLOADER_PLAYER_J1',
    fallback_tab: 'NBA_94COL_PLAYER_J1',
    badge_prefix: 'NBA-PLAYERJ1',
    is_differential: true,
    is_default: true,
  },
  SCENARIO_C: {
    mode: 'SCENARIO_C',
    profile_id: 'nba_scenario_c',
    base1_id: 'nba-scenario-c-base-1',
    disc1_id: 'scenario_c_discovery_1',
    disc2_id: 'scenario_c_discovery_2',
    default_ensemble_id: 'scenario_c_ens_ref3_aligned',
    short_fa: 'SCENARIO_C',
    subtitle_fa: 'تیم + استادیوم + قطب افق ASC/DSC',
    primary_tab: 'NBA_113COL_UPLOADER_SCENARIO_C',
    fallback_tab: 'NBA_94COL_SCENARIO_C',
    badge_prefix: 'NBA-SCENARIOC',
    is_differential: true,
    is_default: false,
  },
  SCENARIO_B: {
    mode: 'SCENARIO_B',
    profile_id: 'nba_scenario_b',
    base1_id: 'nba-scenario-b-base-1',
    disc1_id: 'scenario_b_discovery_1',
    disc2_id: 'scenario_b_discovery_2',
    default_ensemble_id: 'scenario_b_ens_ref3_aligned',
    short_fa: 'SCENARIO_B',
    subtitle_fa: 'تیم + استادیوم بدون افق (تفاضلی)',
    primary_tab: 'NBA_113COL_UPLOADER_SCENARIO_B',
    fallback_tab: 'NBA_94COL_SCENARIO_B',
    badge_prefix: 'NBA-SCENARIOB',
    is_differential: true,
    is_default: false,
  },
  FULL_NAME: {
    mode: 'FULL_NAME',
    profile_id: 'nba_fullname',
    base1_id: 'nba-fullname-base-1',
    disc1_id: 'fullname_discovery_1',
    disc2_id: 'fullname_discovery_2',
    default_ensemble_id: 'ens_ref3_aligned',
    short_fa: 'FULL_NAME',
    subtitle_fa: 'تک‌لایه نام کامل ۳۰ تیم',
    primary_tab: 'NBA_113COL_UPLOADER_FULLNAME',
    fallback_tab: 'NBA_94COL_FULLNAME',
    badge_prefix: 'NBA-FULLNAME',
    is_differential: false,
    is_default: false,
  },
  TRICODE: {
    mode: 'TRICODE',
    profile_id: 'nba_tricode',
    base1_id: 'nba-tricode-base-1',
    disc1_id: 'tricode_discovery_1',
    disc2_id: 'tricode_discovery_2',
    default_ensemble_id: 'tricode_ens_ref3_aligned',
    short_fa: 'TRICODE',
    subtitle_fa: 'تک‌لایه کد ۳حرفی ۳۰ تیم',
    primary_tab: 'NBA_113COL_UPLOADER_TRICODE',
    fallback_tab: 'NBA_94COL_TRICODE',
    badge_prefix: 'NBA-TRICODE',
    is_differential: false,
    is_default: false,
  },
};

export const CORE_LOCKED_PROFILE_IDS: readonly string[] = [
  'nba_player_j1',
  'nba_scenario_c',
  'nba_scenario_b',
  'nba_fullname',
  'nba_tricode',
];

export interface ColumnSchemaItem {
  index: number;
  excel_letter: string;
  col_key: string;
  name: string;
  persian_label: string;
  group_id: number;
  group_title: string;
  kind: 'categorical' | 'numeric' | 'discrete_numeric' | 'date' | 'blank';
  has_numeric: boolean;
  is_outcome: boolean;
  scanner_eligible: boolean;
}

export interface DatasetProfile {
  id: string;
  name: string;
  symbol: string;
  dataset_mode?: DatasetMode;
  gematria_mode?: GematriaMode;
  is_differential?: boolean;
  short_label_fa?: string;
  spreadsheet_url: string;
  spreadsheet_id: string;
  sheet_tab: string;
  gid?: string | null;
  fallback_tab?: string;
  fallback_gid?: string;
  auto_sync_sheets?: boolean;
  is_default: boolean;
  has_parquet?: boolean;
  last_synced_at?: string | null;
  last_sync_source?: string | null;
}

export interface DateEntry {
  date: string;
  actual_dir: string;
  weekday: string;
  games_count?: number;
  settled_count?: number;
  up_count?: number;
  down_count?: number;
  pending_count?: number;
}

export interface PregameTeamRecord {
  season: string;
  home_tricode: string;
  away_tricode: string;
  home_wins: number;
  home_losses: number;
  home_games: number;
  home_record: string;
  home_win_pct: number | null;
  away_wins: number;
  away_losses: number;
  away_games: number;
  away_record: string;
  away_win_pct: number | null;
  win_pct_diff: number | null;
  both_min5_games: boolean;
}

export interface SignalGatesConfig {
  quality_gate_enabled: boolean;
  require_3of3: boolean;
  min_purity_pct: number;
  mismatch_veto_enabled: boolean;
  mismatch_min_team_games: number;
  mismatch_threshold_pct: number;
}

export interface SignalGateEvaluation {
  signal_status: 'ACTIONABLE' | 'NO_TRADE';
  is_actionable: boolean;
  is_mismatch_veto: boolean;
  is_weak_2of3: boolean;
  is_low_purity: boolean;
  primary_reason: 'MISMATCH_VETO' | 'WEAK_2OF3' | 'LOW_PURITY' | null;
  reasons: string[];
  badge_fa: string;
  pregame_win_pct_diff: number | null;
  home_pre_record: string;
  away_pre_record: string;
  home_pre_win_pct: number | null;
  away_pre_win_pct: number | null;
  home_pre_games: number;
  away_pre_games: number;
  mismatch_eligible: boolean;
}

export interface ActionableSignalsSummary {
  games: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  coverage_pct: number;
  pending_games?: number;
}

export interface NoTradeSignalsSummary {
  games: number;
  would_have_won: number;
  avoided_losses: number;
  counterfactual_win_rate_pct: number;
  share_pct?: number;
  mismatch_veto_games: number;
  mismatch_avoided_losses: number;
  weak_or_low_purity_games?: number;
  pending_games?: number;
  pending_mismatch_veto?: number;
}

export interface NBAGameSummary {
  row_order?: number;
  game_id: string;
  date: string;
  matchup: string;
  away_tricode: string;
  home_tricode: string;
  away_full_name: string;
  home_full_name: string;
  arena_name: string;
  arena_city?: string;
  arena_tz?: string;
  is_neutral?: boolean;
  start_time_et?: string;
  start_time_local?: string;
  deg1: number;
  deg2: number;
  deg3: number;
  asc_deg?: number;
  mc_deg?: number;
  actual_dir: string;
  away_score?: number | null;
  home_score?: number | null;
  margin?: number | null;
  total_points?: number | null;
  game_status?: number;
  game_status_text?: string;
  pregame?: PregameTeamRecord;
}

export interface DatasetAudit {
  profile_id: string;
  columns_count: number;
  total_rows: number;
  daily_rows: number;
  weekly_monthly_rows: number;
  settled_rows: number;
  up_rows: number;
  down_rows: number;
  pending_rows: number;
  unique_dates_count?: number;
  min_date: string;
  max_date: string;
  last_settled_date: string;
  first_pending_date: string;
  dates: DateEntry[];
  games_by_date?: Record<string, NBAGameSummary[]>;
  parquet_size_kb: number;
  query_ms: number;
}

export interface ManualFilterInput {
  col_key: string;
  mode: 'categorical' | 'range';
  values: string[];
  tolerance?: number | null;
  min?: number | string | null;
  max?: number | string | null;
  lock_target?: boolean;
  negate?: boolean;
  enabled: boolean;
}

export interface DropdownOption {
  value: string;
  count: number;
  up_count: number;
  down_count: number;
  win_rate_pct: number;
  dominant_dir: 'UP' | 'DOWN' | 'TIE';
  is_target: boolean;
}

export interface DropdownMeta {
  col_key: string;
  index?: number;
  excel_letter: string;
  name: string;
  short_label: string;
  persian_label: string;
  group_id?: number;
  group_title?: string;
  kind: string;
  has_numeric: boolean;
  is_outcome?: boolean;
  excel_min: number | null;
  excel_max: number | null;
  target_value: string;
  target_num: number | null;
  target_count: number;
  target_up_count?: number;
  target_down_count?: number;
  total_distinct?: number;
  matching_distinct?: number;
  options: DropdownOption[];
}

export interface AutoFilterFacetResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  target_date: string;
  target_game_id?: string;
  context_pool_rows: number;
  facet: DropdownMeta;
}

export interface NextRecommendation {
  col_key: string;
  excel_letter: string;
  name: string;
  short_label: string;
  persian_label: string;
  value: string;
  count: number;
  up_count: number;
  down_count: number;
  win_rate_pct: number;
}

export interface AppliedManualFilter {
  col_key: string;
  name: string;
  persian_label?: string;
  excel_letter: string;
  clamped_range?: [number, number] | null;
  values: string[];
  tolerance?: number | string | null;
  min?: number | string | null;
  max?: number | string | null;
  lock_target?: boolean;
  negate?: boolean;
  after_count?: number;
  after_up?: number;
  after_down?: number;
}

export interface NBATwinGamePoint {
  game_id: string;
  date: string;
  matchup: string;
  arena_name?: string;
  actual_dir: 'UP' | 'DOWN';
  open_price: number;
  close_price: number;
  price_change: number;
  return_pct: number;
  away_score: number;
  home_score: number;
  margin: number;
  total_points: number;
  overlap_count?: number;
  matched_members?: string[];
}

export interface ScoreProjectionsPayload {
  timeframe: GematriaMode;
  gematria_mode: GematriaMode;
  target_date: string;
  target_game_id: string;
  matchup: string;
  arena_name: string;
  deg1: number;
  deg2: number;
  deg3: number;
  strict_walk_forward: boolean;
  max_twin_date: string | null;
  predicted_dir: 'UP' | 'DOWN';
  actual_dir: string;
  total_twins: number;
  up_twins: number;
  down_twins: number;
  aligned_count: number;
  adverse_count: number;
  median_away_score: number | null;
  median_home_score: number | null;
  median_margin: number | null;
  p25_margin: number | null;
  p75_margin: number | null;
  median_total_points: number | null;
  twins: NBATwinGamePoint[];
}

export type ConsensusSizingTier = 'FULL' | 'STRONG' | 'CAUTIOUS' | 'CONTRARIAN';

export interface ConsensusSizingMeta {
  enabled: boolean;
  source: string;
  tier: ConsensusSizingTier;
  is_combo_eligible?: boolean;
  predicted_dir: 'UP' | 'DOWN';
  consensus_dir: 'UP' | 'DOWN';
  is_aligned_with_consensus: boolean;
  agree_count: number;
  aligned_votes: number;
  reference_agree_count: number;
  total_members: number;
  vote_ratio_label: string;
  raw_multiplier: number;
  effective_multiplier: number;
  multiplier: number;
  badge_text: string;
  effective_badge_text?: string;
}

export interface RowSummary {
  row_order: number;
  display_rank?: number;
  timeframe?: GematriaMode;
  gematria_mode?: GematriaMode;
  game_id?: string;
  matchup?: string;
  away_tricode?: string;
  home_tricode?: string;
  away_full_name?: string;
  home_full_name?: string;
  arena_name?: string;
  arena_city?: string;
  arena_state?: string;
  arena_tz?: string;
  arena_lat?: number;
  arena_lon?: number;
  is_neutral?: boolean;
  start_time_utc?: string;
  start_time_local?: string;
  start_time_et?: string;
  deg1?: number;
  deg2?: number;
  deg3?: number;
  home_gem?: number;
  away_gem?: number;
  combined_gem?: number;
  asc_deg?: number;
  mc_deg?: number;
  game_status?: number;
  game_status_text?: string;
  away_score?: number | null;
  home_score?: number | null;
  margin?: number | null;
  total_points?: number | null;
  date: string;
  date_raw: string;
  day: string;
  weekday: string;
  price: number | null;
  open_price: number | null;
  close_price: number | null;
  price_change: number | null;
  return_pct: number | null;
  actual_dir: string;
  prim: string[];
  final: string[];
  ele_p: string[];
  geo_fig: string;
  cells: Record<string, string>;
  overlap_count?: number;
  total_member_overlap_count?: number;
  matched_members?: string[];
  pregame?: PregameTeamRecord;
}

export interface ManualDayResponse {
  ok: boolean;
  profile_id: string;
  timeframe?: GematriaMode;
  gematria_mode?: GematriaMode;
  query_ms: number;
  target_date: string;
  target_game_id?: string;
  games_on_date?: NBAGameSummary[];
  target_day: string;
  target_day_persian: string;
  day_filter: string;
  resolved_day_name: string;
  include_today: boolean;
  base_pool_rows: number;
  target_row: RowSummary;
  pregame_team_strength?: PregameTeamRecord;
  signal_gate?: SignalGateEvaluation;
  gates_config?: SignalGatesConfig;
  next_recommendation?: NextRecommendation | null;
  stats: {
    total_rows: number;
    up_count: number;
    down_count: number;
    avg_up: number;
    avg_down: number;
    sum_price_change: number;
    avg_price_change: number;
    win_rate_pct: number;
    dominant_dir: string;
  };
  dropdowns: DropdownMeta[];
  applied_filters: AppliedManualFilter[];
  pagination: {
    page: number;
    page_size: number;
    total_rows: number;
    total_pages: number;
    from_row: number;
    to_row: number;
  };
  rows: RowSummary[];
  score_projections?: ScoreProjectionsPayload;
  formula_consensus?: FormulaConsensusPayload | null;
  consensus_sizing?: ConsensusSizingMeta;
}

export interface ChainStep {
  col_key: string;
  mode: 'exact' | 'range' | 'sign_range';
  tolerance: number;
  enabled: boolean;
  label?: string;
}

export interface ColumnDefaultTolerance {
  col_key: string;
  eligible: boolean;
  mode: 'exact' | 'range' | 'sign_range';
  tolerance: number;
  has_numeric_bounds: boolean;
  excel_min: number | null;
  excel_max: number | null;
  sign_quantiles?: {
    q33: number;
    q50: number;
    q67: number;
    train_nonzero_n: number;
    train_cutoff_date: string;
  } | null;
  family_key: string;
  family_label: string;
}

export type EnsemblePoolMode = 'union' | 'aligned';

export interface PriorityChain {
  id: string;
  timeframe?: GematriaMode;
  gematria_mode?: GematriaMode;
  locked_builtin?: boolean;
  is_ensemble?: boolean;
  ensemble_group?: 'base3' | 'ref3' | 'base5' | string;
  pool_mode?: EnsemblePoolMode;
  is_discovery_slot?: boolean;
  discovery_slot?: number;
  is_empty?: boolean;
  slot_type?: 'builtin' | 'discovery_1' | 'discovery_2' | 'custom' | 'ensemble' | string;
  name: string;
  method_badge: string;
  order_mode?: 'priority' | 'largest_freq';
  min_samples: number;
  max_cap?: number | null;
  steps: ChainStep[];
}

export interface EnsembleMemberAnatomyItem {
  member_index: number;
  chain_id: string;
  slot_type: string;
  short_label: string;
  name: string;
  method_badge: string;
  order_mode: string;
  min_samples: number;
  max_cap?: number | null;
  predicted_dir: 'UP' | 'DOWN';
  confidence_pct: number;
  up_count: number;
  down_count: number;
  final_count: number;
  applied_steps: number;
  skipped_steps: number;
  applied_preview: string;
  is_aligned: boolean;
  pool_status: 'INCLUDED' | 'EXCLUDED_MINORITY' | string;
  max_twin_date?: string | null;
}

export interface EnsembleExecutionMeta {
  ensemble_id: string;
  name: string;
  method_badge: string;
  ensemble_group: 'base3' | 'ref3' | 'base5' | string;
  pool_mode: EnsemblePoolMode;
  predicted_dir: 'UP' | 'DOWN';
  up_votes: number;
  down_votes: number;
  agree_count: number;
  total_members: number;
  included_members_count: number;
  excluded_members_count: number;
  is_unanimous: boolean;
  vote_badge: string;
  raw_twins_sum: number;
  unique_twins_count: number;
  deduplicated_overlap_removed: number;
  empty_discovery_slots: string[];
  overlap_distribution: Record<string, number>;
  members: EnsembleMemberAnatomyItem[];
}

export interface EnsembleLeaderboardWindowStats {
  key: string;
  label: string;
  wins: number;
  losses: number;
  days: number;
  dropped: number;
  win_rate_pct: number;
  pnl_usd: number;
  unanimous_games?: number;
  unanimous_win_rate_pct?: number;
  avg_confidence_pct: number;
  avg_unique_twins: number;
}

export interface EnsembleLeaderboardTargetPreview {
  target_date: string;
  target_game_id?: string;
  matchup?: string;
  actual_dir: string;
  outcome: 'WIN' | 'LOSS' | 'PENDING' | 'UNKNOWN';
  predicted_dir: 'UP' | 'DOWN';
  up_votes: number;
  down_votes: number;
  agree_count: number;
  total_members: number;
  is_unanimous: boolean;
  vote_badge: string;
  unique_twins: number;
  raw_twins_sum: number;
  deduplicated_overlap_removed: number;
  up_twins: number;
  down_twins: number;
  confidence_pct: number;
}

export interface EnsembleLeaderboardItem {
  rank: number;
  chain_id: string;
  name: string;
  method_badge: string;
  timeframe: GematriaMode;
  gematria_mode?: GematriaMode;
  is_ensemble: boolean;
  locked_builtin: boolean;
  ensemble_group: 'base3' | 'ref3' | 'base5' | string;
  pool_mode: EnsemblePoolMode;
  members_count: number;
  member_labels: string[];
  empty_discovery_slots: string[];
  dropped: number;
  coverage_pct: number;
  windows: Record<string, EnsembleLeaderboardWindowStats>;
  w1_key: string;
  w2_key: string;
  w3_key: string;
  w4_key: string;
  w1_label: string;
  w2_label: string;
  w3_label: string;
  w4_label: string;
  w1_win_rate: number;
  w1_wins: number;
  w1_days: number;
  w1_dropped: number;
  w1_pnl_usd: number;
  w2_win_rate: number;
  w2_wins: number;
  w2_days: number;
  w2_dropped: number;
  w2_pnl_usd: number;
  w3_win_rate: number;
  w3_wins: number;
  w3_days: number;
  w3_dropped: number;
  w3_pnl_usd: number;
  w4_win_rate: number;
  w4_wins: number;
  w4_days: number;
  w4_dropped: number;
  w4_pnl_usd: number;
  tp1_hit_pct: number;
  tp2_hit_pct: number;
  unanimous_win_rate_pct?: number;
  avg_confidence_pct: number;
  avg_unique_twins: number;
  pnl_1y_usd: number;
  composite_score: number;
  target_preview: EnsembleLeaderboardTargetPreview;
}

export interface EnsembleLeaderboardResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  timeframe: GematriaMode;
  gematria_mode?: GematriaMode;
  target_date: string;
  target_game_id?: string;
  include_self: boolean;
  strict_walk_forward: boolean;
  dropped: number;
  window_keys: string[];
  window_labels: string[];
  evaluated_members_count: number;
  has_discovery_1: boolean;
  has_discovery_2: boolean;
  ensembles: EnsembleLeaderboardItem[];
}

export interface FormulaConsensusItem {
  chain_id: string;
  slot_type: 'builtin_1' | 'discovery_1' | 'discovery_2' | string;
  short_label: string;
  name: string;
  predicted_dir: 'UP' | 'DOWN';
  confidence_pct: number;
  up_count: number;
  down_count: number;
  final_count: number;
  max_twin_date?: string | null;
}

export interface FormulaConsensusPayload {
  ok?: boolean;
  profile_id?: string;
  query_ms: number;
  timeframe: GematriaMode;
  gematria_mode?: GematriaMode;
  target_date: string;
  target_game_id?: string;
  matchup?: string;
  strict_walk_forward: boolean;
  consensus_dir: 'UP' | 'DOWN';
  agree_count: number;
  total_evaluated: number;
  vote_ratio_label?: string;
  up_votes: number;
  down_votes: number;
  is_unanimous: boolean;
  has_discovery: boolean;
  badge_text: string;
  formulas: FormulaConsensusItem[];
}

export interface AutoStepTrace {
  step: number;
  col_key: string;
  excel_letter: string;
  name: string;
  persian_label: string;
  mode: string;
  tolerance: number;
  applied_value: string;
  clamped_bounds?: [number, number] | null;
  before_count: number;
  after_count: number;
  raw_candidate_count: number;
  status: 'APPLIED' | 'SKIPPED';
  status_label: string;
}

export interface AutoRunResponse {
  ok: boolean;
  profile_id: string;
  timeframe?: GematriaMode;
  gematria_mode?: GematriaMode;
  query_ms: number;
  target_date: string;
  target_game_id?: string;
  games_on_date?: NBAGameSummary[];
  include_today: boolean;
  is_ensemble?: boolean;
  chain_id?: string | null;
  pool_mode?: EnsemblePoolMode | null;
  ensemble?: EnsembleExecutionMeta | null;
  min_samples: number;
  max_cap?: number | null;
  order_mode?: string;
  method_badge: string;
  target_row: RowSummary;
  predicted_dir: 'UP' | 'DOWN';
  tie_broken_by?: string | null;
  actual_dir: string;
  outcome: 'WIN' | 'LOSS' | 'PENDING' | 'UNKNOWN';
  up_count: number;
  down_count: number;
  final_count: number;
  win_rate_pct: number;
  avg_up: number;
  avg_down: number;
  avg_price_change: number;
  steps: AutoStepTrace[];
  final_rows: RowSummary[];
  score_projections?: ScoreProjectionsPayload;
  formula_consensus?: FormulaConsensusPayload | null;
  consensus_sizing?: ConsensusSizingMeta;
  pregame_team_strength?: PregameTeamRecord;
  signal_gate?: SignalGateEvaluation;
  gates_config?: SignalGatesConfig;
}

export interface WeeklyDayItem {
  game_id: string;
  matchup: string;
  away_tricode: string;
  home_tricode: string;
  away_full_name: string;
  home_full_name: string;
  arena_name: string;
  arena_city?: string;
  arena_tz?: string;
  start_time_et?: string;
  start_time_local?: string;
  deg1: number;
  deg2: number;
  deg3: number;
  asc_deg?: number;
  mc_deg?: number;
  date: string;
  date_raw: string;
  week_start_date?: string;
  week_end_date?: string;
  day: string;
  day_persian?: string;
  weekday: string;
  away_score?: number | null;
  home_score?: number | null;
  open_price?: number | null;
  close_price?: number | null;
  price_change: number | null;
  total_points?: number | null;
  actual_dir: string;
  predicted_dir: 'UP' | 'DOWN';
  predicted_team_tricode?: string;
  predicted_team_full_name?: string;
  consensus_tier?: '3/3' | '2/3' | string;
  is_unanimous_3of3?: boolean;
  agree_count?: number;
  total_members?: number;
  vote_label?: string;
  tie_broken_by?: string | null;
  outcome: 'WIN' | 'LOSS' | 'PENDING';
  pnl_usd: number | null;
  final_count: number;
  up_count: number;
  down_count: number;
  confidence_pct: number;
  applied_steps: number;
  skipped_steps: number;
  applied_preview: string;
  geo_fig: string;
  bcd_phase: string;
  pregame?: PregameTeamRecord;
  signal_gate?: SignalGateEvaluation;
}

export interface WeekBlock {
  week_number: number;
  week_monday: string;
  week_friday: string;
  total_days: number;
  settled_days: number;
  pending_days: number;
  dropped_days?: number;
  wins: number;
  losses: number;
  actionable_games?: number;
  actionable_wins?: number;
  actionable_win_rate_pct?: number | null;
  no_trade_games?: number;
  mismatch_veto_games?: number;
  games_3of3?: number;
  wins_3of3?: number;
  games_2of3?: number;
  wins_2of3?: number;
  win_rate_pct: number | null;
  win_rate_3of3_pct?: number | null;
  win_rate_2of3_pct?: number | null;
  pnl_usd: number;
  days: WeeklyDayItem[];
}

export interface MonthlyBreakdownItem {
  month: string;
  days: number;
  wins: number;
  losses: number;
  net_wins: number;
  win_rate_pct: number;
  pnl_usd: number;
  actionable_games?: number;
  actionable_wins?: number;
  actionable_win_rate_pct?: number;
  no_trade_games?: number;
  games_3of3?: number;
  wins_3of3?: number;
  win_rate_3of3_pct?: number;
  games_2of3?: number;
  wins_2of3?: number;
  win_rate_2of3_pct?: number;
}

export interface ConsensusTierScorecard {
  games: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  share_pct: number;
  pending_games: number;
  pending_up: number;
  pending_down: number;
}

export interface WeeklyScheduleResponse {
  ok: boolean;
  profile_id: string;
  timeframe?: GematriaMode;
  gematria_mode?: GematriaMode;
  chain_name: string;
  query_ms: number;
  window: string;
  order_mode?: string;
  min_samples: number;
  coverage_pct: number;
  dropped_days?: number;
  start_date?: string;
  last_settled_date?: string;
  gates_config?: SignalGatesConfig;
  summary: {
    settled_days: number;
    settled_games?: number;
    settled_wins: number;
    settled_losses: number;
    net_wins?: number;
    dropped_days?: number;
    coverage_pct?: number;
    overall_win_rate_pct: number;
    actionable_signals?: ActionableSignalsSummary;
    no_trade_signals?: NoTradeSignalsSummary;
    tier_3of3?: ConsensusTierScorecard;
    tier_2of3?: ConsensusTierScorecard;
    up_signals?: {
      wins: number;
      losses: number;
      total: number;
      win_rate_pct: number;
    };
    down_signals?: {
      wins: number;
      losses: number;
      total: number;
      win_rate_pct: number;
    };
    total_pnl_usd: number;
    settled_weeks_count: number;
    weeks_80_plus: number;
    weeks_90_plus?: number;
    pending_days: number;
    pending_games?: number;
    pending_up: number;
    pending_down: number;
  };
  monthly_breakdown: MonthlyBreakdownItem[];
  weeks: WeekBlock[];
}

export interface OptimizedChainCandidate {
  rank: number;
  timeframe?: GematriaMode;
  gematria_mode?: GematriaMode;
  steps_count: number;
  lead_col_key?: string;
  lead_col_name?: string;
  lead_excel_letter?: string;
  lead_family_key?: string;
  lead_family_label?: string;
  has_early_matchup_and_arena?: boolean;
  early_matchup_cols?: string[];
  early_arena_cols?: string[];
  train_objective_score?: number;
  train_avg_confidence_pct?: number;
  is_oos_discovery?: boolean;
  w1_key?: string;
  w2_key?: string;
  w3_key?: string;
  w4_key?: string;
  w1_label?: string;
  w2_label?: string;
  w3_label?: string;
  w4_label?: string;
  w1_win_rate?: number;
  w1_wins?: number;
  w1_days?: number;
  w1_pnl_usd?: number;
  w2_win_rate?: number;
  w2_wins?: number;
  w2_days?: number;
  w2_pnl_usd?: number;
  w3_win_rate?: number;
  w3_wins?: number;
  w3_days?: number;
  w3_pnl_usd?: number;
  w4_win_rate?: number;
  w4_wins?: number;
  w4_days?: number;
  w4_pnl_usd?: number;
  win_rate_1m: number;
  wins_1m: number;
  days_1m: number;
  win_rate_3m: number;
  wins_3m: number;
  days_3m: number;
  win_rate_6m?: number;
  wins_6m?: number;
  days_6m?: number;
  win_rate_1y?: number;
  wins_1y?: number;
  days_1y?: number;
  pnl_1y_usd?: number;
  tp1_hit_pct?: number;
  avg_confidence_pct?: number;
  coverage_pct: number;
  chain_title: string;
  steps: ChainStep[];
}

export interface OptimizerResponse {
  ok: boolean;
  profile_id: string;
  timeframe?: GematriaMode;
  gematria_mode?: GematriaMode;
  query_ms: number;
  cached?: boolean;
  target_window: string;
  is_oos_discovery?: boolean;
  enforce_matchup_early?: boolean;
  train_games_count?: number;
  oos_test_games_count?: number;
  train_cutoff_date?: string | null;
  window_keys?: string[];
  window_labels?: string[];
  evaluated_candidates: number;
  min_samples: number;
  max_steps: number;
  require_day_first?: boolean;
  chains: OptimizedChainCandidate[];
}

// ---- Official NBA Results Sync (`cdn.nba.com`, `gameStatus == 3` Final + OT) ----
export interface PriceSyncStatus {
  symbol: string;
  feed_source?: string;
  last_settled_date: string | null;
  last_settled_game_id?: string | null;
  last_settled_matchup?: string | null;
  last_settled_close: number | null;
  last_settled_open?: number | null;
  last_settled_change?: number | null;
  last_settled_return_pct?: number | null;
  last_settled_dir?: string | null;
  settled_games_count?: number;
  pending_games_count?: number;
  last_sync_utc: string | null;
  last_sync_et: string | null;
  last_status: string;
  last_message: string;
  last_error?: string | null;
  newly_settled_count?: number;
  newly_settled_dates?: string[];
}

export interface PriceSyncResponse {
  ok: boolean;
  synced: boolean;
  updated: boolean;
  profile_id: string;
  symbol: string;
  trigger: string;
  newly_settled_count: number;
  newly_settled_dates: string[];
  latest_settled_date: string | null;
  message: string;
  price_sync: PriceSyncStatus;
  audit?: DatasetAudit | null;
}

export interface SheetsConfig {
  spreadsheet_url: string;
  spreadsheet_id: string;
  player_j1_tab?: string;
  scenario_c_tab?: string;
  scenario_b_tab?: string;
  fullname_tab: string;
  tricode_tab: string;
  tabs?: Record<
    string,
    {
      primary_tab: string;
      primary_gid: string;
      fallback_tab: string;
      fallback_gid: string;
    }
  >;
  auto_sync_sheets: boolean;
  last_synced_at: string | null;
  last_sync_source: string | null;
  per_mode_sync?: Record<string, Record<string, unknown>>;
}

export interface SheetsSyncResponse {
  ok: boolean;
  synced?: boolean;
  synced_modes?: DatasetMode[];
  synced_count?: number;
  message: string;
  auth_mode?: string;
  per_mode_audits?: Partial<Record<DatasetMode, DatasetAudit>>;
  per_mode_errors?: Record<string, string>;
  nba_cdn_sync?: Record<string, unknown> | null;
  player_j1_audit?: DatasetAudit | null;
  scenario_c_audit?: DatasetAudit | null;
  scenario_b_audit?: DatasetAudit | null;
  fullname_audit?: DatasetAudit | null;
  tricode_audit?: DatasetAudit | null;
  sheets_config?: SheetsConfig;
  profiles_state?: {
    active_profile_id: string;
    decision_engine_mode?: DecisionEngineMode;
    sheets_config?: SheetsConfig;
    profiles: DatasetProfile[];
  };
  price_sync?: PriceSyncStatus;
}

// ---- Tab 2: Nightly Signal Board & Suggested `3/3` Combo Candidates ----
export interface NightlyModeGameEval {
  gematria_mode: GematriaMode;
  chain_id: string;
  chain_name: string;
  deg1: number;
  deg2: number;
  deg3: number;
  home_gem: number;
  away_gem: number;
  combined_gem: number;
  predicted_dir: 'UP' | 'DOWN';
  predicted_team_tricode: string;
  predicted_team_full_name: string;
  predicted_label_fa: string;
  confidence_pct: number;
  up_count: number;
  down_count: number;
  final_count: number;
  agree_count: number;
  total_members: number;
  vote_label: string;
  consensus_tier: '3/3' | '2/3';
  is_3of3: boolean;
  outcome: 'WIN' | 'LOSS' | 'PENDING';
  pregame?: PregameTeamRecord;
  signal_gate?: SignalGateEvaluation;
  member_votes: Array<{
    short_label: string;
    predicted_dir: 'UP' | 'DOWN';
    confidence_pct: number;
    final_count: number;
  }>;
}

export interface NightlyComboLegItem {
  game_id: string;
  matchup: string;
  arena_name: string;
  start_time_et: string;
  predicted_dir: 'UP' | 'DOWN';
  predicted_team_tricode: string;
  predicted_team_full_name: string;
  predicted_label_fa: string;
  confidence_pct: number;
  final_count: number;
  vote_label: string;
  outcome: 'WIN' | 'LOSS' | 'PENDING';
  away_score: number | null;
  home_score: number | null;
  dual_3of3_lock: boolean;
  pregame_win_pct_diff?: number | null;
}

export interface NightlyComboTicket {
  leg_count: number;
  title: string;
  legs: NightlyComboLegItem[];
  combined_empirical_prob_pct: number;
  breakeven_decimal_odds: number | null;
  outcome: 'WIN' | 'LOSS' | 'PENDING';
}

export interface NightlyBoardGameRow {
  game_id: string;
  date: string;
  matchup: string;
  away_tricode: string;
  home_tricode: string;
  away_full_name: string;
  home_full_name: string;
  arena_name: string;
  arena_city: string;
  arena_state: string;
  arena_tz: string;
  is_neutral: boolean;
  start_time_et: string;
  start_time_local: string;
  asc_deg: number;
  mc_deg: number;
  actual_dir: string;
  away_score: number | null;
  home_score: number | null;
  margin: number | null;
  total_points: number | null;
  game_status: number;
  game_status_text: string;
  pregame?: PregameTeamRecord;
  live_injury?: GameLiveInjuryOverlay;
  kalshi_market?: KalshiGameMarketGate;
  fair_adj_cents?: number;
  fair_adj_prob_pct?: number;
  has_injury_adjustment?: boolean;
  full_name: NightlyModeGameEval | null;
  tricode: NightlyModeGameEval | null;
  modes_agree: boolean;
  dual_3of3_lock: boolean;
  dual_actionable?: boolean;
}

export interface NightlySignalBoardResponse {
  ok: boolean;
  has_data: boolean;
  target_date: string;
  strict_walk_forward?: boolean;
  gates_config?: SignalGatesConfig;
  fullname_chain?: { id: string; name: string };
  tricode_chain?: { id: string; name: string };
  summary: {
    total_games: number;
    fullname_3of3_count?: number;
    tricode_3of3_count?: number;
    fullname_actionable_count?: number;
    tricode_actionable_count?: number;
    fullname_no_trade_count?: number;
    tricode_no_trade_count?: number;
    fullname_mismatch_veto_count?: number;
    tricode_mismatch_veto_count?: number;
    dual_agree_count?: number;
    dual_3of3_lock_count?: number;
    dual_actionable_count?: number;
    fullname_settled_games?: number;
    fullname_settled_wins?: number;
    fullname_win_rate_pct?: number | null;
    fullname_actionable_win_rate_pct?: number | null;
    tricode_settled_games?: number;
    tricode_settled_wins?: number;
    tricode_win_rate_pct?: number | null;
    tricode_actionable_win_rate_pct?: number | null;
  };
  combo_baskets: Record<
    'FULL_NAME' | 'TRICODE' | 'DUAL_3OF3',
    {
      candidates_3of3: NightlyComboLegItem[];
      combo_2leg: NightlyComboTicket | null;
      combo_3leg: NightlyComboTicket | null;
    }
  >;
  games: NightlyBoardGameRow[];
  kalshi_operational_view?: KalshiOperationalView;
  live_injury_monitor?: LiveInjuryMonitorHeader;
  kalshi_live_feed?: KalshiLiveFeedHeader;
  query_ms: number;
}

// ---- Tab 5: Direct Statistical Comparison `FULL_NAME` vs `TRICODE`, Combo Simulator, 4-Pattern Loss Autopsy & 30-Team Audit ----
export interface NBATeamAuditItem {
  tricode: string;
  full_name: string;
  conference: string;
  division: string;
  arena_name: string;
  arena_city: string;
  arena_state: string;
  lat: number;
  lon: number;
  tz: string;
  full_name_gem: number;
  full_name_deg: number;
  tricode_gem: number;
  tricode_deg: number;
  settled_games?: number;
  full_name_wins?: number;
  full_name_win_rate_pct?: number;
  tricode_wins?: number;
  tricode_win_rate_pct?: number;
  full_name_3of3_win_rate_pct?: number;
  tricode_3of3_win_rate_pct?: number;
}

export interface AnalyticsModeSummary {
  gematria_mode: GematriaMode;
  chain_id: string;
  chain_name: string;
  games: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  actionable?: ActionableSignalsSummary;
  no_trade?: NoTradeSignalsSummary;
  tier_3of3: {
    games: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    share_pct: number;
  };
  tier_2of3: {
    games: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    share_pct: number;
  };
  home_up: { games: number; wins: number; losses: number; win_rate_pct: number };
  away_down: { games: number; wins: number; losses: number; win_rate_pct: number };
  last_14d_win_rate_pct: number;
  last_14d_games: number;
  last_30d_win_rate_pct: number;
  last_30d_games: number;
  last_60d_win_rate_pct: number;
  last_60d_games: number;
}

export interface ComboSimulatorModeResult {
  mode: string;
  top_2leg: {
    eligible_nights: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    breakeven_decimal_odds: number | null;
    max_win_streak: number;
  };
  top_3leg: {
    eligible_nights: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    breakeven_decimal_odds: number | null;
    max_win_streak: number;
  };
  all_pairs_2leg: {
    eligible_nights: number;
    total_combos: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    breakeven_decimal_odds: number | null;
  };
  all_triples_3leg: {
    eligible_nights: number;
    total_combos: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    breakeven_decimal_odds: number | null;
  };
  recent_nightly_combos: Array<{
    date: string;
    mode: string;
    count_3of3: number;
    wins_3of3: number;
    top_2leg_outcome: 'WIN' | 'LOSS';
    top_2leg_summary: string;
    top_3leg_outcome: 'WIN' | 'LOSS' | 'N/A';
    top_3leg_summary: string;
  }>;
}

export interface LossAutopsyPattern1Mode {
  games: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  tier_3of3_win_rate_pct: number;
  tier_2of3_win_rate_pct: number;
  losses_2of3: number;
  loss_share_2of3_pct: number;
  losses_lt_60: number;
  loss_share_lt_60_pct: number;
  losses_lt_62: number;
  loss_share_lt_62_pct: number;
  losses_lt_65: number;
  loss_share_lt_65_pct: number;
  losses_2of3_or_lt_62: number;
  loss_share_2of3_or_lt_62_pct: number;
}

export interface LossAutopsyCloneMetrics {
  multi_game_nights: number;
  mixed_actual_nights: number;
  mixed_share_of_multi_nights_pct: number;
  unidirectional_multi_nights: number;
  unidirectional_multi_pct: number;
  unidirectional_on_mixed_nights: number;
  unidirectional_on_mixed_pct: number;
  duplicate_pool_multi_nights: number;
  duplicate_pool_multi_pct: number;
  duplicate_pool_mixed_nights: number;
  duplicate_pool_mixed_pct: number;
  losses_in_unidirectional_mixed_nights: number;
  share_of_total_losses_pct: number;
}

export interface LossAutopsySharedRegimeRow {
  regime: string;
  games: number;
  actual_up_wins: number;
  actual_up_pct: number;
  actual_down_wins: number;
  actual_down_pct: number;
  tricode_win_rate_pct: number;
  tricode_loss_rate_pct: number;
  tricode_losses: number;
  fullname_win_rate_pct: number;
  fullname_loss_rate_pct: number;
  fullname_losses: number;
  dual_games: number;
  dual_win_rate_pct: number;
  dual_loss_rate_pct: number;
}

export interface LossAutopsyModeRegimeRow {
  regime: string;
  games: number;
  actual_up_wins: number;
  actual_up_pct: number;
  actual_down_wins: number;
  actual_down_pct: number;
  model_win_rate_pct: number;
  model_loss_rate_pct: number;
  model_losses: number;
  dual_games: number;
  dual_win_rate_pct: number;
  dual_loss_rate_pct: number;
}

export interface LossAutopsyPattern4Threshold {
  contra_games: number;
  contra_wins: number;
  contra_losses: number;
  contra_win_rate_pct: number;
  contra_loss_rate_pct: number;
  share_of_all_losses_pct: number;
  share_of_min5_losses_pct: number;
  pro_stronger_games: number;
  pro_stronger_wins: number;
  pro_stronger_win_rate_pct: number;
}

export interface LossAutopsyPattern4Mode {
  total_games: number;
  total_losses: number;
  min5_eligible_games: number;
  min5_eligible_losses: number;
  diff_20: LossAutopsyPattern4Threshold;
  diff_25: LossAutopsyPattern4Threshold;
}

export interface LossAutopsyPayload {
  meta: {
    total_settled_in_db: number;
    opening_night_seed_games: number;
    evaluated_5season_games: number;
    evaluated_current_season_games: number;
    evaluated_train_4season_games: number;
    current_season_start: string;
  };
  pattern1_all_5seasons: Record<'TRICODE' | 'FULL_NAME' | 'DUAL', LossAutopsyPattern1Mode>;
  pattern1_current_season: Record<'TRICODE' | 'FULL_NAME' | 'DUAL', LossAutopsyPattern1Mode>;
  pattern2_same_night_clone_trap: {
    multi_game_nights_total: number;
    mixed_actual_nights_total: number;
    mixed_actual_nights_pct: number;
    tricode_all_members_have_ar_az: boolean;
    fullname_all_members_have_ar_az: boolean;
    pure_sky_no_ar_az_benchmark: LossAutopsyCloneMetrics;
    tricode_active: LossAutopsyCloneMetrics;
    fullname_active: LossAutopsyCloneMetrics;
    dual_agree: LossAutopsyCloneMetrics;
    members_ar_az_audit: Array<{
      mode: string;
      chain_id: string;
      has_ar_az: boolean;
      columns: string[];
    }>;
  };
  pattern3_regimes_5seasons: {
    ruler_sync: LossAutopsySharedRegimeRow[];
    spread_regime: Record<'TRICODE' | 'FULL_NAME', LossAutopsyModeRegimeRow[]>;
    bcd_phase: Record<'TRICODE' | 'FULL_NAME', LossAutopsyModeRegimeRow[]>;
    weekday: LossAutopsySharedRegimeRow[];
  };
  pattern4_all_5seasons: Record<'TRICODE' | 'FULL_NAME' | 'DUAL', LossAutopsyPattern4Mode>;
  pattern4_current_season: Record<'TRICODE' | 'FULL_NAME' | 'DUAL', LossAutopsyPattern4Mode>;
}

export interface AnalyticsReportResponse {
  ok: boolean;
  has_both_modes: boolean;
  strict_walk_forward?: boolean;
  window: string;
  gates_config?: SignalGatesConfig;
  head_to_head: {
    evaluated_settled_games: number;
    date_from: string;
    date_to: string;
    full_name: AnalyticsModeSummary;
    tricode: AnalyticsModeSummary;
    leader_overall: 'FULL_NAME' | 'TRICODE' | 'TIE';
    delta_overall_pct: number;
    leader_3of3: 'FULL_NAME' | 'TRICODE' | 'TIE';
    delta_3of3_pct: number;
    leader_actionable?: 'FULL_NAME' | 'TRICODE' | 'TIE';
    delta_actionable_pct?: number;
    dual_agree: {
      games: number;
      wins: number;
      losses: number;
      win_rate_pct: number;
      share_pct: number;
      actionable?: ActionableSignalsSummary;
      no_trade?: NoTradeSignalsSummary;
    };
    dual_3of3: { games: number; wins: number; losses: number; win_rate_pct: number; share_pct: number };
    disagree: {
      games: number;
      full_name_wins: number;
      tricode_wins: number;
      full_name_win_rate_pct: number;
      tricode_win_rate_pct: number;
    };
  } | null;
  loss_autopsy?: LossAutopsyPayload | null;
  combo_simulator: Record<'FULL_NAME' | 'TRICODE' | 'DUAL_3OF3', ComboSimulatorModeResult> | null;
  monthly_comparison: Array<{
    month: string;
    games: number;
    full_name_wins: number;
    full_name_win_rate_pct: number;
    tricode_wins: number;
    tricode_win_rate_pct: number;
    full_name_3of3_games: number;
    full_name_3of3_win_rate_pct: number;
    tricode_3of3_games: number;
    tricode_3of3_win_rate_pct: number;
    dual_3of3_games: number;
    dual_3of3_win_rate_pct: number;
  }>;
  teams_audit: NBATeamAuditItem[];
  games_comparison: Array<{
    date: string;
    game_id: string;
    matchup: string;
    arena_name: string;
    away_score: number | null;
    home_score: number | null;
    actual_dir: string;
    pregame?: PregameTeamRecord;
    fn_dir: 'UP' | 'DOWN';
    fn_vote: string;
    fn_is_3of3: boolean;
    fn_conf: number;
    fn_outcome: string;
    fn_gate?: SignalGateEvaluation;
    fn_deg1: number;
    fn_deg2: number;
    fn_deg3: number;
    tr_dir: 'UP' | 'DOWN';
    tr_vote: string;
    tr_is_3of3: boolean;
    tr_conf: number;
    tr_outcome: string;
    tr_gate?: SignalGateEvaluation;
    tr_deg1: number;
    tr_deg2: number;
    tr_deg3: number;
    modes_agree: boolean;
    dual_3of3: boolean;
    dual_actionable?: boolean;
  }>;
  query_ms: number;
}

// ---- 3-Way Decision Engine, 100% Coverage (`NO_TRADE = 0`) 3-Tier Walk-Forward & PENDING Decision Desk ----
export interface DecisionEngineSpecItem {
  mode: DecisionEngineMode;
  title_fa: string;
  short_fa: string;
  description_fa: string;
}

export interface WalkForwardTierItem {
  tier_key: 'TIER_1' | 'TIER_2' | 'TIER_3';
  tier_num: 1 | 2 | 3;
  label_fa: string;
  short_fa: string;
  badge_tone: string;
  total: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  share_pct: number;
}

export interface WalkForwardWindowSummary {
  window_key: string;
  title_fa: string;
  subtitle_fa: string;
  start_date: string | null;
  end_date: string | null;
  n_settled: number;
  n_predicted: number;
  no_trade_count: number;
  coverage_pct: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  brier_score: number | null;
  home_up: {
    predicted: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    share_pct: number;
  };
  away_down: {
    predicted: number;
    wins: number;
    losses: number;
    win_rate_pct: number;
    share_pct: number;
  };
  tiers: {
    TIER_1: WalkForwardTierItem;
    TIER_2: WalkForwardTierItem;
    TIER_3: WalkForwardTierItem;
  };
  tier_sum_check: number;
  monotonic_health: {
    is_strict_monotonic: boolean;
    is_t1_ge_t3: boolean;
    t1_minus_t3_pct: number;
    status: 'MONOTONIC_HEALTHY' | 'PARTIAL_POSITIVE' | 'NON_MONOTONIC';
    label_fa: string;
  };
  consensus_meta: {
    unanimous_3of3: {
      total: number;
      wins: number;
      losses: number;
      win_rate_pct: number;
      share_pct: number;
    };
    majority_2of3: {
      total: number;
      wins: number;
      losses: number;
      win_rate_pct: number;
      share_pct: number;
    };
  };
}

export interface Idx5FormGameMeta {
  home_idx_5_form: number;
  away_idx_5_form: number;
  idx_5_form_diff: number;
  home_pyth_pct: number;
  away_pyth_pct: number;
  home_host_record: string;
  away_road_record: string;
  home_host_win_pct: number;
  away_road_win_pct: number;
  home_last15_record: string;
  away_last15_record: string;
  home_last15_net_pts: number;
  away_last15_net_pts: number;
  home_rest_days: number;
  away_rest_days: number;
  home_is_b2b: boolean;
  away_is_b2b: boolean;
  form_logit?: number;
  form_prob_up_pct?: number;
}

export interface SingleEngineGameVerdict {
  engine_mode: DecisionEngineMode;
  predicted_dir: 'UP' | 'DOWN';
  no_trade: boolean;
  predicted_team_tricode: string;
  predicted_team_full_name: string;
  predicted_label_fa: string;
  model_prob_up_pct: number;
  margin_from_50_pct: number;
  fair_prob_pct: number;
  fair_cents: number;
  fair_up_cents: number;
  fair_down_cents: number;
  tier_key: 'TIER_1' | 'TIER_2' | 'TIER_3';
  tier_num: 1 | 2 | 3;
  tier_label_fa: string;
  tier_short_fa: string;
  outcome: 'WIN' | 'LOSS' | 'PENDING';
}

export type ActionTierKey = 'COMBO_CORE' | 'COMBO_PLUS' | 'TIER_H' | 'TIER_U' | 'TIER_X';

export interface GameActionTierInfo {
  action_tier_key: ActionTierKey;
  short_fa: string;
  label_fa: string;
  kalshi_role_fa: string;
  kalshi_guidance_fa: string;
  badge_tone: string;
  is_combo_leg: boolean;
  is_contrarian: boolean;
  is_skip: boolean;
  form_dir: 'UP' | 'DOWN';
  form_conf_pct: number;
  pure_astro_dir: 'UP' | 'DOWN';
  form_astro_aligned: boolean;
  recommended_dir: 'UP' | 'DOWN';
  recommended_team_tricode: string;
  recommended_team_full_name: string;
  contrarian_subbranch?: 'TIER_U_GOLD' | 'TIER_U_SILVER' | null;
  contrarian_dir?: 'UP' | 'DOWN' | null;
  contrarian_team_tricode?: string | null;
  contrarian_team_full_name?: string | null;
  upset_prob_pct?: number | null;
  upset_fair_cents?: number | null;
  max_buy_cents?: number | null;
  skip_reason_fa?: string | null;
}

export interface ActionTierHistoricalRow {
  action_tier_key: ActionTierKey;
  short_fa: string;
  label_fa: string;
  kalshi_role_fa: string;
  badge_tone: string;
  is_contrarian: boolean;
  is_skip: boolean;
  direction_basis: 'MODEL_DIRECT' | 'CONTRARIAN_UNDERDOG' | 'SKIP_COUNTERFACTUAL_MODEL';
  total: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  share_pct: number;
  avg_per_night: number;
}

export interface ActionTierWindowSummary {
  window_key: string;
  title_fa: string;
  n_settled: number;
  unique_nights: number;
  tier_sum_check: number;
  tiers: Record<ActionTierKey, ActionTierHistoricalRow>;
}

export interface TierUThresholdSplitAudit {
  n: number;
  wins: number;
  losses: number;
  actual_upset_win_pct: number;
  expected_underdog_win_pct: number;
  edge_pct: number;
  fair_unit_roi: number;
}

export interface TierUTrainGuardSummary {
  train_cutoff_date: string;
  train_games_evaluated: number;
  locked_theta_form: number;
  min_train_samples: number;
  min_train_edge_pct: number;
  min_twins: number;
  max_raw_purity_pct: number;
  gold_active: boolean;
  silver_active: boolean;
  any_active: boolean;
  status_code: string;
  verdict_fa: string;
  gold_train_h1_edge_pct?: number;
  gold_train_h2_edge_pct?: number;
  thresholds_audit: Record<
    string,
    {
      theta_form: number;
      TIER_U_GOLD: { train: TierUThresholdSplitAudit; oos: TierUThresholdSplitAudit };
      TIER_U_SILVER: { train: TierUThresholdSplitAudit; oos: TierUThresholdSplitAudit };
    }
  >;
  leak_free_4season_loso_reference?: Record<string, unknown>;
}

export type ComboLegRole = 'COMBO_CORE' | 'ANCHOR_H' | 'VALUE_PLUS' | 'COMBO_PLUS';

export interface KalshiGameMarketGate {
  available: boolean;
  feed_status: string;
  fetched_at_utc?: string | null;
  recommended_team_tricode: string;
  ticker?: string | null;
  event_ticker?: string | null;
  kalshi_live_cents: number | null;
  yes_bid_cents?: number | null;
  yes_ask_cents?: number | null;
  mid_cents?: number | null;
  last_price_cents?: number | null;
  spread_cents?: number | null;
  price_basis?: string;
  volume_contracts?: number | null;
  is_extreme_in_play?: boolean;
  away_kalshi_cents?: number | null;
  home_kalshi_cents?: number | null;
  base_fair_cents: number;
  fair_adj_cents: number;
  edge_cents: number | null;
  gap_vs_base_fair_cents: number | null;
  market_sanity_veto: boolean;
  veto_threshold_cents?: number;
  veto_badge_fa?: string | null;
  veto_reason_fa?: string | null;
}

export interface KalshiLiveFeedHeader {
  ok: boolean;
  available: boolean;
  status: string;
  fetched_at_utc?: string | null;
  cache_ttl_sec?: number;
  cache_hit?: boolean;
  cache_age_sec?: number;
  is_stale?: boolean;
  markets_count?: number;
  matchups_count?: number;
  error?: string | null;
}

export interface CoreMultiComboFairSummary {
  combo_id?: string;
  title_fa?: string;
  leg_count: number;
  legs: Array<{
    game_id: string;
    matchup: string;
    recommended_team_tricode: string;
    predicted_dir: 'UP' | 'DOWN';
    combo_leg_role?: string | null;
    fair_prob_pct: number;
    fair_cents: number;
    base_fair_cents?: number;
    kalshi_live_cents?: number | null;
    edge_cents?: number | null;
  }>;
  combined_fair_prob_pct: number;
  combined_fair_cents: number;
  combined_kalshi_cents?: number | null;
  combined_edge_cents?: number | null;
  breakeven_decimal_odds: number | null;
}

export interface BalancedSplitCombosSummary {
  mode: '2+2' | '3+2' | string;
  total_legs: number;
  prob_gap_pct?: number;
  title_fa: string;
  combos: CoreMultiComboFairSummary[];
}

export interface HeldOrVetoedComboCandidate {
  game_id: string;
  matchup: string;
  recommended_team_tricode: string;
  base_action_tier: string;
  reason_fa: string;
  market_sanity_veto?: boolean;
}

export interface SlateOperationalBaskets {
  slate_date: string | null;
  total_games: number;
  partition_sum_check: number;
  combo_basket: {
    title_fa: string;
    subtitle_fa: string;
    core_count: number;
    plus_count: number;
    anchor_h_count?: number;
    value_plus_count?: number;
    total_count: number;
    core_games: GameDecisionCard[];
    plus_games: GameDecisionCard[];
    core_2leg: CoreMultiComboFairSummary | null;
    core_3leg: CoreMultiComboFairSummary | null;
    split_combos?: BalancedSplitCombosSummary | null;
    held_or_vetoed_games?: HeldOrVetoedComboCandidate[];
  };
  tier_h_basket: {
    title_fa: string;
    subtitle_fa: string;
    count: number;
    games: GameDecisionCard[];
  };
  tier_u_basket: {
    title_fa: string;
    subtitle_fa: string;
    is_guard_active: boolean;
    gold_active: boolean;
    silver_active: boolean;
    count: number;
    games: GameDecisionCard[];
  };
  tier_x_basket: {
    title_fa: string;
    subtitle_fa: string;
    count: number;
    games: GameDecisionCard[];
  };
}

export interface SyncFreshnessMeta {
  dataset_mode: DatasetMode;
  last_synced_at: string | null;
  last_sync_source?: string | null;
  sheet_tab?: string | null;
  pre_tipoff_reminder_fa?: string;
}

export type ComboSafetyGateStatus = 'READY' | 'HOLD_GTD' | 'STAR_OUT_ALERT';

export interface LiveInjuryPlayerChip {
  player_name: string;
  team_tricode: string;
  chip_type: 'OUT' | 'GTD' | 'PROBABLE' | 'ACTIVE';
  raw_status: string;
  is_star_player: boolean;
  is_key_player: boolean;
  is_fresh_since_sheet_sync: boolean;
  absence_type?: 'LONG_TERM_OUT' | 'FRESH_STAR_OUT' | 'ROTATION_OUT' | null;
  is_long_term_out?: boolean;
  is_fresh_star_out?: boolean;
  consecutive_missed_games?: number | null;
  absence_label_fa?: string | null;
  reason: string;
  source: string;
}

export interface ComboSafetyGateInfo {
  gate_status: ComboSafetyGateStatus;
  badge_fa: string;
  reason_fa: string;
  selected_team_tricode: string;
  opponent_team_tricode: string;
  action_tier_key: string;
  lineup_locked: boolean;
  needs_sheet_resync: boolean;
  opponent_resync_advisory: boolean;
  tipoff_et: string;
  tipoff_pst: string;
  deadline_utc: string | null;
  deadline_et: string;
  deadline_pst: string;
  minutes_to_deadline: number | null;
  minutes_to_tipoff: number | null;
  selected_team_fresh_star_outs: string[];
  selected_team_key_gtds: string[];
  opponent_fresh_star_outs: string[];
  opponent_key_gtds: string[];
  home_fresh_star_outs_15g?: string[];
  away_fresh_star_outs_15g?: string[];
  home_long_term_star_outs_15g?: string[];
  away_long_term_star_outs_15g?: string[];
  selected_team_fresh_star_outs_15g?: string[];
  opponent_fresh_star_outs_15g?: string[];
  selected_team_long_term_star_outs_15g?: string[];
  opponent_long_term_star_outs_15g?: string[];
}

export interface GameLiveInjuryOverlay {
  lineup_locked: boolean;
  lineup_stage: 'LINEUP_LOCKED' | 'PRE_LOCK_INJURY_REPORT' | string;
  combo_safety_gate: ComboSafetyGateInfo;
  away_chips: LiveInjuryPlayerChip[];
  home_chips: LiveInjuryPlayerChip[];
  away_starters: string[];
  home_starters: string[];
}

export interface LiveInjuryMonitorHeader {
  ok: boolean;
  is_cold_cache?: boolean;
  dataset_mode: DatasetMode;
  trigger: string;
  today_et: string;
  tomorrow_et: string;
  last_checked_at_utc: string | null;
  last_checked_at_et: string | null;
  last_checked_at_pst: string | null;
  next_auto_check_at_utc: string | null;
  poll_interval_sec: number;
  poll_mode: 'FAST_5M_PREGAME' | 'STANDARD_30M' | string;
  poll_mode_label_fa: string;
  nearest_pending_game?: {
    game_id: string;
    date: string;
    matchup: string;
    start_time_utc: string;
    start_time_et: string;
    minutes_to_tipoff: number;
  } | null;
  last_sheet_synced_at: string | null;
  sources: {
    cdn_boxscore?: {
      source: string;
      checked_games: number;
      lineup_locked_games: number;
      awaiting_35m_unlock_games: number;
      status: string;
      error?: string | null;
    };
    nba_official_pdf?: {
      source: string;
      status: string;
      pdf_url?: string | null;
      report_slot_et?: string | null;
      pages_count?: number;
      records_count?: number;
      error?: string | null;
    };
    espn_json?: {
      source: string;
      status: string;
      injuries_ok?: boolean;
      scoreboard_ok?: boolean;
      teams_with_injuries?: number;
      error?: string | null;
    };
  };
  summary: {
    monitored_pending_games: number;
    ready_count: number;
    hold_gtd_count: number;
    star_out_alert_count: number;
    lineup_locked_count: number;
  };
  games?: Array<Record<string, unknown>>;
}

export interface KalshiOperationalView {
  dataset_mode: DatasetMode;
  decision_engine_mode: DecisionEngineMode;
  target_date: string;
  sync_freshness: SyncFreshnessMeta;
  hybrid_calibration: Record<string, unknown>;
  tier_u_train_guard: TierUTrainGuardSummary;
  slate_operational_baskets: SlateOperationalBaskets;
  action_tiers_historical: Record<string, ActionTierWindowSummary>;
  games: GameDecisionCard[];
  live_injury_monitor?: LiveInjuryMonitorHeader;
  kalshi_live_feed?: KalshiLiveFeedHeader;
}

export interface GameDecisionCard extends SingleEngineGameVerdict {
  game_id: string;
  row_order: number;
  date: string;
  matchup: string;
  away_tricode: string;
  home_tricode: string;
  away_full_name: string;
  home_full_name: string;
  arena_name: string;
  arena_city: string;
  start_time_utc: string;
  start_time_et: string;
  start_time_local: string;
  actual_dir: string;
  away_score: number | null;
  home_score: number | null;
  margin: number | null;
  fair_adj_prob_up_pct?: number;
  fair_adj_prob_pct?: number;
  fair_adj_cents?: number;
  fair_adj_up_cents?: number;
  fair_adj_down_cents?: number;
  injury_logit_delta_up?: number;
  injury_logit_delta_selected?: number;
  has_injury_adjustment?: boolean;
  home_fresh_star_outs?: string[];
  away_fresh_star_outs?: string[];
  home_long_term_star_outs?: string[];
  away_long_term_star_outs?: string[];
  kalshi_market?: KalshiGameMarketGate;
  combo_leg_role?: ComboLegRole | null;
  combo_hold_reason_fa?: string | null;
  action_tier?: GameActionTierInfo;
  live_injury?: GameLiveInjuryOverlay;
  idx_5_form: Idx5FormGameMeta;
  astro_twins: {
    astro_predicted_dir: 'UP' | 'DOWN';
    up_twins: number;
    down_twins: number;
    total_twins: number;
    raw_purity_pct: number;
    shrunk_logit_z_ast?: number;
    saturated_logit_z_sat?: number;
    agree_count: number;
    total_members: number;
    vote_label: string;
    consensus_tier: '3/3' | '2/3';
    is_3of3: boolean;
    member_chains: Array<{
      slot_index: number;
      chain_id: string;
      short_label: string;
      predicted_dir: 'UP' | 'DOWN';
      confidence_pct: number;
      up_count: number;
      down_count: number;
      final_count: number;
    }>;
  };
  engines_comparison: Record<DecisionEngineMode, SingleEngineGameVerdict>;
}

export interface WalkForwardDashboardResponse {
  ok: boolean;
  has_data: boolean;
  dataset_mode: DatasetMode;
  dataset_mode_spec?: Record<string, unknown>;
  is_differential?: boolean;
  profile_id: string;
  decision_engine_mode: DecisionEngineMode;
  decision_engine_spec: DecisionEngineSpecItem;
  all_engine_specs: DecisionEngineSpecItem[];
  train_cutoff_date: string;
  sync_freshness?: SyncFreshnessMeta;
  live_injury_monitor?: LiveInjuryMonitorHeader;
  kalshi_live_feed?: KalshiLiveFeedHeader;
  total_rows?: number;
  settled_rows?: number;
  pending_rows?: number;
  last_settled_date?: string | null;
  no_trade_count: number;
  coverage_pct: number;
  tier_thresholds_locked?: {
    train_cutoff_date: string;
    q33_margin: number;
    q67_margin: number;
    tier1_min_prob_pct: number;
    tier2_min_prob_pct: number;
  };
  idx5_calibration?: Record<string, unknown>;
  hybrid_calibration?: Record<string, unknown>;
  tier_u_train_guard?: TierUTrainGuardSummary;
  action_tiers_historical?: Record<string, ActionTierWindowSummary>;
  slate_operational_baskets?: SlateOperationalBaskets;
  active_chain_id?: string;
  active_chain_name?: string;
  ref3_ensemble_id?: string;
  windows: WalkForwardWindowSummary[];
  engines_matrix: Record<
    DecisionEngineMode,
    {
      engine_mode: DecisionEngineMode;
      spec: DecisionEngineSpecItem;
      train_q33_margin: number;
      train_q67_margin: number;
      train_q33_prob_pct: number;
      train_q67_prob_pct: number;
      windows: Record<string, WalkForwardWindowSummary>;
    }
  >;
  lift_by_window?: Record<
    string,
    {
      hybrid_win_rate_pct: number;
      control_form_win_rate_pct: number;
      pure_astro_win_rate_pct: number;
      lift_vs_form_pct: number;
      lift_vs_pure_astro_pct: number;
      tier1_lift_vs_form_pct: number;
    }
  >;
  next_slate_date?: string | null;
  next_slate_games_count?: number;
  pending_dates: string[];
  selected_pending_date: string | null;
  pending_games: GameDecisionCard[];
  tonight_games?: GameDecisionCard[];
  query_ms: number;
}

export interface DiscoverLockResponse {
  ok: boolean;
  train_cutoff_date: string;
  selection_bias: number;
  locked_modes: DatasetMode[];
  results_by_mode: Record<string, Record<string, unknown>>;
}
