"""Detached test fixture for long-task persistence and lifecycle tests only."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

from fiola.long_tasks import store
from fiola.long_tasks.manager import process_identity
from fiola.long_tasks.worker import _write_json


def run(root: Path, task_id: str, token: str) -> None:
    root = root.resolve()
    if not store.claimed(root, task_id, token, os.getpid(), process_identity(os.getpid())): return
    stop = threading.Event(); cancel = threading.Event()
    def heartbeat() -> None:
        while not stop.wait(2): store.update(root, task_id, heartbeat_at=store.utcnow())
    def watcher() -> None:
        while not stop.wait(.1):
            with closing(store.connect(root)) as db:
                row = db.execute("SELECT cancel_requested FROM tasks WHERE id=?", (task_id,)).fetchone()
            if row and row[0]: cancel.set(); return
    threading.Thread(target=heartbeat, daemon=True).start()
    threading.Thread(target=watcher, daemon=True).start()
    directory = store.task_dir(root, task_id)
    try:
        delay = max(0.0, min(float(os.environ.get("FIOLA_LONG_TASK_TEST_DELAY_SECONDS", "0")), 300.0))
        fail_stage = os.environ.get("FIOLA_LONG_TASK_TEST_FAIL_ONCE", "")
        for index, stage in enumerate(store.STAGES):
            task = store.get(root, task_id)
            row = next(item for item in task["stages"] if item["name"] == stage)
            if row["status"] == "completed": continue
            if cancel.is_set():
                store.update(root, task_id, status="cancelled", child_pid=None)
                store.emit(root, task_id, "task_cancelled", "Fixture cancellation preserved previous checkpoints", level="warning")
                return
            attempt = int(row.get("attempt", 0)) + 1
            store.update(root, task_id, status="running", stage=stage, stage_index=index)
            store.stage_update(root, task_id, stage, status="running", started_at=store.utcnow(), attempt=attempt, error_json=None)
            store.emit(root, task_id, "stage_started", f"Fixture stage {stage} started", stage=stage, data={"attempt": attempt})
            failure_marker = directory / f".fixture-failed-{stage}"
            if stage == fail_stage and not failure_marker.exists():
                failure_marker.write_text("one injected fixture failure\n", encoding="utf-8")
                error = {"type": "FixtureStageFailure", "message": f"Injected fixture error at {stage}"}
                store.stage_update(root, task_id, stage, status="failed", completed_at=store.utcnow(), error_json=error)
                store.update(root, task_id, status="failed", error_json={"stage": stage, **error})
                store.emit(root, task_id, "stage_failed", "Recoverable fixture failure", stage=stage, level="error", data=error)
                return
            remaining = delay if stage == "analysis" else 0
            while remaining > 0:
                interval = min(.2, remaining)
                if cancel.wait(interval):
                    partial = {"stage": stage, "status": "cancelled", "output": "Fixture work interrupted after a durable checkpoint."}
                    artifact = directory / "artifacts" / "stages" / f"{stage}-attempt-{attempt}.json"
                    _write_json(artifact, partial)
                    store.stage_update(root, task_id, stage, status="cancelled", completed_at=store.utcnow(),
                                       result_path=str(artifact.relative_to(directory)), output_excerpt=partial["output"])
                    store.update(root, task_id, status="cancelled", child_pid=None)
                    store.emit(root, task_id, "task_cancelled", "Fixture cancellation preserved partial output", stage=stage, level="warning")
                    return
                remaining -= interval
            result = {"stage": stage, "status": "completed", "output": f"Fixture checkpoint for {stage}, attempt {attempt}.",
                      "execution_source": "test_fixture_not_an_agent"}
            artifact = directory / "artifacts" / "stages" / f"{stage}-attempt-{attempt}.json"
            _write_json(artifact, result)
            store.stage_update(root, task_id, stage, status="completed", agent_id="fixture-agent", completed_at=store.utcnow(),
                               result_path=str(artifact.relative_to(directory)), output_excerpt=result["output"])
            store.emit(root, task_id, "stage_finished", f"Fixture stage {stage} completed", stage=stage, data={"attempt": attempt})
            if os.environ.get("FIOLA_LONG_TASK_TEST_ORPHAN_AFTER_STAGE") == stage:
                kwargs = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)} if os.name == "nt" else {"start_new_session": True}
                child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kwargs)
                store.update(root, task_id, child_pid=child.pid, child_identity=process_identity(child.pid))
                os._exit(24)
            if os.environ.get("FIOLA_LONG_TASK_TEST_CRASH_AFTER_STAGE") == stage:
                os._exit(23)  # Simulate an abrupt worker loss after the durable checkpoint.
        state = {row["name"]: row["status"] for row in store.get(root, task_id)["stages"]}
        _write_json(directory / "artifacts" / "result.json", {"task_id": task_id, "status": "completed",
                    "stage_statuses": state, "execution_source": "test_fixture_not_an_agent"})
        store.update(root, task_id, status="completed", stage=None, result_json={"artifact": "artifacts/result.json"})
        store.emit(root, task_id, "task_finished", "Fixture task completed", data={"execution_source": "test_fixture_not_an_agent"})
    finally:
        stop.set()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True); parser.add_argument("--task-id", required=True); parser.add_argument("--token", required=True)
    args = parser.parse_args()
    run(Path(args.root), args.task_id, args.token)
    return 0


if __name__ == "__main__": raise SystemExit(main())
