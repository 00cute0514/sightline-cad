"""Unit tests for data-derived CAD map schematics and sector synthesis."""

from __future__ import annotations

from pipeline.map_geometry import GRID_RESOLUTION, MapBounds, MapGeometryAccumulator


def test_bounds_normalization_clamps_and_inverts_y() -> None:
    bounds = MapBounds(min_x=0.0, max_x=1000.0, min_y=-500.0, max_y=500.0)
    assert bounds.normalize(0.0, 500.0) == (0.0, 0.0)
    assert bounds.normalize(1000.0, -500.0) == (1.0, 1.0)
    assert bounds.normalize(500.0, 0.0) == (0.5, 0.5)
    assert bounds.normalize(-200.0, 900.0) == (0.0, 0.0)


def test_three_site_map_synthesizes_three_plant_clusters_and_cad_grid() -> None:
    acc = MapGeometryAccumulator(map_name="haven")
    acc.update_bounds({"min": {"x": 0.0, "y": 0.0}, "max": {"x": 10000.0, "y": 10000.0}})
    for dx in (-120.0, 0.0, 120.0):
        # Three distinct spike sites
        acc.plant_points.append((2000.0 + dx, 7000.0))
        acc.plant_points.append((5000.0 + dx, 6800.0))
        acc.plant_points.append((8200.0 + dx, 7100.0))
        acc.atk_spawn_points.append((5000.0 + dx, 1500.0))
        acc.def_spawn_points.append((5000.0 + dx, 8800.0))
        acc.walk_points.extend(
            [
                (2000.0 + dx, 7000.0),
                (5000.0 + dx, 5000.0),
                (8200.0 + dx, 7100.0),
            ]
        )

    schematic = acc.build_schematic()
    assert schematic.site_count == 3
    assert len(schematic.plant_clusters) == 3
    assert [c["site"] for c in schematic.plant_clusters] == ["A", "B", "C"]
    assert len(schematic.walkable_grid) == GRID_RESOLUTION
    assert len(schematic.walkable_grid[0]) == GRID_RESOLUTION

    # Point near leftmost site should classify as Site A Core
    sec_a = schematic.classify_sector(0.20, 0.30)
    assert sec_a.sector_id == "site_a"
    # Point near rightmost site should classify as Site C Core
    sec_c = schematic.classify_sector(0.82, 0.29)
    assert sec_c.sector_id == "site_c"
