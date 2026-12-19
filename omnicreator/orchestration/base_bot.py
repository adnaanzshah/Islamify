"""[Block (1) Start : Imports, Context & Reusable BotUtils]"""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Any, Deque, Dict, List

IST = timezone(timedelta(hours=5, minutes=30))


class BotUtils:
    """Reusable helpers shared across all bots, folders, and channels."""

    @staticmethod
    def utc_now_str() -> str:
        """[Entry: none | Exit: DD/MM/YY HH:MM:SS UTC str]"""
        return datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC")

    @staticmethod
    def merge_io(defaults: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
        """[Entry: defaults, payload (select *) | Exit: merged dict preserving all extra keys]"""
        merged = dict(defaults)
        merged.update(payload)
        return merged

    @staticmethod
    def make_packet(source: str, status: str = "ok", **data: Any) -> Dict[str, Any]:
        """[Entry: source, status, **data (select *) | Exit: standardized I/O packet]"""
        return {
            "source": source,
            "status": status,
            "ts_utc": BotUtils.utc_now_str(),
            **data,
        }


class LogBus:
    """Thread-safe circular buffer for live Bot & Module Logs."""

    def __init__(self, max_entries: int = 250) -> None:
        self._logs: Deque[Dict[str, str]] = deque(maxlen=max_entries)
        self._lock = threading.Lock()

    def push(self, bot_name: str, message: str, level: str = "info") -> None:
        entry = {
            "time": BotUtils.utc_now_str(),
            "bot": bot_name,
            "level": level,
            "message": message,
        }
        with self._lock:
            self._logs.appendleft(entry)

    def get_recent(self, limit: int = 80) -> List[Dict[str, str]]:
        with self._lock:
            return list(self._logs)[:limit]


@dataclass
class BotContext:
    """Runtime identity & settings injected dynamically (no prefed literals)."""

    channel_name: str = ""
    channel_handle: str = ""
    default_reciter: str = ""
    default_voice: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "channel_name": self.channel_name,
            "channel_handle": self.channel_handle,
            "default_reciter": self.default_reciter,
            "default_voice": self.default_voice,
            **self.extra,
        }


""" [Block (1) End : Imports, Context & Reusable BotUtils]"""


""" [Block (2) Start : BaseBot Daemon Thread with Entry/Exit Hooks]"""


class BaseBot(threading.Thread):
    """Base autonomous daemon thread with standardized entry_point / exit_point."""

    def __init__(
        self,
        name: str,
        role: str,
        log_bus: LogBus,
        poll_interval: float = 1.0,
    ) -> None:
        super().__init__(daemon=True, name=name)
        self.bot_name = name
        self.role = role
        self.log_bus = log_bus
        self.poll_interval = poll_interval
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        self.status: str = "idle"
        self.last_action: str = "Standing by"
        self.processed_count: int = 0
        self.queue_size: int = 0

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        """Standardized input gate (select *): subclasses override or extend."""
        return self.exit_point(status="ok", **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        """Standardized output gate (select *): forwards all keys untouched."""
        return BotUtils.make_packet(self.bot_name, status=status, **payload)

    def set_state(self, status: str, last_action: str, queue_size: int = 0) -> None:
        with self._lock:
            self.status = status
            self.last_action = last_action
            self.queue_size = max(0, queue_size)

    def log(self, message: str, level: str = "info") -> None:
        self.log_bus.push(self.bot_name, message, level=level)

    def stop(self) -> None:
        self._stop_event.set()

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "name": self.bot_name,
                "role": self.role,
                "status": self.status,
                "last_action": self.last_action,
                "processed": self.processed_count,
                "queue": self.queue_size,
            }

    def tick(self) -> None:
        """Override in subclasses."""
        pass

    def run(self) -> None:
        self.log(f"{self.bot_name} ({self.role}) online.")
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception as exc:
                self.set_state("error", str(exc), self.queue_size)
                self.log(f"Error: {exc}", level="error")
            time.sleep(self.poll_interval)


""" [Block (2) End : BaseBot Daemon Thread with Entry/Exit Hooks]"""
