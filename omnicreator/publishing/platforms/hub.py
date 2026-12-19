"""[Block (1) Start : Publishing Platforms Hub]"""

from typing import Any, Dict

from omnicreator.publishing.platforms.youtube_api import YouTubeAPI

REGISTRY: Dict[str, Any] = {
    "YouTubeAPI": YouTubeAPI,
    "youtube": YouTubeAPI,
}


def entry_point(api: YouTubeAPI, **payload: Any) -> Dict[str, Any]:
    return api.entry_point(**payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {
        "source": "omnicreator.publishing.platforms.hub",
        "status": status,
        **payload,
    }


""" [Block (1) End : Publishing Platforms Hub]"""
