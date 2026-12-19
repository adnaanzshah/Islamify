"""[Block (1) Start : Publishing Hub]"""

from typing import Any, Dict

from omnicreator.publishing.platforms.youtube_api import YouTubeAPI
from omnicreator.publishing.seo_engine import SEOEngine

REGISTRY: Dict[str, Any] = {
    "SEOEngine": SEOEngine,
    "YouTubeAPI": YouTubeAPI,
    "youtube": YouTubeAPI,
}


def entry_point(target: Any = None, **payload: Any) -> Dict[str, Any]:
    if target is not None and hasattr(target, "entry_point"):
        return target.entry_point(**payload)
    return exit_point(**payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.publishing.hub", "status": status, **payload}


""" [Block (1) End : Publishing Hub]"""
