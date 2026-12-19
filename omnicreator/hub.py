"""[Block (1) Start : OmniCreator Root Engine Hub]"""

from typing import Any, Dict

from omnicreator.content import hub as content_hub
from omnicreator.core import hub as core_hub
from omnicreator.data import hub as data_hub
from omnicreator.integrations import hub as integrations_hub
from omnicreator.intelligence import hub as intelligence_hub
from omnicreator.orchestration import hub as orchestration_hub
from omnicreator.production import hub as production_hub
from omnicreator.publishing import hub as publishing_hub
from omnicreator.runner import hub as runner_hub
from omnicreator.storage import hub as storage_hub
from omnicreator.testing import hub as testing_hub

REGISTRY: Dict[str, Any] = {
    "content": content_hub,
    "core": core_hub,
    "data": data_hub,
    "integrations": integrations_hub,
    "intelligence": intelligence_hub,
    "orchestration": orchestration_hub,
    "production": production_hub,
    "publishing": publishing_hub,
    "runner": runner_hub,
    "storage": storage_hub,
    "testing": testing_hub,
}


def entry_point(subsystem: str = "", **payload: Any) -> Dict[str, Any]:
    """Root engine entry gate (select *): routes to any subsystem hub."""
    if not subsystem:
        return exit_point(subsystems=list(REGISTRY.keys()), **payload)
    hub = REGISTRY.get(subsystem.lower())
    if hub is None:
        return exit_point(
            status="error", error=f"Unknown subsystem: {subsystem}", **payload
        )
    return exit_point(
        subsystem=subsystem,
        exports=list(getattr(hub, "REGISTRY", {}).keys()),
        **payload,
    )


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    """Root engine exit gate (select *)."""
    return {"source": "omnicreator.hub", "status": status, **payload}


""" [Block (1) End : OmniCreator Root Engine Hub]"""
