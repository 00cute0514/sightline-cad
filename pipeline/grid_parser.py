"""Streaming parser for official GRID VALORANT event feeds and ability supplements.

Handles GRID data caveats cleanly:
- Streams `.jsonl.zst` files line by line without decompressing to disk.
- Separates multi-session feeds (`grid-started-feed`) and filters against
  official `meta/games.csv` `session_valid` and `finished` flags.
- Drops games rolled back via `series-!started-game`.
- Computes elapsed round clock from `round-ended-freezetime` UTC timestamps so
  2025 (clock reset quirk) and 2026 feeds share identical bucketing.
- Applies `val-ability-supplements` quality rules (`gap_exceeded` frame fallback,
  1 Hz low-rate series detection, and honest caster-origin + aim-ray extraction).
"""

from __future__ import annotations

import bisect
import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import zstandard as zstd

from pipeline.map_geometry import MapGeometryAccumulator
from pipeline.taxonomy import (
    classify_ability,
    classify_clock_bucket,
    format_agent_name,
    normalize_weapon_name,
)

LOW_RATE_INTERVAL_MS: float = 750.0


@dataclass(slots=True)
class SeriesMeta:
    """Index row from `val/series.csv`."""

    series_id: str
    event: str
    stage: str
    scheduled_start: str
    teams_label: str
    feed_relpath: str
    supplement_relpath: str


@dataclass(slots=True)
class AbilityCastRecord:
    """Single spatialized ability cast (caster origin + 2D aim vector)."""

    team_id: str
    player_id: str
    player_name: str
    side: str  # "attacker" | "defender"
    agent: str
    ability_id: str
    ability_name: str
    tier: str
    clock_bucket: str
    elapsed_sec: float
    x: float
    y: float
    vx: float
    vy: float
    in_grid: bool
    low_rate: bool
    spatial_source: str  # "supplement" | "grid_fallback"


@dataclass(slots=True)
class WeaponPositionRecord:
    """Representative per-round, per-clock-bucket position for an Operator/Odin holder."""

    team_id: str
    player_id: str
    player_name: str
    side: str
    agent: str
    weapon: str  # "operator" | "odin"
    clock_bucket: str  # "0-20s" | "20-40s" | "40s+"
    x: float
    y: float
    source: str  # "live_contact" | "freezetime_setup" | "ability" | "round_end"
    kills_in_bucket: int = 0


@dataclass(slots=True)
class RoundPlayerSnapshot:
    """Per-round player economy, agent, and Operator/Odin possession state."""

    player_id: str
    player_name: str
    team_id: str
    side: str
    agent: str
    loadout_value: int
    has_operator: bool = False
    has_odin: bool = False
    operator_kills: int = 0
    odin_kills: int = 0
    first_kill_with_operator: bool = False
    first_kill_with_odin: bool = False


@dataclass(slots=True)
class ParsedRound:
    """Complete tactical snapshot for one valid VALORANT round."""

    series_id: str
    game_id: str
    event: str
    stage: str
    date: str
    map_name: str
    round_number: int
    team_ids: dict[str, str]  # side -> team_id
    team_names: dict[str, str]  # team_id -> name
    winner_team_id: str | None
    win_type: str | None
    players: list[RoundPlayerSnapshot]
    casts: list[AbilityCastRecord]
    weapon_positions: list[WeaponPositionRecord]


@dataclass(slots=True)
class ParsedGameSummary:
    """Match-level provenance record for clickable drilldown."""

    series_id: str
    game_id: str
    event: str
    stage: str
    date: str
    map_name: str
    team1_id: str
    team1_name: str
    team1_score: int
    team2_id: str
    team2_name: str
    team2_score: int
    rounds_parsed: int
    low_rate: bool


@dataclass(slots=True)
class ParsedSeriesResult:
    """Worker output returned to the main aggregation process."""

    series_id: str
    rounds: list[ParsedRound] = field(default_factory=list)
    games: list[ParsedGameSummary] = field(default_factory=list)
    map_accumulators: dict[str, MapGeometryAccumulator] = field(default_factory=dict)
    skipped_invalid_games: int = 0
    rolled_back_games: int = 0


