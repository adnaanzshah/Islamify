"""[Block (1) Start : SEOBot]"""

from typing import Any, Dict, List, Optional

from omnicreator.publishing.seo_engine import SEOEngine
from omnicreator.orchestration.base_bot import BaseBot, LogBus


class SEOBot(BaseBot):
    """Optimizer: generates title, description, tags, and score using X AI guidance."""

    def __init__(self, seo_engine: SEOEngine, log_bus: LogBus) -> None:
        super().__init__("SEOBot", "Optimizer", log_bus, poll_interval=1.5)
        self.seo_engine = seo_engine

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        meta = self.optimize(
            ayah_data=payload["ayah_data"],
            content_type=payload.get("content_type", "short"),
            custom_title=payload.get("custom_title", ""),
            rl_pattern=payload.get("rl_pattern", ""),
            rl_avoid_pattern=payload.get("rl_avoid_pattern", ""),
            rl_winning_tags=payload.get("rl_winning_tags"),
        )
        return self.exit_point(**payload, seo_meta=meta)

    def optimize(
        self,
        ayah_data: Dict[str, Any],
        content_type: str = "short",
        custom_title: str = "",
        rl_pattern: str = "",
        rl_avoid_pattern: str = "",
        rl_winning_tags: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        self.set_state("working", f"Scoring SEO for {ayah_data['reference']}", 1)
        meta = self.seo_engine.build_metadata(
            ayah_data,
            content_type=content_type,
            custom_title=custom_title,
            rl_pattern=rl_pattern,
            rl_avoid_pattern=rl_avoid_pattern,
            rl_winning_tags=rl_winning_tags,
        )
        self.processed_count += 1
        self.set_state(
            "idle", f"SEO {meta['seo_score']}/100 for {ayah_data['reference']}", 0
        )
        return meta


""" [Block (1) End : SEOBot]"""
