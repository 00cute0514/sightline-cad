import React, { useEffect, useMemo, useRef, useState } from "react";
import { Crosshair, Eye, Layers, RotateCcw } from "lucide-react";
import type {
  AnalysisMode,
  HeatmapPoint,
  MapSchematic,
  WeaponFilter,
} from "../types";
import { TIER_META } from "../engine";

interface TacticalCanvasProps {
  schematic: MapSchematic;
  points: HeatmapPoint[];
  mode: AnalysisMode;
  tier: string;
  weapon: WeaponFilter;
  selectedSectorId: string;
  theme: "light" | "dark";
  lowRateSharePct: number;
  onSelectSector: (sectorId: string) => void;
  onInspectMatches: (gameIndices: number[], title: string) => void;
}

const CANVAS_SIZE = 640;
const PAD = 38;
const PLOT = CANVAS_SIZE - PAD * 2;

function toCanvas(nx: number, ny: number): [number, number] {
  return [PAD + nx * PLOT, PAD + ny * PLOT];
}

function getRampColor(t: number, mode: AnalysisMode, tier: string): [number, number, number, number] {
  const clamped = Math.max(0, Math.min(1, t));
  if (clamped < 0.04) return [0, 0, 0, 0];

  if (mode === "weapon") {
    // Amber -> Signal Orange -> Operator Crimson
    if (clamped < 0.45) {
      const u = clamped / 0.45;
      return [
        Math.round(245 + (234 - 245) * u),
        Math.round(158 + (88 - 158) * u),
        Math.round(11 + (12 - 11) * u),
        Math.round(55 + 115 * u),
      ];
    }
    const u = (clamped - 0.45) / 0.55;
    return [
      Math.round(234 + (220 - 234) * u),
      Math.round(88 + (38 - 88) * u),
      Math.round(12 + (38 - 12) * u),
      Math.round(170 + 65 * u),
    ];
  }

  if (tier === "placeable") {
    // Mint -> Emerald Teal -> Deep Cobalt
    if (clamped < 0.5) {
      const u = clamped / 0.5;
      return [
        Math.round(45 + (13 - 45) * u),
        Math.round(212 + (148 - 212) * u),
        Math.round(191 + (136 - 191) * u),
        Math.round(55 + 115 * u),
      ];
    }
    const u = (clamped - 0.5) / 0.5;
    return [
      Math.round(13 + (2 - 13) * u),
      Math.round(148 + (100 - 148) * u),
      Math.round(136 + (199 - 136) * u),
      Math.round(170 + 65 * u),
    ];
  }

  // Cobalt -> Indigo -> Signal Orange for general utility tiers
  if (clamped < 0.5) {
    const u = clamped / 0.5;
    return [
      Math.round(56 + (2 - 56) * u),
      Math.round(189 + (132 - 189) * u),
      Math.round(248 + (199 - 248) * u),
      Math.round(50 + 110 * u),
    ];
  }
  const u = (clamped - 0.5) / 0.5;
  return [
    Math.round(2 + (234 - 2) * u),
    Math.round(132 + (88 - 132) * u),
    Math.round(199 + (12 - 199) * u),
    Math.round(160 + 70 * u),
  ];
}