def parse_iso_ts(raw: str) -> float:
    """Parse UTC ISO-8601 timestamp into POSIX epoch seconds."""
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()


def stream_jsonl_zst(path: Path) -> Iterator[dict[str, Any]]:
    """Yield decoded JSON objects from a `.jsonl.zst` file via streaming."""
    with zstd.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                yield json.loads(stripped)


def load_series_index(data_dir: Path) -> list[SeriesMeta]:
    """Load `val/series.csv` rows."""
    out: list[SeriesMeta] = []
    with open(data_dir / "val" / "series.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out.append(
                SeriesMeta(
                    series_id=row["series_id"],
                    event=row["event"],
                    stage=row["stage"],
                    scheduled_start=row["scheduled_start"],
                    teams_label=row["teams"],
                    feed_relpath=row["file"],
                    supplement_relpath=row.get("ability_supplement", ""),
                )
            )
    return out


def load_valid_game_keys(data_dir: Path) -> tuple[set[tuple[str, int, str]], dict[str, str]]:
    """Read `meta/games.csv` and `meta/teams.csv` for canonical names & validity.

    Returns:
        valid_keys: Set of `(series_id, session, game_id)` where `session_valid`
            and `finished` are both True.
        canonical_teams: Mapping of `team_id -> latest team name`.
    """
    valid_keys: set[tuple[str, int, str]] = set()
    with open(data_dir / "meta" / "games.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("title") != "val":
                continue
            if (
                row.get("session_valid", "").lower() == "true"
                and row.get("finished", "").lower() == "true"
            ):
                valid_keys.add(
                    (
                        row["series_id"],
                        int(row.get("session") or 1),
                        row["game_id"],
                    )
                )

    canonical_teams: dict[str, str] = {}
    with open(data_dir / "meta" / "teams.csv", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("title") == "val":
                canonical_teams[row["team_id"]] = row["name"]

    return valid_keys, canonical_teams


def _extract_supplement_pose(rec: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """Extract (x, y, vx, vy) obeying val-ability-supplements quality rules."""
    quality = rec.get("quality", "")
    if quality == "missing_both":
        return None

    frame: dict[str, Any] | None = None
    if quality == "gap_exceeded":
        candidates: list[dict[str, Any]] = []
        for key in ("frame_before", "frame_after"):
            cand = rec.get(key)
            if isinstance(cand, dict) and isinstance(cand.get("position"), dict):
                candidates.append(cand)
        if candidates:
            best = min(candidates, key=lambda c: abs(float(c.get("offset_ms", 1e9))))
            if abs(float(best.get("offset_ms", 1e9))) <= 1250.0:
                frame = best
    else:
        interp = rec.get("interpolated")
        if isinstance(interp, dict) and isinstance(interp.get("position"), dict):
            frame = interp

    if not frame:
        return None

    pos = frame.get("position") or {}
    view = frame.get("view") or {}
    if "x" not in pos or "y" not in pos:
        return None
    vx = float(view.get("x", 0.0))
    vy = float(view.get("y", 0.0))
    return float(pos["x"]), float(pos["y"]), vx, vy


def _load_supplement(
    sup_path: Path,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], bool]:
    """Load ability supplement indexed by `grid_event_id` and non-grid per `game_id`."""
    by_event_id: dict[str, dict[str, Any]] = {}
    non_grid_by_game: dict[str, list[dict[str, Any]]] = {}
    interval_samples: list[float] = []

    if not sup_path.exists():
        return by_event_id, non_grid_by_game, False

    for rec in stream_jsonl_zst(sup_path):
        fb = rec.get("frame_before")
        fa = rec.get("frame_after")
        if (
            len(interval_samples) < 200
            and isinstance(fb, dict)
            and isinstance(fa, dict)
            and "offset_ms" in fb
            and "offset_ms" in fa
        ):
            span = float(fa["offset_ms"]) - float(fb["offset_ms"])
            if 50.0 <= span <= 2500.0:
                interval_samples.append(span)

        if rec.get("in_grid") and rec.get("grid_event_id"):
            by_event_id[str(rec["grid_event_id"])] = rec
        else:
            gid = str(rec.get("game_id") or "")
            if gid:
                non_grid_by_game.setdefault(gid, []).append(rec)

    is_low_rate = False
    if interval_samples:
        interval_samples.sort()
        median_ms = interval_samples[len(interval_samples) // 2]
        is_low_rate = median_ms >= LOW_RATE_INTERVAL_MS

    return by_event_id, non_grid_by_game, is_low_rate


@dataclass(slots=True)
class _RoundWorking:
    round_number: int
    start_ts: float
    freezetime_end_ts: float | None = None
    end_ts: float | None = None
    had_first_kill: bool = False
    team_ids: dict[str, str] = field(default_factory=dict)
    team_names: dict[str, str] = field(default_factory=dict)
    winner_team_id: str | None = None
    win_type: str | None = None
    players: dict[str, RoundPlayerSnapshot] = field(default_factory=dict)
    casts: list[AbilityCastRecord] = field(default_factory=list)
    # Keyed by (player_id, weapon, clock_bucket) for strict 1-per-round-bucket dedupe
    weapon_pos: dict[tuple[str, str, str], WeaponPositionRecord] = field(default_factory=dict)
    pending_pre_casts: list[tuple[float, AbilityCastRecord]] = field(default_factory=list)


@dataclass(slots=True)
class _GameWorking:
    game_id: str
    session: int
    map_name: str
    team_scores: dict[str, int] = field(default_factory=dict)
    team_names: dict[str, str] = field(default_factory=dict)
    rounds: list[_RoundWorking] = field(default_factory=list)
    player_team: dict[str, str] = field(default_factory=dict)
    player_name: dict[str, str] = field(default_factory=dict)
    player_agent: dict[str, str] = field(default_factory=dict)
    player_side: dict[str, str] = field(default_factory=dict)


def _priority_of_source(source: str) -> int:
    if source == "live_contact":
        return 3
    if source == "ability":
        return 2
    if source == "freezetime_setup":
        return 1
    return 0


def _record_weapon_pos(
    rnd: _RoundWorking,
    snap: RoundPlayerSnapshot,
    weapon: str,
    bucket: str,
    x: float,
    y: float,
    source: str,
    kill_inc: int = 0,
) -> None:
    if bucket not in ("0-20s", "20-40s", "40s+"):
        return
    key = (snap.player_id, weapon, bucket)
    existing = rnd.weapon_pos.get(key)
    if existing is None:
        rnd.weapon_pos[key] = WeaponPositionRecord(
            team_id=snap.team_id,
            player_id=snap.player_id,
            player_name=snap.player_name,
            side=snap.side,
            agent=snap.agent,
            weapon=weapon,
            clock_bucket=bucket,
            x=x,
            y=y,
            source=source,
            kills_in_bucket=kill_inc,
        )
    else:
        existing.kills_in_bucket += kill_inc
        if _priority_of_source(source) > _priority_of_source(existing.source):
            existing.x = x
            existing.y = y
            existing.source = source


def _extract_inventory_weapons(player_dict: dict[str, Any]) -> tuple[bool, bool]:
    inv = player_dict.get("inventory")
    items = inv.get("items") if isinstance(inv, dict) else []
    has_op = False
    has_odin = False
    for item in items or []:
        w = normalize_weapon_name(item.get("name") or item.get("id"))
        if w == "operator":
            has_op = True
        elif w == "odin":
            has_odin = True
    return has_op, has_odin


def parse_series(
    meta: SeriesMeta,
    data_dir: Path,
    valid_game_keys: set[tuple[str, int, str]] | None,
    canonical_teams: dict[str, str],
) -> ParsedSeriesResult:
    """Stream and parse one VALORANT GRID series + its ability supplement."""
    result = ParsedSeriesResult(series_id=meta.series_id)
    feed_path = data_dir / meta.feed_relpath
    if not feed_path.exists():
        return result

    sup_path = data_dir / meta.supplement_relpath if meta.supplement_relpath else Path()
    sup_by_event, non_grid_by_game, is_low_rate = (
        _load_supplement(sup_path) if meta.supplement_relpath else ({}, {}, False)
    )

    session_num = 0
    games: dict[tuple[int, str], _GameWorking] = {}
    rolled_back: set[tuple[int, str]] = set()
    current_game_key: tuple[int, str] | None = None
    walk_stride = 0
    date_str = meta.scheduled_start[:10] if meta.scheduled_start else ""

    def ensure_map_acc(map_key: str) -> MapGeometryAccumulator:
        acc = result.map_accumulators.get(map_key)
        if acc is None:
            acc = MapGeometryAccumulator(map_name=map_key)
            result.map_accumulators[map_key] = acc
        return acc

    def get_game_from_state(series_state: dict[str, Any]) -> dict[str, Any] | None:
        glist = series_state.get("games") or []
        if not glist:
            return None
        # Prefer the active (unfinished or last) game in the array
        for g in reversed(glist):
            if not g.get("finished"):
                return g
        return glist[-1]

    for env in stream_jsonl_zst(feed_path):
        ts = parse_iso_ts(env["occurredAt"])
        for ev in env.get("events") or []:
            etype = ev.get("type", "")
            ss = ev.get("seriesState") or {}

            if etype == "grid-started-feed":
                session_num += 1
                current_game_key = None
                continue

            if etype == "series-!started-game":
                tgt_id = str((ev.get("target") or {}).get("id") or "")
                if tgt_id:
                    rolled_back.add((session_num, tgt_id))
                    result.rolled_back_games += 1
                    if current_game_key == (session_num, tgt_id):
                        current_game_key = None
                continue

            # Track active game metadata from full states or structural events
            if ev.get("includesFullState") or etype in (
                "series-started-game",
                "game-started-round",
                "round-ended-freezetime",
                "game-ended-round",
                "series-ended-game",
            ):
                gdict = get_game_from_state(ss)
                if gdict and gdict.get("id"):
                    gid = str(gdict["id"])
                    gkey = (session_num, gid)
                    mp = gdict.get("map") or {}
                    mname = str(mp.get("name") or "").strip().lower()
                    if gkey not in games and mname:
                        games[gkey] = _GameWorking(
                            game_id=gid,
                            session=session_num,
                            map_name=mname,
                        )
                    if gkey in games:
                        current_game_key = gkey
                        gw = games[gkey]
                        if mname:
                            gw.map_name = mname
                        if gw.map_name:
                            ensure_map_acc(gw.map_name).update_bounds(mp.get("bounds"))
                        for tm in gdict.get("teams") or []:
                            tid = str(tm.get("id") or "")
                            if not tid:
                                continue
                            tname = canonical_teams.get(tid) or str(tm.get("name") or tid)
                            gw.team_names[tid] = tname
                            if tm.get("score") is not None:
                                gw.team_scores[tid] = int(tm["score"])
                            tside = str(tm.get("side") or "").lower()
                            for pl in tm.get("players") or []:
                                pid = str(pl.get("id") or "")
                                if not pid:
                                    continue
                                gw.player_team[pid] = tid
                                if pl.get("name"):
                                    gw.player_name[pid] = str(pl["name"])
                                ch = (pl.get("character") or {}).get("name")
                                if ch:
                                    gw.player_agent[pid] = format_agent_name(str(ch))
                                if tside in ("attacker", "defender"):
                                    gw.player_side[pid] = tside

            if current_game_key is None or current_game_key in rolled_back:
                continue
            gw = games.get(current_game_key)
            if gw is None or not gw.map_name:
                continue
            macc = ensure_map_acc(gw.map_name)

            if etype == "game-started-round":
                rnum = len(gw.rounds) + 1
                gw.rounds.append(_RoundWorking(round_number=rnum, start_ts=ts))
                continue

            if not gw.rounds:
                continue
            rnd = gw.rounds[-1]

            if etype == "round-ended-freezetime":
                rnd.freezetime_end_ts = ts
                # Finalize elapsed_sec for pre-round casts recorded before barrier drop
                for cast_ts, cast_rec in rnd.pending_pre_casts:
                    cast_rec.elapsed_sec = round(cast_ts - ts, 2)
                    cast_rec.clock_bucket = classify_clock_bucket(cast_rec.elapsed_sec)
                    rnd.casts.append(cast_rec)
                rnd.pending_pre_casts.clear()

                gdict = get_game_from_state(ss)
                if gdict:
                    for tm in gdict.get("teams") or []:
                        tid = str(tm.get("id") or "")
                        tside = str(tm.get("side") or "").lower()
                        tname = canonical_teams.get(tid) or str(tm.get("name") or tid)
                        if tid:
                            rnd.team_names[tid] = tname
                            gw.team_names[tid] = tname
                            if tside in ("attacker", "defender"):
                                rnd.team_ids[tside] = tid
                        for pl in tm.get("players") or []:
                            pid = str(pl.get("id") or "")
                            if not pid:
                                continue
                            pname = str(pl.get("name") or gw.player_name.get(pid, pid))
                            agent = format_agent_name(
                                (pl.get("character") or {}).get("name")
                                or gw.player_agent.get(pid, "Unknown")
                            )
                            has_op, has_odin = _extract_inventory_weapons(pl)
                            snap = RoundPlayerSnapshot(
                                player_id=pid,
                                player_name=pname,
                                team_id=tid,
                                side=tside,
                                agent=agent,
                                loadout_value=int(pl.get("loadoutValue") or 0),
                                has_operator=has_op,
                                has_odin=has_odin,
                            )
                            rnd.players[pid] = snap
                            pos = pl.get("position")
                            if isinstance(pos, dict) and "x" in pos and "y" in pos:
                                px, py = float(pos["x"]), float(pos["y"])
                                if tside == "attacker":
                                    macc.atk_spawn_points.append((px, py))
                                elif tside == "defender":
                                    macc.def_spawn_points.append((px, py))
                                macc.walk_points.append((px, py))
                                if has_op:
                                    _record_weapon_pos(
                                        rnd, snap, "operator", "0-20s", px, py, "freezetime_setup"
                                    )
                                if has_odin:
                                    _record_weapon_pos(
                                        rnd, snap, "odin", "0-20s", px, py, "freezetime_setup"
                                    )
                continue

            if etype == "player-used-ability":
                actor = ev.get("actor") or {}
                pid = str(actor.get("id") or "")
                ab_id = str((ev.get("target") or {}).get("id") or "")
                if not pid or not ab_id:
                    continue
                ev_id = str(ev.get("id") or "")
                sup_rec = sup_by_event.get(ev_id)
                pose: tuple[float, float, float, float] | None = None
                spatial_src = "supplement"
                if sup_rec is not None:
                    pose = _extract_supplement_pose(sup_rec)
                if pose is None:
                    gpos = ((actor.get("state") or {}).get("game") or {}).get("position")
                    if isinstance(gpos, dict) and "x" in gpos and "y" in gpos:
                        pose = (float(gpos["x"]), float(gpos["y"]), 0.0, 0.0)
                        spatial_src = "grid_fallback"
                if pose is None:
                    continue

                px, py, vx, vy = pose
                walk_stride += 1
                if walk_stride % 3 == 0:
                    macc.walk_points.append((px, py))

                snap = rnd.players.get(pid)
                tid = snap.team_id if snap else gw.player_team.get(pid, "")
                side = snap.side if snap else gw.player_side.get(pid, "")
                pname = snap.player_name if snap else gw.player_name.get(pid, pid)
                agent = snap.agent if snap else gw.player_agent.get(pid, "Unknown")
                if not tid or side not in ("attacker", "defender"):
                    continue

                ab_meta = classify_ability(ab_id)
                if rnd.freezetime_end_ts is None:
                    cast_rec = AbilityCastRecord(
                        team_id=tid,
                        player_id=pid,
                        player_name=pname,
                        side=side,
                        agent=agent,
                        ability_id=ab_meta.ability_id,
                        ability_name=ab_meta.display_name,
                        tier=ab_meta.tier,
                        clock_bucket="pre_round",
                        elapsed_sec=-5.0,
                        x=px,
                        y=py,
                        vx=vx,
                        vy=vy,
                        in_grid=True,
                        low_rate=is_low_rate,
                        spatial_source=spatial_src,
                    )
                    rnd.pending_pre_casts.append((ts, cast_rec))
                else:
                    elapsed = round(ts - rnd.freezetime_end_ts, 2)
                    bucket = classify_clock_bucket(elapsed)
                    rnd.casts.append(
                        AbilityCastRecord(
                            team_id=tid,
                            player_id=pid,
                            player_name=pname,
                            side=side,
                            agent=agent,
                            ability_id=ab_meta.ability_id,
                            ability_name=ab_meta.display_name,
                            tier=ab_meta.tier,
                            clock_bucket=bucket,
                            elapsed_sec=elapsed,
                            x=px,
                            y=py,
                            vx=vx,
                            vy=vy,
                            in_grid=True,
                            low_rate=is_low_rate,
                            spatial_source=spatial_src,
                        )
                    )
                    if snap is not None and bucket in ("0-20s", "20-40s", "40s+"):
                        if snap.has_operator:
                            _record_weapon_pos(rnd, snap, "operator", bucket, px, py, "ability")
                        if snap.has_odin:
                            _record_weapon_pos(rnd, snap, "odin", bucket, px, py, "ability")
                continue

            if etype in ("player-killed-player", "player-damaged-player"):
                actor = ev.get("actor") or {}
                target = ev.get("target") or {}
                aid = str(actor.get("id") or "")
                tid_tgt = str(target.get("id") or "")
                apos = ((actor.get("state") or {}).get("game") or {}).get("position")
                tpos = ((target.get("state") or {}).get("game") or {}).get("position")

                if isinstance(apos, dict) and "x" in apos and "y" in apos:
                    walk_stride += 1
                    if etype == "player-killed-player" or walk_stride % 4 == 0:
                        macc.walk_points.append((float(apos["x"]), float(apos["y"])))
                if isinstance(tpos, dict) and "x" in tpos and "y" in tpos:
                    if etype == "player-killed-player":
                        macc.walk_points.append((float(tpos["x"]), float(tpos["y"])))

                if rnd.freezetime_end_ts is None:
                    continue
                bucket = classify_clock_bucket(ts - rnd.freezetime_end_ts)
                if bucket not in ("0-20s", "20-40s", "40s+"):
                    continue

                if etype == "player-killed-player":
                    delta_game = ((actor.get("stateDelta") or {}).get("game") or {})
                    delta_round = ((actor.get("stateDelta") or {}).get("round") or {})
                    wkills = delta_game.get("weaponKills") or {}
                    is_first = bool(delta_round.get("firstKill")) or (not rnd.had_first_kill)
                    rnd.had_first_kill = True
                    snap_a = rnd.players.get(aid)
                    if snap_a is not None:
                        for raw_w, cnt in wkills.items():
                            cw = normalize_weapon_name(raw_w)
                            if cw == "operator":
                                snap_a.has_operator = True
                                snap_a.operator_kills += int(cnt)
                                if is_first:
                                    snap_a.first_kill_with_operator = True
                            elif cw == "odin":
                                snap_a.has_odin = True
                                snap_a.odin_kills += int(cnt)
                                if is_first:
                                    snap_a.first_kill_with_odin = True
                        if isinstance(apos, dict) and "x" in apos and "y" in apos:
                            ax, ay = float(apos["x"]), float(apos["y"])
                            if snap_a.has_operator:
                                k_inc = int(wkills.get("operator", 0))
                                _record_weapon_pos(
                                    rnd, snap_a, "operator", bucket, ax, ay, "live_contact", k_inc
                                )
                            if snap_a.has_odin:
                                k_inc = int(wkills.get("odin", 0))
                                _record_weapon_pos(
                                    rnd, snap_a, "odin", bucket, ax, ay, "live_contact", k_inc
                                )
                    snap_t = rnd.players.get(tid_tgt)
                    if snap_t is not None and isinstance(tpos, dict) and "x" in tpos and "y" in tpos:
                        tx, ty = float(tpos["x"]), float(tpos["y"])
                        if snap_t.has_operator:
                            _record_weapon_pos(
                                rnd, snap_t, "operator", bucket, tx, ty, "live_contact"
                            )
                        if snap_t.has_odin:
                            _record_weapon_pos(rnd, snap_t, "odin", bucket, tx, ty, "live_contact")
                else:
                    # player-damaged-player
                    sources = (
                        ((actor.get("stateDelta") or {}).get("game") or {}).get("damageDealtSources")
                        or ((actor.get("state") or {}).get("game") or {}).get("damageDealtSources")
                        or []
                    )
                    snap_a = rnd.players.get(aid)
                    if snap_a is not None:
                        for src_entry in sources:
                            sname = (src_entry.get("source") or {}).get("name")
                            cw = normalize_weapon_name(sname)
                            if cw == "operator":
                                snap_a.has_operator = True
                            elif cw == "odin":
                                snap_a.has_odin = True
                        if isinstance(apos, dict) and "x" in apos and "y" in apos:
                            ax, ay = float(apos["x"]), float(apos["y"])
                            if snap_a.has_operator:
                                _record_weapon_pos(
                                    rnd, snap_a, "operator", bucket, ax, ay, "live_contact"
                                )
                            if snap_a.has_odin:
                                _record_weapon_pos(
                                    rnd, snap_a, "odin", bucket, ax, ay, "live_contact"
                                )
                continue

            if etype == "player-completed-plantBomb":
                apos = (((ev.get("actor") or {}).get("state") or {}).get("game") or {}).get(
                    "position"
                )
                if isinstance(apos, dict) and "x" in apos and "y" in apos:
                    px, py = float(apos["x"]), float(apos["y"])
                    macc.plant_points.append((px, py))
                    macc.walk_points.append((px, py))
                continue

            if etype == "team-won-round":
                actor = ev.get("actor") or {}
                win_tid = str(actor.get("id") or "")
                rdelta = (actor.get("stateDelta") or {}).get("round") or {}
                if win_tid:
                    rnd.winner_team_id = win_tid
                if rdelta.get("winType"):
                    rnd.win_type = str(rdelta["winType"])
                if rnd.freezetime_end_ts is not None:
                    bucket = classify_clock_bucket(ts - rnd.freezetime_end_ts)
                    gstate = (actor.get("state") or {}).get("game") or {}
                    for pl in gstate.get("players") or []:
                        pid = str(pl.get("id") or "")
                        snap = rnd.players.get(pid)
                        ppos = pl.get("position")
                        if snap and isinstance(ppos, dict) and "x" in ppos and "y" in ppos:
                            px, py = float(ppos["x"]), float(ppos["y"])
                            if snap.has_operator:
                                _record_weapon_pos(
                                    rnd, snap, "operator", bucket, px, py, "round_end"
                                )
                            if snap.has_odin:
                                _record_weapon_pos(rnd, snap, "odin", bucket, px, py, "round_end")
                continue

            if etype == "game-ended-round":
                rnd.end_ts = ts
                # Flush any pre-casts if freezetime_end was missing
                if rnd.pending_pre_casts:
                    for _, cast_rec in rnd.pending_pre_casts:
                        rnd.casts.append(cast_rec)
                    rnd.pending_pre_casts.clear()
                continue

    # Attach non-grid buy-phase / signature supplement casts cleanly to valid rounds
    for (sess, gid), gw in games.items():
        if (sess, gid) in rolled_back:
            continue
        if valid_game_keys is not None and (meta.series_id, sess, gid) not in valid_game_keys:
            result.skipped_invalid_games += 1
            continue

        non_grid = non_grid_by_game.get(gid) or []
        if non_grid and gw.rounds:
            starts = [r.start_ts for r in gw.rounds]
            for rec in non_grid:
                ab_raw = rec.get("ability")
                if not ab_raw:
                    continue
                pose = _extract_supplement_pose(rec)
                if pose is None:
                    continue
                r_ts = parse_iso_ts(rec["occurred_at"])
                idx = bisect.bisect_right(starts, r_ts) - 1
                if idx < 0:
                    continue
                target_rnd = gw.rounds[idx]
                # Only assign inside this round's active window (drop post-round leaks)
                if target_rnd.end_ts is not None and r_ts > target_rnd.end_ts:
                    continue
                pid = str(rec.get("player_id") or "")
                snap = target_rnd.players.get(pid)
                if snap is None:
                    continue
                elapsed = (
                    round(r_ts - target_rnd.freezetime_end_ts, 2)
                    if target_rnd.freezetime_end_ts is not None
                    else -5.0
                )
                ab_meta = classify_ability(str(ab_raw))
                px, py, vx, vy = pose
                target_rnd.casts.append(
                    AbilityCastRecord(
                        team_id=snap.team_id,
                        player_id=snap.player_id,
                        player_name=snap.player_name,
                        side=snap.side,
                        agent=snap.agent,
                        ability_id=ab_meta.ability_id,
                        ability_name=ab_meta.display_name,
                        tier=ab_meta.tier,
                        clock_bucket=classify_clock_bucket(elapsed),
                        elapsed_sec=elapsed,
                        x=px,
                        y=py,
                        vx=vx,
                        vy=vy,
                        in_grid=False,
                        low_rate=is_low_rate,
                        spatial_source="supplement",
                    )
                )

        t_items = list(gw.team_names.items())
        t1_id, t1_name = t_items[0] if len(t_items) >= 1 else ("", "Team 1")
        t2_id, t2_name = t_items[1] if len(t_items) >= 2 else ("", "Team 2")
        valid_rounds_count = 0

        for rnd in gw.rounds:
            if not rnd.players or len(rnd.team_ids) < 2:
                continue
            valid_rounds_count += 1
            result.rounds.append(
                ParsedRound(
                    series_id=meta.series_id,
                    game_id=gid,
                    event=meta.event,
                    stage=meta.stage,
                    date=date_str,
                    map_name=gw.map_name,
                    round_number=rnd.round_number,
                    team_ids=dict(rnd.team_ids),
                    team_names=dict(rnd.team_names),
                    winner_team_id=rnd.winner_team_id,
                    win_type=rnd.win_type,
                    players=list(rnd.players.values()),
                    casts=rnd.casts,
                    weapon_positions=list(rnd.weapon_pos.values()),
                )
            )

        if valid_rounds_count > 0:
            result.games.append(
                ParsedGameSummary(
                    series_id=meta.series_id,
                    game_id=gid,
                    event=meta.event,
                    stage=meta.stage,
                    date=date_str,
                    map_name=gw.map_name,
                    team1_id=t1_id,
                    team1_name=t1_name,
                    team1_score=gw.team_scores.get(t1_id, 0),
                    team2_id=t2_id,
                    team2_name=t2_name,
                    team2_score=gw.team_scores.get(t2_id, 0),
                    rounds_parsed=valid_rounds_count,
                    low_rate=is_low_rate,
                )
            )

    return result
