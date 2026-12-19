"""[Block (1) Start : Islamify Domain Hub]"""

from typing import Any, Dict

from omnicreator.content.domains.islamify.quran_api import (
    AUTHENTIC_RECITERS,
    BISMILLAH_PATTERNS,
    QuranAPI,
    SURAH_NAMES,
)

REGISTRY: Dict[str, Any] = {
    "AUTHENTIC_RECITERS": AUTHENTIC_RECITERS,
    "BISMILLAH_PATTERNS": BISMILLAH_PATTERNS,
    "QuranAPI": QuranAPI,
    "SURAH_NAMES": SURAH_NAMES,
}


def entry_point(api: QuranAPI, **payload: Any) -> Dict[str, Any]:
    return api.entry_point(**payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {
        "source": "omnicreator.content.domains.islamify.hub",
        "status": status,
        **payload,
    }


""" [Block (1) End : Islamify Domain Hub]"""
