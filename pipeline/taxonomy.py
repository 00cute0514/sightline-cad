"""VALORANT ability taxonomy, clock bucketing, and heavy weapon definitions.

Prioritizes Cloud9 coaching tiers with Sentinel placeable utility first,
followed by Recon, Smoke, Reactive Stall, Flash, and Mobility.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

TIER_ORDER: Final[tuple[str, ...]] = (
    "placeable",
    "recon",
    "smoke",
    "stall",
    "flash",
    "mobility",
)

COACH_FILTER_TIERS: Final[tuple[str, ...]] = (
    "placeable",
    "recon",
    "smoke",
    "stall",
    "flash",
)

TIER_LABELS: Final[dict[str, str]] = {
    "placeable": "Placeable Utility (Tier 1)",
    "recon": "Recon & Info",
    "smoke": "Vision Denial / Smokes",
    "stall": "Reactive Stall / Area Denial",
    "flash": "Flash & Blind",
    "mobility": "Mobility / Entry",
}

CLOUD9_TEAM_IDS: Final[frozenset[str]] = frozenset({"79", "3429"})

TRACKED_WEAPONS: Final[tuple[str, ...]] = ("operator", "odin")

CLOCK_BUCKETS: Final[tuple[str, ...]] = (
    "pre_round",
    "0-20s",
    "20-40s",
    "40s+",
)

OPERATOR_CLOCK_BUCKETS: Final[tuple[str, ...]] = (
    "0-20s",
    "20-40s",
    "40s+",
)


@dataclass(frozen=True, slots=True)
class AbilityMeta:
    """Normalized metadata for a GRID VALORANT ability identifier."""

    ability_id: str
    display_name: str
    tier: str
    is_sentinel_placeable: bool = False


_PLACEABLE_ABILITIES: Final[dict[str, str]] = {
    # Cypher
    "trapwire": "Trapwire",
    "spycam": "Spycam",
    "cyber-cage": "Cyber Cage",
    # Killjoy
    "turret": "Turret",
    "alarmbot": "Alarmbot",
    "nanoswarm": "Nanoswarm",
    "lockdown": "Lockdown",
    # Vyse
    "shear": "Shear",
    "arc-rose": "Arc Rose",
    "razorvine": "Razorvine",
    # Chamber
    "trademark": "Trademark",
    "rendezvous": "Rendezvous",
    # Deadlock
    "sonic-sensor": "Sonic Sensor",
    "barrier-mesh": "Barrier Mesh",
    # Sage
    "barrier-orb": "Barrier Orb",
}

_RECON_ABILITIES: Final[dict[str, str]] = {
    "recon-bolt": "Recon Bolt",
    "owl-drone": "Owl Drone",
    "haunt": "Haunt",
    "prowler": "Prowler",
    "trailblazer": "Trailblazer",
    "seekers": "Seekers",
    "zero-point": "ZERO/point",
    "stealth-drone": "Stealth Drone",
    "dizzy": "Dizzy",
    "wingman": "Wingman",
    "thrash": "Thrash",
    "fakeout": "Fakeout",
    "neural-theft": "Neural Theft",
}

_SMOKE_ABILITIES: Final[dict[str, str]] = {
    "dark-cover": "Dark Cover",
    "stars": "Astral Star",
    "nebula-dissipate": "Nebula / Dissipate",
    "toxic-screen": "Toxic Screen",
    "poison-cloud": "Poison Cloud",
    "viper's-pit": "Viper's Pit",
    "sky-smoke": "Sky Smoke",
    "ruse": "Ruse",
    "high-tide": "High Tide",
    "cascade": "Cascade",
    "cove": "Cove",
    "cloudburst": "Cloudburst",
    "blaze": "Blaze",
    "fast-lane": "Fast Lane",
}

_STALL_ABILITIES: Final[dict[str, str]] = {
    "snake-bite": "Snake Bite",
    "incendiary": "Incendiary",
    "orbital-strike": "Orbital Strike",
    "frag-ment": "FRAG/ment",
    "paint-shells": "Paint Shells",
    "boom-bot": "Boom Bot",
    "guided-salvo": "Guided Salvo",
    "special-delivery": "Special Delivery",
    "armageddon": "Armageddon",
    "gravnet": "GravNet",
    "slow-orb": "Slow Orb",
    "seize": "Seize",
    "gravity-well": "Gravity Well",
    "nova-pulse": "Nova Pulse",
    "fault-line": "Fault Line",
    "aftershock": "Aftershock",
    "rolling-thunder": "Rolling Thunder",
    "meddle": "Meddle",
    "mosh-pit": "Mosh Pit",
    "hot-hands": "Hot Hands",
    "shock-bolt": "Shock Bolt",
    "hunter's-fury": "Hunter's Fury",
    "saturate": "Saturate",
    "convergent-paths": "Convergent Paths",
    "relay-bolt": "Relay Bolt",
    "reckoning": "Reckoning",
    "storm-surge": "Storm Surge",
    "undercut": "Undercut",
    "contingency": "Contingency",
    "steel-garden": "Steel Garden",
    "nightfall": "Nightfall",
    "annihilation": "Annihilation",
    "null-cmd": "NULL/cmd",
}

_FLASH_ABILITIES: Final[dict[str, str]] = {
    "flashpoint": "Flashpoint",
    "paranoia": "Paranoia",
    "guiding-light": "Guiding Light",
    "flash-drive": "FLASH/drive",
    "blindside": "Blindside",
    "curveball": "Curveball",
    "leer": "Leer",
}

_MOBILITY_ABILITIES: Final[dict[str, str]] = {
    "tailwind": "Tailwind",
    "updraft": "Updraft",
    "blast-pack": "Blast Pack",
    "showstopper": "Showstopper",
    "shrouded-step": "Shrouded Step",
    "from-the-shadows": "From the Shadows",
    "high-gear": "High Gear",
    "gatecrash": "Gatecrash",
    "dimensional-drift": "Dimensional Drift",
    "light-speed": "Light Speed",
    "refract": "Refract",
    "stim-beacon": "Stim Beacon",
    "headhunter": "Headhunter",
    "double-tap": "Double Tap",
    "kill-contract": "Kill Contract",
    "devour": "Devour",
    "dismiss": "Dismiss",
    "healing-orb": "Healing Orb",
    "resurrection": "Resurrection",
    "regrowth": "Regrowth",
    "pick-me-up": "Pick-Me-Up",
    "not-dead-yet": "Not Dead Yet",
}


def _build_registry() -> dict[str, AbilityMeta]:
    registry: dict[str, AbilityMeta] = {}
    groups: list[tuple[str, dict[str, str], bool]] = [
        ("placeable", _PLACEABLE_ABILITIES, True),
        ("recon", _RECON_ABILITIES, False),
        ("smoke", _SMOKE_ABILITIES, False),
        ("stall", _STALL_ABILITIES, False),
        ("flash", _FLASH_ABILITIES, False),
        ("mobility", _MOBILITY_ABILITIES, False),
    ]
    for tier, mapping, is_placeable in groups:
        for ab_id, label in mapping.items():
            registry[ab_id] = AbilityMeta(
                ability_id=ab_id,
                display_name=label,
                tier=tier,
                is_sentinel_placeable=is_placeable,
            )
    return registry


ABILITY_REGISTRY: Final[dict[str, AbilityMeta]] = _build_registry()


def classify_ability(ability_id: str | None) -> AbilityMeta:
    """Classify a GRID ability identifier into Cloud9 priority tiers."""
    if not ability_id:
        return AbilityMeta("unknown", "Unknown Ability", "mobility", False)
    normalized = ability_id.strip().lower()
    if normalized in ABILITY_REGISTRY:
        return ABILITY_REGISTRY[normalized]

    # Heuristic fallback for newly released agents/abilities (e.g. Veto, Miks)
    display = normalized.replace("-", " ").title()
    if any(k in normalized for k in ("trap", "turret", "wire", "trip", "sensor", "wall", "barrier", "mine", "cam")):
        return AbilityMeta(normalized, display, "placeable", True)
    if any(k in normalized for k in ("recon", "drone", "scan", "reveal", "hawk", "scout", "eye")):
        return AbilityMeta(normalized, display, "recon", False)
    if any(k in normalized for k in ("smoke", "screen", "cloud", "veil", "mist", "nebula")):
        return AbilityMeta(normalized, display, "smoke", False)
    if any(k in normalized for k in ("flash", "blind", "glare", "curve")):
        return AbilityMeta(normalized, display, "flash", False)
    stall_keywords = (
        "molly", "nade", "grenade", "swarm", "stun", "concuss", "slow", "tether", "salvo"
    )
    if any(k in normalized for k in stall_keywords):
        return AbilityMeta(normalized, display, "stall", False)
    return AbilityMeta(normalized, display, "mobility", False)


def classify_clock_bucket(elapsed_sec: float) -> str:
    """Map elapsed live-round seconds (since freezetime end) to a tactical bucket."""
    if elapsed_sec < 0.0:
        return "pre_round"
    if elapsed_sec < 20.0:
        return "0-20s"
    if elapsed_sec < 40.0:
        return "20-40s"
    return "40s+"


def normalize_weapon_name(raw_name: str | None) -> str | None:
    """Return tracked canonical weapon id ('operator' or 'odin') if matched."""
    if not raw_name:
        return None
    low = raw_name.strip().lower()
    if low == "operator":
        return "operator"
    if low == "odin":
        return "odin"
    return None


def format_agent_name(agent_id: str | None) -> str:
    """Format GRID character id into clean display name."""
    if not agent_id:
        return "Unknown"
    low = agent_id.strip().lower()
    if low == "kay/o":
        return "KAY/O"
    return low.title()
