import type {
  CoachFilters,
  HeatmapPoint,
  MapSchematic,
  MatchProvenance,
  SectorStatRow,
  TeamMapPayload,
  TeamPayload,
  UtilityCell,
  WeaponSample,
} from "./types";

export const TIER_META: Record<
  string,
  { label: string; short: string; color: string; bg: string; desc: string }
> = {
  placeable: {
    label: "Placeable Utility (Tier 1)",
    short: "Placeable",
    color: "#0D9488",
    bg: "rgba(13, 148, 136, 0.14)",
    desc: "Cypher, Killjoy, Vyse, Chamber, Deadlock, Sage setups",
  },
  recon: {
    label: "Recon & Info",
    short: "Recon",
    color: "#0284C7",
    bg: "rgba(2, 132, 199, 0.14)",
    desc: "Sova, Fade, Skye, KAY/O, Tejo info casts",
  },
  smoke: {
    label: "Vision / Smokes",
    short: "Smoke",
    color: "#4F46E5",
    bg: "rgba(79, 70, 229, 0.14)",
    desc: "Omen, Astra, Viper, Brimstone, Clove, Harbor vision denial",
  },
  stall: {
    label: "Reactive Stall",
    short: "Stall",
    color: "#EA580C",
    bg: "rgba(234, 88, 12, 0.14)",
    desc: "Mollies, grenades, gravnets, concusses & choke denial",
  },
  flash: {
    label: "Flashes & Blinds",
    short: "Flash",
    color: "#D97706",
    bg: "rgba(217, 119, 6, 0.14)",
    desc: "Breach, Omen, Skye, KAY/O, Yoru, Phoenix flashes",
  },
  all: {
    label: "All Utility Tiers",
    short: "All Tiers",
    color: "#0F172A",
    bg: "rgba(15, 23, 42, 0.08)",
    desc: "Combined spatial casts across all ability classes",
  },
};

export const CLOCK_LABELS: Record<string, string> = {
  all: "All Phases",
  pre_round: "Pre-Round (Buy)",
  "0-20s": "0–20s Early",
  "20-40s": "20–40s Mid",
  "40s+": "40s+ Late/Retake",
};

export function pct(num: number, denom: number): number {
  if (denom <= 0) return 0;
  return Math.round((num / denom) * 1000) / 10;
}

export function computeDenominator(
  mapData: TeamMapPayload,
  side: CoachFilters["side"],
  player: string,
  agent: string
): { rounds: number; matches: number; rids: Set<number>; gameIndices: Set<number> } {
  const rids = new Set<number>();
  for (const row of mapData.roster_denominators) {
    if (side !== "all" && row.side !== side) continue;
    if (player !== "all" && row.player !== player) continue;
    if (agent !== "all" && row.agent !== agent) continue;
    for (const r of row.rids) {
      rids.add(r);
    }
  }
  const gameIndices = new Set<number>();
  for (const r of rids) {
    gameIndices.add(Math.floor(r / 100));
  }
  return { rounds: rids.size, matches: gameIndices.size, rids, gameIndices };
}

export interface ComputedUtilityView {
  denomRounds: number;
  denomMatches: number;
  matchedRounds: number;
  matchedMatches: number;
  matchedRatePct: number;
  totalCasts: number;
  lowRateSharePct: number;
  points: HeatmapPoint[];
  sectorStats: SectorStatRow[];
  abilityBreakdown: Array<{
    abilityId: string;
    abilityName: string;
    tier: string;
    rounds: number;
    denomRounds: number;
    ratePct: number;
    casts: number;
    topSector: string;
  }>;
  clockBreakdown: Array<{
    bucket: string;
    label: string;
    rounds: number;
    casts: number;
    ratePct: number;
  }>;
  matchingMatches: MatchProvenance[];
}

