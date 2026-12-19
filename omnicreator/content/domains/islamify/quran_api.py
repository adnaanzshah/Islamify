"""[Block (1) Start : Imports, Patterns & Reciters]"""

from pathlib import Path
import re
from typing import Any, Dict, List
import requests

from omnicreator.core.dsa import LRUCache

BISMILLAH_PATTERNS = [
    "بِسْمِ ٱللَّهِ ٱلرَّحْمَٰنِ ٱلرَّحِيمِ",
    "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ",
    "بِسْمِ اللهِ الرَّحْمٰنِ الرَّحِيْمِ",
    "بِسْمِ اللَّهِ الرَّحْمَنِ الرَّحِيمِ",
]

SURAH_NAMES: List[str] = [
    "",
    "Al-Fatihah",
    "Al-Baqarah",
    "Ali 'Imran",
    "An-Nisa",
    "Al-Ma'idah",
    "Al-An'am",
    "Al-A'raf",
    "Al-Anfal",
    "At-Tawbah",
    "Yunus",
    "Hud",
    "Yusuf",
    "Ar-Ra'd",
    "Ibrahim",
    "Al-Hijr",
    "An-Nahl",
    "Al-Isra",
    "Al-Kahf",
    "Maryam",
    "Taha",
    "Al-Anbya",
    "Al-Hajj",
    "Al-Mu'minun",
    "An-Nur",
    "Al-Furqan",
    "Ash-Shu'ara",
    "An-Naml",
    "Al-Qasas",
    "Al-'Ankabut",
    "Ar-Rum",
    "Luqman",
    "As-Sajdah",
    "Al-Ahzab",
    "Saba",
    "Fatir",
    "Ya-Sin",
    "As-Saffat",
    "Sad",
    "Az-Zumar",
    "Ghafir",
    "Fussilat",
    "Ash-Shuraa",
    "Az-Zukhruf",
    "Ad-Dukhan",
    "Al-Jathiyah",
    "Al-Ahqaf",
    "Muhammad",
    "Al-Fath",
    "Al-Hujurat",
    "Qaf",
    "Adh-Dhariyat",
    "At-Tur",
    "An-Najm",
    "Al-Qamar",
    "Ar-Rahman",
    "Al-Waqi'ah",
    "Al-Hadid",
    "Al-Mujadila",
    "Al-Hashr",
    "Al-Mumtahanah",
    "As-Saf",
    "Al-Jumu'ah",
    "Al-Munafiqun",
    "At-Taghabun",
    "At-Talaq",
    "At-Tahrim",
    "Al-Mulk",
    "Al-Qalam",
    "Al-Haqqah",
    "Al-Ma'arij",
    "Nuh",
    "Al-Jinn",
    "Al-Muzzammil",
    "Al-Muddaththir",
    "Al-Qiyamah",
    "Al-Insan",
    "Al-Mursalat",
    "An-Naba",
    "An-Nazi'at",
    "'Abasa",
    "At-Takwir",
    "Al-Infitar",
    "Al-Mutaffifin",
    "Al-Inshiqaq",
    "Al-Buruj",
    "At-Tariq",
    "Al-A'la",
    "Al-Ghashiyah",
    "Al-Fajr",
    "Al-Balad",
    "Ash-Shams",
    "Al-Layl",
    "Ad-Duhaa",
    "Ash-Sharh",
    "At-Tin",
    "Al-'Alaq",
    "Al-Qadr",
    "Al-Bayyinah",
    "Az-Zalzalah",
    "Al-'Adiyat",
    "Al-Qari'ah",
    "At-Takathur",
    "Al-'Asr",
    "Al-Humazah",
    "Al-Fil",
    "Quraysh",
    "Al-Ma'un",
    "Al-Kawthar",
    "Al-Kafirun",
    "An-Nasr",
    "Al-Masad",
    "Al-Ikhlas",
    "Al-Falaq",
    "An-Nas",
]

AUTHENTIC_RECITERS: List[Dict[str, str]] = [
    {"id": "ar.shaatree", "label": "Abu Bakr al-Shatri (Soft, Warm — #1)"},
    {"id": "ar.mahermuaiqly", "label": "Maher Al-Muaiqly (Smooth, Melodic — #2)"},
    {"id": "ar.ahmedajamy", "label": "Ahmed ibn Ali al-Ajamy (Gentle — #3)"},
    {"id": "ar.hanirifai", "label": "Hani ar-Rifai (Calm, Gentle)"},
    {"id": "ar.hudhaify", "label": "Ali al-Hudhaify (Steady, Dignified)"},
    {"id": "ar.minshawi", "label": "Muhammad Siddiq al-Minshawi (Classic, Calm)"},
]
""" [Block (1) End : Imports, Patterns & Reciters]"""


""" [Block (2) Start : QuranAPI Domain Provider]"""


