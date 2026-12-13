from datetime import datetime, timezone
from pathlib import Path
import threading
from typing import Any, Dict, List

from flask import Flask, jsonify, render_template, request, send_from_directory

from bots.base_bot import IST
from bots.team import StudioOrchestrator
from core.db_store import StudioDBStore
from core.modules import ModulesRegistry
from core.online_assistant import OnlineStudioAssistant
from core.quota_tracker import YouTubeQuotaTracker
from core.quran_api import QuranAPI
from core.rl_niche_model import WeeklyRLModelManager
from core.seo_engine import SEOEngine
from core.storage_manager import DynamicStorageManager
from core.video_engine import AVAILABLE_VOICES, OUTPUT_DIR

BASE_DIR = Path(__file__).resolve().parent

app = Flask(
    __name__,
    template_folder=str(BASE_DIR / "templates"),
    static_folder=str(BASE_DIR / "static"),
)

studio = StudioOrchestrator()
studio.start_all()
modules = ModulesRegistry(studio.seo_engine, studio.schedule_heap, studio.log_bus)
db_store = StudioDBStore()
rl_manager = (
    WeeklyRLModelManager()
)  # X AI: scikit-learn Ridge + 30d yt-dlp full metadata
quota_tracker = YouTubeQuotaTracker()
storage_manager = DynamicStorageManager(total_budget_mb=1024.0)
assistant = OnlineStudioAssistant(
    studio, rl_manager, db_store=db_store
)  # Duck.ai: read-only reporter
studio.script_engine.attach_duck(assistant)  # Duck.ai: read-only reporter

DEBUG_MODE = False


def _save_live_benchmarks(rows: List[Dict[str, Any]]) -> None:
    """Persist live yt-dlp niche benchmarks into SQLite niche_benchmarks."""
    if DEBUG_MODE or not rows:
        return
    now_utc = datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC")
    try:
        conn = db_store._connect()
        try:
            for b in rows:
                conn.execute(
                    """
                    INSERT INTO niche_benchmarks
                        (pattern_id, pattern_template, source, weight, avg_outlier_views, outcome, notes, updated_utc)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(pattern_id) DO UPDATE SET
                        pattern_template = excluded.pattern_template,
                        source = excluded.source,
                        weight = excluded.weight,
                        avg_outlier_views = excluded.avg_outlier_views,
                        outcome = excluded.outcome,
                        notes = excluded.notes,
                        updated_utc = excluded.updated_utc
                    """,
                    (
                        str(b.get("id", "")),
                        str(b.get("pattern", "")),
                        str(b.get("source", "yt-dlp-30d")),
                        float(b.get("weight", 1.0)),
                        int(b.get("outlier_views", 0)),
                        str(b.get("outcome", "neutral")),
                        str(b.get("notes", "")),
                        now_utc,
                    ),
                )
            conn.commit()
        finally:
            conn.close()
    except Exception as exc:
        studio.log_bus.push(
            "RL-TitleBandit", f"Benchmark save warning: {exc}", level="error"
        )


@app.route("/")
def index() -> str:
    return render_template("index.html")


@app.route("/outputs/<path:filename>")
def serve_output(filename: str):
    return send_from_directory(str(OUTPUT_DIR), filename)


@app.route("/api/bootstrap", methods=["GET"])
def api_bootstrap():
    return jsonify(
        {
            "surahs": QuranAPI.list_surahs(),
            "voices": AVAILABLE_VOICES,
            "reciters": QuranAPI.list_reciters(),
            "gpu": "RTX 3050 NVENC"
            if studio.video_engine.nvenc_available
            else "CPU x264",
            "debug_mode": DEBUG_MODE,
            "now_utc": datetime.now(timezone.utc).isoformat(),
        }
    )


@app.route("/api/debug/toggle", methods=["POST"])
def api_debug_toggle():
    global DEBUG_MODE
    payload = request.get_json(silent=True) or {}
    DEBUG_MODE = bool(payload.get("enabled", not DEBUG_MODE))
    state_lbl = (
        "ON (nothing saved to DB/RL files)"
        if DEBUG_MODE
        else "OFF (live persistence active)"
    )
    studio.log_bus.push("Studio", f"Debug mode turned {state_lbl}", level="info")
    return jsonify({"ok": True, "debug_mode": DEBUG_MODE})


