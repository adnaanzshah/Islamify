from collections import deque
from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Any, Deque, Dict, List

IST = timezone(timedelta(hours=5, minutes=30))


class LogBus:
    """Thread-safe circular buffer for live Bot & Module Logs (DD/MM/YY HH:MM:SS UTC)."""

    def __init__(self, max_entries: int = 250) -> None:
        self._logs: Deque[Dict[str, str]] = deque(maxlen=max_entries)
        self._lock = threading.Lock()

    def push(self, bot_name: str, message: str, level: str = "info") -> None:
        now_utc = datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC")
        entry = {
            "time": now_utc,
            "bot": bot_name,
            "level": level,
            "message": message,
        }
        with self._lock:
            self._logs.appendleft(entry)

    def get_recent(self, limit: int = 80) -> List[Dict[str, str]]:
        with self._lock:
            return list(self._logs)[:limit]


class BaseBot(threading.Thread):
    """Base autonomous daemon thread for all Islamify Studio bots."""

    def __init__(
        self, name: str, role: str, log_bus: LogBus, poll_interval: float = 1.0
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
