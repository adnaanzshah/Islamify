from datetime import datetime, timedelta, timezone
from pathlib import Path
from queue import Empty, Queue
import random
import threading
from typing import Any, Dict, List, Optional, Tuple

from bots.base_bot import BaseBot, LogBus, IST
from core.dsa import ScheduleMinHeap, VideoTrie
from core.quran_api import QuranAPI
from core.script_engine import ScriptEngine
from core.seo_engine import SEOEngine
from core.video_engine import OUTPUT_DIR, VideoEngine
from core.youtube_api import YouTubeAPI

AUTO_TOPIC_POOLS: Dict[str, List[Tuple[int, int, str]]] = {
    "peace": [
        (13, 28, "Heart Peace / Remembrance"),
        (94, 5, "Ease After Hardship"),
        (94, 6, "With Hardship Comes Ease"),
        (2, 286, "Allah Does Not Burden Beyond Capacity"),
        (93, 3, "Your Lord Has Not Forsaken You"),
    ],
    "dua": [
        (2, 186, "Allah Is Near to Every Dua"),
        (40, 60, "Call Upon Me & I Will Respond"),
        (3, 8, "Dua for Steadfast Hearts"),
        (20, 114, "Dua for Beneficial Knowledge"),
        (25, 74, "Dua for Righteous Family"),
    ],
    "mercy": [
        (39, 53, "Never Despair of Allah's Mercy"),
        (7, 156, "My Mercy Encompasses All Things"),
        (6, 54, "Allah Has Prescribed Mercy"),
        (1, 3, "Most Gracious, Most Merciful"),
    ],
    "meaning": [
        (1, 2, "Meaning of Alhamdulillah"),
        (112, 1, "Pure Oneness of Allah"),
        (2, 255, "Ayatul Kursi Reflection"),
        (103, 1, "Value of Time"),
        (55, 13, "Which Favors Will You Deny"),
    ],
}


class ScoutBot(BaseBot):
    """Researcher: fetches authenticated Quran ayahs (Uthmani + Sahih + Transliteration)."""

    def __init__(self, quran_api: QuranAPI, log_bus: LogBus) -> None:
        super().__init__("ScoutBot", "Researcher", log_bus, poll_interval=1.5)
        self.quran_api = quran_api
        self.jobs: Queue[Dict[str, Any]] = Queue()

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
        self.fetch_batch(job["surah"], job["start_ayah"], job["count"])


class ScriptBot(BaseBot):
    """Writer: structures narration and scene beats using ScriptEngine."""

    def __init__(self, script_engine: ScriptEngine, log_bus: LogBus) -> None:
        super().__init__("ScriptBot", "Writer", log_bus, poll_interval=1.5)
        self.script_engine = script_engine

    def build_script(
        self, ayah_data: Dict[str, Any], duration: int = 15
    ) -> Dict[str, Any]:
        self.set_state("working", f"Drafting script for {ayah_data['reference']}", 1)
        generated = self.script_engine.generate_narration(ayah_data, duration=duration)
        script = {
            "reference": ayah_data["reference"],
            "intro_text": generated["intro_text"],
            "english_text": generated["english_text"],
            "prompt": generated["prompt"],
            "source": generated["source"],
        }
        self.processed_count += 1
        self.set_state(
            "idle",
            f"Script ready ({generated['source']}) for {ayah_data['reference']}",
            0,
        )
        return script


class SEOBot(BaseBot):
    """Optimizer: generates VidIQ-style title, description, tags, and 0-100 score using X AI guidance."""

    def __init__(self, seo_engine: SEOEngine, log_bus: LogBus) -> None:
        super().__init__("SEOBot", "Optimizer", log_bus, poll_interval=1.5)
        self.seo_engine = seo_engine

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


