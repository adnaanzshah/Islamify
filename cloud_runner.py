import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple
from bots.base_bot import IST
from bots.team import StudioOrchestrator
from core.db_store import StudioDBStore
from core.rl_niche_model import WeeklyRLModelManager
from core.storage_manager import DynamicStorageManager
from core.video_engine import DYNAMIC_SPRITE_DIR

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "studio_config.txt"
CHANNEL_FILE = BASE_DIR / "channel.txt"
LAST_UPLOAD_JSON = BASE_DIR / "data" / "last_upload.json"
MAX_SAFE_UPLOADS = 6
MAX_PER_RUN = 3
MAX_CACHED_SPRITES = 60
SCHEDULE_AHEAD_DAYS = 7

CLAIM_FRIENDLY_RECITERS = [
    "ar.mahermuaiqly",
    "ar.shaatree",
    "ar.ahmedajamy",
    "ar.hanirifai",
    "ar.hudhaify",
    "ar.minshawi",
]

SAFETY_BLOCKLIST = {
    "blood",
    "satan",
    "devil",
    "hell",
    "hellfire",
    "curse",
    "kill",
    "slay",
    "slaughter",
    "war",
    "battle",
    "weapon",
    "sword",
    "torture",
    "torment",
    "punish",
    "punishment",
    "wrath",
    "revenge",
    "enemy",
    "enemies",
    "idol",
    "idolatry",
    "hypocrite",
    "hypocrites",
    "dark",
    "ritual",
    "demon",
    "evil",
    "destroy",
    "destruction",
    "burning",
    "blaze",
    "shackle",
    "chains",
    "hate",
}


def is_content_safe(text: str) -> bool:
    if not text:
        return True
    words = set(re.findall(r"[a-z]+", text.lower()))
    return words.isdisjoint(SAFETY_BLOCKLIST)


def prune_sprite_queue_fifo(
    db_store: StudioDBStore, max_keep: int = MAX_CACHED_SPRITES
) -> int:
    if not DYNAMIC_SPRITE_DIR.exists():
        return 0
    files = sorted(
        DYNAMIC_SPRITE_DIR.glob("sprite_*.png"),
        key=lambda p: p.stat().st_mtime,
    )
    if len(files) <= max_keep:
        return 0
    to_remove = files[: len(files) - max_keep]
    removed = 0
    for p in to_remove:
        try:
            p.unlink()
            removed += 1
        except OSError:
            pass
        try:
            conn = db_store._connect()
            try:
                conn.execute(
                    "DELETE FROM sprite_registry WHERE file_path = ?", (str(p),)
                )
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
    if removed:
        print(
            f"[cloud] Popped {removed} oldest sprite(s) from FIFO queue (cap={max_keep})."
        )
    return removed


def build_daily_slots_ist(target_date_utc: datetime) -> List[datetime]:
    """
        Generate 3 daily publish times in IST for target_date, rounded to :00 or :30:
    - Slot 1: 10:00 AM – 01:30 PM IST
    - Slot 2: 02:00 PM – 05:30 PM IST
    - Slot 3: 06:00 PM – 09:30 PM IST
    """
    target_ist = target_date_utc.astimezone(IST).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    slot_1 = target_ist.replace(
        hour=random.randint(10, 13), minute=random.choice([0, 30])
    )
    slot_2 = target_ist.replace(
        hour=random.randint(14, 17), minute=random.choice([0, 30])
    )
    slot_3 = target_ist.replace(
        hour=random.randint(18, 21), minute=random.choice([0, 30])
    )
    return [slot_1, slot_2, slot_3]


def _parse_iso_utc(raw: str) -> Optional[datetime]:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(
            timezone.utc
        )
    except Exception:
        return None