@app.route("/api/rl/train-now", methods=["POST"])
def api_rl_train_now():
    cached = studio.sync_bot.get_cached_state()
    videos = list(cached["videos"])
    benchmarks = db_store.get_benchmarks()
    history_30d = db_store.get_niche_videos_30d()
    dbg = DEBUG_MODE

    def _run_training() -> None:
        status = rl_manager.train_now(
            videos,
            benchmarks,
            history_30d=history_30d,
            debug_mode=dbg,
            manual=True,
            on_benchmarks_updated=_save_live_benchmarks,
            on_niche_saved=db_store.upsert_niche_videos,
        )
        if not dbg:
            db_store.upsert_rl_model(
                "weekly",
                status["weekly"].get("label", "Weekly Active"),
                status["weekly"].get("avg_views", 0.0),
                status["weekly"].get("combined_x_score", 0.0),
                status["weekly"].get("best_pattern", ""),
            )
            db_store.upsert_rl_model(
                "golden",
                status["golden"].get("label", "Golden Backup"),
                status["golden"].get("avg_views", 0.0),
                status["golden"].get("combined_x_score", 0.0),
                status["golden"].get("best_pattern", ""),
            )
        studio.log_bus.push(
            "RL-TitleBandit", status["last_train_note"], level="success"
        )
        if status.get("observations"):
            studio.log_bus.push("RL-TitleBandit", status["observations"], level="info")

    threading.Thread(target=_run_training, daemon=True, name="XAITrainer").start()
    return jsonify({"ok": True, "started": True, **rl_manager.status()})


@app.route("/api/state", methods=["GET"])
def api_state():
    cached = studio.sync_bot.get_cached_state()
    videos = cached["videos"]
    benchmarks = db_store.get_benchmarks()

    if videos:
        modules.rl_bandit.learn_from_videos(videos)
        modules.velocity_tracker.update(videos)
        rl_manager.evaluate(videos, debug_mode=DEBUG_MODE)

        if rl_manager.should_auto_train_thursday():
            history_30d = db_store.get_niche_videos_30d()

            def _auto_thu() -> None:
                st = rl_manager.train_now(
                    list(videos),
                    list(benchmarks),
                    history_30d=history_30d,
                    debug_mode=DEBUG_MODE,
                    manual=False,
                    on_benchmarks_updated=_save_live_benchmarks,
                    on_niche_saved=db_store.upsert_niche_videos,
                )
                if not DEBUG_MODE:
                    db_store.upsert_rl_model(
                        "weekly",
                        st["weekly"].get("label", "Weekly Active"),
                        st["weekly"].get("avg_views", 0.0),
                        st["weekly"].get("combined_x_score", 0.0),
                        st["weekly"].get("best_pattern", ""),
                    )
                    db_store.upsert_rl_model(
                        "golden",
                        st["golden"].get("label", "Golden Backup"),
                        st["golden"].get("avg_views", 0.0),
                        st["golden"].get("combined_x_score", 0.0),
                        st["golden"].get("best_pattern", ""),
                    )
                studio.log_bus.push(
                    "RL-TitleBandit", st["last_train_note"], level="success"
                )

            threading.Thread(
                target=_auto_thu, daemon=True, name="AutoThuTrainer"
            ).start()

    renders: List[Dict[str, Any]] = []
    if OUTPUT_DIR.exists():
        for p in sorted(
            OUTPUT_DIR.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True
        ):
            if p.suffix.lower() in (".mp4", ".png"):
                st = p.stat()
                renders.append(
                    {
                        "filename": p.name,
                        "media_type": "image"
                        if p.suffix.lower() == ".png"
                        else "video",
                        "size_mb": round(st.st_size / (1024 * 1024), 2),
                        "url": f"/outputs/{p.name}",
                    }
                )

    return jsonify(
        {
            "now_utc": datetime.now(timezone.utc).isoformat(),
            "gpu": "RTX 3050 NVENC"
            if studio.video_engine.nvenc_available
            else "CPU x264",
            "debug_mode": DEBUG_MODE,
            "yt_quota": quota_tracker.status(),
            "storage": storage_manager.snapshot(),
            "db_summary": db_store.get_usage_summary(),
            "rl_status": rl_manager.status(),
            "recommendations": rl_manager.get_recommendations(benchmarks),
            "stats": cached["stats"],
            "next_up": cached["next_up"],
            "last_sync_utc": cached["last_sync_utc"],
            "team": studio.get_team_snapshot(),
            "modules": modules.snapshots(),
            "logs": studio.log_bus.get_recent(80),
            "last_preview": studio.render_bot.get_last_preview(),
            "renders": renders,
            "youtube_videos": videos,
        }
    )