class UploadBot(BaseBot):
    """Channel Manager: uploads immediately, unlisted, or scheduled with custom UTC/IST gap."""

    def __init__(self, youtube_api: YouTubeAPI, log_bus: LogBus) -> None:
        super().__init__("UploadBot", "Channel Manager", log_bus, poll_interval=2.0)
        self.youtube_api = youtube_api
        self.queue: Queue[Dict[str, Any]] = Queue()

    def enqueue_upload(self, task: Dict[str, Any]) -> None:
        self.queue.put(task)
        self.set_state(
            "queued",
            f"Queued upload: {task.get('title', 'Video')[:32]}",
            self.queue.qsize(),
        )

    def tick(self) -> None:
        try:
            task = self.queue.get_nowait()
        except Empty:
            if self.status != "idle":
                self.set_state("idle", self.last_action, 0)
            return

        remaining = self.queue.qsize()
        title = task["title"]
        video_path = Path(task["path"])
        mode = task.get("mode", "unlisted")
        publish_dt = task.get("publish_at_ist")

        self.set_state("working", f"Uploading: {title[:32]}", remaining + 1)
        self.log(f"Uploading '{title}' (mode={mode})...")

        result = self.youtube_api.upload_video(
            video_path=video_path,
            title=title,
            description=task["description"],
            tags=task.get("tags", []),
            mode=mode,
            publish_at_ist=publish_dt,
            playlist_title=task.get("playlist_title"),
        )
        if result.get("ok"):
            self.processed_count += 1
            msg = f"Uploaded OK -> {result.get('url', '')}"
            if mode == "schedule" and publish_dt:
                msg += f" (Scheduled {publish_dt.astimezone(timezone.utc).strftime('%d/%m/%y %H:%M:%S UTC')})"
            self.log(msg, level="success")
            self.set_state("idle", f"Uploaded {title[:28]}", remaining)
        else:
            self.log(
                f"Upload failed for '{title}': {result.get('error')}", level="error"
            )
            self.set_state(
                "error", f"Failed: {result.get('error', '')[:40]}", remaining
            )