def inspect_youtube_buffer(
    studio: StudioOrchestrator,
    target_buffer_days: int,
    steady_per_day: int,
    catchup_per_day: int,
    max_per_day: int,
) -> Dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    future_dates: List[datetime] = []
    try:
        cached = studio.sync_bot.sync_now() or {}
        for v in cached.get("videos", []) or []:
            raw_pub = v.get("publishAt") or v.get("publish_at") or ""
            dt = _parse_iso_utc(str(raw_pub))
            if dt and dt > now_utc:
                future_dates.append(dt)
    except Exception as exc:
        print(
            f"[buffer] Channel sync fallback (treating queue as unknown/empty): {exc}"
        )
    if not future_dates:
        yt = (
            getattr(studio.youtube_api, "service", None)
            or getattr(studio.youtube_api, "_service", None)
            or getattr(studio.youtube_api, "youtube", None)
        )
        if yt is not None:
            try:
                ch = yt.channels().list(part="contentDetails", mine=True).execute()
                items = ch.get("items") or []
                if items:
                    uploads_id = items[0]["contentDetails"]["relatedPlaylists"][
                        "uploads"
                    ]
                    pl = (
                        yt.playlistItems()
                        .list(
                            part="contentDetails", playlistId=uploads_id, maxResults=50
                        )
                        .execute()
                    )
                    vid_ids = [
                        it["contentDetails"]["videoId"]
                        for it in (pl.get("items") or [])
                        if it.get("contentDetails", {}).get("videoId")
                    ]
                    if vid_ids:
                        vresp = (
                            yt.videos()
                            .list(part="status", id=",".join(vid_ids[:50]))
                            .execute()
                        )
                        for vobj in vresp.get("items") or []:
                            st = vobj.get("status") or {}
                            raw_pub = st.get("publishAt") or ""
                            dt = _parse_iso_utc(str(raw_pub))
                            if dt and dt > now_utc:
                                future_dates.append(dt)
            except Exception as exc:
                print(f"[buffer] Direct YouTube schedule check skipped: {exc}")
    scheduled_count = len(future_dates)
    if future_dates:
        furthest_utc = max(future_dates)
        buffer_days = round(
            max(0.0, (furthest_utc - now_utc).total_seconds() / 86400.0), 1
        )
        next_start_utc = furthest_utc + timedelta(hours=4)
    else:
        furthest_utc = None
        buffer_days = 0.0
        next_start_utc = now_utc + timedelta(hours=2)
    if buffer_days < 3.0:
        recommended = min(max_per_day, max(steady_per_day, catchup_per_day))
        mode_label = f"catch-up {recommended}/day"
    elif buffer_days < float(target_buffer_days):
        ramp = min(max_per_day, max(steady_per_day + 1, catchup_per_day - 1))
        recommended = ramp
        mode_label = f"ramp {recommended}/day"
    else:
        recommended = min(max_per_day, steady_per_day)
        mode_label = f"steady {recommended}/day"
    summary = f"{scheduled_count} scheduled ahead ({buffer_days}d / {target_buffer_days}d target) -> {mode_label}"
    return {
        "scheduled_count": scheduled_count,
        "furthest_utc": furthest_utc,
        "buffer_days": buffer_days,
        "recommended_daily": recommended,
        "next_start_utc": next_start_utc,
        "summary": summary,
    }


def sync_x_ai_ideas_to_db(
    db_store: StudioDBStore, ai_topics: List[Dict[str, Any]]
) -> int:
    if not ai_topics:
        return 0
    generated: List[Dict[str, Any]] = []
    for t in ai_topics:
        label = str(t.get("label", "")).strip()
        category = str(t.get("category", "quran")).lower()
        surah_hint = int(t.get("surah_hint") or 0)
        topic_key = str(t.get("topic_key", "")).strip()
        if not topic_key or not label:
            continue
        pillar = "sunnah" if "sunnah" in category or "hadith" in category else "x_ai"
        s_num = surah_hint if 1 <= surah_hint <= 114 else random.randint(1, 114)
        _, _, s_total = db_store.get_surah_by_seq(s_num - 1)
        a_num = random.randint(1, max(1, min(10, s_total)))
        generated.append(
            {
                "idea_key": f"{pillar}_{topic_key}_{s_num}_{a_num}",
                "pillar": pillar,
                "surah": s_num,
                "ayah": a_num,
                "title": label,
                "arabic": "",
                "english": str(t.get("sample_title") or label),
                "source": "x_ai",
            }
        )
    return db_store.upsert_content_ideas(generated)


def _get_reciter_pool(cfg: Dict[str, Any]) -> List[str]:
    raw = str(cfg.get("RECITER_ORDER", "")).strip()
    if raw:
        parsed = [r.strip() for r in raw.split(",") if r.strip()]
        if parsed:
            return parsed
    return list(CLAIM_FRIENDLY_RECITERS)


def _apply_kv_file(path: Path, cfg: Dict[str, Any]) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("[") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        k, v = k.strip().upper(), v.strip()
        if k in ("DEBUG_MODE", "UPLOAD_TO_YOUTUBE", "DYNAMIC_BUFFER"):
            cfg[k] = v.lower() in ("true", "1", "yes", "on")
        elif (
            k in ("CHANNEL_NAME", "CHANNEL_HANDLE", "CHANNEL_HASHTAG", "RECITER_ORDER")
            and v
        ):
            cfg[k] = v
        elif k in (
            "UPLOADS_PER_DAY",
            "UPLOADED_TODAY",
            "SERIES_INDEX",
            "SLOT_INDEX_TODAY",
            "STEADY_UPLOADS_PER_DAY",
            "CATCHUP_UPLOADS_PER_DAY",
            "MAX_UPLOADS_PER_DAY",
            "TARGET_BUFFER_DAYS",
        ):
            try:
                cfg[k] = max(0, int(v))
            except ValueError:
                pass
        elif k in ("SERIES_NEXT_AYAH", "SCHEDULE_AHEAD_DAYS"):
            try:
                cfg[k] = max(1, int(v))
            except ValueError:
                pass
        elif k in ("GAP_MINUTES", "TARGET_DURATION_SEC"):
            try:
                cfg[k] = max(10, int(v))
            except ValueError:
                pass
        elif k == "UPLOAD_MODE" and v.lower() in ("schedule", "public", "unlisted"):
            cfg[k] = v.lower()
        elif k == "TODAY_DATE_UTC" and v:
            cfg[k] = v
        elif k == "SERIES_RECITER" and v:
            cfg[k] = v


