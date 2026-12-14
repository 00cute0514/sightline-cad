"""Unit tests for streaming GRID feed + ability supplement parsing edge cases."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import zstandard as zstd

from pipeline.grid_parser import SeriesMeta, parse_series


def _write_zst_lines(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zstd.open(path, "wt", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")


def _build_full_game(
    game_id: str,
    map_name: str,
    op_on_defender: bool = True,
) -> dict[str, Any]:
    def_items = [{"id": "operator", "name": "Operator"}] if op_on_defender else [{"id": "vandal", "name": "Vandal"}]
    return {
        "id": game_id,
        "finished": False,
        "map": {
            "name": map_name,
            "bounds": {"min": {"x": 0.0, "y": 0.0}, "max": {"x": 10000.0, "y": 10000.0}},
        },
        "teams": [
            {
                "id": "79",
                "name": "Cloud9",
                "side": "defender",
                "score": 1,
                "players": [
                    {
                        "id": "p1",
                        "name": "OXY",
                        "character": {"name": "jett"},
                        "loadoutValue": 5700,
                        "position": {"x": 2100.0, "y": 7200.0},
                        "inventory": {"items": def_items},
                    },
                    {
                        "id": "p2",
                        "name": "mitch",
                        "character": {"name": "cypher"},
                        "loadoutValue": 3900,
                        "position": {"x": 2200.0, "y": 7100.0},
                        "inventory": {"items": [{"id": "vandal", "name": "Vandal"}]},
                    },
                ],
            },
            {
                "id": "1079",
                "name": "Sentinels",
                "side": "attacker",
                "score": 0,
                "players": [
                    {
                        "id": "p3",
                        "name": "zekken",
                        "character": {"name": "raze"},
                        "loadoutValue": 3900,
                        "position": {"x": 5000.0, "y": 1500.0},
                        "inventory": {"items": [{"id": "vandal", "name": "Vandal"}]},
                    }
                ],
            },
        ],
    }


def test_parse_series_handles_rollback_gap_exceeded_and_op_dedupe(tmp_path: Path) -> None:
    envelopes = [
        {
            "occurredAt": "2026-03-01T18:00:00.000Z",
            "events": [{"id": "e0", "type": "grid-started-feed"}],
        },
        # Abandoned map that gets rolled back
        {
            "occurredAt": "2026-03-01T18:01:00.000Z",
            "events": [
                {
                    "id": "e1",
                    "type": "series-started-game",
                    "includesFullState": True,
                    "seriesState": {"games": [_build_full_game("g_abandoned", "ascent")]},
                }
            ],
        },
        {
            "occurredAt": "2026-03-01T18:02:00.000Z",
            "events": [
                {
                    "id": "e2",
                    "type": "series-!started-game",
                    "target": {"id": "g_abandoned"},
                }
            ],
        },
        # Valid replayed map
        {
            "occurredAt": "2026-03-01T18:05:00.000Z",
            "events": [
                {
                    "id": "e3",
                    "type": "series-started-game",
                    "includesFullState": True,
                    "seriesState": {"games": [_build_full_game("g_valid", "ascent")]},
                },
                {
                    "id": "e4",
                    "type": "game-started-round",
                    "includesFullState": False,
                    "seriesState": {"games": [{"id": "g_valid", "map": {"name": "ascent"}}]},
                },
            ],
        },
        # Pre-round trapwire cast (before freezetime end -> pre_round bucket!)
        {
            "occurredAt": "2026-03-01T18:05:10.000Z",
            "events": [
                {
                    "id": "ev_trap_pre",
                    "type": "player-used-ability",
                    "actor": {"id": "p2", "state": {"game": {"position": {"x": 100.0, "y": 100.0}}}},
                    "target": {"id": "trapwire"},
                }
            ],
        },
        # Barrier drops -> t = 0.0s
        {
            "occurredAt": "2026-03-01T18:05:25.000Z",
            "events": [
                {
                    "id": "e5",
                    "type": "round-ended-freezetime",
                    "includesFullState": True,
                    "seriesState": {"games": [_build_full_game("g_valid", "ascent", op_on_defender=True)]},
                }
            ],
        },
        # Multiple Operator contacts inside 0-20s must dedupe to 1 position with priority=live_contact
        {
            "occurredAt": "2026-03-01T18:05:33.000Z",
            "events": [
                {
                    "id": "e6",
                    "type": "player-damaged-player",
                    "actor": {
                        "id": "p1",
                        "state": {"game": {"position": {"x": 2400.0, "y": 6500.0}}},
                        "stateDelta": {
                            "game": {
                                "damageDealtSources": [{"source": {"name": "operator"}}]
                            }
                        },
                    },
                    "target": {"id": "p3", "state": {"game": {"position": {"x": 2600.0, "y": 5000.0}}}},
                },
                {
                    "id": "e7",
                    "type": "player-killed-player",
                    "actor": {
                        "id": "p1",
                        "state": {"game": {"position": {"x": 2450.0, "y": 6400.0}}},
                        "stateDelta": {"game": {"weaponKills": {"operator": 1}, "firstKill": True}},
                    },
                    "target": {"id": "p3", "state": {"game": {"position": {"x": 2600.0, "y": 5000.0}}}},
                },
            ],
        },
        {
            "occurredAt": "2026-03-01T18:05:50.000Z",
            "events": [
                {
                    "id": "e8",
                    "type": "team-won-round",
                    "actor": {
                        "id": "79",
                        "stateDelta": {"round": {"won": True, "winType": "opponentEliminated"}},
                        "state": {"game": {"players": [{"id": "p1", "position": {"x": 3000.0, "y": 6000.0}}]}},
                    },
                },
                {"id": "e9", "type": "game-ended-round"},
            ],
        },
    ]

    # Supplement tests gap_exceeded fallback to closest frame (NOT interpolated!)
    supplements = [
        {
            "series_id": "999001",
            "game_id": "g_valid",
            "grid_event_id": "ev_trap_pre",
            "in_grid": True,
            "occurred_at": "2026-03-01T18:05:10.000Z",
            "player_id": "p2",
            "ability": "trapwire",
            "quality": "gap_exceeded",
            "frame_before": {
                "offset_ms": -80,
                "position": {"x": 2250.0, "y": 7150.0, "z": 100.0},
                "view": {"x": 1.0, "y": 0.0, "z": 0.0},
            },
            "frame_after": {
                "offset_ms": 24000,
                "position": {"x": 9999.0, "y": 9999.0, "z": 100.0},
                "view": {"x": 0.0, "y": 1.0, "z": 0.0},
            },
            "interpolated": {
                "position": {"x": 5000.0, "y": 5000.0, "z": 100.0},
                "view": {"x": 0.5, "y": 0.5, "z": 0.0},
            },
        }
    ]

    _write_zst_lines(tmp_path / "val" / "events_999001_grid.jsonl.zst", envelopes)
    _write_zst_lines(tmp_path / "val-ability-supplements" / "999001.jsonl.zst", supplements)

    meta = SeriesMeta(
        series_id="999001",
        event="VCT Americas - Test 2026",
        stage="Playoffs",
        scheduled_start="2026-03-01T18:00:00Z",
        teams_label="Cloud9 vs Sentinels",
        feed_relpath="val/events_999001_grid.jsonl.zst",
        supplement_relpath="val-ability-supplements/999001.jsonl.zst",
    )
    res = parse_series(
        meta=meta,
        data_dir=tmp_path,
        valid_game_keys={("999001", 1, "g_valid")},
        canonical_teams={"79": "Cloud9", "1079": "Sentinels"},
    )

    assert res.rolled_back_games == 1
    assert len(res.games) == 1
    assert res.games[0].game_id == "g_valid"
    assert len(res.rounds) == 1

    rnd = res.rounds[0]
    assert rnd.winner_team_id == "79"
    # Pre-round trapwire used frame_before (2250, 7150), NOT polluted interpolated (5000, 5000)
    assert len(rnd.casts) == 1
    assert rnd.casts[0].tier == "placeable"
    assert rnd.casts[0].clock_bucket == "pre_round"
    assert rnd.casts[0].elapsed_sec == -15.0
    assert rnd.casts[0].x == 2250.0
    assert rnd.casts[0].y == 7150.0

    # Operator 0-20s position deduped to 1 live_contact record, plus 20-40s round_end record
    op_early = [wp for wp in rnd.weapon_positions if wp.weapon == "operator" and wp.clock_bucket == "0-20s"]
    assert len(op_early) == 1
    assert op_early[0].source == "live_contact"
    assert op_early[0].kills_in_bucket == 1

    p1 = next(p for p in rnd.players if p.player_id == "p1")
    assert p1.has_operator is True
    assert p1.operator_kills == 1
    assert p1.first_kill_with_operator is True