class RenderBot(BaseBot):
    """Video Editor: renders batch queues (1-50 videos) via RTX 3050 h264_nvenc."""

    def __init__(
        self,
        video_engine: VideoEngine,
        quran_api: QuranAPI,
        scout_bot: ScoutBot,
        script_bot: ScriptBot,
        seo_bot: SEOBot,
        upload_bot: UploadBot,
        log_bus: LogBus,
    ) -> None:
        super().__init__("RenderBot", "Video Editor", log_bus, poll_interval=1.0)
        self.video_engine = video_engine
        self.quran_api = quran_api
        self.scout_bot = scout_bot
        self.script_bot = script_bot
        self.seo_bot = seo_bot
        self.upload_bot = upload_bot
        self.queue: Queue[Dict[str, Any]] = Queue()
        self.last_preview: Optional[Dict[str, Any]] = None
        self._preview_lock = threading.Lock()

    @staticmethod
    def _pick_auto_surah_ayah(
        rl_pattern: str, rl_winning_tags: List[str]
    ) -> Tuple[int, int, str]:
        hint_text = (rl_pattern + " " + " ".join(rl_winning_tags)).lower()
        if any(k in hint_text for k in ("dua", "pray", "angel", "ask")):
            pool_key = "dua"
        elif any(
            k in hint_text
            for k in ("peace", "heart", "comfort", "calm", "heal", "difficult")
        ):
            pool_key = "peace"
        elif any(k in hint_text for k in ("mercy", "forgiv", "grace")):
            pool_key = "mercy"
        else:
            pool_key = "meaning"
        return random.choice(AUTO_TOPIC_POOLS[pool_key])

    def enqueue_batch(self, config: Dict[str, Any]) -> Dict[str, Any]:
        generation_mode = str(config.get("generation_mode", "manual")).lower()
        rl_pattern = str(config.get("rl_pattern", "") or "")
        rl_avoid_pattern = str(config.get("rl_avoid_pattern", "") or "")
        rl_winning_tags = list(config.get("rl_winning_tags") or [])

        count = max(1, min(50, int(config.get("count", 1))))
        picked_reason = ""
        if generation_mode == "auto":
            surah, start_ayah, picked_reason = self._pick_auto_surah_ayah(
                rl_pattern, rl_winning_tags
            )
            custom_title = ""
            self.log(
                f"X AI Auto-Pick selected Surah {surah}:{start_ayah} ({picked_reason}).",
                level="info",
            )
        else:
            surah = int(config["surah"])
            start_ayah = int(config["start_ayah"])
            custom_title = config.get("custom_title", "") if count == 1 else ""

        content_type = config.get("content_type", "short")
        width = int(config.get("width", 1080))
        height = int(config.get("height", 1920))
        duration = max(10, int(config.get("duration", 15)))
        strict_duration = bool(config.get("strict_duration", True))
        voice = config.get("voice", "en-US-AndrewNeural")
        reciter = config.get("reciter", "ar.alafasy")
        upload_mode = config.get("upload_mode", "schedule")
        gap_minutes = max(0, int(config.get("gap_minutes", 60)))
        start_utc_str = config.get("start_ist", "")
        auto_upload = bool(config.get("auto_upload", False))

        # Parse start_utc_str strictly as UTC and guard against past timestamps
        base_dt: Optional[datetime] = None
        now_utc = datetime.now(timezone.utc)
        if auto_upload and upload_mode == "schedule":
            if start_utc_str:
                try:
                    parsed_utc = datetime.fromisoformat(start_utc_str).replace(
                        tzinfo=timezone.utc
                    )
                except ValueError:
                    parsed_utc = now_utc + timedelta(minutes=30)
            else:
                parsed_utc = now_utc + timedelta(minutes=30)

            # Never schedule in the past (buffer at least +15 min in the future)
            if parsed_utc <= now_utc + timedelta(minutes=5):
                parsed_utc = now_utc + timedelta(minutes=15)
                self.log(
                    f"Schedule time was in the past; auto-bumped to {parsed_utc.strftime('%d/%m/%y %H:%M:%S UTC')}.",
                    level="warning",
                )
            base_dt = parsed_utc.astimezone(IST)

        ayahs = self.scout_bot.fetch_batch(surah, start_ayah, count)
        for idx, ayah_data in enumerate(ayahs):
            publish_dt = (
                (base_dt + timedelta(minutes=gap_minutes * idx)) if base_dt else None
            )
            job = {
                "ayah_data": ayah_data,
                "content_type": content_type,
                "width": width,
                "height": height,
                "duration": duration,
                "strict_duration": strict_duration,
                "voice": voice,
                "reciter": reciter,
                "upload_mode": upload_mode,
                "publish_at_ist": publish_dt,
                "custom_title": custom_title,
                "auto_upload": auto_upload,
                "rl_pattern": rl_pattern,
                "rl_avoid_pattern": rl_avoid_pattern,
                "rl_winning_tags": rl_winning_tags,
            }
            self.queue.put(job)

        self.set_state("queued", f"Queued {len(ayahs)} item(s)", self.queue.qsize())
        self.log(
            f"Batch queued ({generation_mode.upper()}): {len(ayahs)} {content_type}(s) starting Surah {surah}:{start_ayah}."
        )
        return {
            "queued": len(ayahs),
            "first_ref": ayahs[0]["reference"] if ayahs else "",
            "generation_mode": generation_mode,
            "picked_reason": picked_reason,
        }

    def get_last_preview(self) -> Optional[Dict[str, Any]]:
        with self._preview_lock:
            return dict(self.last_preview) if self.last_preview else None

    def tick(self) -> None:
        try:
            job = self.queue.get_nowait()
        except Empty:
            if self.status == "working":
                self.set_state("idle", self.last_action, 0)
            return

        remaining = self.queue.qsize()
        ayah_data = job["ayah_data"]
        ref = ayah_data["reference"]
        ctype = job["content_type"]

        self.set_state("working", f"Rendering {ctype} {ref}", remaining + 1)
        script = self.script_bot.build_script(ayah_data, duration=job["duration"])
        seo_meta = self.seo_bot.optimize(
            ayah_data,
            content_type=ctype,
            custom_title=job.get("custom_title", ""),
            rl_pattern=job.get("rl_pattern", ""),
            rl_avoid_pattern=job.get("rl_avoid_pattern", ""),
            rl_winning_tags=job.get("rl_winning_tags", []),
        )

        if ctype == "post":
            out_path = self.video_engine.render_post_card(
                ayah_data=ayah_data,
                width=job["width"],
                height=job["height"],
            )
            dur = 0.0
            self.log(f"Rendered Post Card {out_path.name}", level="success")
        else:
            out_path, dur = self.video_engine.render_video(
                ayah_data=ayah_data,
                quran_api=self.quran_api,
                content_type=ctype,
                width=job["width"],
                height=job["height"],
                target_duration=job["duration"],
                strict_duration=job["strict_duration"],
                voice=job["voice"],
                reciter=job["reciter"],
                intro_text=script["intro_text"],
                english_text=script["english_text"],
                progress_cb=lambda msg: self.set_state("working", msg, remaining + 1),
            )
            self.log(f"Rendered {out_path.name} ({dur}s)", level="success")

        preview_obj = {
            "filename": out_path.name,
            "media_type": "image" if ctype == "post" else "video",
            "url": f"/outputs/{out_path.name}",
            "duration": dur,
            "title": seo_meta["title"],
            "description": seo_meta["description"],
            "tags": seo_meta["tags"],
            "seo_score": seo_meta["seo_score"],
            "notes": seo_meta["notes"],
            "reference": ref,
            "surah_name": ayah_data["surah_name"],
        }
        with self._preview_lock:
            self.last_preview = preview_obj

        self.processed_count += 1
        self.set_state("idle", f"Done {out_path.name}", remaining)

        if job.get("auto_upload") and ctype != "post":
            self.upload_bot.enqueue_upload(
                {
                    "path": str(out_path),
                    "title": seo_meta["title"],
                    "description": seo_meta["description"],
                    "tags": seo_meta["tags"],
                    "mode": job["upload_mode"],
                    "publish_at_ist": job.get("publish_at_ist"),
                    "playlist_title": f"Surah {ayah_data['surah_name']} — Islamify",
                }
            )