def read_config() -> Dict[str, Any]:
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    cfg: Dict[str, Any] = {
        "CHANNEL_NAME": "Islamify",
        "CHANNEL_HANDLE": "@islamify-ai",
        "CHANNEL_HASHTAG": "#islamify-ai",
        "RECITER_ORDER": ",".join(CLAIM_FRIENDLY_RECITERS),
        "UPLOAD_TO_YOUTUBE": True,
        "DYNAMIC_BUFFER": True,
        "DEBUG_MODE": False,
        "TARGET_BUFFER_DAYS": SCHEDULE_AHEAD_DAYS,
        "STEADY_UPLOADS_PER_DAY": 3,
        "CATCHUP_UPLOADS_PER_DAY": 5,
        "MAX_UPLOADS_PER_DAY": MAX_SAFE_UPLOADS,
        "UPLOADS_PER_DAY": 3,
        "UPLOAD_MODE": "schedule",
        "GAP_MINUTES": 180,
        "TARGET_DURATION_SEC": 15,
        "SCHEDULE_AHEAD_DAYS": SCHEDULE_AHEAD_DAYS,
        "TODAY_DATE_UTC": today_utc,
        "UPLOADED_TODAY": 0,
        "SERIES_INDEX": 0,
        "SERIES_NEXT_AYAH": 1,
        "SERIES_RECITER": "",
        "SLOT_INDEX_TODAY": 0,
    }
    _apply_kv_file(CONFIG_FILE, cfg)
    _apply_kv_file(CHANNEL_FILE, cfg)
    if cfg["TODAY_DATE_UTC"] != today_utc:
        print(
            f"[cloud] New UTC day ({today_utc}) — resetting UPLOADED_TODAY & SLOT_INDEX_TODAY to 0."
        )
        cfg["TODAY_DATE_UTC"] = today_utc
        cfg["UPLOADED_TODAY"] = 0
        cfg["SLOT_INDEX_TODAY"] = 0
    return cfg


