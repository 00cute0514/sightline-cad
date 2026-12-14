export type SideFilter = "all" | "defense" | "attack";
export type AbilityTier = "all" | "placeable" | "recon" | "smoke" | "stall" | "flash" | "mobility";
export type ClockFilter = "all" | "pre_round" | "0-20s" | "20-40s" | "40s+";
export type WeaponFilter = "operator" | "odin";
export type AnalysisMode = "utility" | "weapon";

export interface TeamIndexEntry {
  team_id: string;
  name: string;
  is_cloud9: boolean;
  circuit: string;
  games_count: number;
  rounds_count: number;
  casts_count: number;
  operator_rounds: number;
  operator_rate_pct: number;
  odin_rounds: number;
  anti_strat_count: number;
  maps: string[];
  events: string[];
}

export interface GlobalIndex {
  schema_version: string;
  spatial_semantics: string;
  corpus: {
    series_scanned: number;
    valid_games: number;
    valid_rounds: number;
    teams_indexed: number;
    maps_indexed: number;
    cloud9_team_ids: string[];
    skipped_invalid_games: number;
    rolled_back_games: number;
  };
  teams: TeamIndexEntry[];
}

export interface SectorDef {
  sector_id: string;
  label: string;
  kind: "site" | "approach" | "mid" | "spawn";
  cx: number;
  cy: number;
  radius: number;
  sample_count: number;
}

export interface MapSchematic {
  map_name: string;
  display_name: string;
  site_count: number;
  bounds: {
    min_x: number;
    max_x: number;
    min_y: number;
    max_y: number;
  };
  grid_resolution: number;
  walkable_grid: number[][];
  sectors: SectorDef[];
  plant_clusters: Array<{
    site: string;
    cx: number;
    cy: number;
    radius: number;
    plants: number;
  }>;
  spawn_zones: {
    attacker: { cx: number; cy: number };
    defender: { cx: number; cy: number };
  };
  telemetry_points: number;
}

export interface MatchProvenance {
  game_idx: number;
  series_id: string;
  game_id: string;
  event: string;
  stage: string;
  date: string;
  opponent: string;
  score_for: number;
  score_against: number;
  won: boolean;
  attack_rounds: number;
  defense_rounds: number;
  low_rate: boolean;
  roster: Array<{ player: string; agent: string }>;
}

export interface RosterDenominator {
  side: "attack" | "defense";
  player: string;
  agent: string;
  rids: number[];
}

export interface UtilityCell {
  side: "attack" | "defense";
  tier: string;
  ability_id: string;
  ability_name: string;
  agent: string;
  player: string;
  clock_bucket: "pre_round" | "0-20s" | "20-40s" | "40s+";
  sector_id: string;
  nx: number;
  ny: number;
  vx: number;
  vy: number;
  casts: number;
  in_grid: number;
  low_rate: number;
  mean_elapsed: number;
  rids: number[];
}

export interface WeaponHolder {
  player: string;
  agent: string;
  rounds: number;
  share_pct: number;
}

export interface PossessionShift {
  weapon: WeaponFilter;
  from_window: string;
  from_player: string;
  from_agent: string;
  from_rounds: string;
  to_window: string;
  to_player: string;
  to_agent: string;
  to_rounds: string;
}

export interface WeaponSummary {
  total_rounds: number;
  total_map_rounds: number;
  buy_rate_pct: number;
  attack_rounds: number;
  attack_rate_pct: number;
  defense_rounds: number;
  defense_rate_pct: number;
  wins_with: number;
  win_rate_with_pct: number;
  wins_without: number;
  rounds_without: number;
  win_rate_without_pct: number;
  win_rate_delta_pct: number;
  kills: number;
  first_kills: number;
  defense_clock_rounds: Record<"0-20s" | "20-40s" | "40s+", number>;
  holders: WeaponHolder[];
  possession_shifts: PossessionShift[];
}

export interface WeaponSample {
  weapon: WeaponFilter;
  side: "attack" | "defense";
  player: string;
  agent: string;
  clock_bucket: "0-20s" | "20-40s" | "40s+";
  sector_id: string;
  nx: number;
  ny: number;
  kills: number;
  source: string;
  rid: number;
  won: boolean;
}

export interface AntiStratCard {
  id: string;
  category: "placeable_anchor" | "operator_timing" | "odin_choke" | "early_utility_default";
  severity: "HIGH" | "MEDIUM";
  is_self_scout: boolean;
  title: string;
  finding: string;
  metric: {
    numerator: number;
    denominator: number;
    rate_pct: number;
    matches: number;
    delta_win_pct?: number;
  };
  target_filters: {
    side: SideFilter;
    tier?: AbilityTier;
    weapon?: WeaponFilter;
    clock_bucket?: ClockFilter;
    sector_id?: string;
  };
  protocol_title: string;
  counter_steps: string[];
  provenance_game_ids: string[];
}

export interface TeamMapPayload {
  map_name: string;
  display_name: string;
  matches_count: number;
  total_rounds: number;
  attack_rounds: number;
  defense_rounds: number;
  total_casts: number;
  low_rate_cast_share_pct: number;
  spatial_basis: string;
  players: string[];
  agents: string[];
  matches: MatchProvenance[];
  roster_denominators: RosterDenominator[];
  utility_cells: UtilityCell[];
  weapon_summary: Record<WeaponFilter, WeaponSummary>;
  weapon_samples: WeaponSample[];
  anti_strats: AntiStratCard[];
}

export interface TeamPayload {
  team_id: string;
  name: string;
  is_cloud9: boolean;
  circuit: string;
  tier_order: string[];
  maps_order: string[];
  maps: Record<string, TeamMapPayload>;
}

export interface CoachFilters {
  mode: AnalysisMode;
  side: SideFilter;
  player: string;
  agent: string;
  tier: AbilityTier;
  weapon: WeaponFilter;
  clockBucket: ClockFilter;
  sectorId: string;
}

export interface HeatmapPoint {
  id: string;
  nx: number;
  ny: number;
  vx: number;
  vy: number;
  weight: number;
  rounds: number;
  denomRounds: number;
  ratePct: number;
  casts: number;
  matches: number;
  sectorId: string;
  sectorLabel: string;
  topLabel: string;
  subLabel: string;
  gameIndices: number[];
}

export interface SectorStatRow {
  sectorId: string;
  sectorLabel: string;
  rounds: number;
  denomRounds: number;
  ratePct: number;
  casts: number;
  matches: number;
  topAbilityOrPlayer: string;
  topAgent: string;
  gameIndices: number[];
}