export function computeUtilityView(
  mapData: TeamMapPayload,
  schematic: MapSchematic,
  filters: CoachFilters
): ComputedUtilityView {
  const sectorLabelById = new Map(schematic.sectors.map((s) => [s.sector_id, s.label]));
  const denom = computeDenominator(mapData, filters.side, filters.player, filters.agent);

  // Build clockBreakdown BEFORE applying clockBucket filter so all 4 phases stay comparable
  const baseForClock: UtilityCell[] = mapData.utility_cells.filter((c) => {
    if (filters.side !== "all" && c.side !== filters.side) return false;
    if (filters.player !== "all" && c.player !== filters.player) return false;
    if (filters.agent !== "all" && c.agent !== filters.agent) return false;
    if (filters.tier !== "all" && c.tier !== filters.tier) return false;
    if (filters.sectorId !== "all" && c.sector_id !== filters.sectorId) return false;
    return true;
  });

  const filtered: UtilityCell[] = baseForClock.filter((c) => {
    if (filters.clockBucket !== "all" && c.clock_bucket !== filters.clockBucket) return false;
    return true;
  });

  const matchedRids = new Set<number>();
  const matchedGidxs = new Set<number>();
  let totalCasts = 0;
  let lowRateCasts = 0;

  // Group into spatial bins for crisp canvas hotspots + hover inspection
  const binMap = new Map<
    string,
    {
      sumNx: number;
      sumNy: number;
      sumVx: number;
      sumVy: number;
      casts: number;
      sectorId: string;
      rids: Set<number>;
      gidxs: Set<number>;
      abilities: Map<string, number>;
      players: Map<string, number>;
    }
  >();

  const sectorMap = new Map<
    string,
    {
      rids: Set<number>;
      gidxs: Set<number>;
      casts: number;
      abilities: Map<string, number>;
      agents: Map<string, number>;
    }
  >();

  const abilityMap = new Map<
    string,
    {
      abilityName: string;
      tier: string;
      rids: Set<number>;
      casts: number;
      sectors: Map<string, number>;
    }
  >();

  const clockMap = new Map<string, { rids: Set<number>; casts: number }>();
  for (const b of ["pre_round", "0-20s", "20-40s", "40s+"]) {
    clockMap.set(b, { rids: new Set(), casts: 0 });
  }
  for (const cell of baseForClock) {
    const cAcc = clockMap.get(cell.clock_bucket);
    if (cAcc) {
      cAcc.casts += cell.casts;
      for (const r of cell.rids) cAcc.rids.add(r);
    }
  }

  for (const cell of filtered) {
    totalCasts += cell.casts;
    lowRateCasts += cell.low_rate;
    for (const r of cell.rids) {
      matchedRids.add(r);
      matchedGidxs.add(Math.floor(r / 100));
    }

    // Coarse 16x16 display cluster bin so hotspot pins don't clutter
    const cxBin = Math.min(15, Math.floor(cell.nx * 16));
    const cyBin = Math.min(15, Math.floor(cell.ny * 16));
    const bKey = `${cxBin}_${cyBin}`;
    let bAcc = binMap.get(bKey);
    if (!bAcc) {
      bAcc = {
        sumNx: 0,
        sumNy: 0,
        sumVx: 0,
        sumVy: 0,
        casts: 0,
        sectorId: cell.sector_id,
        rids: new Set(),
        gidxs: new Set(),
        abilities: new Map(),
        players: new Map(),
      };
      binMap.set(bKey, bAcc);
    }
    bAcc.sumNx += cell.nx * cell.casts;
    bAcc.sumNy += cell.ny * cell.casts;
    bAcc.sumVx += cell.vx * cell.casts;
    bAcc.sumVy += cell.vy * cell.casts;
    bAcc.casts += cell.casts;
    for (const r of cell.rids) {
      bAcc.rids.add(r);
      bAcc.gidxs.add(Math.floor(r / 100));
    }
    bAcc.abilities.set(
      cell.ability_name,
      (bAcc.abilities.get(cell.ability_name) ?? 0) + cell.casts
    );
    bAcc.players.set(
      `${cell.player} (${cell.agent})`,
      (bAcc.players.get(`${cell.player} (${cell.agent})`) ?? 0) + cell.casts
    );

    // Sector aggregation
    let sAcc = sectorMap.get(cell.sector_id);
    if (!sAcc) {
      sAcc = { rids: new Set(), gidxs: new Set(), casts: 0, abilities: new Map(), agents: new Map() };
      sectorMap.set(cell.sector_id, sAcc);
    }
    sAcc.casts += cell.casts;
    for (const r of cell.rids) {
      sAcc.rids.add(r);
      sAcc.gidxs.add(Math.floor(r / 100));
    }
    sAcc.abilities.set(cell.ability_name, (sAcc.abilities.get(cell.ability_name) ?? 0) + cell.casts);
    sAcc.agents.set(cell.agent, (sAcc.agents.get(cell.agent) ?? 0) + cell.casts);

    // Ability aggregation
    let aAcc = abilityMap.get(cell.ability_id);
    if (!aAcc) {
      aAcc = {
        abilityName: cell.ability_name,
        tier: cell.tier,
        rids: new Set(),
        casts: 0,
        sectors: new Map(),
      };
      abilityMap.set(cell.ability_id, aAcc);
    }
    aAcc.casts += cell.casts;
    for (const r of cell.rids) aAcc.rids.add(r);
    aAcc.sectors.set(cell.sector_id, (aAcc.sectors.get(cell.sector_id) ?? 0) + cell.casts);
  }

  const topKey = (m: Map<string, number>): string => {
    let best = "—";
    let bestV = -1;
    for (const [k, v] of m.entries()) {
      if (v > bestV) {
        bestV = v;
        best = k;
      }
    }
    return best;
  };

  const points: HeatmapPoint[] = Array.from(binMap.entries())
    .map(([bKey, b]) => {
      const mag = Math.hypot(b.sumVx, b.sumVy);
      const vx = mag > 1e-4 ? b.sumVx / mag : 0;
      const vy = mag > 1e-4 ? b.sumVy / mag : 0;
      return {
        id: `u_${bKey}`,
        nx: b.sumNx / b.casts,
        ny: b.sumNy / b.casts,
        vx,
        vy,
        weight: b.casts,
        rounds: b.rids.size,
        denomRounds: denom.rounds,
        ratePct: pct(b.rids.size, denom.rounds),
        casts: b.casts,
        matches: b.gidxs.size,
        sectorId: b.sectorId,
        sectorLabel: sectorLabelById.get(b.sectorId) ?? b.sectorId,
        topLabel: topKey(b.abilities),
        subLabel: topKey(b.players),
        gameIndices: Array.from(b.gidxs).sort((a, c) => a - c),
      };
    })
    .sort((a, b) => b.rounds - a.rounds || b.casts - a.casts);

  const sectorStats: SectorStatRow[] = Array.from(sectorMap.entries())
    .map(([secId, s]) => ({
      sectorId: secId,
      sectorLabel: sectorLabelById.get(secId) ?? secId,
      rounds: s.rids.size,
      denomRounds: denom.rounds,
      ratePct: pct(s.rids.size, denom.rounds),
      casts: s.casts,
      matches: s.gidxs.size,
      topAbilityOrPlayer: topKey(s.abilities),
      topAgent: topKey(s.agents),
      gameIndices: Array.from(s.gidxs).sort((a, c) => a - c),
    }))
    .sort((a, b) => b.rounds - a.rounds || b.casts - a.casts);

  const abilityBreakdown = Array.from(abilityMap.entries())
    .map(([abId, a]) => ({
      abilityId: abId,
      abilityName: a.abilityName,
      tier: a.tier,
      rounds: a.rids.size,
      denomRounds: denom.rounds,
      ratePct: pct(a.rids.size, denom.rounds),
      casts: a.casts,
      topSector: sectorLabelById.get(topKey(a.sectors)) ?? topKey(a.sectors),
    }))
    .sort((a, b) => b.rounds - a.rounds || b.casts - a.casts);

  const clockBreakdown = (["pre_round", "0-20s", "20-40s", "40s+"] as const).map((bucket) => {
    const c = clockMap.get(bucket)!;
    return {
      bucket,
      label: CLOCK_LABELS[bucket],
      rounds: c.rids.size,
      casts: c.casts,
      ratePct: pct(c.rids.size, denom.rounds),
    };
  });

  const matchingMatches = mapData.matches.filter((m) => matchedGidxs.has(m.game_idx));

  return {
    denomRounds: denom.rounds,
    denomMatches: denom.matches,
    matchedRounds: matchedRids.size,
    matchedMatches: matchedGidxs.size,
    matchedRatePct: pct(matchedRids.size, denom.rounds),
    totalCasts,
    lowRateSharePct: pct(lowRateCasts, totalCasts),
    points,
    sectorStats,
    abilityBreakdown,
    clockBreakdown,
    matchingMatches,
  };
}

