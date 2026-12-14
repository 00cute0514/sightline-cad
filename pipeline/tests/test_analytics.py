"""Unit tests for Engines 1-3: sample-size guards, n/N invariants, and Self-Scouting."""

from __future__ import annotations

from pipeline.analytics import aggregate_all_teams
from pipeline.grid_parser import (
    AbilityCastRecord,
    ParsedGameSummary,
    ParsedRound,
    RoundPlayerSnapshot,
    WeaponPositionRecord,
)
from pipeline.map_geometry import MapGeometryAccumulator


def _make_schematic() -> dict[str, object]:
    acc = MapGeometryAccumulator(map_name="ascent")
    acc.update_bounds({"min": {"x": 0.0, "y": 0.0}, "max": {"x": 10000.0, "y": 10000.0}})
    for dx in (-100.0, 0.0, 100.0):
        acc.plant_points.append((2200.0 + dx, 7500.0))
        acc.plant_points.append((7800.0 + dx, 7500.0))
        acc.atk_spawn_points.append((5000.0 + dx, 1500.0))
        acc.def_spawn_points.append((5000.0 + dx, 8800.0))
        acc.walk_points.extend([(2200.0 + dx, 7500.0), (7800.0 + dx, 7500.0)])
    return {"ascent": acc.build_schematic()}


def test_engine_generates_antistrat_self_scout_and_obeys_n_le_denom() -> None:
    schematics = _make_schematic()
    games = [
        ParsedGameSummary(
            series_id="s1",
            game_id="g1",
            event="VCT Americas - Stage 1 2025",
            stage="Regular Season",
            date="2025-04-01",
            map_name="ascent",
            team1_id="79",
            team1_name="Cloud9",
            team1_score=13,
            team2_id="96",
            team2_name="G2 Esports",
            team2_score=7,
            rounds_parsed=10,
            low_rate=False,
        )
    ]

    rounds: list[ParsedRound] = []
    for rnum in range(1, 11):
        # 8/10 defense rounds have Cypher Trapwire in Site A Core (80% >= 55% threshold)
        casts: list[AbilityCastRecord] = []
        if rnum <= 8:
            casts.append(
                AbilityCastRecord(
                    team_id="79",
                    player_id="p_cy",
                    player_name="mitch",
                    side="defender",
                    agent="Cypher",
                    ability_id="trapwire",
                    ability_name="Trapwire",
                    tier="placeable",
                    clock_bucket="pre_round",
                    elapsed_sec=-8.0,
                    x=2200.0,
                    y=7500.0,
                    vx=0.0,
                    vy=-1.0,
                    in_grid=True,
                    low_rate=False,
                    spatial_source="supplement",
                )
            )
        # 5/10 defense rounds have Operator on Jett in Site A Core at 0-20s, winning 5/5 vs 2/5 without OP
        has_op = rnum <= 5
        winner = "79" if (has_op or rnum in (6, 7)) else "96"
        wpos: list[WeaponPositionRecord] = []
        if has_op:
            wpos.append(
                WeaponPositionRecord(
                    team_id="79",
                    player_id="p_op",
                    player_name="OXY",
                    side="defender",
                    agent="Jett",
                    weapon="operator",
                    clock_bucket="0-20s",
                    x=2250.0,
                    y=7400.0,
                    source="live_contact",
                    kills_in_bucket=1,
                )
            )
        rounds.append(
            ParsedRound(
                series_id="s1",
                game_id="g1",
                event="VCT Americas - Stage 1 2025",
                stage="Regular Season",
                date="2025-04-01",
                map_name="ascent",
                round_number=rnum,
                team_ids={"defender": "79", "attacker": "96"},
                team_names={"79": "Cloud9", "96": "G2 Esports"},
                winner_team_id=winner,
                win_type="opponentEliminated",
                players=[
                    RoundPlayerSnapshot(
                        player_id="p_op",
                        player_name="OXY",
                        team_id="79",
                        side="defender",
                        agent="Jett",
                        loadout_value=5700 if has_op else 3900,
                        has_operator=has_op,
                        operator_kills=1 if has_op else 0,
                        first_kill_with_operator=has_op,
                    ),
                    RoundPlayerSnapshot(
                        player_id="p_cy",
                        player_name="mitch",
                        team_id="79",
                        side="defender",
                        agent="Cypher",
                        loadout_value=3900,
                    ),
                ],
                casts=casts,
                weapon_positions=wpos,
            )
        )

    global_index, outputs = aggregate_all_teams(
        rounds=rounds,
        games=games,
        schematics=schematics,  # type: ignore[arg-type]
        min_games_per_team=1,
    )
    assert global_index["corpus"]["valid_rounds"] == 10
    c9 = next(o for o in outputs if o.team_id == "79")
    assert c9.index_entry["is_cloud9"] is True

    ascent = c9.team_payload["maps"]["ascent"]
    assert ascent["defense_rounds"] == 10

    # Verify Operator win-rate delta: 5/5 (100%) vs 2/5 (40%) -> +60.0%p
    op = ascent["weapon_summary"]["operator"]
    assert op["total_rounds"] == 5
    assert op["win_rate_with_pct"] == 100.0
    assert op["win_rate_without_pct"] == 40.0
    assert op["win_rate_delta_pct"] == 60.0

    # Verify Cloud9 Self-Scouting cards generated with exact n/N invariants
    cards = ascent["anti_strats"]
    categories = {c["category"] for c in cards}
    assert "placeable_anchor" in categories
    assert "operator_timing" in categories
    for card in cards:
        assert card["is_self_scout"] is True
        m = card["metric"]
        assert 0 < m["numerator"] <= m["denominator"]
        assert len(card["provenance_game_ids"]) == m["matches"]
