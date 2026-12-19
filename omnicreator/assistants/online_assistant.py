import atexit
from datetime import datetime, timezone
import json
from pathlib import Path
from queue import Queue
import re
import threading
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
SPRITE_DIR = BASE_DIR / "assets" / "sprites"
OUTPUT_DIR = BASE_DIR / "outputs"
MEMORY_FILE = BASE_DIR / "data" / "duck_memory.json"
DASHBOARD_URL = "http://127.0.0.1:5000"

MAX_MEMORY_CHARS = 6000  # Rolling character cap for pasted conversation history
MAX_MEMORY_TURNS = 20  # Hard cap on stored turns


class OnlineStudioAssistant:
    """Read-only Duck.ai reporter in the single Chromium instance with persistent local rolling memory."""

    def __init__(
        self, studio_ref: Any, rl_manager: Any, db_store: Optional[Any] = None
    ) -> None:
        self.studio = studio_ref
        self.rl_manager = rl_manager
        self.db_store = db_store
        self._mem_lock = threading.RLock()
        self._memory: List[Dict[str, str]] = self._load_memory()
        self._jobs: Queue[tuple[str, Dict[str, Any], threading.Event]] = Queue()
        self._stop_event = threading.Event()
        self._ready = threading.Event()
        self._worker = threading.Thread(
            target=self._browser_loop, daemon=True, name="DuckAIWorker"
        )
        self._worker.start()
        atexit.register(self.shutdown)

    def shutdown(self) -> None:
        self._stop_event.set()
        self._jobs.put(("__STOP__", {}, threading.Event()))

    # ---------------- Persistent Rolling Memory ----------------
    def _load_memory(self) -> List[Dict[str, str]]:
        if not MEMORY_FILE.exists():
            return []
        try:
            raw = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                return [
                    {
                        "role": str(x.get("role", "")),
                        "text": str(x.get("text", "")),
                        "ts": str(x.get("ts", "")),
                    }
                    for x in raw
                    if isinstance(x, dict)
                    and x.get("role") in ("user", "assistant")
                    and x.get("text")
                ][-MAX_MEMORY_TURNS:]
        except Exception:
            pass
        return []

    def _save_memory(self) -> None:
        try:
            MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
            MEMORY_FILE.write_text(
                json.dumps(
                    self._memory[-MAX_MEMORY_TURNS:], ensure_ascii=False, indent=2
                ),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _append_memory(self, question: str, reply: str) -> None:
        if not question.strip() or not reply.strip() or reply.startswith("["):
            return
        ts = datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC")
        clean_reply = re.sub(
            r"^Duck\.ai said:\s*", "", reply.strip(), flags=re.IGNORECASE
        )
        with self._mem_lock:
            self._memory.append({"role": "user", "text": question.strip(), "ts": ts})
            self._memory.append({"role": "assistant", "text": clean_reply, "ts": ts})
            self._memory = self._memory[-MAX_MEMORY_TURNS:]
            self._save_memory()

    def _build_memory_block(self) -> str:
        with self._mem_lock:
            if not self._memory:
                return ""
            selected: List[str] = []
            used_chars = 0
            for entry in reversed(self._memory):
                speaker = "USER" if entry["role"] == "user" else "DUCK.AI"
                line = f"{speaker}: {entry['text']}"
                if used_chars + len(line) + 1 > MAX_MEMORY_CHARS:
                    break
                selected.append(line)
                used_chars += len(line) + 1
            if not selected:
                return ""
            selected.reverse()
            return (
                "=== RECENT CONVERSATION MEMORY (LOCAL ROLLING CONTEXT) ===\n"
                + "\n".join(selected)
                + "\n"
            )

    def clear_memory(self) -> None:
        with self._mem_lock:
            self._memory = []
            self._save_memory()

    def memory_stats(self) -> Dict[str, Any]:
        with self._mem_lock:
            total_chars = sum(len(x.get("text", "")) for x in self._memory)
            return {
                "messages": len(self._memory),
                "chars": total_chars,
                "max_chars": MAX_MEMORY_CHARS,
            }

    @staticmethod
    def _fmt_iso_utc(iso_str: str) -> str:
        if not iso_str:
            return "--"
        try:
            dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(
                timezone.utc
            )
            return dt.strftime("%d/%m/%y %H:%M:%S UTC")
        except ValueError:
            return iso_str

    def build_live_context(self) -> str:
        cached = self.studio.sync_bot.get_cached_state()
        videos: List[Dict[str, Any]] = cached.get("videos", [])
        stats = cached.get("stats", {})

        subs = int(stats.get("subscribers", 0) or 0)
        views = int(stats.get("views", 0) or 0)
        vid_count = int(stats.get("videos", 0) or 0)
        stats_line = (
            f"{subs} subscribers, {views} total views, {vid_count} public videos."
            if (subs > 0 or views > 0 or vid_count > 0 or videos)
            else "Initial YouTube sync is still loading (do NOT treat as zero)."
        )

        scheduled = [v for v in videos if v.get("is_scheduled")]
        public_vids = [
            v
            for v in videos
            if v.get("privacy") == "public" and not v.get("is_scheduled")
        ]
        sprites = (
            sorted([p.name for p in SPRITE_DIR.iterdir() if p.is_file()])
            if SPRITE_DIR.exists()
            else []
        )
        renders = (
            sorted([p.name for p in OUTPUT_DIR.iterdir() if p.is_file()])
            if OUTPUT_DIR.exists()
            else []
        )
        py_files = sorted(
            str(p.relative_to(BASE_DIR))
            for p in BASE_DIR.rglob("*.py")
            if ".venv" not in str(p)
        )

        next_up = cached.get("next_up")
        next_line = (
            f"{next_up.get('title', '')} at {self._fmt_iso_utc(next_up.get('publish_at', ''))}"
            if next_up
            else "None"
        )
        rl_status = self.rl_manager.status()
        weekly = rl_status.get("weekly", {})
        golden = rl_status.get("golden", {})
        top_real = getattr(self.rl_manager, "top_real_examples", []) or []
        weak_real = getattr(self.rl_manager, "weak_real_examples", []) or []
        winning_tags = rl_status.get("winning_tags", []) or []
        observations = (
            rl_status.get("observations", "") or "No observations recorded yet."
        )

        db_summary = (
            self.db_store.get_usage_summary()
            if self.db_store
            else "Database not attached"
        )
        now_utc = datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC")

        return (
            f"=== ISLAMIFY STUDIO — READ-ONLY TELEMETRY (DUCK.AI REPORTER) ===\n"
            f"Role split: You are Duck.ai, a READ-ONLY stats/info reporter. "
            f"X AI (core/rl_niche_model.py) is the SEPARATE scikit-learn Ridge RL engine that drives video generation & title patterns.\n"
            f"Current UTC: {now_utc}\n"
            f"Channel: Islamify (@islamify-ai)\n"
            f"Channel Stats: {stats_line} | Recent sync: {len(scheduled)} scheduled, {len(public_vids)} public.\n"
            f"Next Scheduled Video: {next_line}\n"
            f"Database: {db_summary}\n"
            f"X AI (RL Engine) Status: {rl_status.get('training_status', 'idle').upper()} ({rl_status.get('progress_pct', 0)}%) | Job: {rl_status.get('current_job', 'Standing by')}\n"
            f"X AI Weekly Active: X={weekly.get('combined_x_score', 0.0)} views | Avg={weekly.get('avg_views', 0.0)} | R2={weekly.get('r2_fit', 0.0)} | Samples={weekly.get('samples_used', 0)} (30d={weekly.get('total_30d_entries', 0)}, fresh={weekly.get('web_samples_fetched', 0)})\n"
            f"X AI Golden Backup: X={golden.get('combined_x_score', 0.0)} views | Avg={golden.get('avg_views', 0.0)} | R2={golden.get('r2_fit', 0.0)}\n"
            f"X AI Last Train Note: {rl_status.get('last_train_note', 'None')}\n"
            f"X AI Observations: {observations}\n"
            f"X AI Files: data/x_ai_model.joblib ({rl_status.get('joblib_kb', 0.0)} KB), data/rl_weekly_model.json ({weekly.get('size_kb', 0.0)} KB), data/rl_golden_model.json ({golden.get('size_kb', 0.0)} KB), data/rl_checkpoint.json ({rl_status.get('checkpoint_kb', 0.0)} KB)\n"
            f"Winning Tags: {', '.join(winning_tags[:6]) if winning_tags else 'None yet'}\n"
            f"Top Real YouTube Shorts (DO MORE): {' | '.join(top_real) if top_real else 'Run Train Now to fetch live Shorts'}\n"
            f"Weak Real YouTube Shorts (AVOID): {' | '.join(weak_real) if weak_real else 'Run Train Now to fetch live Shorts'}\n"
            f"Autonomous Team (6 bots): ScoutBot, ScriptBot, RenderBot, SEOBot, UploadBot, SyncBot.\n"
            f"Integrated Modules (12): VidIQ-SEO, TubeBuddy-Tags, HookLab, Thumbnail-Forge, Chapter-Builder, "
            f"Scheduler-Guard, RL-TitleBandit, Hashtag-Optimizer, Caption-Sync, Audio-LUFS, Velocity-Tracker, SafeContent-Guard.\n"
            f"Cached Sprites ({len(sprites)}): {', '.join(sprites) if sprites else 'none'}\n"
            f"Local Renders ({len(renders)}): {', '.join(renders[:10]) if renders else 'none'}\n"
            f"Python Modules ({len(py_files)}): {', '.join(py_files[:22])}"
        )

    @staticmethod
    def _dismiss_dialogs(page: Any) -> None:
        for label in ("Continue", "Get Started", "Next", "I Agree", "Accept"):
            try:
                btn = page.get_by_role("button", name=label)
                if btn.count() > 0 and btn.first.is_visible():
                    btn.first.click()
                    page.wait_for_timeout(450)
            except Exception:
                pass

    @staticmethod
    def _extract_new_reply(before_text: str, after_text: str, question: str) -> str:
        marker = question.strip()
        if marker and marker in after_text:
            tail = after_text.rsplit(marker, 1)[1].strip()
        elif len(after_text) > len(before_text):
            tail = after_text[len(before_text) :].strip()
        else:
            tail = after_text.strip()

        for noise in (
            "2nd Opinion",
            "Jump to latest response",
            "Tools Fast",
            "All chats are private.",
            "AI can make mistakes.",
            "Duck.ai works best in the private",
            "We don't track you.",
            "By clicking 'Continue'",
        ):
            if noise in tail:
                tail = tail.split(noise, 1)[0].strip()

        tail = re.sub(
            r"^Duck\.ai said\s+(?:GPT-[\w.\- ]+|Claude[\w.\- ]+|Llama[\w.\- ]+|Mistral[\w.\- ]+|o\d[\w.\- ]+)\s*",
            "Duck.ai said: ",
            tail,
            flags=re.IGNORECASE,
        )
        tail = " ".join(tail.split()).strip()
        if tail and not tail.lower().startswith("duck.ai said"):
            tail = f"Duck.ai said: {tail}"
        return tail

    def _browser_loop(self) -> None:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=False,
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--start-maximized",
                ],
            )
            context = browser.new_context(
                no_viewport=True,
                locale="en-US",
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
            )
            context.add_init_script(
                "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
            )

            duck_page = context.new_page()
            try:
                duck_page.goto(
                    "https://duck.ai/", timeout=25000, wait_until="domcontentloaded"
                )
                duck_page.wait_for_timeout(1500)
                self._dismiss_dialogs(duck_page)
                self.studio.log_bus.push(
                    "OnlineAssistant",
                    "Single Chromium ready: Duck.ai tab warm (rolling memory enabled).",
                    level="success",
                )
            except Exception as exc:
                self.studio.log_bus.push(
                    "OnlineAssistant", f"Startup pre-warm warning: {exc}", level="error"
                )

            studio_page = context.new_page()
            try:
                studio_page.goto(
                    DASHBOARD_URL, timeout=20000, wait_until="domcontentloaded"
                )
                studio_page.bring_to_front()
            except Exception:
                pass

            self._ready.set()

            try:
                while not self._stop_event.is_set():
                    prompt, result_box, done_event = self._jobs.get()
                    if prompt == "__STOP__":
                        done_event.set()
                        break

                    question = result_box.pop("_question", "")
                    try:
                        new_btn = duck_page.locator(
                            "button:has-text('New Chat'), a:has-text('New Chat')"
                        )
                        if new_btn.count() > 0 and new_btn.first.is_visible():
                            new_btn.first.click()
                            duck_page.wait_for_timeout(500)
                        elif "duck.ai" not in duck_page.url:
                            duck_page.goto(
                                "https://duck.ai/",
                                timeout=25000,
                                wait_until="domcontentloaded",
                            )
                            duck_page.wait_for_timeout(1200)

                        self._dismiss_dialogs(duck_page)
                        textbox = duck_page.locator("textarea").first
                        textbox.wait_for(state="visible", timeout=10000)

                        before_text = (
                            duck_page.locator("main").inner_text()
                            if duck_page.locator("main").count() > 0
                            else ""
                        )
                        textbox.fill(prompt)
                        textbox.press("Enter")

                        duck_page.wait_for_timeout(1000)
                        self._dismiss_dialogs(duck_page)

                        last_clean = ""
                        stable_ticks = 0
                        for _ in range(20):
                            duck_page.wait_for_timeout(900)
                            body_text = duck_page.locator("body").inner_text()
                            if (
                                "84f2" in body_text
                                or "temporarily unavailable" in body_text.lower()
                            ):
                                raise RuntimeError(
                                    "Duck.ai temporarily unavailable (error 84f2)."
                                )

                            after_text = (
                                duck_page.locator("main").inner_text()
                                if duck_page.locator("main").count() > 0
                                else body_text
                            )
                            candidate = self._extract_new_reply(
                                before_text, after_text, question
                            )
                            if (
                                candidate
                                and "LIVE STUDIO STATE:" not in candidate
                                and len(candidate) > 12
                            ):
                                if candidate == last_clean:
                                    stable_ticks += 1
                                    if stable_ticks >= 2:
                                        break
                                else:
                                    last_clean = candidate
                                    stable_ticks = 0

                        if last_clean:
                            result_box["reply"] = last_clean
                            result_box["source"] = "duck-persistent"
                            self._append_memory(question, last_clean)
                        else:
                            sample = (
                                duck_page.locator("main").inner_text()[:260]
                                if duck_page.locator("main").count() > 0
                                else ""
                            ).replace("\n", " ")
                            result_box["reply"] = (
                                f"[No clean reply extracted. Raw tail: {sample}]"
                            )
                            result_box["source"] = "error"
                    except Exception as exc:
                        result_box["reply"] = f"[Assistant session error: {exc}]"
                        result_box["source"] = "error"
                    finally:
                        done_event.set()
            finally:
                context.close()
                browser.close()

    def ask_raw(self, prompt: str, timeout: float = 35.0) -> str:
        """Send a standalone prompt to Duck.ai without telemetry or rolling chat memory."""
        if not self._ready.wait(timeout=10.0):
            return ""
        marker = prompt.strip()[-80:] if len(prompt.strip()) > 80 else prompt.strip()
        result_box: Dict[str, Any] = {"_question": marker}
        done_event = threading.Event()
        self._jobs.put((prompt, result_box, done_event))
        if not done_event.wait(timeout=timeout):
            return ""
        reply = str(result_box.get("reply", "")).strip()
        if not reply or reply.startswith("["):
            return ""
        return re.sub(r"^Duck\.ai said:\s*", "", reply, flags=re.IGNORECASE).strip()

    def answer(self, question: str) -> Dict[str, Any]:
        self._ready.wait(timeout=15.0)
        context_block = self.build_live_context()
        memory_block = self._build_memory_block()
        prompt = (
            "You are Duck.ai, a READ-ONLY telemetry reporter inside Islamify Studio. "
            "Answer concisely and professionally using only the live state and conversation memory below. "
            "Do not claim to modify videos or settings; X AI (RL engine) handles that separately. "
            "Always format dates/times as DD/MM/YY HH:MM:SS UTC.\n\n"
            f"{context_block}\n\n"
            f"{memory_block}"
            f"USER QUESTION: {question}"
        )
        result_box: Dict[str, Any] = {"_question": question}
        done_event = threading.Event()
        self._jobs.put((prompt, result_box, done_event))
        finished = done_event.wait(timeout=35.0)
        if not finished:
            return {
                "reply": "[Assistant timed out waiting for Duck.ai response.]",
                "source": "timeout",
            }
        return result_box