def write_status_to_config(
    cfg: Dict[str, Any],
    last_result: str,
    last_video: str,
    db_store: StudioDBStore,
    rl_manager: WeeklyRLModelManager,
    storage_manager: DynamicStorageManager,
    buffer_status: str = "",
    daily_note: str = "",
    last_scheduled_ist: str = "",
    last_video_url: str = "",
    last_reciter: str = "",
    last_duration_sec: str = "",
    last_pillar: str = "",
    last_run_elapsed_sec: str = "",
    last_voice: str = "",
) -> None:

    now_utc = datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC")
    snap = storage_manager.snapshot()
    rl = rl_manager.status()
    weekly = rl.get("weekly", {})
    sprites_count = (
        len(list(DYNAMIC_SPRITE_DIR.glob("sprite_*.png")))
        if DYNAMIC_SPRITE_DIR.exists()
        else 0
    )
    renders_count = len(db_store.get_recent_render_history(limit=200))
    niche_count = len(db_store.get_niche_videos_30d())
    topics_count = len(db_store.get_topic_dictionary(limit=100))
    ideas_count = db_store.count_content_ideas()
    daily_cap = min(MAX_SAFE_UPLOADS, cfg["UPLOADS_PER_DAY"])
    remaining = max(0, daily_cap - cfg["UPLOADED_TODAY"])
    s_num, s_name, s_total = db_store.get_surah_by_seq(cfg["SERIES_INDEX"])
    surah_total_catalog = db_store.get_surah_catalog_count()
    note_val = daily_note.strip() if daily_note else ""
    content = (
        "# ==============================================================================\n"
        "# ISLAMIFY STUDIO — CLOUD CONTROL & LIVE STATUS\n"
        "# UPLOAD_TO_YOUTUBE=true/false controls live uploads vs local outputs/ only.\n"
        "# DYNAMIC_BUFFER=true auto-scales daily uploads (3 to 6/day) based on your\n"
        "# YouTube scheduled queue so you always build & maintain a 7-day buffer.\n"
        "# ==============================================================================\n\n"
        "[SETTINGS]\n"
        f"CHANNEL_NAME={cfg['CHANNEL_NAME']}\n"
        f"CHANNEL_HANDLE={cfg['CHANNEL_HANDLE']}\n"
        f"CHANNEL_HASHTAG={cfg['CHANNEL_HASHTAG']}\n"
        f"RECITER_ORDER={cfg['RECITER_ORDER']}\n\n"
        f"UPLOAD_TO_YOUTUBE={'true' if cfg.get('UPLOAD_TO_YOUTUBE', True) else 'false'}\n"
        f"DYNAMIC_BUFFER={'true' if cfg.get('DYNAMIC_BUFFER', True) else 'false'}\n"
        f"DEBUG_MODE={'true' if cfg.get('DEBUG_MODE') else 'false'}\n"
        f"TARGET_BUFFER_DAYS={cfg['TARGET_BUFFER_DAYS']}\n"
        f"STEADY_UPLOADS_PER_DAY={cfg['STEADY_UPLOADS_PER_DAY']}\n"
        f"CATCHUP_UPLOADS_PER_DAY={cfg['CATCHUP_UPLOADS_PER_DAY']}\n"
        f"MAX_UPLOADS_PER_DAY={cfg['MAX_UPLOADS_PER_DAY']}\n"
        f"UPLOADS_PER_DAY={cfg['UPLOADS_PER_DAY']}\n\n"
        f"UPLOAD_MODE={cfg['UPLOAD_MODE']}\n"
        f"GAP_MINUTES={cfg['GAP_MINUTES']}\n"
        f"TARGET_DURATION_SEC={cfg['TARGET_DURATION_SEC']}\n"
        f"SCHEDULE_AHEAD_DAYS={cfg['SCHEDULE_AHEAD_DAYS']}\n"
        f"TODAY_DATE_UTC={cfg['TODAY_DATE_UTC']}\n"
        f"UPLOADED_TODAY={cfg['UPLOADED_TODAY']}\n"
        f"SERIES_INDEX={cfg['SERIES_INDEX']}\n"
        f"SERIES_NEXT_AYAH={cfg['SERIES_NEXT_AYAH']}\n"
        f"SERIES_RECITER={cfg['SERIES_RECITER']}\n"
        f"SLOT_INDEX_TODAY={cfg['SLOT_INDEX_TODAY']}\n\n"
        "[LIVE_STATUS]\n"
        f"LAST_RUN_UTC={now_utc}\n"
        f"LAST_RESULT={last_result}\n"
        f"LAST_UPLOADED_VIDEO={last_video}\n"
        f"LAST_VIDEO_URL={last_video_url or 'N/A'}\n"
        f"LAST_SCHEDULED_IST={last_scheduled_ist or 'N/A'}\n"
        f"LAST_PILLAR={last_pillar or 'N/A'}\n"
        f"LAST_RECITER={last_reciter or 'N/A'}\n"
        f"LAST_DURATION_SEC={last_duration_sec or 'N/A'}\n"
        f"LAST_RUN_ELAPSED_SEC={last_run_elapsed_sec or 'N/A'}\n"
        f"REMAINING_TODAY={remaining}\n"
        f"BUFFER_STATUS={buffer_status or 'N/A'}\n"
        f"SERIES_PROGRESS=Surah {s_num} ({s_name}) Ayah {cfg['SERIES_NEXT_AYAH']}/{s_total} [Catalog: {surah_total_catalog} Surahs] | Reciter: {cfg['SERIES_RECITER'] or 'auto'}\n"
        f"SPRITES_TOTAL={sprites_count}\n"
        f"RENDERS_HISTORY_COUNT={renders_count}\n"
        f"NICHE_30D_ROWS={niche_count}\n"
        f"AI_TOPICS_COUNT={topics_count}\n"
        f"DB_IDEAS_COUNT={ideas_count}\n"
        f"X_AI_SCORE={weekly.get('combined_x_score', 0.0)}\n"
        f"X_AI_R2={weekly.get('r2_fit', 0.0)}\n"
        f"STORAGE_USED_MB={snap['total_used_mb']} / {snap['total_budget_mb']} MB ({snap['pct']}%)\n"
        f"STORAGE_FREE_MB={snap['free_mb']} MB\n"
        f"DAILY_NOTE={note_val}\n"
    )
    CONFIG_FILE.write_text(content, encoding="utf-8")


def _write_last_upload_json(
    title: str,
    publish_at_iso: str,
    url: str,
    reciter: str,
    pillar: str,
    duration_sec: float,
    publish_mode: str,
) -> None:
    try:
        LAST_UPLOAD_JSON.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "title": title,
            "publish_at": publish_at_iso,
            "url": url,
            "reciter": reciter,
            "pillar": pillar,
            "duration_sec": duration_sec,
            "publish_mode": publish_mode,
            "updated_utc": datetime.now(timezone.utc).isoformat(),
        }
        LAST_UPLOAD_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"[cloud] Could not write data/last_upload.json: {exc}", file=sys.stderr)


