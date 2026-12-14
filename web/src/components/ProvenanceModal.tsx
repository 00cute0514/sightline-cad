import React from "react";
import { Database, X } from "lucide-react";
import type { MatchProvenance } from "../types";

interface ProvenanceModalProps {
  title: string;
  teamName: string;
  mapDisplayName: string;
  matches: MatchProvenance[];
  onClose: () => void;
}

export const ProvenanceModal: React.FC<ProvenanceModalProps> = ({
  title,
  teamName,
  mapDisplayName,
  matches,
  onClose,
}) => {
  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Match Provenance Inspector"
      onClick={onClose}
    >
      <div className="modal-sheet" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <div className="panel-title-group">
            <Database size={16} className="accent-icon" />
            <div>
              <h3 className="modal-title">GRID MATCH PROVENANCE // {title}</h3>
              <span className="modal-sub mono">
                {teamName} · {mapDisplayName} · {matches.length} official GRID match records
              </span>
            </div>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            aria-label="Close provenance dialog"
          >
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <table className="prov-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Tournament / Stage</th>
                <th>Matchup &amp; Score</th>
                <th>Rounds (ATK/DEF)</th>
                <th>Roster &amp; Agents</th>
                <th>GRID IDs / Rate</th>
              </tr>
            </thead>
            <tbody>
              {matches.map((m) => (
                <tr key={m.game_id}>
                  <td className="mono nowrap">{m.date}</td>
                  <td>
                    <div className="prov-ev">{m.event}</div>
                    <div className="prov-stage">{m.stage}</div>
                  </td>
                  <td className="nowrap">
                    <span className={`res-pill mono ${m.won ? "win" : "loss"}`}>
                      {m.won ? "W" : "L"} {m.score_for}-{m.score_against}
                    </span>{" "}
                    <span>vs {m.opponent}</span>
                  </td>
                  <td className="mono nowrap">
                    {m.attack_rounds + m.defense_rounds} ({m.attack_rounds}/{m.defense_rounds})
                  </td>
                  <td>
                    <div className="roster-tags">
                      {m.roster.map((r) => (
                        <span key={r.player} className="roster-pill mono">
                          {r.player}·{r.agent}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td className="mono nowrap">
                    <div>S:{m.series_id}</div>
                    <div className="muted-xs">G:{m.game_id.slice(0, 8)}</div>
                    <span className={`rate-tag ${m.low_rate ? "low" : "hi"}`}>
                      {m.low_rate ? "1Hz" : "5Hz"}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
