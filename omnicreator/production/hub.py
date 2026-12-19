"""[Block (1) Start : Production Hub]"""

from typing import Any, Dict

from omnicreator.production.video_engine import (
    AVAILABLE_VOICES,
    BROLL_DIR,
    DYNAMIC_SPRITE_DIR,
    OUTPUT_DIR,
    SPRITE_DIR,
    SpriteManager,
    THEME_PALETTES,
    VideoEngine,
)
from omnicreator.production.video_mode_helper import (
    describe_mode_plan,
    get_video_mode,
    list_broll_clips,
    load_channel_config,
)

REGISTRY: Dict[str, Any] = {
    "AVAILABLE_VOICES": AVAILABLE_VOICES,
    "BROLL_DIR": BROLL_DIR,
    "DYNAMIC_SPRITE_DIR": DYNAMIC_SPRITE_DIR,
    "OUTPUT_DIR": OUTPUT_DIR,
    "SPRITE_DIR": SPRITE_DIR,
    "SpriteManager": SpriteManager,
    "THEME_PALETTES": THEME_PALETTES,
    "VideoEngine": VideoEngine,
    "describe_mode_plan": describe_mode_plan,
    "get_video_mode": get_video_mode,
    "list_broll_clips": list_broll_clips,
    "load_channel_config": load_channel_config,
}


def entry_point(engine: VideoEngine, **payload: Any) -> Dict[str, Any]:
    return engine.entry_point(**payload)


def exit_point(**payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.production.hub", "status": "ok", **payload}


""" [Block (1) End : Production Hub]"""
