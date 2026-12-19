"""Bridge old core/rl_niche_model.py -> omnicreator.intelligence.rl_niche_model."""

from omnicreator.intelligence.hub import (
    FEATURE_NAMES,
    NICHE_OUTLIER_PATTERNS,
    NICHE_QUERIES,
    RLUtils,
    WeeklyRLModelManager,
    extract_meta_features,
)

__all__ = [
    "FEATURE_NAMES",
    "NICHE_OUTLIER_PATTERNS",
    "NICHE_QUERIES",
    "RLUtils",
    "WeeklyRLModelManager",
    "extract_meta_features",
]
