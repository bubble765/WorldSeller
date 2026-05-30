from __future__ import annotations

import pickle
from collections import defaultdict
from pathlib import Path
from threading import RLock
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver


WORKFLOW_CHECKPOINT_FILENAME = "langgraph_checkpoint.pkl"

WORKFLOW_CHECKPOINT_ALLOWLIST = [
    ("backend.schemas.product", "ProductInput"),
    ("backend.schemas.product", "ProductProfile"),
    ("backend.schemas.country", "CountryLaunchPlan"),
    ("backend.schemas.country", "CompetitorInsights"),
    ("backend.schemas.country", "CountryProfile"),
    ("backend.schemas.country", "CountryTaskPackage"),
    ("backend.schemas.country", "LocalizedMarketAssets"),
    ("backend.schemas.country", "ShortVideoScript"),
    ("backend.schemas.country", "TrendMatch"),
    ("backend.schemas.global_plan", "CountryResponse"),
    ("backend.schemas.global_plan", "DebateRound"),
    ("backend.schemas.global_plan", "GlobalLaunchPlan"),
    ("backend.schemas.global_plan", "MarketPriority"),
    ("backend.schemas.global_plan", "MemoryJobStatus"),
    ("backend.schemas.global_plan", "WeeklyExecutionPlan"),
    ("backend.schemas.global_plan", "WeeklyTask"),
    ("backend.schemas.evidence", "Evidence"),
    ("backend.schemas.risk", "CulturalRisk"),
]


class PersistentInMemorySaver(InMemorySaver):
    def __init__(self, path: Path) -> None:
        super().__init__()
        self.path = path
        self._lock = RLock()
        self._load_from_disk()

    def _load_from_disk(self) -> None:
        if not self.path.exists():
            return
        with self.path.open("rb") as handle:
            payload = pickle.load(handle)
        self.storage = self._restore_storage(payload.get("storage") or {})
        self.writes = defaultdict(dict, payload.get("writes") or {})
        self.blobs = dict(payload.get("blobs") or {})

    def _restore_storage(self, raw_storage: dict[str, dict[str, dict[str, Any]]]) -> defaultdict:
        storage = defaultdict(lambda: defaultdict(dict))
        for thread_id, namespace_map in raw_storage.items():
            namespace_storage = defaultdict(dict)
            for checkpoint_ns, checkpoints in namespace_map.items():
                namespace_storage[checkpoint_ns] = dict(checkpoints)
            storage[thread_id] = namespace_storage
        return storage

    def _persist(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(f"{self.path.suffix}.tmp")
        payload = {
            "storage": {
                thread_id: {
                    checkpoint_ns: dict(checkpoints)
                    for checkpoint_ns, checkpoints in namespace_map.items()
                }
                for thread_id, namespace_map in self.storage.items()
            },
            "writes": dict(self.writes),
            "blobs": dict(self.blobs),
        }
        with tmp_path.open("wb") as handle:
            pickle.dump(payload, handle, protocol=pickle.HIGHEST_PROTOCOL)
        tmp_path.replace(self.path)

    def put(self, config, checkpoint, metadata, new_versions):
        with self._lock:
            next_config = super().put(config, checkpoint, metadata, new_versions)
            self._persist()
            return next_config

    def put_writes(self, config, writes, task_id, task_path=""):
        with self._lock:
            super().put_writes(config, writes, task_id, task_path)
            self._persist()

    def delete_thread(self, thread_id: str) -> None:
        with self._lock:
            super().delete_thread(thread_id)
            self._persist()


def build_workflow_checkpointer(run_dir: Path | None) -> PersistentInMemorySaver | None:
    if run_dir is None:
        return None
    saver = PersistentInMemorySaver(workflow_checkpoint_path(run_dir))
    return saver.with_allowlist(WORKFLOW_CHECKPOINT_ALLOWLIST)


def workflow_checkpoint_path(run_dir: Path | None) -> Path | None:
    if run_dir is None:
        return None
    return run_dir / WORKFLOW_CHECKPOINT_FILENAME


def workflow_checkpoint_exists(run_dir: Path | None) -> bool:
    path = workflow_checkpoint_path(run_dir)
    return bool(path and path.exists())