@app.route("/api/sync", methods=["POST"])
def api_sync():
    state = studio.sync_bot.sync_now()
    quota_tracker.consume("list", custom_cost=3)
    return jsonify({"ok": True, "state": state})


@app.route("/api/search", methods=["GET"])
def api_search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"results": []})
    return jsonify({"results": studio.video_trie.search_prefix(q, limit=12)})


@app.route("/api/surah/<int:surah_num>", methods=["GET"])
def api_surah_info(surah_num: int):
    try:
        info = studio.quran_api.get_surah_info(surah_num)
        return jsonify({"ok": True, "info": info})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/render/batch", methods=["POST"])
def api_render_batch():
    payload = request.get_json(silent=True) or {}
    if not str(payload.get("custom_title", "")).strip():
        payload["rl_pattern"] = rl_manager.golden.get("best_pattern", "")
        payload["rl_avoid_pattern"] = rl_manager.golden.get("avoid_pattern", "")
        payload["rl_winning_tags"] = rl_manager.winning_tags
        payload["rl_feature_weights"] = rl_manager.weekly.get("feature_weights", {})
    try:
        res = studio.render_bot.enqueue_batch(payload)
        return jsonify({"ok": True, **res})
    except Exception as exc:
        studio.log_bus.push("RenderBot", f"Batch error: {exc}", level="error")
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.route("/api/seo/score", methods=["POST"])
def api_seo_score():
    payload = request.get_json(silent=True) or {}
    title = str(payload.get("title", ""))
    description = str(payload.get("description", ""))
    raw_tags = payload.get("tags", "")
    tags = [
        t.strip()
        for t in (raw_tags.split(",") if isinstance(raw_tags, str) else raw_tags)
        if str(t).strip()
    ]
    content_type = str(payload.get("content_type", "short"))
    expanded_tags = modules.tubebuddy_tags.run(tags, content_type=content_type)
    report = modules.vidiq_seo.run(
        title=title,
        description=description,
        tags=expanded_tags,
        content_type=content_type,
    )
    hooks = modules.hook_lab.run(report["signed_title"], expanded_tags)
    return jsonify({"ok": True, **report, "tags": expanded_tags, "hooks_ok": hooks})


@app.route("/api/renders/delete", methods=["POST"])
def api_renders_delete():
    payload = request.get_json(silent=True) or {}
    filename = Path(str(payload.get("filename", ""))).name
    target = OUTPUT_DIR / filename
    if not filename or not target.exists():
        return jsonify({"ok": False, "error": "File not found"}), 404
    target.unlink()
    studio.log_bus.push("RenderBot", f"Deleted local file: {filename}")
    return jsonify({"ok": True, "deleted": filename})


@app.route("/api/renders/delete-all", methods=["POST"])
def api_renders_delete_all():
    removed = 0
    if OUTPUT_DIR.exists():
        for p in OUTPUT_DIR.iterdir():
            if p.is_file() and p.suffix.lower() in (".mp4", ".png"):
                p.unlink()
                removed += 1
    studio.log_bus.push("RenderBot", f"Cleared {removed} local render(s).")
    return jsonify({"ok": True, "removed": removed})


@app.route("/api/youtube/upload-local", methods=["POST"])
def api_youtube_upload_local():
    payload = request.get_json(silent=True) or {}
    filename = Path(str(payload.get("filename", ""))).name
    target = OUTPUT_DIR / filename
    if not filename or not target.exists():
        return jsonify({"ok": False, "error": "Local file not found"}), 404

    raw_title = str(payload.get("title", filename))
    ctype = "video" if "_video_" in filename.lower() else "short"
    signed_title = SEOEngine.ensure_signature(raw_title, content_type=ctype)
    description = modules.hashtag_opt.run(
        str(payload.get("description", "")), content_type=ctype
    )
    tags_raw = payload.get("tags", "")
    base_tags = [
        t.strip()
        for t in (tags_raw.split(",") if isinstance(tags_raw, str) else tags_raw)
        if str(t).strip()
    ]
    tags = modules.tubebuddy_tags.run(base_tags, content_type=ctype)

    mode = str(payload.get("mode", "unlisted"))
    publish_dt = None
    start_utc_str = str(payload.get("start_utc", "")).strip()
    if mode == "schedule" and start_utc_str:
        try:
            publish_dt = datetime.fromisoformat(start_utc_str).replace(
                tzinfo=timezone.utc
            )
        except ValueError:
            publish_dt = None
    modules.scheduler_guard.validate(publish_dt)

    studio.upload_bot.enqueue_upload(
        {
            "path": str(target),
            "title": signed_title,
            "description": description,
            "tags": tags,
            "mode": mode,
            "publish_at_ist": publish_dt.astimezone(IST) if publish_dt else None,
        }
    )
    quota_tracker.consume("upload")
    return jsonify({"ok": True, "queued": filename, "signed_title": signed_title})