export interface ComputedWeaponView {
  denomWeaponRounds: number;
  denomSideRounds: number;
  matchedRounds: number;
  matchedMatches: number;
  totalKills: number;
  winRatePct: number;
  points: HeatmapPoint[];
  sectorStats: SectorStatRow[];
  bucketBreakdown: Array<{
    bucket: "0-20s" | "20-40s" | "40s+";
    label: string;
    rounds: number;
    kills: number;
    sharePct: number;
    topSector: string;
  }>;
  matchingMatches: MatchProvenance[];
}

export function computeWeaponView(
  mapData: TeamMapPayload,
  schematic: MapSchematic,
  filters: CoachFilters
): ComputedWeaponView {
  const sectorLabelById = new Map(schematic.sectors.map((s) => [s.sector_id, s.label]));
  const denom = computeDenominator(mapData, filters.side, filters.player, filters.agent);

  // All samples for this weapon + side/player/agent (across all clock buckets) define denominator of weapon rounds
  const baseWeaponSamples: WeaponSample[] = mapData.weapon_samples.filter((s) => {
    if (s.weapon !== filters.weapon) return false;
    if (filters.side !== "all" && s.side !== filters.side) return false;
    if (filters.player !== "all" && s.player !== filters.player) return false;
    if (filters.agent !== "all" && s.agent !== filters.agent) return false;
    return true;
  });

  const baseWeaponRids = new Set(baseWeaponSamples.map((s) => s.rid));
  const denomWeaponRounds = baseWeaponRids.size;

  const filtered = baseWeaponSamples.filter((s) => {
    if (filters.clockBucket !== "all" && filters.clockBucket !== "pre_round") {
      if (s.clock_bucket !== filters.clockBucket) return false;
    }
    if (filters.sectorId !== "all" && s.sector_id !== filters.sectorId) return false;
    return true;
  });

  const matchedRids = new Set<number>();
  const wonRids = new Set<number>();
  const matchedGidxs = new Set<number>();
  let totalKills = 0;

  const binMap = new Map<
    string,
    {
      sumNx: number;
      sumNy: number;
      count: number;
      kills: number;
      sectorId: string;
      rids: Set<number>;
      gidxs: Set<number>;
      players: Map<string, number>;
      buckets: Map<string, number>;
    }
  >();

  const sectorMap = new Map<
    string,
    {
      rids: Set<number>;
      gidxs: Set<number>;
      kills: number;
      players: Map<string, number>;
      agents: Map<string, number>;
    }
  >();

  const bucketMap = new Map<
    "0-20s" | "20-40s" | "40s+",
    { rids: Set<number>; kills: number; sectors: Map<string, number> }
  >([
    ["0-20s", { rids: new Set(), kills: 0, sectors: new Map() }],
    ["20-40s", { rids: new Set(), kills: 0, sectors: new Map() }],
    ["40s+", { rids: new Set(), kills: 0, sectors: new Map() }],
  ]);

  for (const s of baseWeaponSamples) {
    const bAcc = bucketMap.get(s.clock_bucket);
    if (bAcc) {
      bAcc.rids.add(s.rid);
      bAcc.kills += s.kills;
      bAcc.sectors.set(s.sector_id, (bAcc.sectors.get(s.sector_id) ?? 0) + 1);
    }
  }

  for (const s of filtered) {
    matchedRids.add(s.rid);
    if (s.won) wonRids.add(s.rid);
    matchedGidxs.add(Math.floor(s.rid / 100));
    totalKills += s.kills;

    const cxBin = Math.min(15, Math.floor(s.nx * 16));
    const cyBin = Math.min(15, Math.floor(s.ny * 16));
    const bKey = `${cxBin}_${cyBin}`;
    let bAcc = binMap.get(bKey);
    if (!bAcc) {
      bAcc = {
        sumNx: 0,
        sumNy: 0,
        count: 0,
        kills: 0,
        sectorId: s.sector_id,
        rids: new Set(),
        gidxs: new Set(),
        players: new Map(),
        buckets: new Map(),
      };
      binMap.set(bKey, bAcc);
    }
    bAcc.sumNx += s.nx;
    bAcc.sumNy += s.ny;
    bAcc.count += 1;
    bAcc.kills += s.kills;
    bAcc.rids.add(s.rid);
    bAcc.gidxs.add(Math.floor(s.rid / 100));
    const plTag = `${s.player} (${s.agent})`;
    bAcc.players.set(plTag, (bAcc.players.get(plTag) ?? 0) + 1);
    bAcc.buckets.set(s.clock_bucket, (bAcc.buckets.get(s.clock_bucket) ?? 0) + 1);

    let sAcc = sectorMap.get(s.sector_id);
    if (!sAcc) {
      sAcc = { rids: new Set(), gidxs: new Set(), kills: 0, players: new Map(), agents: new Map() };
      sectorMap.set(s.sector_id, sAcc);
    }
    sAcc.rids.add(s.rid);
    sAcc.gidxs.add(Math.floor(s.rid / 100));
    sAcc.kills += s.kills;
    sAcc.players.set(s.player, (sAcc.players.get(s.player) ?? 0) + 1);
    sAcc.agents.set(s.agent, (sAcc.agents.get(s.agent) ?? 0) + 1);
  }

  const topKey = (m: Map<string, number>): string => {
    let best = "—";
    let bestV = -1;
    for (const [k, v] of m.entries()) {
      if (v > bestV) {
        bestV = v;
        best = k;
      }
    }
    return best;
  };

  const points: HeatmapPoint[] = Array.from(binMap.entries())
    .map(([bKey, b]) => ({
      id: `w_${bKey}`,
      nx: b.sumNx / b.count,
      ny: b.sumNy / b.count,
      vx: 0,
      vy: 0,
      weight: b.count + b.kills * 0.5,
      rounds: b.rids.size,
      denomRounds: denomWeaponRounds,
      ratePct: pct(b.rids.size, denomWeaponRounds),
      casts: b.kills,
      matches: b.gidxs.size,
      sectorId: b.sectorId,
      sectorLabel: sectorLabelById.get(b.sectorId) ?? b.sectorId,
      topLabel: topKey(b.players),
      subLabel: `${topKey(b.buckets)} · ${b.kills} kills`,
      gameIndices: Array.from(b.gidxs).sort((a, c) => a - c),
    }))
    .sort((a, b) => b.rounds - a.rounds || b.weight - a.weight);

  const sectorStats: SectorStatRow[] = Array.from(sectorMap.entries())
    .map(([secId, s]) => ({
      sectorId: secId,
      sectorLabel: sectorLabelById.get(secId) ?? secId,
      rounds: s.rids.size,
      denomRounds: denomWeaponRounds,
      ratePct: pct(s.rids.size, denomWeaponRounds),
      casts: s.kills,
      matches: s.gidxs.size,
      topAbilityOrPlayer: topKey(s.players),
      topAgent: topKey(s.agents),
      gameIndices: Array.from(s.gidxs).sort((a, c) => a - c),
    }))
    .sort((a, b) => b.rounds - a.rounds);

  const bucketLabels: Record<"0-20s" | "20-40s" | "40s+", string> = {
    "0-20s": "0–20s Aggressive Forward",
    "20-40s": "20–40s Mid-Round Hold",
    "40s+": "40s+ Passive / Retake",
  };

  const bucketBreakdown = (["0-20s", "20-40s", "40s+"] as const).map((bucket) => {
    const b = bucketMap.get(bucket)!;
    const topSec = topKey(b.sectors);
    return {
      bucket,
      label: bucketLabels[bucket],
      rounds: b.rids.size,
      kills: b.kills,
      sharePct: pct(b.rids.size, denomWeaponRounds),
      topSector: sectorLabelById.get(topSec) ?? topSec,
    };
  });

  const matchingMatches = mapData.matches.filter((m) => matchedGidxs.has(m.game_idx));

  return {
    denomWeaponRounds,
    denomSideRounds: denom.rounds,
    matchedRounds: matchedRids.size,
    matchedMatches: matchedGidxs.size,
    totalKills,
    winRatePct: pct(wonRids.size, matchedRids.size),
    points,
    sectorStats,
    bucketBreakdown,
    matchingMatches,
  };
}