class QuranAPI:
    """Authenticated Quran fetcher with LRU caching, Bismillah normalization, and reciter audio."""

    BASE_URL = "https://api.alquran.cloud/v1"

    def __init__(self, cache_capacity: int = 300) -> None:
        self._cache = LRUCache(capacity=cache_capacity)
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": "OmniCreator-Islamify/1.0"})

    def entry_point(self, action: str = "ayah", **payload: Any) -> Dict[str, Any]:
        if action == "range":
            items = self.get_ayah_range(
                int(payload["surah"]),
                int(payload["start_ayah"]),
                int(payload.get("count", 1)),
            )
            return self.exit_point(items=items, **payload)
        if action == "surah":
            return self.exit_point(
                info=self.get_surah_info(int(payload["surah"])), **payload
            )
        return self.exit_point(
            ayah=self.get_ayah(int(payload["surah"]), int(payload["ayah"])), **payload
        )

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        return {
            "source": "omnicreator.content.domains.islamify.quran_api",
            "status": status,
            **payload,
        }

    @staticmethod
    def _strip_leading_bismillah(arabic_text: str, surah: int, ayah: int) -> str:
        if ayah != 1 or surah in (1, 9):
            return arabic_text.strip()
        cleaned = arabic_text.strip()
        for pattern in BISMILLAH_PATTERNS:
            if cleaned.startswith(pattern):
                cleaned = cleaned[len(pattern) :].strip()
                break
        if cleaned.startswith("بِسْمِ") and len(cleaned.split()) > 4:
            cleaned = re.sub(r"^بِسْمِ\s+\S+\s+\S+\s+\S+\s*", "", cleaned).strip()
        return cleaned

    def get_surah_info(self, surah: int) -> Dict[str, Any]:
        cache_key = f"surah_meta:{surah}"
        cached = self._cache.get(cache_key)
        if cached:
            return cached
        resp = self._session.get(f"{self.BASE_URL}/surah/{surah}", timeout=15)
        resp.raise_for_status()
        data = resp.json().get("data", {})
        meta = {
            "number": int(data.get("number", surah)),
            "name_en": data.get(
                "englishName",
                SURAH_NAMES[surah] if 1 <= surah <= 114 else f"Surah {surah}",
            ),
            "name_translation": data.get("englishNameTranslation", ""),
            "name_ar": data.get("name", ""),
            "number_of_ayahs": int(data.get("numberOfAyahs", 0)),
            "revelation_type": data.get("revelationType", ""),
        }
        self._cache.put(cache_key, meta)
        return meta

    def get_ayah(self, surah: int, ayah: int) -> Dict[str, Any]:
        cache_key = f"ayah:{surah}:{ayah}"
        cached = self._cache.get(cache_key)
        if cached:
            return cached
        resp = self._session.get(
            f"{self.BASE_URL}/ayah/{surah}:{ayah}/editions/quran-uthmani,en.sahih,en.transliteration",
            timeout=15,
        )
        resp.raise_for_status()
        arabic_raw = english = transliteration = surah_ar = ""
        surah_name = SURAH_NAMES[surah] if 1 <= surah <= 114 else f"Surah {surah}"
        total_ayahs = 0
        for ed in resp.json().get("data", []):
            identifier = ed.get("edition", {}).get("identifier", "")
            if identifier == "quran-uthmani":
                arabic_raw = ed.get("text", "")
                surah_meta = ed.get("surah", {})
                surah_name = surah_meta.get("englishName", surah_name)
                surah_ar = surah_meta.get("name", "")
                total_ayahs = int(surah_meta.get("numberOfAyahs", 0))
            elif identifier == "en.sahih":
                english = ed.get("text", "").strip()
            elif identifier == "en.transliteration":
                transliteration = ed.get("text", "").strip()
        result = {
            "surah": surah,
            "ayah": ayah,
            "reference": f"{surah}:{ayah}",
            "surah_name": surah_name,
            "surah_name_ar": surah_ar,
            "total_ayahs": total_ayahs,
            "arabic": self._strip_leading_bismillah(arabic_raw, surah, ayah),
            "english": english,
            "transliteration": transliteration,
        }
        self._cache.put(cache_key, result)
        return result

    def get_ayah_range(
        self, surah: int, start_ayah: int, count: int
    ) -> List[Dict[str, Any]]:
        meta = self.get_surah_info(surah)
        items: List[Dict[str, Any]] = []
        current_surah, current_ayah = (
            surah,
            max(1, min(start_ayah, meta["number_of_ayahs"])),
        )
        for _ in range(max(1, min(count, 50))):
            if current_surah > 114:
                break
            surah_meta = self.get_surah_info(current_surah)
            if current_ayah > surah_meta["number_of_ayahs"]:
                current_surah += 1
                current_ayah = 1
                if current_surah > 114:
                    break
            items.append(self.get_ayah(current_surah, current_ayah))
            current_ayah += 1
        return items

    def download_ayah_audio(
        self, surah: int, ayah: int, reciter: str, out_path: Path
    ) -> Path:
        selected_reciter = reciter or "ar.shaatree"
        resp = self._session.get(
            f"{self.BASE_URL}/ayah/{surah}:{ayah}/{selected_reciter}", timeout=15
        )
        resp.raise_for_status()
        audio_url = resp.json().get("data", {}).get("audio", "")
        if not audio_url:
            raise ValueError(
                f"No audio URL returned for {surah}:{ayah} ({selected_reciter})"
            )
        audio_resp = self._session.get(audio_url, timeout=25)
        audio_resp.raise_for_status()
        out_path.write_bytes(audio_resp.content)
        return out_path

    @staticmethod
    def list_surahs() -> List[Dict[str, Any]]:
        return [{"number": i, "name": SURAH_NAMES[i]} for i in range(1, 115)]

    @staticmethod
    def list_reciters() -> List[Dict[str, str]]:
        return list(AUTHENTIC_RECITERS)


""" [Block (2) End : QuranAPI Domain Provider]"""
