# omnicreator/core/hub.py
from omnicreator.core.dsa import LRUCache, ScheduleMinHeap, VideoTrie
REGISTRY = {"LRUCache": LRUCache, "ScheduleMinHeap": ScheduleMinHeap, "VideoTrie": VideoTrie}