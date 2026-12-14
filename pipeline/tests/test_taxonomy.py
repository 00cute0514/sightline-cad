"""Unit tests for Cloud9 priority VALORANT ability taxonomy and clock buckets."""

from __future__ import annotations

import pytest

from pipeline.taxonomy import (
    TIER_ORDER,
    classify_ability,
    classify_clock_bucket,
    format_agent_name,
    normalize_weapon_name,
)


def test_placeable_tier_is_first_priority() -> None:
    assert TIER_ORDER[0] == "placeable"
    required_placeables = [
        "trapwire",
        "spycam",
        "alarmbot",
        "turret",
        "nanoswarm",
        "shear",
        "arc-rose",
        "razorvine",
        "trademark",
        "sonic-sensor",
    ]
    for ab in required_placeables:
        meta = classify_ability(ab)
        assert meta.tier == "placeable", f"Expected {ab} to be placeable, got {meta.tier}"
        assert meta.is_sentinel_placeable is True


def test_other_core_tiers_classified_accurately() -> None:
    assert classify_ability("recon-bolt").tier == "recon"
    assert classify_ability("haunt").tier == "recon"
    assert classify_ability("stealth-drone").tier == "recon"
    assert classify_ability("dark-cover").tier == "smoke"
    assert classify_ability("toxic-screen").tier == "smoke"
    assert classify_ability("snake-bite").tier == "stall"
    assert classify_ability("guided-salvo").tier == "stall"
    assert classify_ability("flashpoint").tier == "flash"
    assert classify_ability("paranoia").tier == "flash"


def test_heuristic_fallback_for_new_agent_abilities() -> None:
    assert classify_ability("custom-trip-mine").tier == "placeable"
    assert classify_ability("pulse-recon-scan").tier == "recon"
    assert classify_ability("unknown-void-smoke").tier == "smoke"
    assert classify_ability(None).ability_id == "unknown"


@pytest.mark.parametrize(
    ("elapsed", "expected"),
    [
        (-15.0, "pre_round"),
        (-0.01, "pre_round"),
        (0.0, "0-20s"),
        (19.99, "0-20s"),
        (20.0, "20-40s"),
        (39.99, "20-40s"),
        (40.0, "40s+"),
        (95.2, "40s+"),
    ],
)
def test_clock_bucket_boundaries(elapsed: float, expected: str) -> None:
    assert classify_clock_bucket(elapsed) == expected


def test_weapon_and_agent_normalization() -> None:
    assert normalize_weapon_name("Operator") == "operator"
    assert normalize_weapon_name("odin") == "odin"
    assert normalize_weapon_name("Vandal") is None
    assert normalize_weapon_name(None) is None
    assert format_agent_name("kay/o") == "KAY/O"
    assert format_agent_name("cypher") == "Cypher"
