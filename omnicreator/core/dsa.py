"""[Block (1) Start : Imports & LRUCache]"""

from collections import OrderedDict
import heapq
import threading
from typing import Any, Dict, List, Optional, Tuple


class LRUCache:
    """Thread-safe Least Recently Used cache for domain items and API metadata."""

    def __init__(self, capacity: int = 256) -> None:
        self.capacity = max(1, capacity)
        self._cache: OrderedDict[Any, Any] = OrderedDict()
        self._lock = threading.Lock()

    def entry_point(self, action: str = "get", **payload: Any) -> Dict[str, Any]:
        if action == "put":
            self.put(payload["key"], payload["value"])
            return self.exit_point(stored=True, **payload)
        if action == "clear":
            self.clear()
            return self.exit_point(cleared=True, **payload)
        return self.exit_point(value=self.get(payload.get("key")), **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        return {"source": "omnicreator.core.dsa.LRUCache", "status": status, **payload}

    def get(self, key: Any) -> Optional[Any]:
        with self._lock:
            if key not in self._cache:
                return None
            self._cache.move_to_end(key)
            return self._cache[key]

    def put(self, key: Any, value: Any) -> None:
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = value
            if len(self._cache) > self.capacity:
                self._cache.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._cache)


""" [Block (1) End : Imports & LRUCache]"""


""" [Block (2) Start : VideoTrie & ScheduleMinHeap]"""


class _TrieNode:
    __slots__ = ("children", "items")

    def __init__(self) -> None:
        self.children: Dict[str, _TrieNode] = {}
        self.items: List[Dict[str, Any]] = []


class VideoTrie:
    """Thread-safe prefix Trie for instant search across renders and platform videos."""

    def __init__(self) -> None:
        self._root = _TrieNode()
        self._lock = threading.Lock()

    def clear(self) -> None:
        with self._lock:
            self._root = _TrieNode()

    def insert(self, key_text: str, payload: Dict[str, Any]) -> None:
        if not key_text:
            return
        normalized = key_text.lower().strip()
        keys_to_index = {normalized}
        for token in normalized.split():
            if len(token) >= 2:
                keys_to_index.add(token)

        with self._lock:
            for key in keys_to_index:
                node = self._root
                for ch in key:
                    if ch not in node.children:
                        node.children[ch] = _TrieNode()
                    node = node.children[ch]
                    if not any(
                        existing.get("id") == payload.get("id")
                        for existing in node.items
                    ):
                        node.items.append(payload)

    def search_prefix(self, prefix: str, limit: int = 12) -> List[Dict[str, Any]]:
        if not prefix:
            return []
        normalized = prefix.lower().strip()
        with self._lock:
            node = self._root
            for ch in normalized:
                if ch not in node.children:
                    return []
                node = node.children[ch]
            return list(node.items[:limit])

    def bulk_load(self, items: List[Dict[str, Any]]) -> None:
        self.clear()
        for item in items:
            title = str(item.get("title", ""))
            surah = str(item.get("surah_name", ""))
            vid_id = str(item.get("id", ""))
            self.insert(f"{title} {surah} {vid_id}", item)


class ScheduleMinHeap:
    """Thread-safe min-heap ordered by earliest ISO-8601 / Unix publishAt timestamp."""

    def __init__(self) -> None:
        self._heap: List[Tuple[float, str, Dict[str, Any]]] = []
        self._lock = threading.Lock()

    def push(self, timestamp: float, item_id: str, payload: Dict[str, Any]) -> None:
        with self._lock:
            heapq.heappush(self._heap, (float(timestamp), str(item_id), payload))

    def pop(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            if not self._heap:
                return None
            return heapq.heappop(self._heap)[2]

    def peek(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            if not self._heap:
                return None
            return self._heap[0][2]

    def get_all_sorted(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [entry[2] for entry in sorted(self._heap, key=lambda x: x[0])]

    def clear(self) -> None:
        with self._lock:
            self._heap.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._heap)


""" [Block (2) End : VideoTrie & ScheduleMinHeap]"""
