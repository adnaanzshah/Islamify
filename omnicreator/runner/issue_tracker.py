"""[Block (1) Start : Imports & IssueTracker Class]"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import threading
import traceback
from typing import Any, Dict, List, Optional


class IssueTracker:
    """Dynamic queue/stack tracking active runtime issues with exact file & line numbers."""

    def __init__(self, state_file: Optional[Path] = None) -> None:
        self._lock = threading.RLock()
        self.state_file = state_file or (
            Path(__file__).resolve().parent.parent.parent
            / "data"
            / "active_issues.json"
        )
        self._issues: List[Dict[str, Any]] = self._load()

    def _load(self) -> List[Dict[str, Any]]:
        if not self.state_file.exists():
            return []
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []

    def _save(self) -> None:
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(
                json.dumps(self._issues, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    @staticmethod
    def _extract_location(exc: Optional[BaseException] = None) -> Dict[str, Any]:
        tb = exc.__traceback__ if exc is not None else sys.exc_info()[2]
        if tb is None:
            return {"file": "unknown", "line": 0, "func": "unknown"}
        last = traceback.extract_tb(tb)[-1]
        return {
            "file": Path(last.filename).name,
            "line": int(last.lineno or 0),
            "func": last.name,
        }

    def push_issue(
        self,
        issue_key: str,
        context: str,
        exc: Optional[BaseException] = None,
        detail: str = "",
        **extra: Any,
    ) -> Dict[str, Any]:
        """[Entry: issue_key, context, exc, detail, **extra (select *) | Exit: issue entry]"""
        loc = self._extract_location(exc)
        now_utc = datetime.now(timezone.utc).strftime("%d/%m/%y %H:%M:%S UTC")
        msg = detail or (str(exc) if exc else context)
        entry: Dict[str, Any] = {
            "key": issue_key,
            "context": context,
            "file": loc["file"],
            "line": loc["line"],
            "func": loc["func"],
            "error": msg[:300],
            "last_seen_utc": now_utc,
            "count": 1,
            **extra,
        }
        with self._lock:
            for existing in self._issues:
                if existing.get("key") == issue_key:
                    existing.update(
                        {
                            **entry,
                            "count": int(existing.get("count", 1)) + 1,
                        }
                    )
                    self._save()
                    print(
                        f"[ISSUE] {loc['file']}:{loc['line']} ({loc['func']}) | "
                        f"{issue_key}: {msg}",
                        file=sys.stderr,
                    )
                    return dict(existing)
            self._issues.append(entry)
            self._save()
        print(
            f"[ISSUE] {loc['file']}:{loc['line']} ({loc['func']}) | {issue_key}: {msg}",
            file=sys.stderr,
        )
        return entry

    def resolve_issue(self, issue_key: str) -> bool:
        """Dynamically pop/delete an issue once fixed or no longer occurring."""
        with self._lock:
            before = len(self._issues)
            self._issues = [i for i in self._issues if i.get("key") != issue_key]
            changed = len(self._issues) != before
            if changed:
                self._save()
                print(f"[ISSUE RESOLVED] Cleared '{issue_key}' from active queue.")
            return changed

    def get_active(self) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self._issues)

    def clear_all(self) -> None:
        with self._lock:
            self._issues = []
            self._save()

    def entry_point(self, action: str = "list", **payload: Any) -> Dict[str, Any]:
        if action == "push":
            item = self.push_issue(
                issue_key=str(payload.get("issue_key", "general")),
                context=str(payload.get("context", "")),
                exc=payload.get("exc"),
                detail=str(payload.get("detail", "")),
            )
            return self.exit_point(issue=item, total=len(self._issues), **payload)
        if action == "resolve":
            ok = self.resolve_issue(str(payload.get("issue_key", "")))
            return self.exit_point(resolved=ok, total=len(self._issues), **payload)
        return self.exit_point(
            issues=self.get_active(), total=len(self._issues), **payload
        )

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        return {"source": "issue_tracker", "status": status, **payload}


""" [Block (1) End : Imports & IssueTracker Class]"""
