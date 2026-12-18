"""Bridge old core/video_engine.py -> omnicreator.production.video_engine."""

from omnicreator.production.hub import (
    AVAILABLE_VOICES,
    BROLL_DIR,
    DYNAMIC_SPRITE_DIR,
    OUTPUT_DIR,
    SPRITE_DIR,
    SpriteManager,
    THEME_PALETTES,
    VideoEngine,
)

__all__ = [
    "AVAILABLE_VOICES",
    "BROLL_DIR",
    "DYNAMIC_SPRITE_DIR",
    "OUTPUT_DIR",
    "SPRITE_DIR",
    "SpriteManager",
    "THEME_PALETTES",
    "VideoEngine",
]
