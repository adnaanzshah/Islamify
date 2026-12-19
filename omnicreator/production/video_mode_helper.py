"""[Block (1) Start : Video Mode Helper]"""

import json
from pathlib import Path
from typing import Any, Dict, List

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_CHANNEL_FILE = BASE_DIR / "channel.txt"
DEFAULT_BROLL_DIR = BASE_DIR / "assets" / "broll"

VALID_MODES = ("native", "hybrid", "broll")


def load_channel_config(channel_file: Path = DEFAULT_CHANNEL_FILE) -> Dict[str, str]:
    """Reads KEY=VALUE pairs from channel.txt into a dictionary."""
    cfg: Dict[str, str] = {}
    if not channel_file.exists():
        return cfg
    for raw_line in channel_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        cfg[key.strip().upper()] = val.strip().strip('"').strip("'")
    return cfg


def get_video_mode(channel_file: Path = DEFAULT_CHANNEL_FILE) -> str:
    """Returns normalized VIDEO_MODE ('native', 'hybrid', or 'broll'), defaulting to 'native'."""
    cfg = load_channel_config(channel_file)
    mode = cfg.get("VIDEO_MODE", "native").strip().lower()
    return mode if mode in VALID_MODES else "native"


def list_broll_clips(broll_dir: Path = DEFAULT_BROLL_DIR) -> List[Path]:
    """Returns sorted available B-roll MP4 files."""
    if not broll_dir.exists():
        return []
    return sorted(
        p for p in broll_dir.glob("*.mp4") if p.is_file() and p.stat().st_size > 0
    )


def describe_mode_plan(channel_file: Path = DEFAULT_CHANNEL_FILE) -> Dict[str, object]:
    """Summarizes active VIDEO_MODE and available B-roll assets."""
    mode = get_video_mode(channel_file)
    clips = list_broll_clips()
    return {
        "channel_file": str(channel_file),
        "video_mode": mode,
        "use_broll": mode in ("hybrid", "broll") and len(clips) > 0,
        "broll_clip_count": len(clips),
        "broll_clips": [c.name for c in clips],
    }


def entry_point(**payload: Any) -> Dict[str, Any]:
    """Standardized input gate (select *)."""
    ch_file = Path(payload.get("channel_file", DEFAULT_CHANNEL_FILE))
    return exit_point(**describe_mode_plan(ch_file), **payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    """Standardized output gate (select *)."""
    return {
        "source": "omnicreator.production.video_mode_helper",
        "status": status,
        **payload,
    }


if __name__ == "__main__":
    print(json.dumps(describe_mode_plan(), indent=2))
""" [Block (1) End : Video Mode Helper]"""
