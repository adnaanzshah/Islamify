from datetime import datetime, timezone
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import cloud_runner
from core.db_store import StudioDBStore


def test_ist_slots_rounded_to_30_min() -> None:
    now_utc = datetime.now(timezone.utc)
    for _ in range(20):
        slots = cloud_runner.build_daily_slots_ist(now_utc)
        assert len(slots) == 3, f"Expected 3 slots, got {len(slots)}"
        for s in slots:
            assert s.minute in (0, 30), f"Slot not rounded to 30 min: {s}"
        assert 10 <= slots[0].hour <= 13, f"Slot 1 out of range: {slots[0]}"
        assert 14 <= slots[1].hour <= 17, f"Slot 2 out of range: {slots[1]}"
        assert 18 <= slots[2].hour <= 21, f"Slot 3 out of range: {slots[2]}"
    print("[PASS] IST 30-min rounded slots (10 AM–10 PM)")


def test_safety_filter() -> None:
    assert (
        cloud_runner.is_content_safe("With every hardship comes ease and mercy.")
        is True
    )
    assert (
        cloud_runner.is_content_safe("Spread peace and kindness to your parents.")
        is True
    )
    assert cloud_runner.is_content_safe("A dark ritual of blood and satan.") is False
    assert (
        cloud_runner.is_content_safe("Destroy the enemy with war and slaughter.")
        is False
    )
    print("[PASS] Content safety filter")


def test_db_store_themes() -> None:
    db = StudioDBStore()
    themes = db.get_themes_lru()
    assert isinstance(themes, list), "get_themes_lru must return a list"
    if themes:
        t = themes[0]
        for key in ("theme_key", "core", "edge", "accent", "text", "sub", "style"):
            assert key in t, f"Missing theme key: {key}"
    print(f"[PASS] SQLite theme_palettes ({len(themes)} theme(s) loaded)")


def test_config_reader() -> None:
    cfg = cloud_runner.read_config()
    for key in (
        "UPLOADS_PER_DAY",
        "UPLOAD_MODE",
        "SCHEDULE_AHEAD_DAYS",
        "SERIES_INDEX",
        "SERIES_NEXT_AYAH",
    ):
        assert key in cfg, f"Missing config key: {key}"
    print("[PASS] studio_config.txt reader")


if __name__ == "__main__":
    test_ist_slots_rounded_to_30_min()
    test_safety_filter()
    test_db_store_themes()
    test_config_reader()
    print("\nALL STUDIO TESTS PASSED.")
