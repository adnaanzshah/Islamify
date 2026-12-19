"""[Block (1) Start : Storage Hub]"""

from typing import Any, Dict

from omnicreator.storage.storage_manager import DynamicStorageManager, TOTAL_BUDGET_MB

REGISTRY: Dict[str, Any] = {
    "DynamicStorageManager": DynamicStorageManager,
    "TOTAL_BUDGET_MB": TOTAL_BUDGET_MB,
}


def entry_point(manager: DynamicStorageManager, **payload: Any) -> Dict[str, Any]:
    return manager.entry_point(**payload)


def exit_point(**payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.storage.hub", "status": "ok", **payload}


""" [Block (1) End : Storage Hub]"""
