"""Original CAD tactical floorplan & sector synthesis from GRID coordinates.

All map schematics are generated strictly from aggregated match telemetry
(bounds, walkable density contours, spike-plant clusters, and freezetime
spawn envelopes). Zero official Riot Games minimap textures are used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

THREE_SITE_MAPS: frozenset[str] = frozenset({"haven", "lotus"})
GRID_RESOLUTION: int = 48
HEATMAP_RESOLUTION: int = 12


@dataclass(slots=True)
class MapBounds:
    """Axis-aligned playable world coordinate bounds in GRID centimetres."""

    min_x: float
    max_x: float
    min_y: float
    max_y: float

    def normalize(self, x: float, y: float) -> tuple[float, float]:
        """Project world (x, y) into [0, 1] x [0, 1] with y inverted for canvas."""
        span_x = max(self.max_x - self.min_x, 1.0)
        span_y = max(self.max_y - self.min_y, 1.0)
        nx = (x - self.min_x) / span_x
        ny = 1.0 - ((y - self.min_y) / span_y)
        return (
            float(min(1.0, max(0.0, nx))),
            float(min(1.0, max(0.0, ny))),
        )


@dataclass(slots=True)
class SectorDefinition:
    """Data-derived tactical map sector used for quantitative callout aggregation."""

    sector_id: str
    label: str
    kind: str  # "site" | "approach" | "mid" | "spawn"
    cx: float
    cy: float
    radius: float
    sample_count: int = 0


@dataclass(slots=True)
class MapSchematic:
    """Original CAD floorplan blueprint & sector partition for one VALORANT map."""

    map_name: str
    display_name: str
    bounds: MapBounds
    site_count: int
    walkable_grid: list[list[float]]
    sectors: list[SectorDefinition]
    plant_clusters: list[dict[str, Any]]
    spawn_zones: dict[str, dict[str, float]]
    telemetry_points: int

    def classify_sector(self, nx: float, ny: float) -> SectorDefinition:
        """Assign a normalized (nx, ny) point to its nearest tactical sector."""
        best = self.sectors[0]
        best_score = float("inf")
        for sec in self.sectors:
            dist = math.hypot(nx - sec.cx, ny - sec.cy)
            # Slightly prefer explicit spike site cores when inside site radius
            weight = 0.85 if (sec.kind == "site" and dist <= sec.radius) else 1.0
            score = dist * weight
            if score < best_score:
                best_score = score
                best = sec
        return best

    def to_dict(self) -> dict[str, Any]:
        """Serialize schematic for the static CAD frontend."""
        return {
            "map_name": self.map_name,
            "display_name": self.display_name,
            "site_count": self.site_count,
            "bounds": {
                "min_x": round(self.bounds.min_x, 1),
                "max_x": round(self.bounds.max_x, 1),
                "min_y": round(self.bounds.min_y, 1),
                "max_y": round(self.bounds.max_y, 1),
            },
            "grid_resolution": GRID_RESOLUTION,
            "walkable_grid": self.walkable_grid,
            "sectors": [
                {
                    "sector_id": s.sector_id,
                    "label": s.label,
                    "kind": s.kind,
                    "cx": round(s.cx, 4),
                    "cy": round(s.cy, 4),
                    "radius": round(s.radius, 4),
                    "sample_count": s.sample_count,
                }
                for s in self.sectors
            ],
            "plant_clusters": self.plant_clusters,
            "spawn_zones": self.spawn_zones,
            "telemetry_points": self.telemetry_points,
        }


@dataclass(slots=True)
class MapGeometryAccumulator:
    """Streams raw world points across series to synthesize a MapSchematic."""

    map_name: str
    min_x: float = float("inf")
    max_x: float = float("-inf")
    min_y: float = float("inf")
    max_y: float = float("-inf")
    has_official_bounds: bool = False
    walk_points: list[tuple[float, float]] = field(default_factory=list)
    plant_points: list[tuple[float, float]] = field(default_factory=list)
    atk_spawn_points: list[tuple[float, float]] = field(default_factory=list)
    def_spawn_points: list[tuple[float, float]] = field(default_factory=list)

    def update_bounds(self, raw_bounds: dict[str, Any] | None) -> None:
        if not raw_bounds:
            return
        mn = raw_bounds.get("min") or {}
        mx = raw_bounds.get("max") or {}
        if "x" in mn and "y" in mn and "x" in mx and "y" in mx:
            bx0, by0 = float(mn["x"]), float(mn["y"])
            bx1, by1 = float(mx["x"]), float(mx["y"])
            if bx1 > bx0 and by1 > by0:
                if not self.has_official_bounds:
                    self.min_x, self.max_x = bx0, bx1
                    self.min_y, self.max_y = by0, by1
                    self.has_official_bounds = True
                else:
                    self.min_x = min(self.min_x, bx0)
                    self.max_x = max(self.max_x, bx1)
                    self.min_y = min(self.min_y, by0)
                    self.max_y = max(self.max_y, by1)

    def merge(self, other: MapGeometryAccumulator) -> None:
        """Merge another worker's accumulator for the same map."""
        if other.has_official_bounds:
            if not self.has_official_bounds:
                self.min_x, self.max_x = other.min_x, other.max_x
                self.min_y, self.max_y = other.min_y, other.max_y
                self.has_official_bounds = True
            else:
                self.min_x = min(self.min_x, other.min_x)
                self.max_x = max(self.max_x, other.max_x)
                self.min_y = min(self.min_y, other.min_y)
                self.max_y = max(self.max_y, other.max_y)
        self.walk_points.extend(other.walk_points)
        self.plant_points.extend(other.plant_points)
        self.atk_spawn_points.extend(other.atk_spawn_points)
        self.def_spawn_points.extend(other.def_spawn_points)

    def build_schematic(self) -> MapSchematic:
        """Finalize bounds, walkable CAD grid, plant clusters, and sectors."""
        bounds = self._resolve_bounds()
        grid = self._build_walkable_grid(bounds)
        site_count = 3 if self.map_name in THREE_SITE_MAPS else 2

        norm_plants = [bounds.normalize(x, y) for x, y in self.plant_points]
        norm_atk = [bounds.normalize(x, y) for x, y in self.atk_spawn_points]
        norm_def = [bounds.normalize(x, y) for x, y in self.def_spawn_points]

        atk_center = _median_point(norm_atk, fallback=(0.5, 0.88))
        def_center = _median_point(norm_def, fallback=(0.5, 0.14))

        clusters = _cluster_sites(norm_plants, k=site_count)
        # Order clusters deterministically from left-to-right (x) then top-to-bottom (y)
        clusters.sort(key=lambda c: (round(c[0], 2), round(c[1], 2)))
        site_letters = ["A", "B", "C"][: len(clusters)]

        plant_cluster_dicts: list[dict[str, Any]] = []
        sectors: list[SectorDefinition] = []

        for letter, (cx, cy, radius, count) in zip(site_letters, clusters):
            plant_cluster_dicts.append(
                {
                    "site": letter,
                    "cx": round(cx, 4),
                    "cy": round(cy, 4),
                    "radius": round(radius, 4),
                    "plants": count,
                }
            )
            sectors.append(
                SectorDefinition(
                    sector_id=f"site_{letter.lower()}",
                    label=f"Site {letter} Core",
                    kind="site",
                    cx=cx,
                    cy=cy,
                    radius=max(0.085, min(0.14, radius * 1.35)),
                    sample_count=count,
                )
            )
            # Approach / Main lane sits 45% from site toward attacker staging
            app_x = cx * 0.58 + atk_center[0] * 0.42
            app_y = cy * 0.58 + atk_center[1] * 0.42
            sectors.append(
                SectorDefinition(
                    sector_id=f"{letter.lower()}_approach",
                    label=f"{letter} Main / Approach",
                    kind="approach",
                    cx=float(min(0.94, max(0.06, app_x))),
                    cy=float(min(0.94, max(0.06, app_y))),
                    radius=0.12,
                    sample_count=0,
                )
            )

        # Mid / Center corridor between sites & spawns
        if clusters:
            mean_sx = sum(c[0] for c in clusters) / len(clusters)
            mean_sy = sum(c[1] for c in clusters) / len(clusters)
        else:
            mean_sx, mean_sy = 0.5, 0.48
        mid_x = float(min(0.85, max(0.15, (mean_sx + atk_center[0] + def_center[0]) / 3.0)))
        mid_y = float(min(0.85, max(0.15, (mean_sy + atk_center[1] + def_center[1]) / 3.0)))

        # Avoid overlapping a central B-site on 3-site maps
        if site_count == 3 and len(clusters) == 3:
            b_cx, b_cy = clusters[1][0], clusters[1][1]
            if math.hypot(mid_x - b_cx, mid_y - b_cy) < 0.09:
                mid_y = float(min(0.85, max(0.15, b_cy + (0.12 if atk_center[1] > b_cy else -0.12))))

        sectors.append(
            SectorDefinition(
                sector_id="mid_control",
                label="Mid / Center Link",
                kind="mid",
                cx=mid_x,
                cy=mid_y,
                radius=0.11,
                sample_count=0,
            )
        )
        sectors.append(
            SectorDefinition(
                sector_id="def_anchor",
                label="Defender Spawn / Link",
                kind="spawn",
                cx=def_center[0],
                cy=def_center[1],
                radius=0.11,
                sample_count=len(norm_def),
            )
        )
        sectors.append(
            SectorDefinition(
                sector_id="atk_staging",
                label="Attacker Staging",
                kind="spawn",
                cx=atk_center[0],
                cy=atk_center[1],
                radius=0.11,
                sample_count=len(norm_atk),
            )
        )

        spawn_zones = {
            "attacker": {"cx": round(atk_center[0], 4), "cy": round(atk_center[1], 4)},
            "defender": {"cx": round(def_center[0], 4), "cy": round(def_center[1], 4)},
        }

        return MapSchematic(
            map_name=self.map_name,
            display_name=self.map_name.title(),
            bounds=bounds,
            site_count=site_count,
            walkable_grid=grid,
            sectors=sectors,
            plant_clusters=plant_cluster_dicts,
            spawn_zones=spawn_zones,
            telemetry_points=len(self.walk_points),
        )

    def _resolve_bounds(self) -> MapBounds:
        if self.has_official_bounds:
            return MapBounds(self.min_x, self.max_x, self.min_y, self.max_y)
        pts = self.walk_points or self.plant_points or [(0.0, 0.0), (10000.0, 10000.0)]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        pad_x = max((max(xs) - min(xs)) * 0.06, 500.0)
        pad_y = max((max(ys) - min(ys)) * 0.06, 500.0)
        return MapBounds(min(xs) - pad_x, max(xs) + pad_x, min(ys) - pad_y, max(ys) + pad_y)

    def _build_walkable_grid(self, bounds: MapBounds) -> list[list[float]]:
        counts = np.zeros((GRID_RESOLUTION, GRID_RESOLUTION), dtype=np.float64)
        for x, y in self.walk_points:
            nx, ny = bounds.normalize(x, y)
            col = min(GRID_RESOLUTION - 1, int(nx * GRID_RESOLUTION))
            row = min(GRID_RESOLUTION - 1, int(ny * GRID_RESOLUTION))
            counts[row, col] += 1.0

        # Light 3x3 box smoothing for clean architectural corridor contours
        padded = np.pad(counts, 1, mode="edge")
        smoothed = (
            padded[:-2, :-2] + padded[:-2, 1:-1] + padded[:-2, 2:]
            + padded[1:-1, :-2] + 2.0 * padded[1:-1, 1:-1] + padded[1:-1, 2:]
            + padded[2:, :-2] + padded[2:, 1:-1] + padded[2:, 2:]
        ) / 10.0

        log_density = np.log1p(smoothed)
        peak = float(np.percentile(log_density[log_density > 0], 96)) if np.any(log_density > 0) else 1.0
        norm = np.clip(log_density / max(peak, 1e-6), 0.0, 1.0)
        return [[round(float(v), 3) for v in row] for row in norm]


