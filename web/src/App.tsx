import React, { useEffect, useMemo, useState } from "react";
import {
  Crosshair,
  Database,
  Download,
  FileJson,
  Moon,
  RotateCcw,
  Shield,
  ShieldAlert,
  SlidersHorizontal,
  Sun,
  Target,
} from "lucide-react";
import type {
  AbilityTier,
  AntiStratCard,
  ClockFilter,
  CoachFilters,
  GlobalIndex,
  MapSchematic,
  MatchProvenance,
  SideFilter,
  TeamPayload,
  WeaponFilter,
} from "./types";
import {
  CLOCK_LABELS,
  TIER_META,
  buildCoachSheetMarkdown,
  computeUtilityView,
  computeWeaponView,
} from "./engine";
import { TacticalCanvas } from "./components/TacticalCanvas";
import { WeaponProfiler } from "./components/WeaponProfiler";
import { AntiStratDeck } from "./components/AntiStratDeck";
import { ProvenanceModal } from "./components/ProvenanceModal";

type ActiveTab = "utility" | "weapon" | "antistrat";

const DEFAULT_FILTERS: CoachFilters = {
  mode: "utility",
  side: "defense",
  player: "all",
  agent: "all",
  tier: "placeable",
  weapon: "operator",
  clockBucket: "all",
  sectorId: "all",
};

const TIER_BUTTONS: AbilityTier[] = [
  "placeable",
  "recon",
  "smoke",
  "stall",
  "flash",
  "all",
];

const CLOCK_BUTTONS: ClockFilter[] = ["all", "pre_round", "0-20s", "20-40s", "40s+"];

function hydrateTeamPayload(raw: TeamPayload): TeamPayload {
  const maps: TeamPayload["maps"] = {};
  for (const [mname, md] of Object.entries(raw.maps)) {
    const rawAny = md as unknown as {
      utility_cells?: TeamPayload["maps"][string]["utility_cells"];
      utility_cells_packed?: Array<
        [string, string, string, string, string, string, string, string, number, number, number, number, number, number, number[]]
      >;
    };
    const cells =
      rawAny.utility_cells ??
      (rawAny.utility_cells_packed ?? []).map((t) => ({
        side: t[0] as "attack" | "defense",
        tier: t[1],
        ability_id: t[2],
        ability_name: t[3],
        agent: t[4],
        player: t[5],
        clock_bucket: t[6] as "pre_round" | "0-20s" | "20-40s" | "40s+",
        sector_id: t[7],
        nx: t[8],
        ny: t[9],
        vx: t[10],
        vy: t[11],
        casts: t[12],
        in_grid: t[12],
        low_rate: t[13],
        mean_elapsed: 0,
        rids: t[14],
      }));
    maps[mname] = { ...md, utility_cells: cells };
  }
  return { ...raw, maps };
}

function pickBestDefaultMap(payload: TeamPayload): string {
  for (const mname of payload.maps_order) {
    const md = payload.maps[mname];
    if (md && md.utility_cells.some((c) => c.tier === "placeable" && c.side === "defense")) {
      return mname;
    }
  }
  return payload.maps_order[0] ?? "";
}

