"""[Block (1) Start : Intelligence Hub]"""

from typing import Any, Dict

from omnicreator.intelligence.modules import (
    AudioLoudnessModule,
    CaptionSyncModule,
    ChapterBuilderModule,
    HashtagOptimizerModule,
    HookLabModule,
    ModuleUtils,
    ModulesRegistry,
    ReinforcementLearningModule,
    SafeContentGuardModule,
    SchedulerGuardModule,
    StudioModule,
    ThumbnailForgeModule,
    TubeBuddyTagsModule,
    VelocityTrackerModule,
    VidIQSEOModule,
)
from omnicreator.intelligence.rl_niche_model import (
    FEATURE_NAMES,
    NICHE_OUTLIER_PATTERNS,
    NICHE_QUERIES,
    RLUtils,
    WeeklyRLModelManager,
    extract_meta_features,
)
from omnicreator.intelligence.script_engine import MASTER_PROMPT_TEMPLATE, ScriptEngine
from omnicreator.intelligence.studio_intel import StudioIntelEngine

REGISTRY: Dict[str, Any] = {
    "AudioLoudnessModule": AudioLoudnessModule,
    "CaptionSyncModule": CaptionSyncModule,
    "ChapterBuilderModule": ChapterBuilderModule,
    "FEATURE_NAMES": FEATURE_NAMES,
    "HashtagOptimizerModule": HashtagOptimizerModule,
    "HookLabModule": HookLabModule,
    "MASTER_PROMPT_TEMPLATE": MASTER_PROMPT_TEMPLATE,
    "ModuleUtils": ModuleUtils,
    "ModulesRegistry": ModulesRegistry,
    "NICHE_OUTLIER_PATTERNS": NICHE_OUTLIER_PATTERNS,
    "NICHE_QUERIES": NICHE_QUERIES,
    "RLUtils": RLUtils,
    "ReinforcementLearningModule": ReinforcementLearningModule,
    "SafeContentGuardModule": SafeContentGuardModule,
    "SchedulerGuardModule": SchedulerGuardModule,
    "ScriptEngine": ScriptEngine,
    "StudioIntelEngine": StudioIntelEngine,
    "StudioModule": StudioModule,
    "ThumbnailForgeModule": ThumbnailForgeModule,
    "TubeBuddyTagsModule": TubeBuddyTagsModule,
    "VelocityTrackerModule": VelocityTrackerModule,
    "VidIQSEOModule": VidIQSEOModule,
    "WeeklyRLModelManager": WeeklyRLModelManager,
    "extract_meta_features": extract_meta_features,
}


def entry_point(target: Any, **payload: Any) -> Dict[str, Any]:
    if hasattr(target, "entry_point"):
        return target.entry_point(**payload)
    return exit_point(**payload)


def exit_point(status: str = "ok", **payload: Any) -> Dict[str, Any]:
    return {"source": "omnicreator.intelligence.hub", "status": status, **payload}


""" [Block (1) End : Intelligence Hub]"""