export function buildCoachSheetMarkdown(
  team: TeamPayload,
  mapData: TeamMapPayload,
  filters: CoachFilters,
  utilityView: ComputedUtilityView,
  weaponView: ComputedWeaponView
): string {
  const modeTag = team.is_cloud9 ? "CLOUD9 SELF-SCOUTING AUDIT" : "PRE-MATCH OPPONENT SCOUTING SHEET";
  const op = mapData.weapon_summary.operator;
  const odin = mapData.weapon_summary.odin;
  const lines: string[] = [
    `# SIGHTLINE CAD — ${modeTag}`,
    `**Team:** ${team.name} (${team.circuit})`,
    `**Map:** ${mapData.display_name} | **Sample:** ${mapData.total_rounds} rounds (${mapData.attack_rounds} ATK / ${mapData.defense_rounds} DEF) across ${mapData.matches_count} official GRID matches`,
    `**Active Filters:** Mode=${filters.mode.toUpperCase()} · Side=${filters.side} · Tier=${filters.tier} · Weapon=${filters.weapon} · Clock=${filters.clockBucket} · Player=${filters.player} · Agent=${filters.agent}`,
    "",
    "---",
    "## 1. Utility Placement & Ability Density (Cast-Origin Telemetry)",
    `- Matched rounds: **${utilityView.matchedRounds}/${utilityView.denomRounds} rounds (${utilityView.matchedRatePct}%)** across **${utilityView.matchedMatches} matches** (${utilityView.totalCasts} casts).`,
    "- *Methodology note: Coordinates reflect GRID supplement interpolated caster origin + unit aim direction at cast time (landing coordinates are not recorded in GRID feeds).*",
    "",
    "| Sector | Rounds (n/N) | Rate | Casts | Primary Ability | Primary Agent | Matches |",
    "|---|---:|---:|---:|---|---|---:|",
    ...utilityView.sectorStats.slice(0, 6).map(
      (s) =>
        `| ${s.sectorLabel} | ${s.rounds}/${s.denomRounds} | ${s.ratePct}% | ${s.casts} | ${s.topAbilityOrPlayer} | ${s.topAgent} | ${s.matches} |`
    ),
    "",
    "## 2. Operator & Odin Economy + Sniper Timing Profiler",
    `- **Operator:** Bought/held in **${op.total_rounds}/${op.total_map_rounds} rounds (${op.buy_rate_pct}%)** — Defense: **${op.defense_rounds}/${mapData.defense_rounds} (${op.defense_rate_pct}%)**, Attack: **${op.attack_rounds}/${mapData.attack_rounds} (${op.attack_rate_pct}%)**.`,
    `- **Operator Win-Rate Impact:** **${op.win_rate_with_pct}%** with OP (${op.wins_with}/${op.total_rounds}) vs **${op.win_rate_without_pct}%** without (${op.wins_without}/${op.rounds_without}) → **${op.win_rate_delta_pct >= 0 ? "+" : ""}${op.win_rate_delta_pct}%p** (${op.kills} kills, ${op.first_kills} first kills).`,
    `- **Odin:** Bought/held in **${odin.total_rounds}/${odin.total_map_rounds} rounds (${odin.buy_rate_pct}%)** — WR with Odin: **${odin.win_rate_with_pct}%** (${odin.wins_with}/${odin.total_rounds}), ${odin.kills} kills.`,
    `- **Active Weapon Clock Windows (${filters.weapon.toUpperCase()}):**`,
    ...weaponView.bucketBreakdown.map(
      (b) => `  - ${b.label}: **${b.rounds}/${weaponView.denomWeaponRounds} weapon rounds (${b.sharePct}%)** · Top sector: ${b.topSector} (${b.kills} kills)`
    ),
    "",
    "## 3. Automated Anti-Strat & Counter-Protocols",
  ];

  if (mapData.anti_strats.length === 0) {
    lines.push("- No high-frequency exploitable setups met the minimum sample threshold on this map.");
  } else {
    for (const card of mapData.anti_strats) {
      lines.push(`### [${card.severity}] ${card.title}`);
      lines.push(`- **Evidence:** ${card.finding}`);
      lines.push(`- **${card.protocol_title}:**`);
      for (const step of card.counter_steps) {
        lines.push(`  1. ${step}`);
      }
      lines.push("");
    }
  }

  lines.push("## 4. Match Provenance");
  lines.push("| Date | Event | Opponent | Score | Series ID | Game ID |");
  lines.push("|---|---|---|---|---|---|");
  for (const m of mapData.matches) {
    lines.push(
      `| ${m.date} | ${m.event} (${m.stage}) | vs ${m.opponent} | ${m.score_for}-${m.score_against} (${m.won ? "W" : "L"}) | ${m.series_id} | \`${m.game_id}\` |`
    );
  }
  lines.push("");
  lines.push("---");
  lines.push("Generated locally by Sightline CAD (Team NoA) from official GRID esports telemetry. Not endorsed by Riot Games.");
  return lines.join("\n");
}