function downloadBlob(content: string, filename: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

export const App: React.FC = () => {
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [indexData, setIndexData] = useState<GlobalIndex | null>(null);
  const [mapsData, setMapsData] = useState<Record<string, MapSchematic> | null>(null);
  const [selectedTeamId, setSelectedTeamId] = useState<string>("");
  const [teamCache, setTeamCache] = useState<Record<string, TeamPayload>>({});
  const [selectedMap, setSelectedMap] = useState<string>("");
  const [activeTab, setActiveTab] = useState<ActiveTab>("utility");
  const [filters, setFilters] = useState<CoachFilters>(DEFAULT_FILTERS);
  const [loadingError, setLoadingError] = useState<string | null>(null);
  const [exportToast, setExportToast] = useState<string | null>(null);
  const [provenanceView, setProvenanceView] = useState<{
    title: string;
    matches: MatchProvenance[];
  } | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
  }, [theme]);

  // Initial load of global index and original CAD map schematics
  useEffect(() => {
    let cancelled = false;
    Promise.all([
      fetch("./data/index.json").then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status} loading index.json`);
        return r.json() as Promise<GlobalIndex>;
      }),
      fetch("./data/maps.json").then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status} loading maps.json`);
        return r.json() as Promise<Record<string, MapSchematic>>;
      }),
    ])
      .then(([idx, maps]) => {
        if (cancelled) return;
        setIndexData(idx);
        setMapsData(maps);
        // Default to G2 Esports (or top VCT Americas opponent) for immediate opponent prep
        const firstOpponent =
          idx.teams.find((t) => t.team_id === "96") ??
          idx.teams.find((t) => !t.is_cloud9 && t.circuit.includes("VCT Americas")) ??
          idx.teams.find((t) => !t.is_cloud9) ??
          idx.teams[0];
        if (firstOpponent) {
          setSelectedTeamId(firstOpponent.team_id);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setLoadingError(err instanceof Error ? err.message : "Failed to load scouting data.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // On-demand load selected team bundle
  useEffect(() => {
    if (!selectedTeamId) return;
    if (teamCache[selectedTeamId]) {
      const cached = teamCache[selectedTeamId];
      if (!selectedMap || !cached.maps[selectedMap]) {
        setSelectedMap(pickBestDefaultMap(cached));
      }
      return;
    }

    let cancelled = false;
    fetch(`./data/teams/${selectedTeamId}.json`)
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status} loading team ${selectedTeamId}`);
        return r.json() as Promise<TeamPayload>;
      })
      .then((rawPayload) => {
        if (cancelled) return;
        const payload = hydrateTeamPayload(rawPayload);
        setTeamCache((prev) => ({ ...prev, [selectedTeamId]: payload }));
        setSelectedMap((prevMap) =>
          prevMap && payload.maps[prevMap] ? prevMap : pickBestDefaultMap(payload)
        );
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setLoadingError(err instanceof Error ? err.message : "Failed to load team profile.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [selectedTeamId, teamCache, selectedMap]);

  const currentTeam = selectedTeamId ? teamCache[selectedTeamId] : undefined;
  const currentMapData = currentTeam && selectedMap ? currentTeam.maps[selectedMap] : undefined;
  const currentSchematic = mapsData && selectedMap ? mapsData[selectedMap] : undefined;

  // Keep player/agent filters valid when changing team or map
  const effectiveFilters: CoachFilters = useMemo(() => {
    if (!currentMapData) return filters;
    const validPlayer =
      filters.player === "all" || currentMapData.players.includes(filters.player)
        ? filters.player
        : "all";
    const validAgent =
      filters.agent === "all" || currentMapData.agents.includes(filters.agent)
        ? filters.agent
        : "all";
    const validSector =
      filters.sectorId === "all" ||
      (currentSchematic?.sectors.some((s) => s.sector_id === filters.sectorId) ?? false)
        ? filters.sectorId
        : "all";
    return {
      ...filters,
      player: validPlayer,
      agent: validAgent,
      sectorId: validSector,
    };
  }, [filters, currentMapData, currentSchematic]);

  const utilityView = useMemo(() => {
    if (!currentMapData || !currentSchematic) return null;
    return computeUtilityView(currentMapData, currentSchematic, effectiveFilters);
  }, [currentMapData, currentSchematic, effectiveFilters]);

  const weaponView = useMemo(() => {
    if (!currentMapData || !currentSchematic) return null;
    return computeWeaponView(currentMapData, currentSchematic, effectiveFilters);
  }, [currentMapData, currentSchematic, effectiveFilters]);

  const groupedTeams = useMemo(() => {
    if (!indexData) return { c9: [], vct: [], gc: [] };
    return {
      c9: indexData.teams.filter((t) => t.is_cloud9),
      vct: indexData.teams.filter((t) => !t.is_cloud9 && t.circuit.includes("VCT Americas")),
      gc: indexData.teams.filter((t) => !t.is_cloud9 && !t.circuit.includes("VCT Americas")),
    };
  }, [indexData]);

  const handleSwitchTeam = (teamId: string) => {
    setSelectedTeamId(teamId);
    setFilters((prev) => ({ ...prev, player: "all", agent: "all", sectorId: "all" }));
  };

  const handleSwitchMap = (mapName: string) => {
    setSelectedMap(mapName);
    setFilters((prev) => ({ ...prev, sectorId: "all" }));
  };

  const handleSwitchTab = (tab: ActiveTab) => {
    setActiveTab(tab);
    if (tab === "utility") {
      setFilters((prev) => ({ ...prev, mode: "utility" }));
    } else if (tab === "weapon") {
      setFilters((prev) => ({
        ...prev,
        mode: "weapon",
        clockBucket: prev.clockBucket === "pre_round" ? "all" : prev.clockBucket,
      }));
    }
  };

  const handleApplyAntiStrat = (card: AntiStratCard) => {
    const isWeaponCard = card.category === "operator_timing" || card.category === "odin_choke";
    setFilters((prev) => ({
      ...prev,
      mode: isWeaponCard ? "weapon" : "utility",
      side: card.target_filters.side ?? prev.side,
      tier: card.target_filters.tier ?? prev.tier,
      weapon: card.target_filters.weapon ?? prev.weapon,
      clockBucket: card.target_filters.clock_bucket ?? "all",
      sectorId: card.target_filters.sector_id ?? "all",
      player: "all",
      agent: "all",
    }));
  };

  const handleInspectMatchIndices = (gameIndices: number[], title: string) => {
    if (!currentMapData) return;
    const set = new Set(gameIndices);
    const list = currentMapData.matches.filter((m) => set.has(m.game_idx));
    setProvenanceView({ title, matches: list.length > 0 ? list : currentMapData.matches });
  };

  const handleInspectGameIds = (gameIds: string[], title: string) => {
    if (!currentMapData) return;
    const set = new Set(gameIds);
    const list = currentMapData.matches.filter((m) => set.has(m.game_id));
    setProvenanceView({ title, matches: list.length > 0 ? list : currentMapData.matches });
  };

  const triggerExport = (format: "md" | "json") => {
    if (!currentTeam || !currentMapData || !utilityView || !weaponView) return;
    const slug = `${currentTeam.name.toLowerCase().replace(/[^a-z0-9]+/g, "_")}_${currentMapData.map_name}`;
    if (format === "md") {
      const md = buildCoachSheetMarkdown(
        currentTeam,
        currentMapData,
        effectiveFilters,
        utilityView,
        weaponView
      );
      downloadBlob(md, `sightline_${slug}_coach_sheet.md`, "text/markdown;charset=utf-8");
      setExportToast(`Exported Markdown Coach Sheet (${currentTeam.name} · ${currentMapData.display_name})`);
    } else {
      const payload = {
        generated_by: "Sightline CAD (Team NoA)",
        team: { id: currentTeam.team_id, name: currentTeam.name, is_cloud9: currentTeam.is_cloud9 },
        map: currentMapData.display_name,
        filters: effectiveFilters,
        sample: {
          matches: currentMapData.matches_count,
          total_rounds: currentMapData.total_rounds,
          attack_rounds: currentMapData.attack_rounds,
          defense_rounds: currentMapData.defense_rounds,
        },
        utility_summary: {
          matched_rounds: utilityView.matchedRounds,
          denom_rounds: utilityView.denomRounds,
          rate_pct: utilityView.matchedRatePct,
          top_sectors: utilityView.sectorStats.slice(0, 6),
        },
        weapon_summary: currentMapData.weapon_summary,
        anti_strats: currentMapData.anti_strats,
        provenance: currentMapData.matches,
      };
      downloadBlob(
        JSON.stringify(payload, null, 2),
        `sightline_${slug}_coach_sheet.json`,
        "application/json;charset=utf-8"
      );
      setExportToast(`Exported JSON Coach Bundle (${currentTeam.name} · ${currentMapData.display_name})`);
    }
    window.setTimeout(() => setExportToast(null), 3500);
  };

  if (loadingError) {
    return (
      <div className="boot-screen">
        <h2>SIGHTLINE CAD // Data Load Error</h2>
        <p>{loadingError}</p>
      </div>
    );
  }

  if (!indexData || !mapsData || !currentTeam || !currentMapData || !currentSchematic || !utilityView || !weaponView) {
    return (
      <div className="boot-screen">
        <div className="boot-spinner" />
        <p className="mono">INITIALIZING SIGHTLINE CAD TELEMETRY ENGINE...</p>
      </div>
    );
  }

  const canvasPoints =
    effectiveFilters.mode === "weapon" ? weaponView.points : utilityView.points;

  return (
    <div className="app-shell">
      {/* Top Command Header */}
      <header className="top-bar">
        <div className="brand-block">
          <div className="brand-emblem">
            <Crosshair size={18} />
          </div>
          <div className="brand-text">
            <div className="brand-name">
              SIGHTLINE <span className="brand-sub">// CAD</span>
            </div>
            <div className="brand-tag mono">
              VALORANT TACTICAL SCOUTING · {indexData.corpus.valid_games.toLocaleString()} GRID MAPS ·{" "}
              {indexData.corpus.valid_rounds.toLocaleString()} ROUNDS
            </div>
          </div>
        </div>

        <nav className="mode-tabs" aria-label="Primary scouting engines">
          <button
            type="button"
            className={`mode-tab ${activeTab === "utility" ? "active" : ""}`}
            onClick={() => handleSwitchTab("utility")}
            data-testid="tab-utility"
          >
            <Target size={14} />
            <span>1 · Utility Placement</span>
          </button>
          <button
            type="button"
            className={`mode-tab ${activeTab === "weapon" ? "active" : ""}`}
            onClick={() => handleSwitchTab("weapon")}
            data-testid="tab-weapon"
          >
            <Crosshair size={14} />
            <span>2 · Operator &amp; Odin</span>
          </button>
          <button
            type="button"
            className={`mode-tab ${activeTab === "antistrat" ? "active" : ""}`}
            onClick={() => handleSwitchTab("antistrat")}
            data-testid="tab-antistrat"
          >
            <Shield size={14} />
            <span>
              3 · {currentTeam.is_cloud9 ? "Self-Scout" : "Anti-Strat"} ({currentMapData.anti_strats.length})
            </span>
          </button>
        </nav>

        <div className="header-actions">
          <div className="c9-quick-group" aria-label="Cloud9 Self-Scouting quick toggles">
            {groupedTeams.c9.map((c9t) => {
              const active = selectedTeamId === c9t.team_id;
              return (
                <button
                  key={c9t.team_id}
                  type="button"
                  className={`c9-pill ${active ? "active" : ""}`}
                  onClick={() => handleSwitchTeam(c9t.team_id)}
                  data-testid={`self-scout-${c9t.team_id}`}
                >
                  <ShieldAlert size={13} />
                  <span>{c9t.name} Self-Scout</span>
                </button>
              );
            })}
          </div>

          <button
            type="button"
            className="action-btn"
            onClick={() => triggerExport("md")}
            title="Download Pre-Match Coach Tactical Sheet (Markdown)"
            data-testid="export-md"
          >
            <Download size={14} />
            <span>Coach Sheet</span>
          </button>
          <button
            type="button"
            className="action-btn"
            onClick={() => triggerExport("json")}
            title="Export structured JSON scouting bundle"
            data-testid="export-json"
          >
            <FileJson size={14} />
            <span>JSON</span>
          </button>
          <button
            type="button"
            className="icon-btn"
            onClick={() => setTheme((t) => (t === "light" ? "dark" : "light"))}
            title="Toggle Daylight CAD Blueprint / Night Radar theme"
            aria-label="Toggle theme"
            data-testid="theme-toggle"
          >
            {theme === "light" ? <Moon size={15} /> : <Sun size={15} />}
          </button>
        </div>
      </header>

      {exportToast && (
        <div className="toast-banner mono" role="status" data-testid="export-toast">
          {exportToast}
        </div>
      )}

      {/* Dynamic Coach Filter Strip */}
      <section className="filter-bar" aria-label="Coach tactical filters">
        <div className="filter-row-primary">
          <div className="filter-field team-field">
            <label htmlFor="team-select">TEAM PROFILE</label>
            <select
              id="team-select"
              value={selectedTeamId}
              onChange={(e) => handleSwitchTeam(e.target.value)}
              data-testid="select-team"
            >
              <optgroup label="Cloud9 Self-Scouting (VCT & GC)">
                {groupedTeams.c9.map((t) => (
                  <option key={t.team_id} value={t.team_id}>
                    ★ {t.name} ({t.games_count} maps · {t.rounds_count} rds)
                  </option>
                ))}
              </optgroup>
              <optgroup label="VCT Americas & Masters Toronto">
                {groupedTeams.vct.map((t) => (
                  <option key={t.team_id} value={t.team_id}>
                    {t.name} ({t.games_count} maps · OP {t.operator_rate_pct}%)
                  </option>
                ))}
              </optgroup>
              <optgroup label="VCT Game Changers (Global)">
                {groupedTeams.gc.map((t) => (
                  <option key={t.team_id} value={t.team_id}>
                    {t.name} ({t.games_count} maps · OP {t.operator_rate_pct}%)
                  </option>
                ))}
              </optgroup>
            </select>
          </div>

          <div className="filter-field">
            <label>SIDE</label>
            <div className="pill-group">
              {(["defense", "attack", "all"] as SideFilter[]).map((s) => (
                <button
                  key={s}
                  type="button"
                  className={effectiveFilters.side === s ? "active" : ""}
                  onClick={() => setFilters((p) => ({ ...p, side: s }))}
                  data-testid={`side-${s}`}
                >
                  {s === "all" ? "Both" : s === "defense" ? "Defense" : "Attack"}
                </button>
              ))}
            </div>
          </div>

          <div className="filter-field">
            <label htmlFor="player-select">PLAYER</label>
            <select
              id="player-select"
              value={effectiveFilters.player}
              onChange={(e) => setFilters((p) => ({ ...p, player: e.target.value }))}
              data-testid="select-player"
            >
              <option value="all">All Players ({currentMapData.players.length})</option>
              {currentMapData.players.map((pl) => (
                <option key={pl} value={pl}>
                  {pl}
                </option>
              ))}
            </select>
          </div>

          <div className="filter-field">
            <label htmlFor="agent-select">AGENT</label>
            <select
              id="agent-select"
              value={effectiveFilters.agent}
              onChange={(e) => setFilters((p) => ({ ...p, agent: e.target.value }))}
              data-testid="select-agent"
            >
              <option value="all">All Agents ({currentMapData.agents.length})</option>
              {currentMapData.agents.map((ag) => (
                <option key={ag} value={ag}>
                  {ag}
                </option>
              ))}
            </select>
          </div>

          <div className="filter-field">
            <label>ROUND CLOCK</label>
            <div className="pill-group">
              {CLOCK_BUTTONS.filter(
                (b) => !(effectiveFilters.mode === "weapon" && b === "pre_round")
              ).map((b) => (
                <button
                  key={b}
                  type="button"
                  className={effectiveFilters.clockBucket === b ? "active" : ""}
                  onClick={() => setFilters((p) => ({ ...p, clockBucket: b }))}
                  data-testid={`clock-${b}`}
                >
                  {b === "all" ? "All" : b === "pre_round" ? "Pre" : b}
                </button>
              ))}
            </div>
          </div>

          <button
            type="button"
            className="reset-btn"
            onClick={() =>
              setFilters({
                ...DEFAULT_FILTERS,
                mode: activeTab === "weapon" ? "weapon" : "utility",
              })
            }
            title="Reset all tactical filters"
          >
            <RotateCcw size={13} />
            <span>Reset</span>
          </button>
        </div>

        {/* Map Selector Strip + Ability Tier Priority Strip */}
        <div className="filter-row-secondary">
          <div className="map-strip" role="tablist" aria-label="Played maps">
            <span className="strip-label mono">MAP:</span>
            {currentTeam.maps_order.map((mname) => {
              const md = currentTeam.maps[mname];
              const active = mname === selectedMap;
              return (
                <button
                  key={mname}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  className={`map-chip ${active ? "active" : ""}`}
                  onClick={() => handleSwitchMap(mname)}
                  data-testid={`map-btn-${mname}`}
                >
                  <span>{md.display_name}</span>
                  <span className="map-cnt mono">{md.matches_count}g</span>
                </button>
              );
            })}
          </div>

          <div className="tier-strip">
            <SlidersHorizontal size={13} className="muted-icon" />
            {effectiveFilters.mode === "utility" ? (
              <>
                <span className="strip-label mono">TIER:</span>
                {TIER_BUTTONS.map((t) => {
                  const meta = TIER_META[t];
                  const active = effectiveFilters.tier === t;
                  return (
                    <button
                      key={t}
                      type="button"
                      className={`tier-chip ${active ? "active" : ""} ${
                        t === "placeable" ? "tier-priority" : ""
                      }`}
                      style={
                        active
                          ? { backgroundColor: meta.color, borderColor: meta.color, color: "#fff" }
                          : undefined
                      }
                      onClick={() => setFilters((p) => ({ ...p, tier: t }))}
                      data-testid={`tier-${t}`}
                      title={meta.desc}
                    >
                      {meta.short}
                    </button>
                  );
                })}
              </>
            ) : (
              <>
                <span className="strip-label mono">WEAPON:</span>
                {(["operator", "odin"] as WeaponFilter[]).map((w) => (
                  <button
                    key={w}
                    type="button"
                    className={`tier-chip ${effectiveFilters.weapon === w ? "active-crimson" : ""}`}
                    onClick={() => setFilters((p) => ({ ...p, weapon: w }))}
                  >
                    {w.toUpperCase()} ({currentMapData.weapon_summary[w].total_rounds}r)
                  </button>
                ))}
              </>
            )}
          </div>
        </div>
      </section>

      {/* Main Two-Column Tactical Command Workspace */}
      <main className="workspace-grid">
        {/* Left Column: Original CAD Tactical Blueprint + Live KPI Footer */}
        <section className="left-pane">
          <TacticalCanvas
            schematic={currentSchematic}
            points={canvasPoints}
            mode={effectiveFilters.mode}
            tier={effectiveFilters.tier}
            weapon={effectiveFilters.weapon}
            selectedSectorId={effectiveFilters.sectorId}
            theme={theme}
            lowRateSharePct={utilityView.lowRateSharePct}
            onSelectSector={(secId) => setFilters((p) => ({ ...p, sectorId: secId }))}
            onInspectMatches={handleInspectMatchIndices}
          />

          {/* Compact Provenance & Sample KPI Bar */}
          <div className="cad-panel sample-bar">
            <div className="sample-kpis">
              <div className="sample-item">
                <span className="sample-k">TEAM / CIRCUIT</span>
                <strong className="sample-v">
                  {currentTeam.name}
                  {currentTeam.is_cloud9 && <span className="self-badge mono">SELF-SCOUT</span>}
                </strong>
              </div>
              <div className="sample-item">
                <span className="sample-k">MATCHED SAMPLE</span>
                <strong className="sample-v mono" data-testid="kpi-sample">
                  {effectiveFilters.mode === "utility"
                    ? `${utilityView.matchedRounds}/${utilityView.denomRounds} rds (${utilityView.matchedRatePct}%)`
                    : `${weaponView.matchedRounds}/${weaponView.denomWeaponRounds} ${effectiveFilters.weapon.toUpperCase()} rds`}
                </strong>
              </div>
              <div className="sample-item">
                <span className="sample-k">MATCH COVERAGE</span>
                <strong className="sample-v mono">
                  {effectiveFilters.mode === "utility"
                    ? `${utilityView.matchedMatches}/${currentMapData.matches_count} matches`
                    : `${weaponView.matchedMatches}/${currentMapData.matches_count} matches`}
                </strong>
              </div>
              <div className="sample-item">
                <span className="sample-k">
                  {effectiveFilters.mode === "utility" ? "CASTS RECORDED" : "WEAPON KILLS / WR"}
                </span>
                <strong className="sample-v mono">
                  {effectiveFilters.mode === "utility"
                    ? `${utilityView.totalCasts.toLocaleString()} casts`
                    : `${weaponView.totalKills} kills · ${weaponView.winRatePct}% WR`}
                </strong>
              </div>
            </div>
            <button
              type="button"
              className="prov-open-btn mono"
              onClick={() =>
                setProvenanceView({
                  title: `${currentTeam.name} on ${currentMapData.display_name}`,
                  matches: currentMapData.matches,
                })
              }
              data-testid="open-provenance"
            >
              <Database size={13} />
              <span>All Provenance ({currentMapData.matches_count})</span>
            </button>
          </div>
        </section>

        {/* Right Column: Synchronized Analytical Engine Panels */}
        <section className="right-pane">
          {activeTab === "utility" && (
            <div className="stack-col">
              {/* Engine 1: Quantitative Sector Breakdown */}
              <div className="cad-panel">
                <div className="panel-head">
                  <div className="panel-title-group">
                    <Target size={15} className="accent-icon-teal" />
                    <span className="panel-title">
                      ENGINE 1 // SECTOR FREQUENCY ({TIER_META[effectiveFilters.tier]?.short.toUpperCase()})
                    </span>
                  </div>
                  <span className="count-pill mono">
                    Denom: {utilityView.denomRounds} {effectiveFilters.side} rds
                  </span>
                </div>

                {utilityView.sectorStats.length === 0 ? (
                  <p className="empty-hint">
                    No utility casts match this exact filter slice. Broaden tier, clock, or player filters.
                  </p>
                ) : (
                  <div className="sector-table">
                    {utilityView.sectorStats.slice(0, 7).map((row) => {
                      const active = effectiveFilters.sectorId === row.sectorId;
                      return (
                        <div
                          key={row.sectorId}
                          className={`sector-row ${active ? "selected" : ""}`}
                        >
                          <button
                            type="button"
                            className="sector-name-btn"
                            onClick={() =>
                              setFilters((p) => ({
                                ...p,
                                sectorId: p.sectorId === row.sectorId ? "all" : row.sectorId,
                              }))
                            }
                          >
                            {row.sectorLabel}
                          </button>
                          <div className="sector-bar-col">
                            <div className="bar-track">
                              <div
                                className="bar-fill-teal"
                                style={{
                                  width: `${Math.min(100, row.ratePct)}%`,
                                  backgroundColor: TIER_META[effectiveFilters.tier]?.color,
                                }}
                              />
                            </div>
                            <span className="muted-xs">
                              {row.topAbilityOrPlayer} ({row.topAgent}) · {row.casts} casts
                            </span>
                          </div>
                          <span className="mono bold-sm nowrap">
                            {row.rounds}/{row.denomRounds} ({row.ratePct}%)
                          </span>
                          <button
                            type="button"
                            className="btn-link mono"
                            onClick={() =>
                              handleInspectMatchIndices(
                                row.gameIndices,
                                `${row.sectorLabel} · ${row.topAbilityOrPlayer}`
                              )
                            }
                          >
                            {row.matches}m
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Round Phase Timing Distribution */}
              <div className="cad-panel">
                <div className="panel-head">
                  <span className="panel-title">ROUND-CLOCK CAST TIMING DISTRIBUTION</span>
                </div>
                <div className="phase-grid">
                  {utilityView.clockBreakdown.map((cb) => {
                    const active = effectiveFilters.clockBucket === cb.bucket;
                    return (
                      <button
                        key={cb.bucket}
                        type="button"
                        className={`phase-box ${active ? "active" : ""}`}
                        onClick={() =>
                          setFilters((p) => ({
                            ...p,
                            clockBucket:
                              p.clockBucket === cb.bucket ? "all" : (cb.bucket as ClockFilter),
                          }))
                        }
                      >
                        <span className="phase-k mono">{CLOCK_LABELS[cb.bucket]}</span>
                        <strong className="phase-v mono">{cb.ratePct}%</strong>
                        <span className="phase-sub mono">
                          {cb.rounds}/{utilityView.denomRounds} rds · {cb.casts} casts
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Top Abilities Table */}
              <div className="cad-panel">
                <div className="panel-head">
                  <span className="panel-title">TOP ABILITIES IN ACTIVE SLICE</span>
                </div>
                <div className="ability-list">
                  {utilityView.abilityBreakdown.slice(0, 6).map((ab) => (
                    <div key={ab.abilityId} className="stat-row">
                      <div className="stat-row-left">
                        <span
                          className="tier-dot"
                          style={{ backgroundColor: TIER_META[ab.tier]?.color ?? "#64748B" }}
                        />
                        <span className="row-primary">{ab.abilityName}</span>
                        <span className="muted-xs">{ab.topSector}</span>
                      </div>
                      <span className="stat-row-val mono">
                        {ab.rounds}/{ab.denomRounds} rds ({ab.ratePct}%) · {ab.casts}c
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Quick Anti-Strat Preview Banner */}
              {currentMapData.anti_strats.length > 0 && (
                <div className="cad-panel quick-as-banner">
                  <div>
                    <div className="quick-as-k mono">
                      {currentTeam.is_cloud9 ? "SELF-SCOUT EXPOSURE ALERT" : "TOP ANTI-STRAT FINDING"}
                    </div>
                    <div className="quick-as-text">{currentMapData.anti_strats[0].finding}</div>
                  </div>
                  <button
                    type="button"
                    className="btn-pin"
                    onClick={() => handleSwitchTab("antistrat")}
                  >
                    Open {currentMapData.anti_strats.length} Protocols →
                  </button>
                </div>
              )}
            </div>
          )}

          {activeTab === "weapon" && (
            <WeaponProfiler
              mapData={currentMapData}
              weapon={effectiveFilters.weapon}
              clockBucket={effectiveFilters.clockBucket}
              weaponView={weaponView}
              onSelectWeapon={(w) => setFilters((p) => ({ ...p, weapon: w }))}
              onSelectClock={(c) => setFilters((p) => ({ ...p, clockBucket: c }))}
              onSelectSector={(secId) =>
                setFilters((p) => ({
                  ...p,
                  sectorId: p.sectorId === secId ? "all" : secId,
                }))
              }
              onInspectMatches={handleInspectMatchIndices}
            />
          )}

          {activeTab === "antistrat" && (
            <AntiStratDeck
              teamName={currentTeam.name}
              isSelfScout={currentTeam.is_cloud9}
              mapDisplayName={currentMapData.display_name}
              cards={currentMapData.anti_strats}
              matches={currentMapData.matches}
              onApplyCardFilters={handleApplyAntiStrat}
              onInspectGameIds={handleInspectGameIds}
            />
          )}
        </section>
      </main>

      <footer className="app-footer mono">
        <span>
          SIGHTLINE CAD v1.0 · Team NoA · Built for Cloud9 × JetBrains Sky&apos;s The Limit Hackathon 2026
        </span>
        <span>
          Data: Official GRID Esports Telemetry (aggregates only) · Original CAD Schematics (Not endorsed by Riot Games)
        </span>
      </footer>

      {provenanceView && (
        <ProvenanceModal
          title={provenanceView.title}
          teamName={currentTeam.name}
          mapDisplayName={currentMapData.display_name}
          matches={provenanceView.matches}
          onClose={() => setProvenanceView(null)}
        />
      )}
    </div>
  );
};