class SyncBot(BaseBot):
    """Analyst: silent background polling for stats, YouTube list, Trie & future-only MinHeap."""

    def __init__(
        self,
        youtube_api: YouTubeAPI,
        video_trie: VideoTrie,
        schedule_heap: ScheduleMinHeap,
        log_bus: LogBus,
    ) -> None:
        super().__init__("SyncBot", "Analyst", log_bus, poll_interval=45.0)
        self.youtube_api = youtube_api
        self.video_trie = video_trie
        self.schedule_heap = schedule_heap
        self._lock = threading.Lock()
        self.stats: Dict[str, Any] = {
            "connected": False,
            "subscribers": 0,
            "views": 0,
            "videos": 0,
            "title": "Islamify",
        }
        self.videos: List[Dict[str, Any]] = []
        self.last_sync_utc: str = "Never"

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

        trie_items: List[Dict[str, Any]] = []
        for v in videos:
            trie_items.append(
                {
                    "id": v["id"],
                    "title": v["title"],
                    "source": "youtube",
                    "url": v["url"],
                    "status": "scheduled"
                    if v.get("is_scheduled")
                    else v.get("privacy", ""),
                }
            )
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
            next_up = self.schedule_heap.peek()
            return {
                "stats": dict(self.stats),
                "videos": list(self.videos),
                "next_up": next_up,
                "last_sync_utc": self.last_sync_utc,
            }

    def tick(self) -> None:
        self.sync_now()


class StudioOrchestrator:
    """Central manager wiring core engines, DSA structures, and all 6 bots."""

    def __init__(self) -> None:
        self.log_bus = LogBus()
        self.quran_api = QuranAPI()
        self.script_engine = ScriptEngine()
        self.seo_engine = SEOEngine()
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
            scout_bot=self.scout_bot,
            script_bot=self.script_bot,
            seo_bot=self.seo_bot,
            upload_bot=self.upload_bot,
            log_bus=self.log_bus,
        )
        self.sync_bot = SyncBot(
            youtube_api=self.youtube_api,
            video_trie=self.video_trie,
            schedule_heap=self.schedule_heap,
            log_bus=self.log_bus,
        )

        self.all_bots: List[BaseBot] = [
            self.scout_bot,
            self.script_bot,
            self.render_bot,
            self.seo_bot,
            self.upload_bot,
            self.sync_bot,
        ]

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