def run_previous_run_audits(studio: StudioOrchestrator, db_store: StudioDBStore) -> str:
    due = db_store.get_due_upload_audits()
    if not due:
        return ""
    notes: List[str] = []
    has_helper = hasattr(studio.youtube_api, "audit_video_status")
    yt = (
        getattr(studio.youtube_api, "service", None)
        or getattr(studio.youtube_api, "_service", None)
        or getattr(studio.youtube_api, "youtube", None)
    )
    if not has_helper and yt is None:
        return ""
    for item in due:
        vid, reciter, title = item["video_id"], item["reciter"], item["title"]
        try:
            if has_helper:
                audit = studio.youtube_api.audit_video_status(vid)
                if not audit.get("ok"):
                    continue
                reasons = audit.get("reasons", [])
            else:
                resp = yt.videos().list(part="status,contentDetails", id=vid).execute()
                items = resp.get("items") or []
                if not items:
                    continue
                info = items[0]
                status_obj = info.get("status", {})
                cd_obj = info.get("contentDetails", {})
                reasons = []
                if cd_obj.get("licensedContent") is True:
                    reasons.append("licensedContent=True (likely Content ID)")
                if status_obj.get("uploadStatus") in ("rejected", "failed"):
                    reasons.append(f"uploadStatus={status_obj.get('uploadStatus')}")
                if status_obj.get("rejectionReason"):
                    reasons.append(f"rejection={status_obj.get('rejectionReason')}")
                blocked = (cd_obj.get("regionRestriction") or {}).get("blocked")
                if blocked:
                    reasons.append(f"regionBlocked={len(blocked)} regions")
            if reasons:
                reason_str = "; ".join(reasons)
                db_store.resolve_upload_audit(
                    vid, reciter, is_flagged=True, reason=reason_str
                )
                msg = f"BANNED reciter {reciter} ({title[:40]}): {reason_str}"
                print(f"[audit] {msg}")
                notes.append(msg)
            else:
                db_store.resolve_upload_audit(
                    vid, reciter, is_flagged=False, reason="clean"
                )
                print(f"[audit] CLEAN: {vid} ({reciter})")
        except Exception as exc:
            print(f"[audit] Check skipped for {vid}: {exc}", file=sys.stderr)
    return " | ".join(notes)


def _pick_reciter_from_pool(pool: List[str], locked: str = "") -> str:
    if locked and locked in pool:
        return locked
    return pool[0] if pool else CLAIM_FRIENDLY_RECITERS[0]


def _build_pillar_item(
    pillar: str,
    cfg: Dict[str, Any],
    studio: StudioOrchestrator,
    active_reciters: List[str],
    db_store: StudioDBStore,
) -> Tuple[Dict[str, Any], str, bool, str, str]:
    pool = active_reciters or _get_reciter_pool(cfg)
    hashtag = cfg["CHANNEL_HASHTAG"]
    channel_tag = re.sub(r"[^A-Za-z0-9]", "", cfg["CHANNEL_NAME"]) or "Islamify"
    recent_refs = {
        str(r.get("surah_ref", "")).strip()
        for r in db_store.get_recent_render_history(limit=12)
        if r.get("surah_ref")
    }
    if pillar == "series":
        if not cfg.get("SERIES_RECITER") or cfg["SERIES_RECITER"] not in pool:
            cfg["SERIES_RECITER"] = _pick_reciter_from_pool(pool)
        locked_reciter = cfg["SERIES_RECITER"]
        total_surahs = db_store.get_surah_catalog_count()
        s_num, s_name, s_total = db_store.get_surah_by_seq(cfg["SERIES_INDEX"])
        ayah_num = cfg["SERIES_NEXT_AYAH"]
        if ayah_num > s_total:
            ayahs = studio.scout_bot.fetch_batch(s_num, 1, s_total) or []
            # Keep on-screen Arabic strictly matched to audio_2 (surah:1) so text & recitation align
            combined_ar = ayahs[0]["arabic"] if ayahs else ""
            combined_en = f"Complete Surah {s_name} ({s_num}) reminder: " + " ".join(
                a.get("english", "") for a in ayahs[:3]
            )
            summary_data = {
                "surah": s_num,
                "ayah": 1,
                "reference": f"{s_num}:1-{s_total}",
                "surah_name": s_name,
                "arabic": combined_ar,
                "english": combined_en[:320],
                "transliteration": f"Full Surah {s_name} Summary ({s_total} Verses)",
            }
            post_caption = (
                f"SURAH COMPLETE — Surah {s_name} ({s_num}, {s_total} Verses) | "
                f"We just finished our daily reflection series on Surah {s_name}. "
                f"Save this post and share your favorite verse below! "
                f"#Quran #Surah{s_name.replace('-', '').replace(' ', '')} #{channel_tag} #IslamicReminders"
            )
            cfg["SERIES_INDEX"] = (cfg["SERIES_INDEX"] + 1) % max(1, total_surahs)
            cfg["SERIES_NEXT_AYAH"] = 1
            other_reciters = [r for r in pool if r != locked_reciter] or pool
            cfg["SERIES_RECITER"] = other_reciters[0]
            return (
                summary_data,
                f"Complete Surah {s_name} Summary ({s_num}) #Shorts {hashtag}",
                True,
                post_caption,
                locked_reciter,
            )
        fetched = studio.scout_bot.fetch_batch(s_num, ayah_num, 1)
        if fetched and is_content_safe(fetched[0].get("english", "")):
            cfg["SERIES_NEXT_AYAH"] = ayah_num + 1
            fetched[0].setdefault("reference", f"{s_num}:{ayah_num}")
            return (
                fetched[0],
                f"Surah {s_name} Day {ayah_num}/{s_total} | {s_num}:{ayah_num} #Shorts {hashtag}",
                False,
                "",
                locked_reciter,
            )
        cfg["SERIES_NEXT_AYAH"] = ayah_num + 1
    db_ideas = db_store.get_ideas_for_pillar(pillar, exclude_refs=recent_refs, limit=25)
    if not db_ideas:
        db_ideas = db_store.get_ideas_for_pillar(
            "x_ai", exclude_refs=recent_refs, limit=25
        )
    random.shuffle(db_ideas)
    for idea in db_ideas:
        s_num, a_num = idea["surah"], idea["ayah"]
        ref_key = f"{s_num}:{a_num}"
        if not is_content_safe(idea.get("english", "")):
            continue
        db_store.mark_idea_used(idea["idea_key"])
        fetched = studio.scout_bot.fetch_batch(s_num, a_num, 1)
        if fetched and is_content_safe(fetched[0].get("english", "")):
            data = fetched[0]
            data.setdefault("reference", ref_key)
            if pillar == "sunnah" and idea.get("title"):
                data["surah_name"] = f"Sunnah • {idea.get('source', 'x_ai')}"
                return (
                    data,
                    f"Daily Sunnah: {idea['title']} #Shorts {hashtag}",
                    False,
                    "",
                    random.choice(pool),
                )
            return data, "", False, "", random.choice(pool)
    total_surahs = db_store.get_surah_catalog_count()
    for _ in range(12):
        s_num, _, s_total = db_store.get_surah_by_seq(
            random.randint(0, max(0, total_surahs - 1))
        )
        a_num = random.randint(1, max(1, s_total))
        ref_key = f"{s_num}:{a_num}"
        if ref_key in recent_refs:
            continue
        fetched = studio.scout_bot.fetch_batch(s_num, a_num, 1)
        if fetched and is_content_safe(fetched[0].get("english", "")):
            fetched[0].setdefault("reference", ref_key)
            return fetched[0], "", False, "", random.choice(pool)
    fetched = studio.scout_bot.fetch_batch(1, 1, 1)
    fetched[0].setdefault("reference", "1:1")
    return fetched[0], "", False, "", random.choice(pool)


