# SIGHTLINE // CAD — VALORANT Tactical Scouting, Utility Placement & Operator Profiler

> **Cloud9 × JetBrains: Sky's The Limit Hackathon 2026 — Category 1 (VAL / Game Changers)**  
> Built by **Team NoA** · MIT License · $0 Paid APIs · 100% Real GRID Esports Telemetry

**Sightline CAD** is a zero-backend, blueprint-grade VALORANT tactical scouting workbench designed for **Cloud9 (VCT Americas)** and **Cloud9 GC (VCT Game Changers)** coaching staffs. It streams all **857 official GRID VALORANT series (1,983 valid played maps, 40,635 rounds)** alongside the official `val-ability-supplements` 3D movement telemetry to deliver quantitative pre-match opponent prep and Cloud9 self-scouting.

---

## Core Engines

1. **Engine 1 — Utility Placement & Ability Analysis (Placeable First)**
   - Enforces Cloud9's priority ability hierarchy: **Sentinel Placeable Utility first** (Cypher Trapwire/Spycam/Cyber Cage, Killjoy Turret/Alarmbot/Nanoswarm/Lockdown, Vyse Shear/Arc Rose/Razorvine, Chamber Trademark/Rendezvous, Deadlock Sonic Sensor/Barrier Mesh, Sage Barrier Orb), followed by **Recon**, **Smokes**, **Reactive Stall**, and **Flashes**.
   - Renders Gaussian density heatmaps and **interpolated 2D unit aim vectors (Sightlines)** over **100% original CAD floorplan schematics** synthesized directly from GRID playable bounds, walkable telemetry contours, and spike-plant clusters (zero Riot Games minimap textures).
   - Explicitly surfaces **GRID cast-origin semantics** (caster origin + aim vector at cast timestamp; projectile landing points are not present in GRID telemetry and are never fabricated) and `1 Hz` vs `5 Hz` sampling flags.
2. **Engine 2 — Operator & Odin Economy + Sniper Angle Profiler**
   - Tracks Operator and Odin buy/hold rates by map, side (`Defense` vs `Attack`), player, and agent, plus round-win impact (`win_rate_with` vs `win_rate_without`, delta percentage points, kills, and round opening kills).
   - Profiles spatial sniper & heavy-weapon positions across three tactical clock buckets: **`0–20s` (Aggressive Forward)**, **`20–40s` (Mid-Round Hold)**, and **`40s+` (Passive / Retake)**, strictly deduplicated to 1 representative observation per player × round × bucket (`n <= N` invariant).
   - Automatically detects **chronological possession shifts** across tournaments/dates when teams hand off Operator or Odin duties between players or agents.
3. **Engine 3 — Automated Anti-Strat Generator & Cloud9 Self-Scouting**
   - Flags statistically repeatable setups (e.g., `>=55%` placeable repeat setups or `>=40%` early `0–20s` Operator anchors above minimum sample thresholds) and generates concrete 3-step Cloud9 counter-protocols with one-click **"Pin Pattern on CAD Map"** focus.
   - Includes dedicated one-click **Cloud9 Self-Scout** (`VCT Americas`, team ID `79`) and **Cloud9 GC Self-Scout** (`Game Changers NA`, team ID `3429`) modes that expose Cloud9's own predictable setups and recommend counter-anti-strat mix-ups.
4. **Full Provenance & Coach Sheet Export**
   - Every tendency, sector bar, hotspot cluster, and anti-strat card displays explicit sample sizes (`n/N rounds`, `k matches`) and clickable **GRID Match Provenance** (`series_id`, `game_id`, event, stage, date, opponent, score, roster, and `1Hz`/`5Hz` flag).
   - Exports the active scouting view to a printable **Markdown** or structured **JSON** Pre-Match Coach Tactical Sheet in one click.

---

## Repository Layout

```text
app/
├── .idea/                    # Genuine JetBrains PyCharm Community 2025.2.6.1 project, runConfigs & inspection profile
├── pipeline/                 # Python 3.12 streaming ETL, CAD geometry synthesizer, Engines 1-3 & pytest suite
│   ├── taxonomy.py           # Cloud9 priority ability tiers, clock buckets, weapon normalization
│   ├── map_geometry.py       # Original CAD floorplan & spike-site sector synthesis from GRID bounds/telemetry
│   ├── grid_parser.py        # Multi-session streaming .jsonl.zst parser + supplement quality handling
│   ├── analytics.py          # Engines 1-3 aggregation, possession shift detection, Anti-Strat & Self-Scout
│   ├── build_scouting_data.py# Multi-process CLI builder generating compact static JSON aggregates
│   └── tests/                # Full pytest unit test suite (16/16 passing)
├── web/                      # React 19 + TypeScript + Vite static CAD frontend (Daylight CAD & Night Radar)
│   ├── src/
│   ├── public/data/          # Aggregated scouting statistics ONLY (zero raw GRID feeds or meta CSVs)
│   └── dist/                 # Zero-backend GitHub Pages production bundle (with .nojekyll)
├── pyproject.toml
├── AI_SHOWCASE.md            # JetBrains PyCharm + AI-assisted engineering workflow & evidence
└── LICENSE                   # MIT License (Team NoA)
```

---

## Quick Start (Zero Paid APIs)

### 1. Run Python Unit Tests & Rebuild Aggregates from Official GRID Starter
Clone the official hackathon data repo *next to* this repository (never inside it):
```bash
export STL_DATA_DIR="../stl-hackathon-2026-grid-starter"
python -m venv .venv
.venv/Scripts/pip install -r pipeline/requirements.txt
.venv/Scripts/pytest -v
.venv/Scripts/python -m pipeline.build_scouting_data --data-dir "$STL_DATA_DIR" --output web/public/data
```

### 2. Run or Build the Static CAD Frontend
```bash
cd web
npm install
npm run build        # outputs self-contained static bundle to web/dist/
npm run preview      # serves static build locally at http://localhost:4173
```

### 3. Open in JetBrains PyCharm Community Edition
Open `app/` in **PyCharm Community Edition 2025.2.6.1**. Shared `.idea/` run configurations (`Run ETL Pipeline`, `Run Pytest Suite`) and inspection profile (`.idea/inspectionProfiles/Project_Default.xml`) load automatically.

---

## Data License & Riot IP Compliance

- **No raw GRID data committed:** Per the official hackathon Data License, `.gitignore` blocks all `.zst`, `.jsonl`, `meta/`, `series.csv`, and database extracts. Only original source code and pure aggregated statistical outputs are included.
- **Original visual assets:** All 13 VALORANT map blueprints are original CAD vector/contour renderings computed purely from aggregated GRID coordinate distributions. No official Riot Games minimap textures, agent portraits, or copyrighted audio/music are used.
- VALORANT is a trademark of Riot Games, Inc. Match telemetry is provided by GRID. This project is not endorsed by Riot Games.
