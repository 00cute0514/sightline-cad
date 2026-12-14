"""Engines 1, 2, and 3: Utility Placement, Operator/Odin Profiler, and Anti-Strat Generator.

Aggregates parsed GRID rounds against data-derived MapSchematics into compact
per-team tactical bundles with exact round-level denominators (n/N rounds, k matches)
and match provenance. Zero fabricated statistics.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

from pipeline.grid_parser import ParsedGameSummary, ParsedRound
from pipeline.map_geometry import HEATMAP_RESOLUTION, MapSchematic
from pipeline.taxonomy import (
    CLOUD9_TEAM_IDS,
    OPERATOR_CLOCK_BUCKETS,
    TIER_ORDER,
    TRACKED_WEAPONS,
)

MIN_ROUNDS_FOR_ANTISTRAT: int = 6
HIGH_FREQ_PLACEABLE_THRESHOLD: float = 0.55
HIGH_FREQ_DEFAULT_THRESHOLD: float = 0.60
EARLY_OP_SECTOR_THRESHOLD: float = 0.40
MIN_OP_ROUNDS_FOR_RULE: int = 3
MIN_ODIN_ROUNDS_FOR_RULE: int = 3


@dataclass(slots=True)
class TeamBuildOutput:
    """Complete serialized payload for one team plus its index summary row."""

    team_id: str
    index_entry: dict[str, Any]
    team_payload: dict[str, Any]


def _round_rate(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round((numerator / denominator) * 100.0, 1)


def _bin_coord(val: float, resolution: int = HEATMAP_RESOLUTION) -> int:
    return min(resolution - 1, max(0, int(val * resolution)))


def _detect_possession_shifts(
    chronological_games: list[dict[str, Any]],
    weapon_round_rows: list[dict[str, Any]],
    weapon: str,
) -> list[dict[str, Any]]:
    """Detect chronological shifts in primary Operator/Odin holder across events/dates."""
    by_event_holder: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
    event_order: list[str] = []
    game_lookup = {g["game_idx"]: g for g in chronological_games}

    for row in weapon_round_rows:
        if row["weapon"] != weapon:
            continue
        g = game_lookup.get(row["game_idx"])
        if not g:
            continue
        ev_key = f"{g['event']} ({g['date'][:7]})"
        if ev_key not in by_event_holder:
            event_order.append(ev_key)
        by_event_holder[ev_key][(row["player"], row["agent"])] += 1

    timeline: list[dict[str, Any]] = []
    for ev_key in event_order:
        counts = by_event_holder[ev_key]
        total = sum(counts.values())
        if total < 2:
            continue
        (top_player, top_agent), top_cnt = counts.most_common(1)[0]
        timeline.append(
            {
                "window": ev_key,
                "primary_player": top_player,
                "primary_agent": top_agent,
                "rounds": top_cnt,
                "total_weapon_rounds": total,
                "share_pct": _round_rate(top_cnt, total),
            }
        )

    shifts: list[dict[str, Any]] = []
    for prev, curr in zip(timeline, timeline[1:]):
        if (
            prev["primary_player"] != curr["primary_player"]
            or prev["primary_agent"] != curr["primary_agent"]
        ):
            shifts.append(
                {
                    "weapon": weapon,
                    "from_window": prev["window"],
                    "from_player": prev["primary_player"],
                    "from_agent": prev["primary_agent"],
                    "from_rounds": f"{prev['rounds']}/{prev['total_weapon_rounds']}",
                    "to_window": curr["window"],
                    "to_player": curr["primary_player"],
                    "to_agent": curr["primary_agent"],
                    "to_rounds": f"{curr['rounds']}/{curr['total_weapon_rounds']}",
                }
            )
    return shifts


def _build_antistrats_for_map(
    team_name: str,
    is_self_scout: bool,
    map_name: str,
    matches: list[dict[str, Any]],
    side_round_totals: dict[str, int],
    utility_cells: list[dict[str, Any]],
    weapon_summary: dict[str, Any],
    weapon_samples: list[dict[str, Any]],
    sector_labels: dict[str, str],
) -> list[dict[str, Any]]:
    """Engine 3: Generate evidence-backed Anti-Strat or Cloud9 Self-Scout protocols."""
    cards: list[dict[str, Any]] = []
    game_id_by_idx = {m["game_idx"]: m["game_id"] for m in matches}

    # --- Rule A: High-frequency Sentinel Placeable Utility setups (>=55%) ---
    placeable_by_key: dict[tuple[str, str, str], dict[str, Any]] = {}
    for cell in utility_cells:
        if cell["tier"] != "placeable":
            continue
        key = (cell["side"], cell["sector_id"], cell["ability_id"])
        acc = placeable_by_key.get(key)
        if acc is None:
            acc = {
                "side": cell["side"],
                "sector_id": cell["sector_id"],
                "ability_id": cell["ability_id"],
                "ability_name": cell["ability_name"],
                "rids": set(),
                "gidxs": set(),
                "players": Counter(),
                "agents": Counter(),
                "buckets": Counter(),
            }
            placeable_by_key[key] = acc
        acc["rids"].update(cell["rids"])
        for rid in cell["rids"]:
            acc["gidxs"].add(rid // 100)
        acc["players"][cell["player"]] += len(cell["rids"])
        acc["agents"][cell["agent"]] += len(cell["rids"])
        acc["buckets"][cell["clock_bucket"]] += len(cell["rids"])

    # Also evaluate aggregate placeable density per (side, sector_id)
    placeable_sector_agg: dict[tuple[str, str], dict[str, Any]] = {}
    for acc in placeable_by_key.values():
        skey = (acc["side"], acc["sector_id"])
        sacc = placeable_sector_agg.get(skey)
        if sacc is None:
            sacc = {
                "side": acc["side"],
                "sector_id": acc["sector_id"],
                "rids": set(),
                "gidxs": set(),
                "abilities": Counter(),
                "players": Counter(),
                "agents": Counter(),
            }
            placeable_sector_agg[skey] = sacc
        sacc["rids"].update(acc["rids"])
        sacc["gidxs"].update(acc["gidxs"])
        sacc["abilities"][acc["ability_name"]] += len(acc["rids"])
        sacc["players"].update(acc["players"])
        sacc["agents"].update(acc["agents"])

    placeable_candidates: list[tuple[float, dict[str, Any]]] = []
    for sacc in placeable_sector_agg.values():
        side = sacc["side"]
        denom = side_round_totals.get(side, 0)
        num = len(sacc["rids"])
        if denom < MIN_ROUNDS_FOR_ANTISTRAT or num < 4:
            continue
        rate = num / denom
        if rate >= HIGH_FREQ_PLACEABLE_THRESHOLD:
            top_ab = sacc["abilities"].most_common(1)[0][0]
            top_pl = sacc["players"].most_common(1)[0][0]
            top_ag = sacc["agents"].most_common(1)[0][0]
            sec_label = sector_labels.get(sacc["sector_id"], sacc["sector_id"])
            k_matches = len(sacc["gidxs"])
            pct = _round_rate(num, denom)
            severity = "HIGH" if rate >= 0.70 else "MEDIUM"
            if is_self_scout:
                title = f"Exposed Placeable Pattern: {sec_label} ({side.title()})"
                finding = (
                    f"{team_name} casts Sentinel placeable utility (led by {top_pl} on {top_ag}, "
                    f"{top_ab}) from {sec_label} in {num}/{denom} {side} rounds ({pct}%) "
                    f"across {k_matches} matches — high opponent anti-strat risk."
                )
                protocol_title = "Cloud9 Mix-Up & Counter-Anti-Strat Protocol"
                steps = [
                    (
                        f"Vary {top_ag} {top_ab} anchor between {sec_label} and adjacent link "
                        "every 2–3 rounds to break opponent pre-round clear scripts."
                    ),
                    (
                        "Delay secondary Sentinel activation past 0:15 so early opponent "
                        "shock/salvo clears whiff on empty ground."
                    ),
                    (
                        f"Pair a decoy early presence at {sec_label} with an opposite-lane fast "
                        "reclear when opponents invest utility to break the default setup."
                    ),
                ]
            else:
                title = f"Predictable Sentinel Anchor: {sec_label} ({side.title()})"
                finding = (
                    f"{team_name} casts Sentinel placeable utility (led by {top_pl} on {top_ag}, "
                    f"{top_ab}) from {sec_label} in {num}/{denom} {side} rounds ({pct}%) "
                    f"across {k_matches} matches."
                )
                protocol_title = "Cloud9 Utility-Break & Execute Punish"
                steps = [
                    (
                        "Assign pre-planned clear utility (Shock Bolt / Paint Shells / "
                        f"Guided Salvo / ZERO-point) to {sec_label} before committing entry."
                    ),
                    (
                        f"Force {top_pl} ({top_ag}) to burn recharge cooldowns with early contact "
                        "fake at 0:10–0:20, then hit the weakened site window."
                    ),
                    (
                        f"Exploit the heavy {sec_label} Sentinel investment by running rapid "
                        f"mid-to-opposite-site splits when {top_ag} anchors solo."
                    ),
                ]
            card = {
                "id": f"as_placeable_{side}_{sacc['sector_id']}",
                "category": "placeable_anchor",
                "severity": severity,
                "is_self_scout": is_self_scout,
                "title": title,
                "finding": finding,
                "metric": {
                    "numerator": num,
                    "denominator": denom,
                    "rate_pct": pct,
                    "matches": k_matches,
                },
                "target_filters": {
                    "side": side,
                    "tier": "placeable",
                    "sector_id": sacc["sector_id"],
                    "clock_bucket": "all",
                },
                "protocol_title": protocol_title,
                "counter_steps": steps,
                "provenance_game_ids": [
                    game_id_by_idx[i] for i in sorted(sacc["gidxs"]) if i in game_id_by_idx
                ],
            }
            priority_bonus = (0.35 if side == "defense" else 0.0) + (
                0.20 if sacc["sector_id"] not in ("atk_staging", "def_anchor") else -0.15
            )
            placeable_candidates.append((rate + priority_bonus, card))

    placeable_candidates.sort(key=lambda pair: pair[0], reverse=True)
    cards.extend(c for _, c in placeable_candidates[:3])

    # --- Rule B: Operator Early Timing / High Economy Impact ---
    op_stats = weapon_summary.get("operator") or {}
    op_def_rounds = int(op_stats.get("defense_rounds", 0))
    op_total_rounds = int(op_stats.get("total_rounds", 0))
    if op_def_rounds >= MIN_OP_ROUNDS_FOR_RULE:
        early_by_sector: dict[str, dict[str, Any]] = {}
        for ws in weapon_samples:
            if (
                ws["weapon"] != "operator"
                or ws["side"] != "defense"
                or ws["clock_bucket"] != "0-20s"
            ):
                continue
            sec = ws["sector_id"]
            acc = early_by_sector.setdefault(
                sec, {"rids": set(), "gidxs": set(), "players": Counter(), "agents": Counter()}
            )
            acc["rids"].add(ws["rid"])
            acc["gidxs"].add(ws["rid"] // 100)
            acc["players"][ws["player"]] += 1
            acc["agents"][ws["agent"]] += 1

        ranked_early = sorted(
            early_by_sector.items(), key=lambda kv: len(kv[1]["rids"]), reverse=True
        )
        if ranked_early:
            sec_id, acc = ranked_early[0]
            num = len(acc["rids"])
            rate = num / op_def_rounds
            if num >= 3 and rate >= EARLY_OP_SECTOR_THRESHOLD:
                sec_label = sector_labels.get(sec_id, sec_id)
                top_pl = acc["players"].most_common(1)[0][0]
                top_ag = acc["agents"].most_common(1)[0][0]
                pct = _round_rate(num, op_def_rounds)
                delta_wr = op_stats.get("win_rate_delta_pct", 0.0)
                k_matches = len(acc["gidxs"])
                if is_self_scout:
                    title = f"Telegraphed 0-20s Operator Line: {sec_label}"
                    finding = (
                        f"{team_name}'s {top_pl} ({top_ag}) opens {sec_label} during 0-20s in "
                        f"{num}/{op_def_rounds} Operator defense rounds ({pct}%) across {k_matches} matches "
                        f"(team OP round-win delta: {delta_wr:+.1f}%p)."
                    )
                    protocol_title = "Cloud9 Sniper Rotation & Decoy Mix-Up"
                    steps = [
                        (
                            f"Shift {top_pl}'s first-contact OP angle off {sec_label} into "
                            "20-40s mid-round traps on alternating gun rounds."
                        ),
                        (
                            "Have a rifle teammate jiggle-bait the default early line while "
                            "the OP anchors the off-angle retake lane."
                        ),
                        (
                            "Track opponent jump-spot/drone habits and counter-flash their "
                            "recon clear rather than dry-holding the predictable lane."
                        ),
                    ]
                else:
                    title = f"Aggressive 0-20s Operator Angle: {sec_label}"
                    finding = (
                        f"{team_name}'s {top_pl} ({top_ag}) stages in {sec_label} during 0-20s in "
                        f"{num}/{op_def_rounds} Operator defense rounds ({pct}%) across {k_matches} matches "
                        f"(OP win-rate swing: {delta_wr:+.1f}%p)."
                    )
                    protocol_title = "Cloud9 Anti-OP Sightline & Economy Deny"
                    steps = [
                        (
                            f"Mandatory jump-spot or drone/prowler clear at {sec_label} inside "
                            f"0:00–0:15 whenever {team_name} clears 4,700+ credits."
                        ),
                        (
                            f"Drop early denial smoke/flash across {sec_label} before first "
                            f"contact to force {top_pl} off the 0-20s forward line."
                        ),
                        (
                            f"Prioritize post-plant exit hunts targeting {top_pl} to break "
                            f"the {op_total_rounds}-round Operator economy cycle."
                        ),
                    ]
                cards.append(
                    {
                        "id": f"as_op_early_{sec_id}",
                        "category": "operator_timing",
                        "severity": "HIGH" if rate >= 0.55 or delta_wr >= 10.0 else "MEDIUM",
                        "is_self_scout": is_self_scout,
                        "title": title,
                        "finding": finding,
                        "metric": {
                            "numerator": num,
                            "denominator": op_def_rounds,
                            "rate_pct": pct,
                            "matches": k_matches,
                            "delta_win_pct": delta_wr,
                        },
                        "target_filters": {
                            "side": "defense",
                            "weapon": "operator",
                            "clock_bucket": "0-20s",
                            "sector_id": sec_id,
                        },
                        "protocol_title": protocol_title,
                        "counter_steps": steps,
                        "provenance_game_ids": [
                            game_id_by_idx[i] for i in sorted(acc["gidxs"]) if i in game_id_by_idx
                        ],
                    }
                )

    # --- Rule C: Odin Wall-Bang / Choke Spam Profiler ---
    odin_stats = weapon_summary.get("odin") or {}
    odin_total = int(odin_stats.get("total_rounds", 0))
    if odin_total >= MIN_ODIN_ROUNDS_FOR_RULE:
        odin_by_sector: dict[str, dict[str, Any]] = {}
        for ws in weapon_samples:
            if ws["weapon"] != "odin":
                continue
            sec = ws["sector_id"]
            acc = odin_by_sector.setdefault(
                sec, {"rids": set(), "gidxs": set(), "players": Counter(), "agents": Counter()}
            )
            acc["rids"].add(ws["rid"])
            acc["gidxs"].add(ws["rid"] // 100)
            acc["players"][ws["player"]] += 1
            acc["agents"][ws["agent"]] += 1
        if odin_by_sector:
            sec_id, acc = max(odin_by_sector.items(), key=lambda kv: len(kv[1]["rids"]))
            sec_label = sector_labels.get(sec_id, sec_id)
            top_pl = acc["players"].most_common(1)[0][0]
            top_ag = acc["agents"].most_common(1)[0][0]
            total_map_rounds = side_round_totals.get("defense", 0) + side_round_totals.get(
                "attack", 0
            )
            pct = _round_rate(odin_total, max(total_map_rounds, 1))
            k_matches = len(acc["gidxs"])
            cards.append(
                {
                    "id": f"as_odin_{sec_id}",
                    "category": "odin_choke",
                    "severity": "MEDIUM",
                    "is_self_scout": is_self_scout,
                    "title": (
                        f"Odin Spam Signature: {top_pl} at {sec_label}"
                        if not is_self_scout
                        else f"Exposed Odin Choke Hold: {top_pl} at {sec_label}"
                    ),
                    "finding": (
                        f"{team_name} fields Odin in {odin_total}/{total_map_rounds} rounds ({pct}%) "
                        f"on {map_name.title()}, anchored by {top_pl} ({top_ag}) around {sec_label} "
                        f"across {k_matches} matches (Odin WR: {odin_stats.get('win_rate_with_pct', 0.0)}%)."
                    ),
                    "metric": {
                        "numerator": odin_total,
                        "denominator": total_map_rounds,
                        "rate_pct": pct,
                        "matches": k_matches,
                        "delta_win_pct": odin_stats.get("win_rate_delta_pct", 0.0),
                    },
                    "target_filters": {
                        "side": "defense",
                        "weapon": "odin",
                        "clock_bucket": "all",
                        "sector_id": sec_id,
                    },
                    "protocol_title": (
                        "Cloud9 Anti-Spam Displacement Protocol"
                        if not is_self_scout
                        else "Cloud9 Odin Position Variance Protocol"
                    ),
                    "counter_steps": [
                        (
                            f"Avoid dry single-lane walks through {sec_label}; lead with "
                            "concuss/molly displacement to break Odin crouch-spam accuracy."
                        ),
                        (
                            "Pair simultaneous mid split pressure with fast trade spacing so "
                            "the Odin user cannot reset spray between two angles."
                        ),
                        f"Track {top_pl}'s half-buy/bonus rounds where Odin substitutes for rifle economy.",
                    ],
                    "provenance_game_ids": [
                        game_id_by_idx[i] for i in sorted(acc["gidxs"]) if i in game_id_by_idx
                    ],
                }
            )

    # --- Rule D: Early 0-20s Recon / Smoke Default Tendency (>=60%) ---
    early_tier_sector: dict[tuple[str, str, str], dict[str, Any]] = {}
    for cell in utility_cells:
        if cell["tier"] not in ("recon", "smoke") or cell["clock_bucket"] != "0-20s":
            continue
        key = (cell["side"], cell["tier"], cell["sector_id"])
        acc = early_tier_sector.get(key)
        if acc is None:
            acc = {
                "side": cell["side"],
                "tier": cell["tier"],
                "sector_id": cell["sector_id"],
                "rids": set(),
                "gidxs": set(),
                "abilities": Counter(),
                "players": Counter(),
            }
            early_tier_sector[key] = acc
        acc["rids"].update(cell["rids"])
        for rid in cell["rids"]:
            acc["gidxs"].add(rid // 100)
        acc["abilities"][cell["ability_name"]] += len(cell["rids"])
        acc["players"][cell["player"]] += len(cell["rids"])

    best_default: tuple[float, dict[str, Any]] | None = None
    for acc in early_tier_sector.values():
        side = acc["side"]
        denom = side_round_totals.get(side, 0)
        num = len(acc["rids"])
        if denom < MIN_ROUNDS_FOR_ANTISTRAT or num < 4:
            continue
        rate = num / denom
        if rate >= HIGH_FREQ_DEFAULT_THRESHOLD:
            if best_default is None or rate > best_default[0]:
                best_default = (rate, acc)

    if best_default is not None:
        rate, acc = best_default
        side = acc["side"]
        denom = side_round_totals.get(side, 0)
        num = len(acc["rids"])
        pct = _round_rate(num, denom)
        sec_label = sector_labels.get(acc["sector_id"], acc["sector_id"])
        top_ab = acc["abilities"].most_common(1)[0][0]
        top_pl = acc["players"].most_common(1)[0][0]
        tier_word = "Early Recon" if acc["tier"] == "recon" else "Early Smoke"
        k_matches = len(acc["gidxs"])
        cards.append(
            {
                "id": f"as_default_{side}_{acc['tier']}_{acc['sector_id']}",
                "category": "early_utility_default",
                "severity": "MEDIUM",
                "is_self_scout": is_self_scout,
                "title": f"{tier_word} Default Tell: {sec_label} ({side.title()})",
                "finding": (
                    f"{team_name} opens 0-20s with {acc['tier']} utility ({top_ab} by {top_pl}) "
                    f"from {sec_label} in {num}/{denom} {side} rounds ({pct}%) across {k_matches} matches."
                ),
                "metric": {
                    "numerator": num,
                    "denominator": denom,
                    "rate_pct": pct,
                    "matches": k_matches,
                },
                "target_filters": {
                    "side": side,
                    "tier": acc["tier"],
                    "clock_bucket": "0-20s",
                    "sector_id": acc["sector_id"],
                },
                "protocol_title": (
                    "Cloud9 Timing-Window Punish"
                    if not is_self_scout
                    else "Cloud9 Default Timing Variance"
                ),
                "counter_steps": [
                    (
                        f"Pre-aim and immediately break/wait out {top_ab} at {sec_label} "
                        "during 0:03–0:15 without revealing full rotation."
                    ),
                    (
                        f"Exploit the 20-40s cooldown trough immediately after {top_pl} "
                        f"burns early {acc['tier']} charges."
                    ),
                    (
                        "Punish greedy solo reclears on the opposite extremity while "
                        "early utility commits focus to one lane."
                    ),
                ],
                "provenance_game_ids": [
                    game_id_by_idx[i] for i in sorted(acc["gidxs"]) if i in game_id_by_idx
                ],
            }
        )

    return cards


def aggregate_all_teams(
    rounds: list[ParsedRound],
    games: list[ParsedGameSummary],
    schematics: dict[str, MapSchematic],
    min_games_per_team: int = 12,
) -> tuple[dict[str, Any], list[TeamBuildOutput]]:
    """Run Engines 1–3 across all parsed rounds and return index + per-team payloads."""
    # Group games and rounds by team_id -> map_name
    games_by_team_map: dict[str, dict[str, list[ParsedGameSummary]]] = defaultdict(
        lambda: defaultdict(list)
    )
    team_names: dict[str, str] = {}
    team_events: dict[str, set[str]] = defaultdict(set)

    for g in games:
        team_names[g.team1_id] = g.team1_name
        team_names[g.team2_id] = g.team2_name
        team_events[g.team1_id].add(g.event)
        team_events[g.team2_id].add(g.event)
        games_by_team_map[g.team1_id][g.map_name].append(g)
        games_by_team_map[g.team2_id][g.map_name].append(g)

    rounds_by_team_map: dict[str, dict[str, list[ParsedRound]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for rnd in rounds:
        for tid in rnd.team_ids.values():
            rounds_by_team_map[tid][rnd.map_name].append(rnd)

    outputs: list[TeamBuildOutput] = []
    for team_id, map_games_dict in games_by_team_map.items():
        total_games = sum(len(v) for v in map_games_dict.values())
        is_c9 = team_id in CLOUD9_TEAM_IDS
        is_vct_tier1 = any(
            "VCT Americas" in e or "Masters" in e for e in team_events[team_id]
        )
        if not is_c9 and not is_vct_tier1 and total_games < min_games_per_team:
            continue

        tname = team_names.get(team_id, team_id)
        maps_payload: dict[str, Any] = {}
        team_total_rounds = 0
        team_total_casts = 0
        team_total_op_rounds = 0
        team_total_odin_rounds = 0
        team_antistrat_count = 0

        for map_name in sorted(map_games_dict.keys()):
            schematic = schematics.get(map_name)
            if schematic is None:
                continue
            sector_labels = {s.sector_id: s.label for s in schematic.sectors}
            raw_games = sorted(
                map_games_dict[map_name],
                key=lambda x: (x.date, x.series_id, x.game_id),
            )
            map_rounds = rounds_by_team_map[team_id].get(map_name, [])
            if not map_rounds:
                continue

            game_idx_by_gid: dict[str, int] = {g.game_id: idx for idx, g in enumerate(raw_games)}
            matches_list: list[dict[str, Any]] = []
            match_atk_cnt: Counter[int] = Counter()
            match_def_cnt: Counter[int] = Counter()
            match_roster: dict[int, dict[str, str]] = defaultdict(dict)

            # Denominator trackers for exact arbitrary (side, player, agent) filtering
            side_totals: dict[str, int] = {"attack": 0, "defense": 0}
            roster_side_rounds: dict[tuple[str, str, str], set[int]] = defaultdict(set)
            players_set: set[str] = set()
            agents_set: set[str] = set()

            # Engine 1: Compact utility cells
            cell_accum: dict[tuple[Any, ...], dict[str, Any]] = {}

            # Engine 2: Operator & Odin trackers
            weapon_round_rows: list[dict[str, Any]] = []
            weapon_samples: list[dict[str, Any]] = []
            weapon_team_rids: dict[tuple[str, str], set[int]] = defaultdict(set)
            weapon_won_rids: dict[str, set[int]] = defaultdict(set)
            weapon_all_rids: dict[str, set[int]] = defaultdict(set)
            weapon_kills_total: Counter[str] = Counter()
            weapon_first_kills: Counter[str] = Counter()
            weapon_holder_counts: dict[str, Counter[tuple[str, str]]] = {
                "operator": Counter(),
                "odin": Counter(),
            }
            all_round_won: dict[int, bool] = {}

            low_rate_casts_map = 0
            total_casts_map = 0

            for rnd in map_rounds:
                gidx = game_idx_by_gid.get(rnd.game_id)
                if gidx is None:
                    continue
                rid = gidx * 100 + rnd.round_number
                # Determine team's side in this round
                if rnd.team_ids.get("attacker") == team_id:
                    team_side = "attack"
                    raw_side = "attacker"
                elif rnd.team_ids.get("defender") == team_id:
                    team_side = "defense"
                    raw_side = "defender"
                else:
                    continue

                team_won = rnd.winner_team_id == team_id
                all_round_won[rid] = team_won
                side_totals[team_side] += 1
                if team_side == "attack":
                    match_atk_cnt[gidx] += 1
                else:
                    match_def_cnt[gidx] += 1

                for snap in rnd.players:
                    if snap.team_id != team_id:
                        continue
                    players_set.add(snap.player_name)
                    agents_set.add(snap.agent)
                    match_roster[gidx][snap.player_name] = snap.agent
                    roster_side_rounds[(team_side, snap.player_name, snap.agent)].add(rid)

                    if snap.has_operator:
                        weapon_team_rids[("operator", team_side)].add(rid)
                        weapon_all_rids["operator"].add(rid)
                        if team_won:
                            weapon_won_rids["operator"].add(rid)
                        weapon_kills_total["operator"] += snap.operator_kills
                        if snap.first_kill_with_operator:
                            weapon_first_kills["operator"] += 1
                        weapon_holder_counts["operator"][(snap.player_name, snap.agent)] += 1
                        weapon_round_rows.append(
                            {
                                "game_idx": gidx,
                                "rid": rid,
                                "weapon": "operator",
                                "side": team_side,
                                "player": snap.player_name,
                                "agent": snap.agent,
                            }
                        )
                    if snap.has_odin:
                        weapon_team_rids[("odin", team_side)].add(rid)
                        weapon_all_rids["odin"].add(rid)
                        if team_won:
                            weapon_won_rids["odin"].add(rid)
                        weapon_kills_total["odin"] += snap.odin_kills
                        if snap.first_kill_with_odin:
                            weapon_first_kills["odin"] += 1
                        weapon_holder_counts["odin"][(snap.player_name, snap.agent)] += 1
                        weapon_round_rows.append(
                            {
                                "game_idx": gidx,
                                "rid": rid,
                                "weapon": "odin",
                                "side": team_side,
                                "player": snap.player_name,
                                "agent": snap.agent,
                            }
                        )

                # Spatialize Engine 1 ability casts
                for cast in rnd.casts:
                    if cast.team_id != team_id:
                        continue
                    cside = "attack" if cast.side == "attacker" else "defense"
                    nx, ny = schematic.bounds.normalize(cast.x, cast.y)
                    sec = schematic.classify_sector(nx, ny)
                    bx = _bin_coord(nx, HEATMAP_RESOLUTION)
                    by = _bin_coord(ny, HEATMAP_RESOLUTION)

                    key = (
                        cside,
                        cast.tier,
                        cast.ability_id,
                        cast.ability_name,
                        cast.agent,
                        cast.player_name,
                        cast.clock_bucket,
                        sec.sector_id,
                        bx,
                        by,
                    )
                    acc = cell_accum.get(key)
                    if acc is None:
                        acc = {
                            "sum_nx": 0.0,
                            "sum_ny": 0.0,
                            "sum_vx": 0.0,
                            "sum_vy": 0.0,
                            "sum_elapsed": 0.0,
                            "casts": 0,
                            "in_grid": 0,
                            "low_rate": 0,
                            "rids": set(),
                        }
                        cell_accum[key] = acc
                    acc["sum_nx"] += nx
                    acc["sum_ny"] += ny
                    # Invert vy to match canvas y-down orientation
                    acc["sum_vx"] += cast.vx
                    acc["sum_vy"] += -cast.vy
                    acc["sum_elapsed"] += cast.elapsed_sec
                    acc["casts"] += 1
                    if cast.in_grid:
                        acc["in_grid"] += 1
                    if cast.low_rate:
                        acc["low_rate"] += 1
                        low_rate_casts_map += 1
                    acc["rids"].add(rid)
                    total_casts_map += 1

                # Spatialize Engine 2 Operator/Odin position samples
                for wp in rnd.weapon_positions:
                    if wp.team_id != team_id or wp.side != raw_side:
                        continue
                    nx, ny = schematic.bounds.normalize(wp.x, wp.y)
                    sec = schematic.classify_sector(nx, ny)
                    weapon_samples.append(
                        {
                            "weapon": wp.weapon,
                            "side": team_side,
                            "player": wp.player_name,
                            "agent": wp.agent,
                            "clock_bucket": wp.clock_bucket,
                            "sector_id": sec.sector_id,
                            "nx": round(nx, 4),
                            "ny": round(ny, 4),
                            "kills": wp.kills_in_bucket,
                            "source": wp.source,
                            "rid": rid,
                            "won": team_won,
                        }
                    )

            for idx, g in enumerate(raw_games):
                is_t1 = g.team1_id == team_id
                opp = g.team2_name if is_t1 else g.team1_name
                s_for = g.team1_score if is_t1 else g.team2_score
                s_agt = g.team2_score if is_t1 else g.team1_score
                matches_list.append(
                    {
                        "game_idx": idx,
                        "series_id": g.series_id,
                        "game_id": g.game_id,
                        "event": g.event,
                        "stage": g.stage,
                        "date": g.date,
                        "opponent": opp,
                        "score_for": s_for,
                        "score_against": s_agt,
                        "won": s_for > s_agt,
                        "attack_rounds": match_atk_cnt[idx],
                        "defense_rounds": match_def_cnt[idx],
                        "low_rate": g.low_rate,
                        "roster": [
                            {"player": pl, "agent": ag}
                            for pl, ag in sorted(match_roster[idx].items())
                        ],
                    }
                )

            # Serialize Engine 1 cells
            utility_cells: list[dict[str, Any]] = []
            for key, acc in cell_accum.items():
                (
                    cside,
                    tier,
                    ab_id,
                    ab_name,
                    agent,
                    player,
                    bucket,
                    sector_id,
                    _bx,
                    _by,
                ) = key
                cnt = acc["casts"]
                mvx = acc["sum_vx"] / cnt
                mvy = acc["sum_vy"] / cnt
                vmag = math.hypot(mvx, mvy)
                if vmag > 1e-4:
                    mvx /= vmag
                    mvy /= vmag
                else:
                    mvx, mvy = 0.0, 0.0
                utility_cells.append(
                    {
                        "side": cside,
                        "tier": tier,
                        "ability_id": ab_id,
                        "ability_name": ab_name,
                        "agent": agent,
                        "player": player,
                        "clock_bucket": bucket,
                        "sector_id": sector_id,
                        "nx": round(acc["sum_nx"] / cnt, 3),
                        "ny": round(acc["sum_ny"] / cnt, 3),
                        "vx": round(mvx, 2),
                        "vy": round(mvy, 2),
                        "casts": cnt,
                        "in_grid": acc["in_grid"],
                        "low_rate": acc["low_rate"],
                        "mean_elapsed": round(acc["sum_elapsed"] / cnt, 1),
                        "rids": sorted(acc["rids"]),
                    }
                )

            # Serialize Engine 2 weapon summary
            total_map_rounds = side_totals["attack"] + side_totals["defense"]
            weapon_summary: dict[str, Any] = {}
            for w in TRACKED_WEAPONS:
                w_all = weapon_all_rids[w]
                w_won = weapon_won_rids[w]
                no_w = set(all_round_won.keys()) - w_all
                no_w_won = sum(1 for r in no_w if all_round_won[r])
                wr_with = _round_rate(len(w_won), len(w_all))
                wr_without = _round_rate(no_w_won, len(no_w))
                delta = round(wr_with - wr_without, 1) if (w_all and no_w) else 0.0
                atk_n = len(weapon_team_rids[(w, "attack")])
                def_n = len(weapon_team_rids[(w, "defense")])

                # Time-bucketed breakdown on defense
                bucket_counts: dict[str, int] = {}
                for b in OPERATOR_CLOCK_BUCKETS:
                    b_rids = {
                        ws["rid"]
                        for ws in weapon_samples
                        if ws["weapon"] == w and ws["side"] == "defense" and ws["clock_bucket"] == b
                    }
                    bucket_counts[b] = len(b_rids)

                holders = [
                    {
                        "player": pl,
                        "agent": ag,
                        "rounds": cnt,
                        "share_pct": _round_rate(cnt, max(len(w_all), 1)),
                    }
                    for (pl, ag), cnt in weapon_holder_counts[w].most_common(8)
                ]
                shifts = _detect_possession_shifts(matches_list, weapon_round_rows, w)

                weapon_summary[w] = {
                    "total_rounds": len(w_all),
                    "total_map_rounds": total_map_rounds,
                    "buy_rate_pct": _round_rate(len(w_all), total_map_rounds),
                    "attack_rounds": atk_n,
                    "attack_rate_pct": _round_rate(atk_n, side_totals["attack"]),
                    "defense_rounds": def_n,
                    "defense_rate_pct": _round_rate(def_n, side_totals["defense"]),
                    "wins_with": len(w_won),
                    "win_rate_with_pct": wr_with,
                    "wins_without": no_w_won,
                    "rounds_without": len(no_w),
                    "win_rate_without_pct": wr_without,
                    "win_rate_delta_pct": delta,
                    "kills": weapon_kills_total[w],
                    "first_kills": weapon_first_kills[w],
                    "defense_clock_rounds": bucket_counts,
                    "holders": holders,
                    "possession_shifts": shifts,
                }

            # Engine 3: Anti-Strat & Self-Scout generator
            anti_strats = _build_antistrats_for_map(
                team_name=tname,
                is_self_scout=is_c9,
                map_name=map_name,
                matches=matches_list,
                side_round_totals=side_totals,
                utility_cells=utility_cells,
                weapon_summary=weapon_summary,
                weapon_samples=weapon_samples,
                sector_labels=sector_labels,
            )

            roster_denominators = [
                {
                    "side": side,
                    "player": pl,
                    "agent": ag,
                    "rids": sorted(rids),
                }
                for (side, pl, ag), rids in sorted(roster_side_rounds.items())
            ]

            # Serialize Engine 1 cells in compact tuple format for fast static loading
            # Tuple schema: [side, tier, ability_id, ability_name, agent, player,
            #                clock_bucket, sector_id, nx, ny, vx, vy, casts, low_rate, rids]
            compact_cells: list[list[Any]] = [
                [
                    c["side"],
                    c["tier"],
                    c["ability_id"],
                    c["ability_name"],
                    c["agent"],
                    c["player"],
                    c["clock_bucket"],
                    c["sector_id"],
                    c["nx"],
                    c["ny"],
                    c["vx"],
                    c["vy"],
                    c["casts"],
                    c["low_rate"],
                    c["rids"],
                ]
                for c in utility_cells
            ]

            maps_payload[map_name] = {
                "map_name": map_name,
                "display_name": schematic.display_name,
                "matches_count": len(matches_list),
                "total_rounds": total_map_rounds,
                "attack_rounds": side_totals["attack"],
                "defense_rounds": side_totals["defense"],
                "total_casts": total_casts_map,
                "low_rate_cast_share_pct": _round_rate(low_rate_casts_map, total_casts_map),
                "spatial_basis": "caster_origin_interpolated",
                "players": sorted(players_set),
                "agents": sorted(agents_set),
                "matches": matches_list,
                "roster_denominators": roster_denominators,
                "utility_cells_packed": compact_cells,
                "weapon_summary": weapon_summary,
                "weapon_samples": weapon_samples,
                "anti_strats": anti_strats,
            }

            team_total_rounds += total_map_rounds
            team_total_casts += total_casts_map
            team_total_op_rounds += weapon_summary["operator"]["total_rounds"]
            team_total_odin_rounds += weapon_summary["odin"]["total_rounds"]
            team_antistrat_count += len(anti_strats)

        if not maps_payload:
            continue

        # Sort maps by matches_count desc for coach convenience
        sorted_map_names = sorted(
            maps_payload.keys(),
            key=lambda m: (maps_payload[m]["matches_count"], maps_payload[m]["total_rounds"]),
            reverse=True,
        )

        circuit = (
            "VCT Americas / Masters"
            if any("VCT Americas" in e or "Masters" in e for e in team_events[team_id])
            else "VCT Game Changers"
        )

        index_entry = {
            "team_id": team_id,
            "name": tname,
            "is_cloud9": is_c9,
            "circuit": circuit,
            "games_count": sum(maps_payload[m]["matches_count"] for m in sorted_map_names),
            "rounds_count": team_total_rounds,
            "casts_count": team_total_casts,
            "operator_rounds": team_total_op_rounds,
            "operator_rate_pct": _round_rate(team_total_op_rounds, team_total_rounds),
            "odin_rounds": team_total_odin_rounds,
            "anti_strat_count": team_antistrat_count,
            "maps": sorted_map_names,
            "events": sorted(team_events[team_id]),
        }

        team_payload = {
            "team_id": team_id,
            "name": tname,
            "is_cloud9": is_c9,
            "circuit": circuit,
            "tier_order": list(TIER_ORDER),
            "maps_order": sorted_map_names,
            "maps": maps_payload,
        }

        outputs.append(
            TeamBuildOutput(
                team_id=team_id,
                index_entry=index_entry,
                team_payload=team_payload,
            )
        )

    # Sort index: Cloud9 teams first, then VCT Americas / Masters, then by games_count desc
    outputs.sort(
        key=lambda o: (
            0 if o.index_entry["is_cloud9"] else 1,
            0 if "VCT Americas" in o.index_entry["circuit"] else 1,
            -o.index_entry["games_count"],
            o.index_entry["name"].lower(),
        )
    )

    global_index = {
        "schema_version": "1.0.0",
        "spatial_semantics": (
            "All utility heatmaps represent caster origin positions and unit aim vectors "
            "interpolated from official GRID val-ability-supplements at the cast timestamp. "
            "Projectile landing locations are not present in GRID telemetry and are never fabricated."
        ),
        "corpus": {
            "valid_games": len(games),
            "valid_rounds": len(rounds),
            "teams_indexed": len(outputs),
            "maps_indexed": len(schematics),
            "cloud9_team_ids": sorted(CLOUD9_TEAM_IDS),
        },
        "teams": [o.index_entry for o in outputs],
    }
    return global_index, outputs