def run_cloud_batch(
    override_count: int = -1, dry_run: bool = False, force_run: bool = False
) -> None:
    run_t0 = time.monotonic()
    cfg = read_config()
    db_store = StudioDBStore()
    rl_manager = WeeklyRLModelManager()
    storage_manager = DynamicStorageManager(total_budget_mb=1024.0)
    channel_name = cfg["CHANNEL_NAME"]
    channel_handle = cfg["CHANNEL_HANDLE"]
    reciter_pool = _get_reciter_pool(cfg)
    prune_sprite_queue_fifo(db_store, max_keep=MAX_CACHED_SPRITES)
    should_upload = (
        bool(cfg.get("UPLOAD_TO_YOUTUBE", True))
        and not dry_run
        and not bool(cfg.get("DEBUG_MODE"))
    )
    is_local_only = not should_upload
    studio = StudioOrchestrator()
    buffer_info = inspect_youtube_buffer(
        studio=studio,
        target_buffer_days=cfg["TARGET_BUFFER_DAYS"],
        steady_per_day=cfg["STEADY_UPLOADS_PER_DAY"],
        catchup_per_day=cfg["CATCHUP_UPLOADS_PER_DAY"],
        max_per_day=min(MAX_SAFE_UPLOADS, cfg["MAX_UPLOADS_PER_DAY"]),
    )
    buffer_status = buffer_info["summary"]
    print(f"[buffer:{channel_handle}] {buffer_status}")
    if override_count >= 0:
        daily_target = min(MAX_SAFE_UPLOADS, override_count)
    elif cfg.get("DYNAMIC_BUFFER", True):
        daily_target = buffer_info["recommended_daily"]
        cfg["UPLOADS_PER_DAY"] = daily_target
    else:
        daily_target = min(MAX_SAFE_UPLOADS, cfg["UPLOADS_PER_DAY"])
    if force_run:
        print(
            f"[cloud:{channel_handle}] FORCE_RUN=true — running 1 video now (upload={should_upload})."
        )
        count = 1
        daily_target = max(daily_target, cfg["UPLOADED_TODAY"] + 1)
    else:
        if daily_target <= 0:
            msg = "Paused (daily_target=0)"
            print(f"[cloud:{channel_handle}] {msg}.")
            write_status_to_config(
                cfg, msg, "None", db_store, rl_manager, storage_manager, buffer_status
            )
            return
        if override_count >= 0:
            count = min(daily_target, MAX_PER_RUN)
        else:
            remaining_today = max(0, daily_target - cfg["UPLOADED_TODAY"])
            count = min(remaining_today, MAX_PER_RUN)
        if count <= 0:
            msg = f"Daily quota reached ({cfg['UPLOADED_TODAY']}/{daily_target} today)"
            print(f"[cloud:{channel_handle}] {msg}.")
            write_status_to_config(
                cfg,
                msg,
                "Unchanged",
                db_store,
                rl_manager,
                storage_manager,
                buffer_status,
            )
            return
    mode = cfg["UPLOAD_MODE"]
    duration = cfg["TARGET_DURATION_SEC"]
    ahead_days = cfg["TARGET_BUFFER_DAYS"]
    audit_note = run_previous_run_audits(studio, db_store) if should_upload else ""
    active_reciters = db_store.get_active_reciters(reciter_pool)
    rl_status = rl_manager.status()
    rl_pattern = rl_status.get("golden", {}).get("best_pattern", "")
    rl_avoid_pattern = rl_status.get("golden", {}).get("avoid_pattern", "")
    rl_winning_tags: List[str] = rl_status.get("winning_tags", []) or []
    if rl_manager.should_auto_train_thursday():
        print(
            f"[cloud:{channel_handle}] Thursday detected — running weekly X AI refresh..."
        )
        cached = studio.sync_bot.sync_now()
        rl_manager.train_now(
            videos=cached.get("videos", []),
            benchmarks=db_store.get_benchmarks(),
            history_30d=db_store.get_niche_videos_30d(),
            debug_mode=is_local_only,
            manual=False,
            on_niche_saved=db_store.upsert_niche_videos,
        )
    ai_topics = db_store.get_topic_dictionary(limit=30)
    added_ideas = sync_x_ai_ideas_to_db(db_store, ai_topics)
    if added_ideas:
        print(
            f"[cloud:{channel_handle}] X AI content_ideas pool ready: {added_ideas} total idea(s) in SQLite."
        )
    pillars = ["series", "x_ai", "sunnah"]
    base_schedule_utc = buffer_info["next_start_utc"]
    slots_pool: List[datetime] = []
    for day_offset in range(0, 4):
        slots_pool.extend(
            build_daily_slots_ist(base_schedule_utc + timedelta(days=day_offset))
        )
    now_ist_floor = datetime.now(timezone.utc).astimezone(IST) + timedelta(minutes=30)
    future_slots = [s for s in slots_pool if s > now_ist_floor]
    if not future_slots:
        future_slots = build_daily_slots_ist(
            datetime.now(timezone.utc) + timedelta(days=1)
        )
    uploaded_ok = 0
    last_video = "None"
    last_result = "Starting..."
    last_error = ""
    daily_note = audit_note
    last_scheduled_ist = ""
    last_video_url = ""
    last_reciter = ""
    last_duration_sec = ""
    last_pillar = ""
    last_run_elapsed_sec = ""
    try:
        for idx in range(count):
            pillar = pillars[(cfg["SLOT_INDEX_TODAY"] + idx) % len(pillars)]
            publish_ist = (
                future_slots[idx % len(future_slots)] if mode == "schedule" else None
            )
            ayah_data, custom_title, is_summary, post_caption, reciter = (
                _build_pillar_item(pillar, cfg, studio, active_reciters, db_store)
            )
            if post_caption:
                daily_note = f"{daily_note} | {post_caption}".strip(" |")
            surah, ayah = ayah_data["surah"], ayah_data["ayah"]
            ayah_data.setdefault("reference", f"{surah}:{ayah}")
            print(
                f"[cloud:{channel_handle}] [{idx + 1}/{count} | Pillar={pillar} | Reciter={reciter} | Today {cfg['UPLOADED_TODAY']}/{daily_target}] "
                f"Surah {surah}:{ayah} -> target {publish_ist.strftime('%d/%m %I:%M %p IST') if publish_ist else mode}"
            )
            script = studio.script_bot.build_script(ayah_data, duration=duration)
            seo_meta = studio.seo_bot.optimize(
                ayah_data,
                content_type="short",
                custom_title=custom_title,
                rl_pattern=rl_pattern,
                rl_avoid_pattern=rl_avoid_pattern,
                rl_winning_tags=rl_winning_tags,
            )
            target_dur = 28 if is_summary else duration
            out_path, dur = studio.video_engine.render_video(
                ayah_data=ayah_data,
                quran_api=studio.quran_api,
                content_type="short",
                width=1080,
                height=1920,
                target_duration=target_dur,
                strict_duration=True,
                voice="random",
                reciter=reciter,
                intro_text=script["intro_text"],
                english_text=ayah_data["english"]
                if pillar == "sunnah" or is_summary
                else script["english_text"],
                extra_sprite_topics=rl_winning_tags,
                channel_name=channel_name,
                channel_handle=channel_handle,
                progress_cb=lambda msg: print(f"  -> {msg}"),
            )
            print(
                f"[cloud:{channel_handle}] Rendered {out_path.name} ({dur}s) | Reciter: {reciter} | {seo_meta['title']}"
            )
            if is_local_only:
                last_video = f"[LOCAL] {out_path.name} | {seo_meta['title']}"
                last_reciter = reciter
                last_duration_sec = f"{dur}s"
                last_pillar = pillar
                last_scheduled_ist = "local-only"
                last_run_elapsed_sec = f"{round(time.monotonic() - run_t0, 1)}s"
                uploaded_ok += 1
                last_result = f"Completed {uploaded_ok}/{count} (UPLOAD_TO_YOUTUBE=false — saved locally)"
                write_status_to_config(
                    cfg,
                    last_result,
                    last_video,
                    db_store,
                    rl_manager,
                    storage_manager,
                    buffer_status,
                    daily_note,
                    last_scheduled_ist=last_scheduled_ist,
                    last_video_url=last_video_url,
                    last_reciter=last_reciter,
                    last_duration_sec=last_duration_sec,
                    last_pillar=last_pillar,
                    last_run_elapsed_sec=last_run_elapsed_sec,
                )
                continue
            playlist_name = (
                f"Daily Sunnah — {channel_name}"
                if pillar == "sunnah"
                else f"Surah {ayah_data['surah_name']} — {channel_name}"
            )
            res = studio.youtube_api.upload_video(
                video_path=out_path,
                title=seo_meta["title"],
                description=seo_meta["description"],
                tags=seo_meta["tags"],
                mode=mode,
                publish_at_ist=publish_ist,
                playlist_title=playlist_name,
            )
            if res.get("ok"):
                uploaded_ok += 1
                cfg["UPLOADED_TODAY"] += 1
                cfg["SLOT_INDEX_TODAY"] += 1
                last_video = seo_meta["title"]
                video_id = res.get("id") or res.get("video_id") or ""
                if video_id:
                    db_store.log_upload_audit(
                        video_id=video_id,
                        reciter=reciter,
                        title=seo_meta["title"],
                        description=seo_meta["description"],
                        tags=seo_meta["tags"],
                        delay_hours=0,
                    )
                when_str = (
                    publish_ist.strftime("%d/%m %I:%M %p IST") if publish_ist else mode
                )
                last_result = f"Uploaded {uploaded_ok}/{count} ({pillar} -> {when_str} | {cfg['UPLOADED_TODAY']}/{daily_target} today)"
                print(
                    f"[cloud:{channel_handle}] Uploaded OK -> {res.get('url', '')} ({when_str})"
                )
                last_scheduled_ist = when_str
                last_video_url = str(res.get("url", ""))
                last_reciter = reciter
                last_duration_sec = f"{dur}s"
                last_pillar = pillar
                last_run_elapsed_sec = f"{round(time.monotonic() - run_t0, 1)}s"
                _write_last_upload_json(
                    title=last_video,
                    publish_at_iso=publish_ist.astimezone(timezone.utc).isoformat()
                    if publish_ist
                    else "",
                    url=last_video_url,
                    reciter=reciter,
                    pillar=pillar,
                    duration_sec=dur,
                    publish_mode=mode,
                )
                # Keep rendered MP4 for GitHub Actions Artifact verification (runner is ephemeral)
                # try:
                #     out_path.unlink()
                # except OSError:
                #     pass
                write_status_to_config(
                    cfg,
                    last_result,
                    last_video,
                    db_store,
                    rl_manager,
                    storage_manager,
                    buffer_status,
                    daily_note,
                    last_scheduled_ist=last_scheduled_ist,
                    last_video_url=last_video_url,
                    last_reciter=last_reciter,
                    last_duration_sec=last_duration_sec,
                    last_pillar=last_pillar,
                    last_run_elapsed_sec=last_run_elapsed_sec,
                )
            else:
                last_error = str(res.get("error", "Unknown upload error"))
                last_result = f"Upload error after {uploaded_ok}/{count}: {last_error}"
                last_run_elapsed_sec = f"{round(time.monotonic() - run_t0, 1)}s"
                print(f"[cloud:{channel_handle}] {last_result}", file=sys.stderr)
                write_status_to_config(
                    cfg,
                    last_result,
                    last_video,
                    db_store,
                    rl_manager,
                    storage_manager,
                    buffer_status,
                    daily_note,
                    last_scheduled_ist=last_scheduled_ist,
                    last_video_url=last_video_url,
                    last_reciter=last_reciter,
                    last_duration_sec=last_duration_sec,
                    last_pillar=last_pillar,
                    last_run_elapsed_sec=last_run_elapsed_sec,
                )
        force_tag = " [FORCED]" if force_run else ""
        if last_error and uploaded_ok < count:
            last_result = f"Completed {uploaded_ok}/{count} this run{force_tag} | ERROR: {last_error[:180]}"
        else:
            last_result = f"Completed {uploaded_ok}/{count} this run{force_tag} ({cfg['UPLOADED_TODAY']}/{daily_target} today, target +{ahead_days}d buffer)"
    finally:
        last_run_elapsed_sec = f"{round(time.monotonic() - run_t0, 1)}s"
        prune_sprite_queue_fifo(db_store, max_keep=MAX_CACHED_SPRITES)
        write_status_to_config(
            cfg,
            last_result,
            last_video,
            db_store,
            rl_manager,
            storage_manager,
            buffer_status,
            daily_note,
            last_scheduled_ist=last_scheduled_ist,
            last_video_url=last_video_url,
            last_reciter=last_reciter,
            last_duration_sec=last_duration_sec,
            last_pillar=last_pillar,
            last_run_elapsed_sec=last_run_elapsed_sec,
        )
        print(f"[cloud:{channel_handle}] Updated studio_config.txt -> {last_result}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Islamify Studio Headless Cloud Runner"
    )
    parser.add_argument(
        "--count", type=int, default=-1, help="Override UPLOADS_PER_DAY (0-6)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Render only; skip YouTube upload"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass daily upload limit and run 1 video now",
    )
    args = parser.parse_args()
    run_cloud_batch(
        override_count=args.count, dry_run=args.dry_run, force_run=args.force
    )
