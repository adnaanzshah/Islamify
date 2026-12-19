"""[Block (1) Start : Runner Hub]"""

from typing import Any, Dict

from omnicreator.runner.issue_tracker import IssueTracker

REGISTRY: Dict[str, Any] = {
    "IssueTracker": IssueTracker,
}


def entry_point(**payload: Any) -> Dict[str, Any]:
    return {"source": "runner.hub", "status": "ok", **payload}


def exit_point(**payload: Any) -> Dict[str, Any]:
    return {"source": "runner.hub", "status": "ok", **payload}


""" [Block (1) End : Runner Hub]"""