def _median_point(
    points: list[tuple[float, float]],
    fallback: tuple[float, float],
) -> tuple[float, float]:
    if not points:
        return fallback
    arr = np.asarray(points, dtype=np.float64)
    return float(np.median(arr[:, 0])), float(np.median(arr[:, 1]))


def _cluster_sites(
    points: list[tuple[float, float]],
    k: int,
) -> list[tuple[float, float, float, int]]:
    """Deterministic farthest-point initialized K-Means for spike plant sites."""
    if len(points) < k:
        defaults = [
            (0.26, 0.36, 0.09, 0),
            (0.74, 0.36, 0.09, 0),
            (0.50, 0.32, 0.09, 0),
        ]
        return defaults[:k]

    arr = np.asarray(points, dtype=np.float64)
    # Deterministic initialization: pick leftmost point, then farthest iteratively
    centroids = [arr[int(np.argmin(arr[:, 0]))].copy()]
    for _ in range(1, k):
        dists = np.min(
            np.stack([np.sum((arr - c) ** 2, axis=1) for c in centroids], axis=0),
            axis=0,
        )
        centroids.append(arr[int(np.argmax(dists))].copy())
    cent_arr = np.asarray(centroids, dtype=np.float64)

    labels = np.zeros(len(arr), dtype=np.int32)
    for _ in range(25):
        dist_mat = np.stack(
            [np.sum((arr - cent_arr[idx]) ** 2, axis=1) for idx in range(k)],
            axis=1,
        )
        new_labels = np.argmin(dist_mat, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for idx in range(k):
            mask = labels == idx
            if np.any(mask):
                cent_arr[idx] = np.mean(arr[mask], axis=0)

    out: list[tuple[float, float, float, int]] = []
    for idx in range(k):
        mask = labels == idx
        cnt = int(np.sum(mask))
        if cnt == 0:
            continue
        cluster_pts = arr[mask]
        cx = float(np.median(cluster_pts[:, 0]))
        cy = float(np.median(cluster_pts[:, 1]))
        radial = np.sqrt((cluster_pts[:, 0] - cx) ** 2 + (cluster_pts[:, 1] - cy) ** 2)
        radius = float(np.percentile(radial, 85)) if cnt >= 3 else 0.08
        out.append((cx, cy, max(0.055, min(0.14, radius)), cnt))
    return out
