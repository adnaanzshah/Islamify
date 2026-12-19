"""[Block (1) Start : SyncBot]"""

from datetime import datetime, timezone
import threading
from typing import Any, Dict, List, Optional

from omnicreator.core.dsa import ScheduleMinHeap, VideoTrie
from omnicreator.production.video_engine import OUTPUT_DIR
from omnicreator.publishing.platforms.youtube_api import YouTubeAPI
from omnicreator.orchestration.base_bot import BaseBot, BotContext, LogBus


class SyncBot(BaseBot):
    """Analyst: silent background polling for stats, YouTube list, Trie & future-only MinHeap."""

    def __init__(
        self,
        youtube_api: YouTubeAPI,
        video_trie: VideoTrie,
        schedule_heap: ScheduleMinHeap,
        log_bus: LogBus,
        context: Optional[BotContext] = None,
    ) -> None:
        super().__init__("SyncBot", "Analyst", log_bus, poll_interval=45.0)
        self.youtube_api = youtube_api
        self.video_trie = video_trie
        self.schedule_heap = schedule_heap
        self.context = context or BotContext()
        self._lock = threading.Lock()
        self.stats: Dict[str, Any] = {
            "connected": False,
            "subscribers": 0,
            "views": 0,
            "videos": 0,
            "title": self.context.channel_name,
        }
        self.videos: List[Dict[str, Any]] = []
        self.last_sync_utc: str = "Never"

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        return self.exit_point(**payload, **self.sync_now())

    def sync_now(self) -> Dict[str, Any]:
        self.set_state("working", "Syncing YouTube & local renders...", 1)
        stats = self.youtube_api.get_channel_stats()
        videos = self.youtube_api.list_videos(max_results=50)
        now_utc = datetime.now(timezone.utc)

        self.schedule_heap.clear()
        for v in videos:
            if v.get("is_scheduled") and v.get("publish_at"):
                try:
                    dt = datetime.fromisoformat(v["publish_at"].replace("Z", "+00:00"))
                    if dt > now_utc:
                        self.schedule_heap.push(dt.timestamp(), v["id"], v)
                except ValueError:
                    pass

        trie_items: List[Dict[str, Any]] = [
            {
                "id": v["id"],
                "title": v["title"],
                "source": "youtube",
                "url": v["url"],
                "status": "scheduled"
                if v.get("is_scheduled")
                else v.get("privacy", ""),
            }
            for v in videos
        ]
        if OUTPUT_DIR.exists():
            for f in sorted(
                OUTPUT_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True
            ):
                if f.suffix.lower() in (".mp4", ".png"):
                    trie_items.append(
                        {
                            "id": f.name,
                            "title": f.name,
                            "source": "local",
                            "url": f"/outputs/{f.name}",
                            "status": "local",
                        }
                    )
        self.video_trie.bulk_load(trie_items)

        with self._lock:
            self.stats = stats
            self.videos = videos
            self.last_sync_utc = now_utc.strftime("%H:%M:%S UTC")

        self.processed_count += 1
        self.set_state("idle", f"Synced ({len(videos)} YT videos)", 0)
        return self.get_cached_state()

    def get_cached_state(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "stats": dict(self.stats),
                "videos": list(self.videos),
                "next_up": self.schedule_heap.peek(),
                "last_sync_utc": self.last_sync_utc,
            }

    def tick(self) -> None:
        self.sync_now()


""" [Block (1) End : SyncBot]"""
