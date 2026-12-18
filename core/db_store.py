"""Bridge old core/db_store.py -> omnicreator.data.db_store."""

from omnicreator.data.hub import (
    ALL_114_SURAHS_BY_LENGTH,
    CAP_MB,
    DB_PATH,
    HARD_LIMIT_MB,
    StudioDBStore,
)

__all__ = [
    "ALL_114_SURAHS_BY_LENGTH",
    "CAP_MB",
    "DB_PATH",
    "HARD_LIMIT_MB",
    "StudioDBStore",
]
