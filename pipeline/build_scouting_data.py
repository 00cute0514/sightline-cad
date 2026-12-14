"""CLI entry point to build Sightline static tactical scouting datasets.

Streams official GRID VALORANT `.jsonl.zst` feeds + ability supplements from
`STL_DATA_DIR` (never copied into the repo) and writes pure aggregated JSON
bundles for the zero-backend Sightline CAD workbench.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from pipeline.analytics import aggregate_all_teams
from pipeline.grid_parser import (
    ParsedGameSummary,
    ParsedRound,
    ParsedSeriesResult,
    SeriesMeta,
    load_series_index,
    load_valid_game_keys,
    parse_series,
)
from pipeline.map_geometry import MapGeometryAccumulator, MapSchematic


def _worker_parse(
    task: tuple[SeriesMeta, str, set[tuple[str, int, str]] | None, dict[str, str]],
) -> ParsedSeriesResult:
    meta, data_dir_str, valid_keys, canonical_teams = task
    return parse_series(meta, Path(data_dir_str), valid_keys, canonical_teams)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"), ensure_ascii=False)


def build_datasets(
    data_dir: Path,
    output_dir: Path,
    workers: int,
    max_series: int | None = None,
    min_games_per_team: int = 4,
) -> dict[str, Any]:
    """Execute full multi-process GRID ingestion and write static JSON outputs."""
    t0 = time.perf_counter()
    series_list = load_series_index(data_dir)
    if max_series is not None and max_series > 0:
        series_list = series_list[:max_series]

    valid_keys, canonical_teams = load_valid_game_keys(data_dir)
    print(
        f"[Sightline ETL] Starting ingestion of {len(series_list)} VALORANT series "
        f"({len(valid_keys)} valid games in meta) using {workers} workers..."
    )

    all_rounds: list[ParsedRound] = []
    all_games: list[ParsedGameSummary] = []
    map_accumulators: dict[str, MapGeometryAccumulator] = {}
    skipped_invalid = 0
    rolled_back = 0

    tasks = [(m, str(data_dir), valid_keys, canonical_teams) for m in series_list]

    if workers <= 1:
        results_iter = (_worker_parse(t) for t in tasks)
        for idx, res in enumerate(results_iter, start=1):
            _merge_series_result(
                res, all_rounds, all_games, map_accumulators
            )
            skipped_invalid += res.skipped_invalid_games
            rolled_back += res.rolled_back_games
            if idx % 100 == 0 or idx == len(tasks):
                print(f"[Sightline ETL] Parsed {idx}/{len(tasks)} series...")
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(_worker_parse, t) for t in tasks]
            for idx, fut in enumerate(as_completed(futures), start=1):
                res = fut.result()
                _merge_series_result(
                    res, all_rounds, all_games, map_accumulators
                )
                skipped_invalid += res.skipped_invalid_games
                rolled_back += res.rolled_back_games
                if idx % 100 == 0 or idx == len(tasks):
                    print(
                        f"[Sightline ETL] Parsed {idx}/{len(tasks)} series "
                        f"({len(all_games)} games, {len(all_rounds)} rounds)..."
                    )

    print("[Sightline ETL] Synthesizing original CAD map schematics from GRID geometry...")
    schematics: dict[str, MapSchematic] = {}
    for mname, acc in sorted(map_accumulators.items()):
        if acc.walk_points or acc.plant_points:
            schematics[mname] = acc.build_schematic()

    print("[Sightline ETL] Running Engines 1-3 (Utility, Operator/Odin, Anti-Strat)...")
    global_index, team_outputs = aggregate_all_teams(
        rounds=all_rounds,
        games=all_games,
        schematics=schematics,
        min_games_per_team=min_games_per_team,
    )

    global_index["corpus"]["series_scanned"] = len(series_list)
    global_index["corpus"]["skipped_invalid_games"] = skipped_invalid
    global_index["corpus"]["rolled_back_games"] = rolled_back

    # Write outputs cleanly
    teams_dir = output_dir / "teams"
    teams_dir.mkdir(parents=True, exist_ok=True)
    # Remove stale team files if regenerating with different threshold
    for old_file in teams_dir.glob("*.json"):
        old_file.unlink()

    _write_json(output_dir / "index.json", global_index)
    _write_json(
        output_dir / "maps.json",
        {mname: sch.to_dict() for mname, sch in sorted(schematics.items())},
    )
    for out in team_outputs:
        _write_json(teams_dir / f"{out.team_id}.json", out.team_payload)

    elapsed = round(time.perf_counter() - t0, 2)
    summary = {
        "elapsed_sec": elapsed,
        "series_scanned": len(series_list),
        "valid_games": len(all_games),
        "valid_rounds": len(all_rounds),
        "maps_built": len(schematics),
        "teams_built": len(team_outputs),
        "skipped_invalid_games": skipped_invalid,
        "rolled_back_games": rolled_back,
    }
    print(f"[Sightline ETL] Complete in {elapsed}s: {json.dumps(summary)}")
    return summary


def _merge_series_result(
    res: ParsedSeriesResult,
    all_rounds: list[ParsedRound],
    all_games: list[ParsedGameSummary],
    map_accumulators: dict[str, MapGeometryAccumulator],
) -> None:
    all_rounds.extend(res.rounds)
    all_games.extend(res.games)
    for mname, acc in res.map_accumulators.items():
        existing = map_accumulators.get(mname)
        if existing is None:
            map_accumulators[mname] = acc
        else:
            existing.merge(acc)


def main() -> None:
    """Parse CLI arguments and run Sightline ETL pipeline."""
    default_data = os.environ.get("STL_DATA_DIR", "../stl-hackathon-2026-grid-starter")
    parser = argparse.ArgumentParser(
        description="Build Sightline VALORANT scouting JSON bundles from GRID feeds."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path(default_data),
        help="Path to official stl-hackathon-2026-grid-starter directory (read-only).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("web/public/data"),
        help="Output directory for aggregated JSON files.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=max(1, min(12, (os.cpu_count() or 4) - 2)),
        help="Number of parallel worker processes.",
    )
    parser.add_argument(
        "--max-series",
        type=int,
        default=None,
        help="Optional cap on number of series (for quick smoke tests).",
    )
    parser.add_argument(
        "--min-games",
        type=int,
        default=12,
        help="Minimum valid games required to publish a non-Cloud9/non-VCT team profile.",
    )
    args = parser.parse_args()

    if not (args.data_dir / "val" / "series.csv").exists():
        raise SystemExit(
            f"ERROR: Could not find val/series.csv under {args.data_dir}. "
            "Set STL_DATA_DIR or pass --data-dir."
        )

    build_datasets(
        data_dir=args.data_dir,
        output_dir=args.output,
        workers=args.workers,
        max_series=args.max_series,
        min_games_per_team=args.min_games,
    )


if __name__ == "__main__":
    main()
