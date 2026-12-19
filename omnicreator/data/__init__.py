"""[Block (1) Start : Data Hub]"""

from typing import Any, Dict

from omnicreator.data.db_store import (
    ALL_114_SURAHS_BY_LENGTH,
    CAP_MB,
    DB_PATH,
    HARD_LIMIT_MB,
    StudioDBStore,
)

REGISTRY: Dict[str, Any] = {
    "ALL_114_SURAHS_BY_LENGTH": ALL_114_SURAHS_BY_LENGTH,
    "CAP_MB": CAP_MB,
    "DB_PATH": DB_PATH,
    "HARD_LIMIT_MB": HARD_LIMIT_MB,
    "StudioDBStore": StudioDBStore,
}


def entry_point(store: StudioDBStore, **payload: Any) -> Dict[str, Any]:
    return store.entry_point(**payload)


def exit_point(**payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.data.hub", "status": "ok", **payload}


""" [Block (1) End : Data Hub]"""
