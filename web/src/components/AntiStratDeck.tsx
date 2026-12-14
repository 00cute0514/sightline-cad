import React from "react";
import { AlertTriangle, Crosshair, ShieldAlert, ShieldCheck } from "lucide-react";
import type { AntiStratCard, MatchProvenance } from "../types";

interface AntiStratDeckProps {
  teamName: string;
  isSelfScout: boolean;
  mapDisplayName: string;
  cards: AntiStratCard[];
  matches: MatchProvenance[];
  onApplyCardFilters: (card: AntiStratCard) => void;
  onInspectGameIds: (gameIds: string[], title: string) => void;
}

const CATEGORY_LABEL: Record<AntiStratCard["category"], string> = {
  placeable_anchor: "SENTINEL PLACEABLE",
  operator_timing: "OPERATOR TIMING",
  odin_choke: "ODIN CHOKE SPAM",
  early_utility_default: "EARLY UTILITY DEFAULT",
};

export const AntiStratDeck: React.FC<AntiStratDeckProps> = ({
  teamName,
  isSelfScout,
  mapDisplayName,
  cards,
  matches,
  onApplyCardFilters,
  onInspectGameIds,
}) => {
  const matchByGid = new Map(matches.map((m) => [m.game_id, m]));

  return (
    <div className="cad-panel">
      <div className="panel-head">
        <div className="panel-title-group">
          {isSelfScout ? (
            <ShieldAlert size={15} className="accent-icon-orange" />
          ) : (
            <ShieldCheck size={15} className="accent-icon-teal" />
          )}
          <span className="panel-title">
            {isSelfScout
              ? `ENGINE 3 // CLOUD9 SELF-SCOUT VULNERABILITY AUDIT (${teamName.toUpperCase()})`
              : `ENGINE 3 // CLOUD9 ANTI-STRAT PROTOCOLS vs ${teamName.toUpperCase()}`}
          </span>
        </div>
        <span className="count-pill mono">{cards.length} flagged setups</span>
      </div>

      {isSelfScout && (
        <div className="self-scout-banner">
          <AlertTriangle size={14} />
          <span>
            <strong>Cloud9 Self-Scouting Mode Active:</strong> Exposing {teamName}&apos;s own
            high-frequency predictable setups on {mapDisplayName} that rival analysts can anti-strat,
            paired with mix-up counter-protocols.
          </span>
        </div>
      )}

      {cards.length === 0 ? (
        <div className="empty-hint">
          No repeatable setups exceeded the statistical anti-strat thresholds (&ge;55% placeable
          repeat or &ge;40% early Operator concentration with sufficient rounds) on {mapDisplayName}.
          Try another map or explore raw density directly on the CAD canvas.
        </div>
      ) : (
        <div className="antistrat-list">
          {cards.map((card) => (
            <article
              key={card.id}
              className={`antistrat-card severity-${card.severity.toLowerCase()}`}
              data-testid={`antistrat-card-${card.id}`}
            >
              <div className="as-head">
                <div className="as-badges">
                  <span className={`sev-badge sev-${card.severity.toLowerCase()} mono`}>
                    {card.severity}
                  </span>
                  <span className="cat-badge mono">{CATEGORY_LABEL[card.category]}</span>
                </div>
                <span className="metric-pill mono">
                  {card.metric.numerator}/{card.metric.denominator} rds ({card.metric.rate_pct}%) ·{" "}
                  {card.metric.matches} matches
                </span>
              </div>

              <h4 className="as-title">{card.title}</h4>
              <p className="as-finding">{card.finding}</p>

              <div className="as-protocol">
                <div className="as-protocol-head">{card.protocol_title}</div>
                <ol className="as-steps">
                  {card.counter_steps.map((step, idx) => (
                    <li key={idx}>{step}</li>
                  ))}
                </ol>
              </div>

              <div className="as-footer">
                <button
                  type="button"
                  className="btn-pin"
                  onClick={() => onApplyCardFilters(card)}
                >
                  <Crosshair size={13} />
                  <span>Pin Pattern on CAD Map</span>
                </button>
                <div className="prov-chips">
                  {card.provenance_game_ids.slice(0, 3).map((gid) => {
                    const m = matchByGid.get(gid);
                    return (
                      <button
                        key={gid}
                        type="button"
                        className="prov-chip mono"
                        onClick={() => onInspectGameIds([gid], card.title)}
                        title={m ? `${m.event} (${m.date}) vs ${m.opponent}` : gid}
                      >
                        {m ? `vs ${m.opponent} (${m.score_for}-${m.score_against})` : gid.slice(0, 8)}
                      </button>
                    );
                  })}
                  {card.provenance_game_ids.length > 3 && (
                    <button
                      type="button"
                      className="prov-chip mono"
                      onClick={() => onInspectGameIds(card.provenance_game_ids, card.title)}
                    >
                      +{card.provenance_game_ids.length - 3} more
                    </button>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
};