export const TacticalCanvas: React.FC<TacticalCanvasProps> = ({
  schematic,
  points,
  mode,
  tier,
  weapon,
  selectedSectorId,
  theme,
  lowRateSharePct,
  onSelectSector,
  onInspectMatches,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [showVectors, setShowVectors] = useState(true);
  const [showSectors, setShowSectors] = useState(true);
  const [hovered, setHovered] = useState<HeatmapPoint | null>(null);
  const [pinned, setPinned] = useState<HeatmapPoint | null>(null);

  // Pick up to 6 non-overlapping hard-number badges
  const calloutPins = useMemo(() => {
    const chosen: HeatmapPoint[] = [];
    for (const pt of points) {
      if (pt.rounds <= 0) continue;
      const [px, py] = toCanvas(pt.nx, pt.ny);
      const overlaps = chosen.some((c) => {
        const [cx, cy] = toCanvas(c.nx, c.ny);
        return Math.hypot(px - cx, py - cy) < 58;
      });
      if (!overlaps) {
        chosen.push(pt);
      }
      if (chosen.length >= 6) break;
    }
    return chosen;
  }, [points]);

  const activeInspector = hovered ?? pinned ?? calloutPins[0] ?? null;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = CANVAS_SIZE * dpr;
    canvas.height = CANVAS_SIZE * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const isDark = theme === "dark";
    const bg = isDark ? "#0B1220" : "#F8FAFC";
    const gridMajor = isDark ? "rgba(148, 163, 184, 0.16)" : "rgba(15, 23, 42, 0.09)";
    const gridMinor = isDark ? "rgba(148, 163, 184, 0.06)" : "rgba(15, 23, 42, 0.04)";
    const rulerText = isDark ? "#94A3B8" : "#64748B";
    const ink = isDark ? "#E2E8F0" : "#0F172A";

    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, CANVAS_SIZE, CANVAS_SIZE);

    // 1. CAD Blueprint drafting grid + coordinate ticks
    const divisions = 8;
    for (let i = 0; i <= divisions * 2; i++) {
      const frac = i / (divisions * 2);
      const x = PAD + frac * PLOT;
      const y = PAD + frac * PLOT;
      const major = i % 2 === 0;
      ctx.strokeStyle = major ? gridMajor : gridMinor;
      ctx.lineWidth = major ? 1 : 0.6;
      ctx.beginPath();
      ctx.moveTo(x, PAD);
      ctx.lineTo(x, PAD + PLOT);
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(PAD, y);
      ctx.lineTo(PAD + PLOT, y);
      ctx.stroke();
    }

    // Outer architectural frame
    ctx.strokeStyle = isDark ? "#334155" : "#94A3B8";
    ctx.lineWidth = 1.25;
    ctx.strokeRect(PAD, PAD, PLOT, PLOT);

    // Coordinate ruler labels in metres (GRID units / 100)
    ctx.fillStyle = rulerText;
    ctx.font = '500 9.5px "IBM Plex Mono", monospace';
    ctx.textAlign = "center";
    const spanX = schematic.bounds.max_x - schematic.bounds.min_x;
    const spanY = schematic.bounds.max_y - schematic.bounds.min_y;
    for (let i = 0; i <= 4; i++) {
      const f = i / 4;
      const wx = Math.round((schematic.bounds.min_x + spanX * f) / 100);
      const wy = Math.round((schematic.bounds.max_y - spanY * f) / 100);
      ctx.fillText(`${wx}m`, PAD + f * PLOT, PAD - 10);
      ctx.save();
      ctx.translate(PAD - 14, PAD + f * PLOT);
      ctx.rotate(-Math.PI / 2);
      ctx.fillText(`${wy}m`, 0, 0);
      ctx.restore();
    }

    // 2. Original CAD Walkable Floorplan Contour synthesized from GRID geometry
    const res = schematic.grid_resolution || schematic.walkable_grid.length;
    const cellW = PLOT / res;
    for (let r = 0; r < res; r++) {
      const row = schematic.walkable_grid[r];
      if (!row) continue;
      for (let c = 0; c < res; c++) {
        const val = row[c];
        if (val < 0.08) continue;
        const rx = PAD + c * cellW;
        const ry = PAD + r * cellW;

        if (val >= 0.24) {
          ctx.fillStyle = isDark
            ? `rgba(51, 65, 85, ${0.26 + val * 0.34})`
            : `rgba(148, 163, 184, ${0.18 + val * 0.28})`;
          ctx.fillRect(rx, ry, cellW + 0.4, cellW + 0.4);
        } else {
          ctx.fillStyle = isDark ? "rgba(30, 41, 59, 0.28)" : "rgba(203, 213, 225, 0.22)";
          ctx.fillRect(rx, ry, cellW + 0.4, cellW + 0.4);
        }

        // Draw CAD wall contour edge where walkable meets non-walkable
        const up = r > 0 ? schematic.walkable_grid[r - 1][c] : 0;
        const dn = r < res - 1 ? schematic.walkable_grid[r + 1][c] : 0;
        const lf = c > 0 ? row[c - 1] : 0;
        const rt = c < res - 1 ? row[c + 1] : 0;
        if (val >= 0.22) {
          ctx.strokeStyle = isDark ? "rgba(148, 163, 184, 0.45)" : "rgba(51, 65, 85, 0.42)";
          ctx.lineWidth = 1;
          if (up < 0.22) {
            ctx.beginPath();
            ctx.moveTo(rx, ry);
            ctx.lineTo(rx + cellW, ry);
            ctx.stroke();
          }
          if (dn < 0.22) {
            ctx.beginPath();
            ctx.moveTo(rx, ry + cellW);
            ctx.lineTo(rx + cellW, ry + cellW);
            ctx.stroke();
          }
          if (lf < 0.22) {
            ctx.beginPath();
            ctx.moveTo(rx, ry);
            ctx.lineTo(rx, ry + cellW);
            ctx.stroke();
          }
          if (rt < 0.22) {
            ctx.beginPath();
            ctx.moveTo(rx + cellW, ry);
            ctx.lineTo(rx + cellW, ry + cellW);
            ctx.stroke();
          }
        }
      }
    }

    // 3. Sector Rings & Spawn Anchors
    if (showSectors) {
      for (const sec of schematic.sectors) {
        const [sx, sy] = toCanvas(sec.cx, sec.cy);
        const sr = sec.radius * PLOT;
        const isSelected = selectedSectorId === sec.sector_id;

        ctx.save();
        ctx.beginPath();
        ctx.arc(sx, sy, sr, 0, Math.PI * 2);
        if (sec.kind === "site") {
          ctx.fillStyle = isSelected
            ? "rgba(2, 132, 199, 0.16)"
            : isDark
              ? "rgba(14, 165, 233, 0.08)"
              : "rgba(2, 132, 199, 0.07)";
          ctx.fill();
          ctx.strokeStyle = isSelected
            ? "#0284C7"
            : isDark
              ? "rgba(56, 189, 248, 0.55)"
              : "rgba(2, 132, 199, 0.50)";
          ctx.lineWidth = isSelected ? 2 : 1.2;
          ctx.setLineDash(isSelected ? [] : [5, 3]);
          ctx.stroke();
        } else {
          ctx.strokeStyle = isSelected
            ? "#EA580C"
            : isDark
              ? "rgba(148, 163, 184, 0.24)"
              : "rgba(100, 116, 139, 0.26)";
          ctx.lineWidth = isSelected ? 2 : 0.9;
          ctx.setLineDash([3, 4]);
          ctx.stroke();
        }
        ctx.restore();
      }
    }

    // 4. Smooth Gaussian KDE Heatmap Buffer
    if (points.length > 0) {
      const hmRes = 128;
      const field = new Float32Array(hmRes * hmRes);
      const sigma = mode === "weapon" ? 4.4 : 4.1;
      const twoSigma2 = 2 * sigma * sigma;
      const reach = Math.ceil(sigma * 3);

      for (const pt of points) {
        const gx = pt.nx * (hmRes - 1);
        const gy = pt.ny * (hmRes - 1);
        const x0 = Math.max(0, Math.floor(gx - reach));
        const x1 = Math.min(hmRes - 1, Math.ceil(gx + reach));
        const y0 = Math.max(0, Math.floor(gy - reach));
        const y1 = Math.min(hmRes - 1, Math.ceil(gy + reach));
        const w = Math.max(1, pt.weight);
        for (let y = y0; y <= y1; y++) {
          const dy2 = (y - gy) * (y - gy);
          for (let x = x0; x <= x1; x++) {
            const dx = x - gx;
            const d2 = dx * dx + dy2;
            field[y * hmRes + x] += w * Math.exp(-d2 / twoSigma2);
          }
        }
      }

      let maxVal = 0;
      for (let i = 0; i < field.length; i++) {
        if (field[i] > maxVal) maxVal = field[i];
      }

      if (maxVal > 0) {
        const off = document.createElement("canvas");
        off.width = hmRes;
        off.height = hmRes;
        const octx = off.getContext("2d");
        if (octx) {
          const img = octx.createImageData(hmRes, hmRes);
          for (let i = 0; i < field.length; i++) {
            const norm = Math.pow(field[i] / maxVal, 0.78);
            const [r, g, b, a] = getRampColor(norm, mode, tier);
            img.data[i * 4] = r;
            img.data[i * 4 + 1] = g;
            img.data[i * 4 + 2] = b;
            img.data[i * 4 + 3] = a;
          }
          octx.putImageData(img, 0, 0);
          ctx.save();
          ctx.imageSmoothingEnabled = true;
          ctx.drawImage(off, PAD, PAD, PLOT, PLOT);
          ctx.restore();
        }
      }
    }

    // 5. Crisp Site & Spawn Blueprint Labels (collision-avoided so labels never overlap)
    const occupiedBoxes: Array<[number, number, number, number]> = [];
    const boxesOverlap = (
      x: number,
      y: number,
      w: number,
      h: number,
      pad = 4
    ): boolean =>
      occupiedBoxes.some(
        ([ox, oy, ow, oh]) =>
          x < ox + ow + pad && x + w + pad > ox && y < oy + oh + pad && y + h + pad > oy
      );

    for (const pc of schematic.plant_clusters) {
      const [px, py] = toCanvas(pc.cx, pc.cy);
      const bx = px - 24;
      const by = py - 10;
      occupiedBoxes.push([bx, by, 48, 20]);
      ctx.save();
      ctx.fillStyle = isDark ? "rgba(15, 23, 42, 0.86)" : "rgba(255, 255, 255, 0.90)";
      ctx.strokeStyle = isDark ? "#38BDF8" : "#0284C7";
      ctx.lineWidth = 1.25;
      ctx.beginPath();
      ctx.roundRect(bx, by, 48, 20, 4);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = isDark ? "#38BDF8" : "#0369A1";
      ctx.font = '700 10.5px "IBM Plex Mono", monospace';
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(`SITE ${pc.site}`, px, py + 0.5);
      ctx.restore();
    }

    const drawSpawnTag = (cx: number, cy: number, text: string, stroke: string) => {
      const [sx, sy] = toCanvas(cx, cy);
      const w = 54;
      const h = 18;
      const offsets: Array<[number, number]> = [
        [0, 0],
        [0, -26],
        [0, 26],
        [44, -22],
        [-44, -22],
        [44, 22],
        [-44, 22],
      ];
      let bx = sx - w / 2;
      let by = sy - h / 2;
      for (const [dx, dy] of offsets) {
        const candX = Math.min(PAD + PLOT - w - 4, Math.max(PAD + 4, sx + dx - w / 2));
        const candY = Math.min(PAD + PLOT - h - 4, Math.max(PAD + 4, sy + dy - h / 2));
        if (!boxesOverlap(candX, candY, w, h, 4)) {
          bx = candX;
          by = candY;
          break;
        }
      }
      occupiedBoxes.push([bx, by, w, h]);
      ctx.save();
      ctx.fillStyle = isDark ? "rgba(15, 23, 42, 0.88)" : "rgba(255, 255, 255, 0.92)";
      ctx.strokeStyle = stroke;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(bx, by, w, h, 3);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = stroke;
      ctx.font = '600 9px "IBM Plex Mono", monospace';
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(text, bx + w / 2, by + h / 2 + 0.5);
      ctx.restore();
    };
    drawSpawnTag(schematic.spawn_zones.defender.cx, schematic.spawn_zones.defender.cy, "DEF SPAWN", "#0284C7");
    drawSpawnTag(schematic.spawn_zones.attacker.cx, schematic.spawn_zones.attacker.cy, "ATK SPAWN", "#EA580C");

    // 6. Aim Direction Vectors (Sightlines) in Utility Mode
    if (mode === "utility" && showVectors) {
      for (const pt of points.slice(0, 28)) {
        if (Math.hypot(pt.vx, pt.vy) < 0.2) continue;
        const [x0, y0] = toCanvas(pt.nx, pt.ny);
        const len = 16 + Math.min(18, pt.rounds * 1.1);
        const x1 = x0 + pt.vx * len;
        const y1 = y0 + pt.vy * len;

        ctx.save();
        ctx.strokeStyle = isDark ? "rgba(226, 232, 240, 0.78)" : "rgba(15, 23, 42, 0.72)";
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();

        // Arrowhead
        const ang = Math.atan2(y1 - y0, x1 - x0);
        ctx.fillStyle = isDark ? "#38BDF8" : "#0F172A";
        ctx.beginPath();
        ctx.moveTo(x1, y1);
        ctx.lineTo(x1 - 5.5 * Math.cos(ang - 0.45), y1 - 5.5 * Math.sin(ang - 0.45));
        ctx.lineTo(x1 - 5.5 * Math.cos(ang + 0.45), y1 - 5.5 * Math.sin(ang + 0.45));
        ctx.closePath();
        ctx.fill();
        ctx.restore();
      }
    }

    // 7. Non-Overlapping Hard-Number Hotspot Callouts (n/N rounds)
    for (const pt of calloutPins) {
      const [px, py] = toCanvas(pt.nx, pt.ny);
      const isFocused = activeInspector?.id === pt.id;
      const accent = mode === "weapon" ? "#DC2626" : TIER_META[tier]?.color ?? "#0D9488";

      ctx.save();
      // Target crosshair dot
      ctx.beginPath();
      ctx.arc(px, py, isFocused ? 6.5 : 4.5, 0, Math.PI * 2);
      ctx.fillStyle = isFocused ? accent : isDark ? "#F8FAFC" : "#0F172A";
      ctx.fill();
      ctx.strokeStyle = isDark ? "#0B1220" : "#FFFFFF";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      // Exact n/N numeric pill positioned to avoid overlapping Site/Spawn/other pills
      const tag = `${pt.rounds}/${pt.denomRounds}`;
      ctx.font = '700 10px "IBM Plex Mono", monospace';
      const tw = ctx.measureText(tag).width + 10;
      const th = 17;
      const candidates: Array<[number, number]> = [
        [px - tw / 2, py - 25],
        [px - tw / 2, py + 11],
        [px + 10, py - th / 2],
        [px - tw - 10, py - th / 2],
        [px - tw / 2, py - 42],
      ];
      let bx = Math.min(PAD + PLOT - tw - 4, Math.max(PAD + 4, px - tw / 2));
      let by = py - 24 < PAD + 4 ? py + 10 : py - 25;
      for (const [cx0, cy0] of candidates) {
        const clampedX = Math.min(PAD + PLOT - tw - 4, Math.max(PAD + 4, cx0));
        const clampedY = Math.min(PAD + PLOT - th - 4, Math.max(PAD + 4, cy0));
        if (!boxesOverlap(clampedX, clampedY, tw, th, 3)) {
          bx = clampedX;
          by = clampedY;
          break;
        }
      }
      occupiedBoxes.push([bx, by, tw, th]);

      ctx.fillStyle = isFocused
        ? accent
        : isDark
          ? "rgba(15, 23, 42, 0.92)"
          : "rgba(255, 255, 255, 0.94)";
      ctx.strokeStyle = isFocused ? "#FFFFFF" : accent;
      ctx.lineWidth = isFocused ? 1.5 : 1.1;
      ctx.beginPath();
      ctx.roundRect(bx, by, tw, 17, 3);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = isFocused ? "#FFFFFF" : ink;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(tag, bx + tw / 2, by + 9);
      ctx.restore();
    }

    // Blueprint title stamp bottom-right inside frame
    ctx.fillStyle = rulerText;
    ctx.font = '600 9px "IBM Plex Mono", monospace';
    ctx.textAlign = "right";
    ctx.fillText(
      `CAD SHEET // ${schematic.display_name.toUpperCase()} · ${schematic.telemetry_points.toLocaleString()} GRID PTS`,
      PAD + PLOT - 6,
      PAD + PLOT - 7
    );
  }, [
    schematic,
    points,
    calloutPins,
    mode,
    tier,
    weapon,
    selectedSectorId,
    theme,
    showVectors,
    showSectors,
    activeInspector,
  ]);

  const findNearestPoint = (e: React.MouseEvent<HTMLCanvasElement>): HeatmapPoint | null => {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const cx = ((e.clientX - rect.left) / rect.width) * CANVAS_SIZE;
    const cy = ((e.clientY - rect.top) / rect.height) * CANVAS_SIZE;

    let best: HeatmapPoint | null = null;
    let bestDist = 28;
    for (const pt of points) {
      const [px, py] = toCanvas(pt.nx, pt.ny);
      const d = Math.hypot(cx - px, cy - py);
      if (d < bestDist) {
        bestDist = d;
        best = pt;
      }
    }
    return best;
  };

  const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const hit = findNearestPoint(e);
    if (hit) {
      setPinned(hit);
      return;
    }
    // Otherwise check if user clicked inside a sector ring
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const cx = ((e.clientX - rect.left) / rect.width) * CANVAS_SIZE;
    const cy = ((e.clientY - rect.top) / rect.height) * CANVAS_SIZE;
    const nx = (cx - PAD) / PLOT;
    const ny = (cy - PAD) / PLOT;
    if (nx >= 0 && nx <= 1 && ny >= 0 && ny <= 1) {
      let closestSec = schematic.sectors[0];
      let minD = Infinity;
      for (const s of schematic.sectors) {
        const d = Math.hypot(nx - s.cx, ny - s.cy);
        if (d < minD) {
          minD = d;
          closestSec = s;
        }
      }
      if (closestSec && minD <= closestSec.radius * 1.25) {
        onSelectSector(
          selectedSectorId === closestSec.sector_id ? "all" : closestSec.sector_id
        );
      }
    }
  };

  return (
    <div className="cad-panel canvas-card">
      <div className="panel-head">
        <div className="panel-title-group">
          <Crosshair size={15} className="accent-icon" />
          <span className="panel-title">
            {schematic.display_name.toUpperCase()} —{" "}
            {mode === "utility"
              ? "UTILITY CAST-ORIGIN DENSITY"
              : `${weapon.toUpperCase()} POSITION & ANGLE MAP`}
          </span>
        </div>
        <div className="canvas-controls">
          {mode === "utility" && (
            <button
              type="button"
              className={`mini-toggle ${showVectors ? "active" : ""}`}
              onClick={() => setShowVectors((v) => !v)}
              title="Toggle GRID supplement unit aim rays from cast origin"
            >
              <Eye size={13} />
              <span>Aim Rays</span>
            </button>
          )}
          <button
            type="button"
            className={`mini-toggle ${showSectors ? "active" : ""}`}
            onClick={() => setShowSectors((v) => !v)}
          >
            <Layers size={13} />
            <span>Sectors</span>
          </button>
          {selectedSectorId !== "all" && (
            <button
              type="button"
              className="mini-toggle active-warn"
              onClick={() => onSelectSector("all")}
            >
              <RotateCcw size={12} />
              <span>Clear Sector</span>
            </button>
          )}
        </div>
      </div>

      <div className="canvas-stage">
        <canvas
          ref={canvasRef}
          className="cad-canvas"
          aria-label={`${schematic.display_name} CAD tactical heatmap`}
          onMouseMove={(e) => setHovered(findNearestPoint(e))}
          onMouseLeave={() => setHovered(null)}
          onClick={handleCanvasClick}
        />
        {points.length === 0 && (
          <div className="canvas-empty-overlay">
            <span>No matching telemetry samples under current filter combination.</span>
          </div>
        )}
      </div>

      {/* Hover / Pinned Cluster Inspector Strip */}
      <div className="inspector-strip" data-testid="cluster-inspector">
        {activeInspector ? (
          <>
            <div className="inspector-main">
              <span className="inspector-sector">{activeInspector.sectorLabel}</span>
              <span className="inspector-metric mono">
                {activeInspector.rounds}/{activeInspector.denomRounds} rounds (
                {activeInspector.ratePct}%) · {activeInspector.matches} matches
              </span>
              <span className="inspector-detail">
                {activeInspector.topLabel} · {activeInspector.subLabel}
                {mode === "utility" ? ` · ${activeInspector.casts} casts` : ""}
              </span>
            </div>
            <button
              type="button"
              className="btn-link mono"
              onClick={() =>
                onInspectMatches(
                  activeInspector.gameIndices,
                  `${activeInspector.sectorLabel} — ${activeInspector.topLabel}`
                )
              }
            >
              Provenance ({activeInspector.matches}) →
            </button>
          </>
        ) : (
          <div className="inspector-main">
            <span className="inspector-detail">
              Hover or click any hotspot badge on the CAD blueprint to inspect exact round frequencies and match provenance.
            </span>
          </div>
        )}
      </div>

      <div className="canvas-footnote mono">
        <span>
          {mode === "utility"
            ? "SEMANTICS: GRID supplement interpolated caster origin + aim direction (projectile landings not in GRID feed)."
            : "SEMANTICS: Per-round deduplicated Operator/Odin position (1 sample per player × round × clock bucket)."}
        </span>
        {mode === "utility" && lowRateSharePct > 0 && (
          <span className="lowrate-pill" title="VCT Americas 2025 feeds sample movement at 1 Hz instead of 5 Hz">
            1Hz Low-Rate Share: {lowRateSharePct}%
          </span>
        )}
      </div>
    </div>
  );
};
