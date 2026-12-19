"""[Block (1) Start : Imports, Config & Reusable WorkflowCLIUtils]"""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional


class WorkflowCLIUtils:
    """Reusable helpers for repo detection, gh account switching, ETA formatting, and smooth progress UI."""

    SPINNER = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    @staticmethod
    def run_cmd(cmd: List[str], check: bool = False) -> subprocess.CompletedProcess:
        return subprocess.run(cmd, capture_output=True, text=True, check=check)

    @classmethod
    def detect_repo_from_git(cls, cwd: Path) -> str:
        """Reads 'owner/repo' from git remote origin inside the cloned satellite folder."""
        res = cls.run_cmd(["git", "-C", str(cwd), "remote", "get-url", "origin"])
        url = (res.stdout or "").strip()
        if not url:
            return ""
        m = re.search(r"github\.com[:/]([^/]+/[^/.]+?)(?:\.git)?$", url)
        return m.group(1) if m else ""

    @classmethod
    def get_active_gh_user(cls) -> str:
        res = cls.run_cmd(["gh", "api", "user", "-q", ".login"])
        return (res.stdout or "").strip() if res.returncode == 0 else ""

    @classmethod
    def switch_gh_user(cls, target_user: str) -> bool:
        if not target_user:
            return False
        current = cls.get_active_gh_user()
        if current.lower() == target_user.lower():
            return True
        res = cls.run_cmd(["gh", "auth", "switch", "--user", target_user])
        if res.returncode == 0:
            print(f"[auth] Switched gh account: {current or '?'} -> {target_user}")
            return True
        print(
            f"[auth] Could not switch to '{target_user}'. "
            f"Run 'gh auth login' once for {target_user}.\n"
            f"       Details: {(res.stderr or res.stdout).strip()}"
        )
        return False

    @staticmethod
    def read_channel_identity(cwd: Path) -> Dict[str, str]:
        info = {"name": "", "handle": "", "hashtag": ""}
        ch_file = cwd / "channel.txt"
        if not ch_file.exists():
            return info
        for line in ch_file.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k, v = k.strip().upper(), v.strip()
            if k == "CHANNEL_NAME":
                info["name"] = v
            elif k == "CHANNEL_HANDLE":
                info["handle"] = v
            elif k == "CHANNEL_HASHTAG":
                info["hashtag"] = v
        return info

    @staticmethod
    def fmt_seconds(sec: float) -> str:
        s = max(0, int(round(sec)))
        m, rem = divmod(s, 60)
        return f"{m:02d}:{rem:02d}"

    @staticmethod
    def render_progress_bar(
        pct: float,
        label: str,
        elapsed_sec: float,
        eta_sec: Optional[float],
        spinner: str = "⠋",
        step_info: str = "",
        width: int = 28,
    ) -> str:
        clamped = max(0.0, min(100.0, float(pct)))
        filled = int((clamped / 100.0) * width)
        bar = "█" * filled + "░" * (width - filled)
        eta_txt = (
            f"ETA {WorkflowCLIUtils.fmt_seconds(eta_sec)}"
            if eta_sec is not None
            else "ETA --:--"
        )
        el_txt = f"{WorkflowCLIUtils.fmt_seconds(elapsed_sec)}"
        step_txt = f" [{step_info}]" if step_info else ""
        return (
            f"\r{spinner} [{bar}] {clamped:5.1f}% | {el_txt} • {eta_txt}{step_txt} | "
            f"{label:<36}"
        )


""" [Block (1) End : Imports, Config & Reusable WorkflowCLIUtils]"""


""" [Block (2) Start : WorkflowLauncher Primary Class & Entry/Exit]"""


