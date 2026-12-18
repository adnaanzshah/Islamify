"""Bridge old core/storage_manager.py -> omnicreator.storage.storage_manager."""

from omnicreator.storage.hub import DynamicStorageManager, TOTAL_BUDGET_MB

__all__ = ["DynamicStorageManager", "TOTAL_BUDGET_MB"]
