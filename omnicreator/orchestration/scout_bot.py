"""[Block (1) Start : ScoutBot]"""

from queue import Empty, Queue
from typing import Any, Dict, List

from omnicreator.content.domains.islamify.quran_api import QuranAPI
from omnicreator.orchestration.base_bot import BaseBot, LogBus


class ScoutBot(BaseBot):
    """Researcher: fetches authenticated content items via domain API."""

    def __init__(self, quran_api: QuranAPI, log_bus: LogBus) -> None:
        super().__init__("ScoutBot", "Researcher", log_bus, poll_interval=1.5)
        self.quran_api = quran_api
        self.jobs: Queue[Dict[str, Any]] = Queue()

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        items = self.fetch_batch(
            int(payload["surah"]),
            int(payload["start_ayah"]),
            int(payload.get("count", 1)),
        )
        return self.exit_point(**payload, items=items)

    def fetch_batch(
        self, surah: int, start_ayah: int, count: int
    ) -> List[Dict[str, Any]]:
        self.set_state(
            "working", f"Fetching Surah {surah}:{start_ayah} (+{count})", count
        )
        items = self.quran_api.get_ayah_range(surah, start_ayah, count)
        self.processed_count += len(items)
        self.set_state("idle", f"Fetched {len(items)} ayah(s) from Surah {surah}", 0)
        self.log(
            f"Scouted {len(items)} authentic ayah(s) starting at {surah}:{start_ayah}."
        )
        return items

    def tick(self) -> None:
        try:
            job = self.jobs.get_nowait()
        except Empty:
            return
        self.entry_point(**job)


""" [Block (1) End : ScoutBot]"""
