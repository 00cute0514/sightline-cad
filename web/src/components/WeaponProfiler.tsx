import React from "react";
import { ArrowRight, Clock, Crosshair, TrendingUp, Users } from "lucide-react";
import type { ClockFilter, TeamMapPayload, WeaponFilter } from "../types";
import type { ComputedWeaponView } from "../engine";

interface WeaponProfilerProps {
  mapData: TeamMapPayload;
  weapon: WeaponFilter;
  clockBucket: ClockFilter;
  weaponView: ComputedWeaponView;
  onSelectWeapon: (w: WeaponFilter) => void;
  onSelectClock: (c: ClockFilter) => void;
  onSelectSector: (sectorId: string) => void;
  onInspectMatches: (gameIndices: number[], title: string) => void;
}

export const WeaponProfiler: React.FC<WeaponProfilerProps> = ({
  mapData,
  weapon,
  clockBucket,
  weaponView,
  onSelectWeapon,
  onSelectClock,
  onSelectSector,
  onInspectMatches,
}) => {
  const summary = mapData.weapon_summary[weapon];
  const otherWeapon: WeaponFilter = weapon === "operator" ? "odin" : "operator";
  const otherSummary = mapData.weapon_summary[otherWeapon];

  return (
    <div className="stack-col">
      {/* Weapon Selector + Core Economy KPIs */}
      <div className="cad-panel">
        <div className="panel-head">
          <div className="panel-title-group">
            <Crosshair size={15} className="accent-icon-crimson" />
            <span className="panel-title">ENGINE 2 // OPERATOR &amp; ODIN PROFILER</span>
          </div>
          <div className="segmented-mini">
            <button
              type="button"
              className={weapon === "operator" ? "active-crimson" : ""}
              onClick={() => onSelectWeapon("operator")}
              data-testid="weapon-btn-operator"
            >
              Operator ({mapData.weapon_summary.operator.total_rounds})
            </button>
            <button
              type="button"
              className={weapon === "odin" ? "active-amber" : ""}
              onClick={() => onSelectWeapon("odin")}
              data-testid="weapon-btn-odin"
            >
              Odin ({mapData.weapon_summary.odin.total_rounds})
            </button>
          </div>
        </div>

        <div className="kpi-grid-4">
          <div className="kpi-box">
            <span className="kpi-label">OVERALL BUY / HOLD</span>
            <strong className="kpi-val mono">{summary.buy_rate_pct}%</strong>
            <span className="kpi-sub mono">
              {summary.total_rounds}/{summary.total_map_rounds} rounds
            </span>
          </div>
          <div className="kpi-box">
            <span className="kpi-label">DEFENSE vs ATTACK</span>
            <strong className="kpi-val mono">
              {summary.defense_rate_pct}% / {summary.attack_rate_pct}%
            </strong>
            <span className="kpi-sub mono">
              {summary.defense_rounds} DEF · {summary.attack_rounds} ATK
            </span>
          </div>
          <div className="kpi-box">
            <span className="kpi-label">ROUND WIN IMPACT</span>
            <strong
              className={`kpi-val mono ${
                summary.win_rate_delta_pct >= 0 ? "text-teal" : "text-orange"
              }`}
            >
              {summary.win_rate_delta_pct >= 0 ? "+" : ""}
              {summary.win_rate_delta_pct}%p
            </strong>
            <span className="kpi-sub mono">
              {summary.win_rate_with_pct}% ({summary.wins_with}/{summary.total_rounds}) vs{" "}
              {summary.win_rate_without_pct}%
            </span>
          </div>
          <div className="kpi-box">
            <span className="kpi-label">LETHALITY</span>
            <strong className="kpi-val mono">{summary.kills} kills</strong>
            <span className="kpi-sub mono">
              {summary.first_kills} opening kills · {otherWeapon.toUpperCase()}: {otherSummary.total_rounds}r
            </span>
          </div>
        </div>
      </div>

      {/* Round-Clock Timing Windows (0-20s / 20-40s / 40s+) */}
      <div className="cad-panel">
        <div className="panel-head">
          <div className="panel-title-group">
            <Clock size={15} className="accent-icon" />
            <span className="panel-title">SNIPER / HEAVY TIMING WINDOWS (CLICK TO FILTER MAP)</span>
          </div>
          {clockBucket !== "all" && (
            <button
              type="button"
              className="btn-link mono"
              onClick={() => onSelectClock("all")}
            >
              Show All Buckets
            </button>
          )}
        </div>
        <div className="clock-cards">
          {weaponView.bucketBreakdown.map((b) => {
            const active = clockBucket === b.bucket;
            return (
              <button
                key={b.bucket}
                type="button"
                className={`clock-card ${active ? "active" : ""}`}
                onClick={() => onSelectClock(active ? "all" : b.bucket)}
                data-testid={`clock-card-${b.bucket}`}
              >
                <div className="clock-card-top">
                  <span className="clock-tag mono">{b.bucket}</span>
                  <span className="clock-pct mono">{b.sharePct}%</span>
                </div>
                <div className="clock-card-label">{b.label}</div>
                <div className="clock-bar-track">
                  <div
                    className="clock-bar-fill"
                    style={{ width: `${Math.min(100, b.sharePct)}%` }}
                  />
                </div>
                <div className="clock-card-meta mono">
                  <span>
                    {b.rounds}/{weaponView.denomWeaponRounds} {weapon} rds · {b.kills}k
                  </span>
                  <span>Top: {b.topSector}</span>
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Possession Distribution & Chronological Shifts */}
      <div className="cad-panel">
        <div className="panel-head">
          <div className="panel-title-group">
            <Users size={15} className="accent-icon" />
            <span className="panel-title">PLAYER / AGENT POSSESSION &amp; SHIFTS</span>
          </div>
        </div>
        {summary.holders.length === 0 ? (
          <p className="empty-hint">
            No {weapon.toUpperCase()} rounds recorded for this team on {mapData.display_name}.
          </p>
        ) : (
          <div className="holder-list">
            {summary.holders.slice(0, 5).map((h) => (
              <div key={`${h.player}_${h.agent}`} className="stat-row">
                <div className="stat-row-left">
                  <span className="row-primary">{h.player}</span>
                  <span className="agent-chip">{h.agent}</span>
                </div>
                <div className="stat-row-bar">
                  <div className="bar-track">
                    <div
                      className="bar-fill-crimson"
                      style={{ width: `${Math.min(100, h.share_pct)}%` }}
                    />
                  </div>
                </div>
                <span className="stat-row-val mono">
                  {h.rounds}/{summary.total_rounds} ({h.share_pct}%)
                </span>
              </div>
            ))}
          </div>
        )}

        {summary.possession_shifts.length > 0 && (
          <div className="shift-block">
            <div className="shift-header">
              <TrendingUp size={13} />
              <span>DETECTED POSSESSION SHIFTS ACROSS EVENTS</span>
            </div>
            {summary.possession_shifts.map((sh, i) => (
              <div key={i} className="shift-item mono">
                <span>
                  <strong>{sh.from_player}</strong> ({sh.from_agent}, {sh.from_rounds})
                  <span className="muted-inline"> · {sh.from_window}</span>
                </span>
                <ArrowRight size={12} />
                <span>
                  <strong>{sh.to_player}</strong> ({sh.to_agent}, {sh.to_rounds})
                  <span className="muted-inline"> · {sh.to_window}</span>
                </span>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Sector Distribution for active weapon filter */}
      {weaponView.sectorStats.length > 0 && (
        <div className="cad-panel">
          <div className="panel-head">
            <span className="panel-title">
              POSITION CLUSTERS BY SECTOR ({weapon.toUpperCase()})
            </span>
          </div>
          <div className="sector-table">
            {weaponView.sectorStats.slice(0, 5).map((s) => (
              <div key={s.sectorId} className="sector-row">
                <button
                  type="button"
                  className="sector-name-btn"
                  onClick={() => onSelectSector(s.sectorId)}
                >
                  {s.sectorLabel}
                </button>
                <span className="muted-sm">{s.topAbilityOrPlayer} ({s.topAgent})</span>
                <span className="mono bold-sm">
                  {s.rounds}/{s.denomRounds} ({s.ratePct}%)
                </span>
                <button
                  type="button"
                  className="btn-link mono"
                  onClick={() =>
                    onInspectMatches(s.gameIndices, `${weapon.toUpperCase()} · ${s.sectorLabel}`)
                  }
                >
                  {s.matches}m
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
