"""[Block (1) Start : UploadBot]"""

from datetime import timezone
from pathlib import Path
from queue import Empty, Queue
from typing import Any, Dict

from omnicreator.publishing.platforms.youtube_api import YouTubeAPI
from omnicreator.orchestration.base_bot import BaseBot, LogBus


class UploadBot(BaseBot):
    """Channel Manager: uploads immediately, unlisted, or scheduled with UTC/IST gap."""

    def __init__(self, youtube_api: YouTubeAPI, log_bus: LogBus) -> None:
        super().__init__("UploadBot", "Channel Manager", log_bus, poll_interval=2.0)
        self.youtube_api = youtube_api
        self.queue: Queue[Dict[str, Any]] = Queue()

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        self.enqueue_upload(payload)
        return self.exit_point(status="queued", **payload)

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


""" [Block (1) End : UploadBot]"""
