"""[Block (1) Start : Production Hub]"""

from typing import Any, Dict

from omnicreator.production.motion_25d import build_25d_zoompan_filter
from omnicreator.production.physics_25d import PhysicsField25D, PhysicsNode3D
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
from sandbox_prompt import (
    generate_media,
    generate_with_fallback,
    resolve_content_format,
)

REGISTRY: Dict[str, Any] = {
    "AVAILABLE_VOICES": AVAILABLE_VOICES,
    "BROLL_DIR": BROLL_DIR,
    "DYNAMIC_SPRITE_DIR": DYNAMIC_SPRITE_DIR,
    "OUTPUT_DIR": OUTPUT_DIR,
    "PhysicsField25D": PhysicsField25D,
    "PhysicsNode3D": PhysicsNode3D,
    "SPRITE_DIR": SPRITE_DIR,
    "SpriteManager": SpriteManager,
    "THEME_PALETTES": THEME_PALETTES,
    "VideoEngine": VideoEngine,
    "build_25d_zoompan_filter": build_25d_zoompan_filter,
    "describe_mode_plan": describe_mode_plan,
    "generate_media": generate_media,
    "generate_with_fallback": generate_with_fallback,
    "get_video_mode": get_video_mode,
    "list_broll_clips": list_broll_clips,
    "load_channel_config": load_channel_config,
    "resolve_content_format": resolve_content_format,
}


def entry_point(engine: VideoEngine = None, **payload: Any) -> Dict[str, Any]:
    if "prompt" in payload:
        content_type = payload.get("content_type", "short")
        domain = payload.get("domain", "general")
        out_path = generate_with_fallback(
            prompt=str(payload["prompt"]),
            content_type=str(content_type),
            domain=str(domain),
        )
        return exit_point(output_path=str(out_path), content_type=content_type)
    if engine is not None and hasattr(engine, "entry_point"):
        return engine.entry_point(**payload)
    return exit_point(**payload)


def exit_point(**payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.production.hub", "status": "ok", **payload}


""" [Block (1) End : Production Hub]"""
