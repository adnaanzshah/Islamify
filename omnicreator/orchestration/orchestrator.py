"""[Block (1) Start : StudioOrchestrator]"""

from typing import Any, Dict, List, Optional

from omnicreator.content.domains.islamify.hub import QuranAPI
from omnicreator.core.hub import ScheduleMinHeap, VideoTrie
from omnicreator.data.hub import StudioDBStore
from omnicreator.intelligence.script_engine import ScriptEngine
from omnicreator.orchestration.base_bot import BaseBot, BotContext, BotUtils, LogBus
from omnicreator.orchestration.render_bot import RenderBot
from omnicreator.orchestration.scout_bot import ScoutBot
from omnicreator.orchestration.script_bot import ScriptBot
from omnicreator.orchestration.seo_bot import SEOBot
from omnicreator.orchestration.sync_bot import SyncBot
from omnicreator.orchestration.upload_bot import UploadBot
from omnicreator.production.hub import VideoEngine
from omnicreator.publishing.hub import SEOEngine
from omnicreator.publishing.platforms.hub import YouTubeAPI


class StudioOrchestrator:
    """Central orchestrator wiring core engines, DB store, DSA structures, and all 6 bots."""

    def __init__(
        self,
        context: Optional[BotContext] = None,
        db_store: Optional[StudioDBStore] = None,
    ) -> None:
        self.context = context or BotContext()
        self.db_store = db_store or StudioDBStore()
        self.log_bus = LogBus()
        self.quran_api = QuranAPI()
        self.script_engine = ScriptEngine()
        self.seo_engine = SEOEngine(
            channel_name=self.context.channel_name,
            channel_handle=self.context.channel_handle,
        )
        self.video_engine = VideoEngine()
        self.youtube_api = YouTubeAPI()

        self.video_trie = VideoTrie()
        self.schedule_heap = ScheduleMinHeap()

        self.scout_bot = ScoutBot(self.quran_api, self.log_bus)
        self.script_bot = ScriptBot(self.script_engine, self.log_bus)
        self.seo_bot = SEOBot(self.seo_engine, self.log_bus)
        self.upload_bot = UploadBot(self.youtube_api, self.log_bus)
        self.render_bot = RenderBot(
            video_engine=self.video_engine,
            quran_api=self.quran_api,
            db_store=self.db_store,
            fetch_batch_fn=self.scout_bot.fetch_batch,
            build_script_fn=self.script_bot.build_script,
            optimize_seo_fn=self.seo_bot.optimize,
            enqueue_upload_fn=self.upload_bot.enqueue_upload,
            log_bus=self.log_bus,
            context=self.context,
        )
        self.sync_bot = SyncBot(
            youtube_api=self.youtube_api,
            video_trie=self.video_trie,
            schedule_heap=self.schedule_heap,
            log_bus=self.log_bus,
            context=self.context,
        )

        self.all_bots: List[BaseBot] = [
            self.scout_bot,
            self.script_bot,
            self.render_bot,
            self.seo_bot,
            self.upload_bot,
            self.sync_bot,
        ]

    def entry_point(self, target: str = "team", **payload: Any) -> Dict[str, Any]:
        """Folder-level entry gate (select *): routes payload to any bot by name."""
        bot_map = {b.bot_name.lower(): b for b in self.all_bots}
        bot = bot_map.get(target.lower())
        if bot is not None:
            return self.exit_point(**bot.entry_point(**payload))
        return self.exit_point(team=self.get_team_snapshot(), **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        """Folder-level exit gate (select *)."""
        return BotUtils.make_packet("orchestration", status=status, **payload)

    def start_all(self) -> None:
        try:
            self.sync_bot.sync_now()
        except Exception:
            pass
        for bot in self.all_bots:
            if not bot.is_alive():
                bot.start()

    def stop_all(self) -> None:
        for bot in self.all_bots:
            bot.stop()

    def get_team_snapshot(self) -> List[Dict[str, Any]]:
        return [bot.snapshot() for bot in self.all_bots]


""" [Block (1) End : StudioOrchestrator]"""