class WorkflowLauncher:
    """Triggers a satellite's manual GitHub Actions workflow with smooth live progress, ETA & logs."""

    def __init__(
        self,
        repo: str = "",
        workflow: str = "run.yml",
        workspace: Optional[Path] = None,
    ) -> None:
        self.workspace = (workspace or Path(os.getcwd())).resolve()
        self.repo = (
            repo or WorkflowCLIUtils.detect_repo_from_git(self.workspace)
        ).strip()
        self.workflow = workflow
        self.channel = WorkflowCLIUtils.read_channel_identity(self.workspace)

    def entry_point(self, **payload: Any) -> Dict[str, Any]:
        res = self.trigger_and_watch(
            upload_mode=str(payload.get("upload_mode", "auto")),
            custom_upload_count=str(payload.get("custom_upload_count", "1")),
            force_run=bool(payload.get("force_run", False)),
            reset_satellite=bool(payload.get("reset_satellite", False)),
            watch_logs=bool(payload.get("watch_logs", True)),
        )
        return self.exit_point(**res, **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        return {
            "source": "omnicreator.scripts.run_workflow",
            "status": status,
            "repo": self.repo,
            **payload,
        }

    def _find_latest_run_id(self) -> Optional[str]:
        res = WorkflowCLIUtils.run_cmd(
            [
                "gh",
                "run",
                "list",
                "--repo",
                self.repo,
                "--workflow",
                self.workflow,
                "--limit",
                "1",
                "--json",
                "databaseId,status,conclusion,url",
            ]
        )
        if res.returncode != 0 or not res.stdout.strip():
            return None
        try:
            items = json.loads(res.stdout)
            if items:
                return str(items[0]["databaseId"])
        except Exception:
            return None
        return None

    def _estimate_typical_duration(self, default_sec: float = 95.0) -> float:
        """Estimates total runtime from recent completed workflow runs."""
        res = WorkflowCLIUtils.run_cmd(
            [
                "gh",
                "run",
                "list",
                "--repo",
                self.repo,
                "--workflow",
                self.workflow,
                "--limit",
                "5",
                "--json",
                "status,conclusion,createdAt,updatedAt",
            ]
        )
        if res.returncode != 0 or not res.stdout.strip():
            return default_sec
        try:
            from datetime import datetime

            durations: List[float] = []
            for item in json.loads(res.stdout):
                if (
                    item.get("status") != "completed"
                    or item.get("conclusion") != "success"
                ):
                    continue
                c_raw = item.get("createdAt", "").replace("Z", "+00:00")
                u_raw = item.get("updatedAt", "").replace("Z", "+00:00")
                if c_raw and u_raw:
                    dt = (
                        datetime.fromisoformat(u_raw) - datetime.fromisoformat(c_raw)
                    ).total_seconds()
                    if 15.0 <= dt <= 900.0:
                        durations.append(dt)
            if durations:
                return round(sum(durations) / len(durations), 1)
        except Exception:
            pass
        return default_sec

    def _get_run_state(self, run_id: str) -> Dict[str, Any]:
        res = WorkflowCLIUtils.run_cmd(
            [
                "gh",
                "run",
                "view",
                run_id,
                "--repo",
                self.repo,
                "--json",
                "status,conclusion,url,jobs",
            ]
        )
        if res.returncode != 0 or not res.stdout.strip():
            return {}
        try:
            return json.loads(res.stdout)
        except Exception:
            return {}

    def trigger_and_watch(
        self,
        upload_mode: str = "auto",
        custom_upload_count: str = "1",
        force_run: bool = False,
        reset_satellite: bool = False,
        watch_logs: bool = True,
    ) -> Dict[str, Any]:
        if not self.repo or "/" not in self.repo:
            raise RuntimeError(
                "Could not detect GitHub repo from git remote. Pass --repo owner/repo."
            )

        owner = self.repo.split("/", 1)[0].strip()
        original_user = WorkflowCLIUtils.get_active_gh_user()
        switched = False

        if original_user.lower() != owner.lower():
            if not WorkflowCLIUtils.switch_gh_user(owner):
                raise RuntimeError(
                    f"Active gh account is '{original_user}', but repo belongs to '{owner}'."
                )
            switched = True

        try:
            ch_label = self.channel["name"] or self.repo.split("/")[-1]
            handle_label = self.channel["handle"] or f"@{self.repo.split('/')[-1]}"
            est_total = self._estimate_typical_duration(default_sec=95.0)
            print("=" * 78)
            print(f"OmniCreator Terminal Runner -> {ch_label} ({handle_label})")
            print(
                f"Repo: {self.repo} | Account: {owner} | Workflow: {self.workflow} "
                f"| Est: ~{WorkflowCLIUtils.fmt_seconds(est_total)}"
            )
            print(
                f"Options: upload_mode={upload_mode} | custom_count={custom_upload_count} "
                f"| force_run={force_run} | reset_satellite={reset_satellite}"
            )
            print("=" * 78)

            before_id = self._find_latest_run_id()
            cmd = [
                "gh",
                "workflow",
                "run",
                self.workflow,
                "--repo",
                self.repo,
                "-f",
                f"upload_mode={upload_mode}",
                "-f",
                f"custom_upload_count={custom_upload_count}",
                "-f",
                f"force_run={'true' if force_run else 'false'}",
                "-f",
                f"reset_satellite={'true' if reset_satellite else 'false'}",
            ]
            res = WorkflowCLIUtils.run_cmd(cmd)
            if res.returncode != 0:
                raise RuntimeError(f"Failed to trigger workflow: {res.stderr.strip()}")

            t0 = time.monotonic()
            shared: Dict[str, Any] = {
                "target_pct": 5.0,
                "display_pct": 2.0,
                "label": "Dispatched! Waiting for runner...",
                "step_info": "",
                "done": False,
                "eta": est_total,
            }
            lock = threading.Lock()

            def _animator() -> None:
                tick = 0
                while True:
                    with lock:
                        if shared["done"]:
                            break
                        cur = shared["display_pct"]
                        tgt = shared["target_pct"]
                        # Smoothly ease display_pct toward target_pct
                        shared["display_pct"] = cur + (tgt - cur) * 0.22
                        elapsed = time.monotonic() - t0
                        eta = (
                            max(0.0, shared["eta"] - elapsed) if shared["eta"] else None
                        )
                        spinner = WorkflowCLIUtils.SPINNER[
                            tick % len(WorkflowCLIUtils.SPINNER)
                        ]
                        line = WorkflowCLIUtils.render_progress_bar(
                            shared["display_pct"],
                            shared["label"][:36],
                            elapsed,
                            eta,
                            spinner=spinner,
                            step_info=shared["step_info"],
                        )
                    print(line, end="", flush=True)
                    tick += 1
                    time.sleep(0.18)

            anim_thread = threading.Thread(target=_animator, daemon=True)
            anim_thread.start()

            run_id = None
            for _ in range(25):
                time.sleep(1.5)
                cand = self._find_latest_run_id()
                if cand and cand != before_id:
                    run_id = cand
                    break

            if not run_id:
                with lock:
                    shared["done"] = True
                anim_thread.join(timeout=1.0)
                print(
                    "\nTriggered, but could not locate new run ID yet. Check GitHub Actions."
                )
                return {"ok": True, "run_id": None}

            url = ""
            conclusion = ""
            while True:
                st = self._get_run_state(run_id)
                url = st.get("url", url)
                run_status = st.get("status", "queued")
                conclusion = st.get("conclusion") or ""
                jobs = st.get("jobs") or []
                steps = jobs[0].get("steps", []) if jobs else []
                done_steps = sum(1 for s in steps if s.get("status") == "completed")
                total_steps = len(steps)
                elapsed = time.monotonic() - t0

                if run_status == "completed":
                    break

                if total_steps > 0:
                    step_pct = 12.0 + (done_steps / total_steps) * 84.0
                    active_step = next(
                        (
                            s.get("name", "")
                            for s in steps
                            if s.get("status") == "in_progress"
                        ),
                        run_status,
                    )
                    if done_steps >= 2:
                        rate = elapsed / done_steps
                        eta_est = max(0.0, rate * (total_steps - done_steps))
                    else:
                        eta_est = max(5.0, est_total - elapsed)
                    step_info = f"{done_steps}/{total_steps}"
                else:
                    step_pct = min(25.0, 8.0 + (elapsed / max(1.0, est_total)) * 40.0)
                    active_step = f"Starting ({run_status})..."
                    eta_est = max(5.0, est_total - elapsed)
                    step_info = "queue"

                with lock:
                    shared["target_pct"] = max(shared["target_pct"], step_pct)
                    shared["label"] = active_step
                    shared["step_info"] = step_info
                    shared["eta"] = elapsed + eta_est
                time.sleep(2.5)

            with lock:
                shared["done"] = True
            anim_thread.join(timeout=1.0)
            total_elapsed = time.monotonic() - t0
            icon = "✓" if conclusion == "success" else "✗"
            print(
                WorkflowCLIUtils.render_progress_bar(
                    100.0,
                    f"Completed ({conclusion.upper()})",
                    total_elapsed,
                    0.0,
                    spinner=icon,
                    step_info="done",
                )
            )
            print(f"\nRun ID: {run_id} | Result: {conclusion.upper()} | {url}")
            if watch_logs:
                print("\n--- STREAMED WORKFLOW LOGS ---")
                log_res = WorkflowCLIUtils.run_cmd(
                    ["gh", "run", "view", run_id, "--repo", self.repo, "--log"]
                )
                print(log_res.stdout[-4000:] if log_res.stdout else log_res.stderr)
            return {
                "ok": conclusion == "success",
                "run_id": run_id,
                "conclusion": conclusion,
                "url": url,
            }
        finally:
            if switched and original_user:
                WorkflowCLIUtils.switch_gh_user(original_user)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Trigger & watch an OmniCreator satellite GitHub Actions workflow from your terminal."
    )
    parser.add_argument(
        "--repo", default="", help="owner/repo (auto-detected from git remote)"
    )
    parser.add_argument(
        "--workflow", default="run.yml", help="Workflow filename (default: run.yml)"
    )
    parser.add_argument(
        "--mode", choices=["auto", "custom"], default="auto", help="upload_mode"
    )
    parser.add_argument(
        "--count",
        default="1",
        help="custom_upload_count (1-6, used with --mode custom)",
    )
    parser.add_argument(
        "--force", action="store_true", help="Bypass daily limit and force 1 upload"
    )
    parser.add_argument(
        "--reset", action="store_true", help="Reset managed satellite files from source"
    )
    parser.add_argument(
        "--no-logs", action="store_true", help="Skip printing streamed logs at the end"
    )
    args = parser.parse_args()

    launcher = WorkflowLauncher(repo=args.repo, workflow=args.workflow)
    result = launcher.trigger_and_watch(
        upload_mode=args.mode,
        custom_upload_count=str(args.count),
        force_run=args.force,
        reset_satellite=args.reset,
        watch_logs=not args.no_logs,
    )
    sys.exit(0 if result.get("ok") else 1)


if __name__ == "__main__":
    main()


""" [Block (2) End : WorkflowLauncher Primary Class & Entry/Exit]"""
