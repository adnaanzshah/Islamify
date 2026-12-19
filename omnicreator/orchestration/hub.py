"""[Block (1) Start : Orchestration Hub (Clean Entry/Exit Registry)]"""

from typing import Any, Dict

from omnicreator.orchestration.base_bot import (
    BaseBot,
    BotContext,
    BotUtils,
    IST,
    LogBus,
)
from omnicreator.orchestration.orchestrator import StudioOrchestrator
from omnicreator.orchestration.render_bot import RenderBot
from omnicreator.orchestration.scout_bot import ScoutBot
from omnicreator.orchestration.script_bot import ScriptBot
from omnicreator.orchestration.seo_bot import SEOBot
from omnicreator.orchestration.sync_bot import SyncBot
from omnicreator.orchestration.upload_bot import UploadBot

REGISTRY: Dict[str, Any] = {
    "IST": IST,
    "BotUtils": BotUtils,
    "LogBus": LogBus,
    "BotContext": BotContext,
    "BaseBot": BaseBot,
    "ScoutBot": ScoutBot,
    "ScriptBot": ScriptBot,
    "SEOBot": SEOBot,
    "UploadBot": UploadBot,
    "RenderBot": RenderBot,
    "SyncBot": SyncBot,
    "StudioOrchestrator": StudioOrchestrator,
}


def entry_point(orchestrator: StudioOrchestrator, **payload: Any) -> Dict[str, Any]:
    """Single clean folder entry gate (select *)."""
    return orchestrator.entry_point(**payload)


def exit_point(**payload: Any) -> Dict[str, Any]:
    """Single clean folder exit gate (select *)."""
    return BotUtils.make_packet("orchestration.hub", **payload)


""" [Block (1) End : Orchestration Hub (Clean Entry/Exit Registry)]"""
