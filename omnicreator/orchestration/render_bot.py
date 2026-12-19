"""[Block (1) Start : RenderBot Setup & Dynamic DB Topic Picker]"""

from datetime import datetime, timedelta, timezone
from queue import Empty, Queue
import random
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple

from omnicreator.data.db_store import StudioDBStore
from omnicreator.content.domains.islamify.quran_api import QuranAPI
from omnicreator.production.video_engine import VideoEngine
from omnicreator.orchestration.base_bot import BaseBot, BotContext, IST, LogBus


class RenderBot(BaseBot):
    """Video Editor: renders batch queues using dynamic DB-backed topics from X AI."""

    def __init__(
        self,
        video_engine: VideoEngine,
        quran_api: QuranAPI,
        db_store: StudioDBStore,
        fetch_batch_fn: Callable[[int, int, int], List[Dict[str, Any]]],
        build_script_fn: Callable[[Dict[str, Any], int], Dict[str, Any]],
        optimize_seo_fn: Callable[..., Dict[str, Any]],
        enqueue_upload_fn: Callable[[Dict[str, Any]], None],
        log_bus: LogBus,
        context: Optional[BotContext] = None,
    ) -> None:
        super().__init__("RenderBot", "Video Editor", log_bus, poll_interval=1.0)
        self.video_engine = video_engine
        self.quran_api = quran_api
        self.db_store = db_store
        self._fetch_batch = fetch_batch_fn
        self._build_script = build_script_fn
        self._optimize_seo = optimize_seo_fn
        self._enqueue_upload = enqueue_upload_fn
        self.context = context or BotContext()
        self.queue: Queue[Dict[str, Any]] = Queue()
        self.last_preview: Optional[Dict[str, Any]] = None
        self._preview_lock = threading.Lock()

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        res = self.enqueue_batch(payload)
        return self.exit_point(**payload, **res)

    def _pick_auto_surah_ayah(
        self, rl_pattern: str, rl_winning_tags: List[str]
    ) -> Tuple[int, int, str]:
        """[Entry: rl_pattern, rl_winning_tags | Exit: (surah, ayah, reason) from DB]"""
        hint_text = (rl_pattern + " " + " ".join(rl_winning_tags)).lower()

        recent_refs = {
            str(r.get("surah_ref", "")).strip()
            for r in self.db_store.get_recent_render_history(limit=12)
            if r.get("surah_ref")
        }
        ideas = self.db_store.get_ideas_for_pillar(
            "x_ai", exclude_refs=recent_refs, limit=25
        )
        if ideas:
            matched = [
                i
                for i in ideas
                if any(
                    tok in str(i.get("title", "")).lower()
                    for tok in hint_text.split()
                    if len(tok) > 3
                )
            ]
            chosen = random.choice(matched or ideas)
            self.db_store.mark_idea_used(chosen["idea_key"])
            return (
                int(chosen["surah"]),
                int(chosen["ayah"]),
                str(chosen.get("title", "x_ai")),
            )

        topics = self.db_store.get_topic_dictionary(limit=30)
        if topics:
            chosen_t = random.choice(topics)
            s_hint = int(chosen_t.get("surah_hint") or 0)
            if 1 <= s_hint <= self.db_store.get_surah_catalog_count():
                _, _, s_total = self.db_store.get_surah_by_seq(s_hint - 1)
                return (
                    s_hint,
                    random.randint(1, max(1, s_total)),
                    str(chosen_t.get("label", "ai_topic")),
                )

        total_surahs = self.db_store.get_surah_catalog_count()
        if total_surahs > 0:
            s_num, s_name, s_total = self.db_store.get_surah_by_seq(
                random.randint(0, total_surahs - 1)
            )
            return s_num, random.randint(1, max(1, s_total)), s_name

        raise RuntimeError("No topics, ideas, or surah_catalog rows found in database.")

    """ [Block (1) End : RenderBot Setup & Dynamic DB Topic Picker]"""

    """ [Block (2) Start : RenderBot Enqueue & Execution Loop]"""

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
        voice = config.get("voice") or self.context.default_voice
        reciter = config.get("reciter") or self.context.default_reciter
        upload_mode = config.get("upload_mode", "schedule")
        gap_minutes = max(0, int(config.get("gap_minutes", 60)))
        start_utc_str = config.get("start_ist", "")
        auto_upload = bool(config.get("auto_upload", False))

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

            if parsed_utc <= now_utc + timedelta(minutes=5):
                parsed_utc = now_utc + timedelta(minutes=15)
                self.log(
                    f"Schedule time was in the past; auto-bumped to {parsed_utc.strftime('%d/%m/%y %H:%M:%S UTC')}.",
                    level="warning",
                )
            base_dt = parsed_utc.astimezone(IST)

        ayahs = self._fetch_batch(surah, start_ayah, count)
        for idx, ayah_data in enumerate(ayahs):
            publish_dt = (
                (base_dt + timedelta(minutes=gap_minutes * idx)) if base_dt else None
            )
            self.queue.put(
                {
                    **config,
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
            )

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
        script = self._build_script(ayah_data, job["duration"])
        seo_meta = self._optimize_seo(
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
                channel_name=self.context.channel_name,
                channel_handle=self.context.channel_handle,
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
                channel_name=self.context.channel_name,
                channel_handle=self.context.channel_handle,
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
            self._enqueue_upload(
                {
                    "path": str(out_path),
                    "title": seo_meta["title"],
                    "description": seo_meta["description"],
                    "tags": seo_meta["tags"],
                    "mode": job["upload_mode"],
                    "publish_at_ist": job.get("publish_at_ist"),
                    "playlist_title": (
                        f"Surah {ayah_data['surah_name']} — {self.context.channel_name}"
                    ),
                }
            )

    """ [Block (2) End : RenderBot Enqueue & Execution Loop]"""