@app.route("/api/youtube/update-status", methods=["POST"])
def api_youtube_update_status():
    payload = request.get_json(silent=True) or {}
    video_id = str(payload.get("video_id", "")).strip()
    action = str(payload.get("action", "go_live")).strip()
    if not video_id:
        return jsonify({"ok": False, "error": "Missing video_id"}), 400

    if action == "go_live":
        res = studio.youtube_api.set_video_status(video_id, privacy="public")
        if res.get("ok"):
            studio.log_bus.push(
                "UploadBot",
                f"Flipped video {video_id} to PUBLIC (Go Live).",
                level="success",
            )
        else:
            studio.log_bus.push(
                "UploadBot",
                f"Go Live failed for {video_id}: {res.get('error')}",
                level="error",
            )
    elif action == "reschedule":
        dt_str = str(payload.get("publish_utc", "")).strip()
        dt_utc = None
        for fmt in (
            "%d/%m/%y %H:%M:%S",
            "%d/%m/%y %H:%M",
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%dT%H:%M:%S",
        ):
            try:
                dt_utc = datetime.strptime(dt_str, fmt).replace(tzinfo=timezone.utc)
                break
            except ValueError:
                continue
        if dt_utc is None:
            return jsonify(
                {
                    "ok": False,
                    "error": "Use DD/MM/YY HH:MM:SS or YYYY-MM-DDTHH:MM (UTC).",
                }
            ), 400
        res = studio.youtube_api.set_video_status(
            video_id, privacy="private", publish_at_utc=dt_utc
        )
        if res.get("ok"):
            studio.log_bus.push(
                "UploadBot",
                f"Rescheduled {video_id} -> {dt_utc.strftime('%d/%m/%y %H:%M:%S UTC')}",
                level="success",
            )
        else:
            studio.log_bus.push(
                "UploadBot",
                f"Reschedule failed for {video_id}: {res.get('error')}",
                level="error",
            )
    else:
        return jsonify({"ok": False, "error": "Unknown action"}), 400

    if res.get("ok"):
        quota_tracker.consume("update")
        studio.sync_bot.sync_now()
    return jsonify(res)


@app.route("/api/youtube/delete", methods=["POST"])
def api_youtube_delete():
    payload = request.get_json(silent=True) or {}
    video_id = str(payload.get("video_id", "")).strip()
    if not video_id:
        return jsonify({"ok": False, "error": "Missing video_id"}), 400
    res = studio.youtube_api.delete_video(video_id)
    if res.get("ok"):
        quota_tracker.consume("delete")
        studio.log_bus.push(
            "UploadBot",
            f"Permanently deleted YouTube video: {video_id}",
            level="warning",
        )
        studio.sync_bot.sync_now()
    return jsonify(res)


@app.route("/api/assistant/ask", methods=["POST"])
def api_assistant_ask():
    payload = request.get_json(silent=True) or {}
    question = str(payload.get("question", "")).strip()
    if not question:
        return jsonify(
            {
                "ok": False,
                "reply": "Ask anything about sprites, renders, scheduled videos, or X AI.",
            }
        )
    return jsonify({"ok": True, **assistant.answer(question)})


@app.route("/api/rl/status", methods=["GET"])
def api_rl_status():
    return jsonify({"ok": True, **rl_manager.status()})


@app.route("/api/rl/restore-golden", methods=["POST"])
def api_rl_restore_golden():
    return jsonify({"ok": True, **rl_manager.fallback_to_golden(debug_mode=DEBUG_MODE)})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
