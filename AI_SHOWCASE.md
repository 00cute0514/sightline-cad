# AI & JetBrains Engineering Showcase — SIGHTLINE // CAD

> **Team NoA** · Cloud9 × JetBrains: Sky's The Limit Hackathon 2026 (Category 1 — VALORANT / Game Changers)

This document details how **JetBrains PyCharm Community Edition 2025.2.6.1** and AI-assisted software engineering worked together to build, debug, and verify **Sightline CAD** from 857 raw GRID `.jsonl.zst` feeds without paid APIs or fabricated statistics.

---

## 1. Real JetBrains PyCharm Community Edition Workflow

Sightline's Python spatial-temporal analytics pipeline (`pipeline/`) is configured as a genuine PyCharm project with shared, portable `.idea/` configuration committed to Git (with user-local `workspace.xml` ignored):

- **Module & Test Roots (`.idea/sightline.iml`, `.idea/modules.xml`):** Marks `pipeline/` as the Python source root, `pipeline/tests/` as the pytest test root, and excludes `.venv/`, `web/node_modules/`, and `web/dist/` from indexing.
- **Shared Run Configurations (`.idea/runConfigurations/`):**
  - `Run_ETL_Pipeline.xml` — executes `pipeline/build_scouting_data.py --output web/public/data` directly from the IDE toolbar.
  - `Run_Pytest_Suite.xml` — runs the 16-test `pytest` suite (`pipeline/tests/`) with PyCharm's integrated test runner.
- **Project Inspection Profile (`.idea/inspectionProfiles/Project_Default.xml`):** Enables `PyTypeCheckerInspection`, `PyUnresolvedReferencesInspection`, `PyPep8Inspection`, `PyPep8NamingInspection`, `PyShadowingNamesInspection`, `PyShadowingBuiltinsInspection`, `PyUnusedLocalInspection`, and `PyBroadExceptionInspection`.

### Genuine Headless `inspect.bat` Audit Trail (Before → After)

We ran PyCharm's real headless inspection engine (`bin/inspect.bat`) directly against `pipeline/`:

1. **Pass 1 (Initial Baseline):** PyCharm 2025.2.6.1 (build `PC-252.28539.58`) flagged **82 total code findings**:
   - `17` PEP 8 line-length (`E501`) warnings in `pipeline/analytics.py` and `pipeline/taxonomy.py`
   - `2` outer-scope variable shadowing warnings (`mname`, `ss`) in `pipeline/grid_parser.py`
   - `2` redundant parentheses warnings in `pipeline/grid_parser.py` and `pipeline/map_geometry.py`
   - `1` PEP 8 naming warning (`test_..._n_le_N`) in `pipeline/tests/test_analytics.py`
   - `60` interpreter/typing warnings before binding the Python 3.12 virtual environment SDK (`Python 3.12 (sightline)`).
2. **Root-Cause Remediation:** We wrapped all long anti-strat protocol strings to <=120 columns, eliminated outer-scope shadowing in nested parser helpers, removed redundant tuple parentheses, normalized test function naming, and configured the Python 3.12.10 SDK with `pip` metadata cleanly in `.idea/misc.xml`.
3. **Final Verification Pass:** Re-running `inspect.bat` across all 10 pipeline files produced **0 Python code errors, 0 type warnings, 0 PEP 8 issues, 0 shadowing warnings, and 0 unresolved references** (only domain-specific esports dictionary entries like `Cypher`, `Killjoy`, `Vyse`, and player tags remain in `SpellCheckingInspection.xml`). Full genuine output is archived at `제출/qc/pycharm_inspection_report.txt`.

---

## 2. How AI Accelerated Domain Discovery Without Fabricating Data

AI coding assistance was strictly bounded by **evidence-first verification** against the real GRID corpus:

1. **Discovering the 2025 vs. 2026 Clock Reset Quirk:**
   - Streaming probes on VCT Americas 2025 (`series 2748746`) vs. Game Changers NA 2026 (`series 2972877`) revealed that `game.clock.currentSeconds` resets to `0` at `round-ended-freezetime` in 2025 feeds while starting at `100` in 2026 feeds.
   - Instead of trusting `clock.currentSeconds`, we engineered UTC timestamp deltas `(event_ts - round_ended_freezetime_ts)`, guaranteeing 100% consistent `pre_round`, `0-20s`, `20-40s`, and `40s+` bucketing across both seasons.
2. **Enforcing Supplement Quality & Honest Cast-Origin Semantics:**
   - Every ability cast is joined against `val-ability-supplements/{seriesId}.jsonl.zst`. When `quality == "gap_exceeded"`, the parser discards polluted `interpolated` positions and selects the nearest valid movement frame (`offset_ms <= 1250 ms`), while automatically flagging `1 Hz` low-rate series (VCT Americas 2025) vs. `5 Hz` series.
   - Because GRID feeds do not record projectile landing coordinates, Sightline explicitly renders **interpolated caster origin + unit aim direction vectors (Aim Rays)** and labels that semantics directly on the CAD canvas.
3. **Zero-Riot-IP Architectural CAD Synthesis:**
   - Rather than copying Riot Games minimap assets, AI helped formulate `pipeline/map_geometry.py`, which computes original architectural CAD floorplans across all 13 maps strictly from GRID `map.bounds`, walkable telemetry contour grids, freezetime spawn envelopes, and deterministic K-Means clustering of `player-completed-plantBomb` coordinates (automatically identifying 2-site vs. 3-site layouts like Haven and Lotus).
4. **Preventing Statistical Overcounting (`n <= N` Invariant):**
   - Operator/Odin position telemetry is strictly deduplicated to 1 representative observation per `(player, round, clock_bucket)` with priority `live_contact > ability > freezetime_setup > round_end`.
   - Frontend arbitrary multi-filter queries compute exact set unions over per-round IDs (`game_idx * 100 + round_num`), guaranteeing mathematical consistency (`0 <= n <= N`) across all 148/103 indexed teams and 2,700+ generated anti-strat cards with **0 invariant violations**.

---

## 3. Privacy, Licensing & Cost Discipline

- **Data Privacy:** Official GRID `.zst` files and `meta/` CSVs are never committed to Git (enforced via `.gitignore` and verified via `git ls-files`). All AI assistance operated locally on schema probes and code architecture without redistributing raw match feeds.
- **Zero Paid APIs ($0.00):** No external LLM API keys, cloud databases, or paid hosting are required at runtime. The static React/TypeScript CAD workbench loads compact pre-aggregated JSON bundles directly in the browser.
- **Open-Source Narration:** Demo video voiceover is synthesized locally with Apache-2.0 **Kokoro ONNX** TTS (`am_michael`), zero copyrighted music, and zero personal data.
