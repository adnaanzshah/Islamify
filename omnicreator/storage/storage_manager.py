"""[Block (1) Start : Imports, Constants & DynamicStorageManager]"""

from pathlib import Path
import threading
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent.parent
TOTAL_BUDGET_MB = 1024.0  # 1 GB hard project ceiling


class DynamicStorageManager:
    """
    Dynamic 1 GB (1,024 MB) storage governor.
    Departments get a lean base + buffer. Any department that grows past its
    soft allocation borrows from the shared Free Pool automatically.
    """

    DEPARTMENTS: List[Dict[str, Any]] = [
        {
            "key": "sprites",
            "name": "Sprites & Graphics",
            "paths": [BASE_DIR / "assets" / "sprites"],
            "base_mb": 40.0,
            "buffer_mb": 30.0,
            "priority": 1,
        },
        {
            "key": "renders",
            "name": "Rendered Videos & Posts",
            "paths": [BASE_DIR / "outputs"],
            "base_mb": 200.0,
            "buffer_mb": 100.0,
            "priority": 2,
        },
        {
            "key": "database",
            "name": "Studio Database (SQLite)",
            "paths": [BASE_DIR / "data" / "studio.db"],
            "base_mb": 50.0,
            "buffer_mb": 25.0,
            "priority": 3,
        },
        {
            "key": "x_ai_models",
            "name": "X AI Models & Weights",
            "paths": [
                BASE_DIR / "data" / "x_ai_model.joblib",
                BASE_DIR / "data" / "rl_weekly_model.json",
                BASE_DIR / "data" / "rl_golden_model.json",
                BASE_DIR / "data" / "rl_checkpoint.json",
            ],
            "base_mb": 5.0,
            "buffer_mb": 5.0,
            "priority": 4,
        },
        {
            "key": "fonts_assets",
            "name": "Fonts & Static Assets",
            "paths": [BASE_DIR / "Amiri", BASE_DIR / "static", BASE_DIR / "templates"],
            "base_mb": 25.0,
            "buffer_mb": 10.0,
            "priority": 5,
        },
        {
            "key": "core_code",
            "name": "Core Code & Bots",
            "paths": [
                BASE_DIR / "omnicreator",
                BASE_DIR / "core",
                BASE_DIR / "bots",
                BASE_DIR / "master_run.py",
            ],
            "base_mb": 10.0,
            "buffer_mb": 5.0,
            "priority": 6,
        },
    ]

    def __init__(
        self,
        total_budget_mb: float = TOTAL_BUDGET_MB,
        departments: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.total_budget_mb = float(total_budget_mb)
        self.departments = departments or self.DEPARTMENTS
        self._lock = threading.RLock()

    def entry_point(self, action: str = "snapshot", **payload: Any) -> Dict[str, Any]:
        """Standardized input gate (select *)."""
        if action == "can_store":
            ok = self.can_store(float(payload.get("extra_mb", 0.0)))
            return self.exit_point(can_store=ok, **payload)
        return self.exit_point(**self.snapshot(), **payload)

    def exit_point(self, status: str = "ok", **payload: Any) -> Dict[str, Any]:
        """Standardized output gate (select *)."""
        return {
            "source": "omnicreator.storage.storage_manager",
            "status": status,
            **payload,
        }

    @staticmethod
    def _measure_path_bytes(path: Path) -> int:
        if not path.exists():
            return 0
        if path.is_file():
            return path.stat().st_size
        total = 0
        for p in path.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
        return total

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            dept_rows: List[Dict[str, Any]] = []
            total_used_mb = 0.0

            for dept in self.departments:
                used_bytes = sum(self._measure_path_bytes(p) for p in dept["paths"])
                used_mb = round(used_bytes / (1024 * 1024), 3)
                total_used_mb += used_mb
                soft_alloc = round(dept["base_mb"] + dept["buffer_mb"], 1)
                dept_rows.append(
                    {
                        "key": dept["key"],
                        "name": dept["name"],
                        "used_mb": used_mb,
                        "base_mb": dept["base_mb"],
                        "buffer_mb": dept["buffer_mb"],
                        "allocated_mb": soft_alloc,
                        "borrowed_mb": 0.0,
                        "priority": dept["priority"],
                    }
                )

            total_used_mb = round(total_used_mb, 2)
            free_pool_mb = round(max(0.0, self.total_budget_mb - total_used_mb), 2)

            available_to_divert = free_pool_mb
            for row in sorted(dept_rows, key=lambda r: r["priority"]):
                needed = row["used_mb"] + row["buffer_mb"]
                if needed > row["allocated_mb"] and available_to_divert > 0:
                    extra = round(
                        min(available_to_divert, needed - row["allocated_mb"]), 2
                    )
                    row["allocated_mb"] = round(row["allocated_mb"] + extra, 2)
                    row["borrowed_mb"] = extra
                    available_to_divert = round(available_to_divert - extra, 2)

            used_pct = round(
                (total_used_mb / max(1.0, self.total_budget_mb)) * 100.0, 1
            )
            return {
                "total_budget_mb": self.total_budget_mb,
                "total_used_mb": total_used_mb,
                "free_mb": free_pool_mb,
                "pct": used_pct,
                "departments": dept_rows,
            }

    def can_store(self, extra_mb: float) -> bool:
        snap = self.snapshot()
        return (snap["total_used_mb"] + extra_mb) <= self.total_budget_mb


""" [Block (1) End : Imports, Constants & DynamicStorageManager]"""
