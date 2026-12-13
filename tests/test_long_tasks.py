from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fiola.long_tasks import manager, store
from fiola.long_tasks.worker import _prepare_implementation_attempt
from fiola.mcp_server import call_tool


REPO = Path(__file__).resolve().parents[1]


class MCPProcess:
    def __init__(self, root: Path):
        env = os.environ.copy()
        env["FIOLA_PROJECT_ROOT"] = str(root)
        env["PYTHONPATH"] = str(REPO) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        self.proc = subprocess.Popen([sys.executable, "-m", "fiola.cli", "mcp-serve"], cwd=root, env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     text=True, encoding="utf-8", bufsize=1)
        self.seq = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self.seq += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.seq, "method": method, "params": params or {}}) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise AssertionError(f"MCP server exited: {self.proc.stderr.read()}")
        result = json.loads(line)
        if "error" in result: raise AssertionError(result["error"])
        return result.get("result", {})

    def tool(self, name: str, arguments: dict) -> dict:
        response = self.call("tools/call", {"name": name, "arguments": arguments})
        if response.get("isError"):
            raise AssertionError(response.get("content"))
        return json.loads(response["content"][0]["text"])

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        if self.proc.stdout: self.proc.stdout.close()
        if self.proc.stderr: self.proc.stderr.close()


class LongTaskTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="fiola-long-task-fixture-")
        self.root = Path(self.temp.name)
        self.old_env = {key: os.environ.get(key) for key in ("FIOLA_LONG_TASK_TEST_DELAY_SECONDS", "FIOLA_LONG_TASK_TEST_FAIL_ONCE", "FIOLA_LONG_TASK_TEST_CRASH_AFTER_STAGE", "FIOLA_LONG_TASK_TEST_ORPHAN_AFTER_STAGE")}
        os.environ.pop("FIOLA_LONG_TASK_TEST_DELAY_SECONDS", None)
        os.environ.pop("FIOLA_LONG_TASK_TEST_FAIL_ONCE", None)
        os.environ.pop("FIOLA_LONG_TASK_TEST_CRASH_AFTER_STAGE", None)
        os.environ.pop("FIOLA_LONG_TASK_TEST_ORPHAN_AFTER_STAGE", None)

    def tearDown(self):
        db_path = self.root / ".fiola" / "long-tasks" / "tasks.sqlite3"
        if db_path.is_file():
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(db_path)) as db:
                pids = [pid for row in db.execute("SELECT worker_pid,child_pid FROM tasks") for pid in row if pid]
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and any(manager._pid_alive(pid) for pid in pids):
                time.sleep(.1)
        for key, value in self.old_env.items():
            if value is None: os.environ.pop(key, None)
            else: os.environ[key] = value
        self.temp.cleanup()

    def _start(self, **extra) -> str:
        options = {"mode": "feature", "implementation_agent_id": "fiola_integration_engineer", "provider": "codex",
                   "writable": False, "write_scope": None, "write_paths": None, "timeout": 90,
                   "codex_windows_sandbox": "mxc", "visual_url": None}
        options.update(extra)
        return manager.start(self.root, "Fixture lifecycle acceptance task", options,
                             _worker_module="long_task_fixture_worker")["task_id"]

    def _wait(self, task_id: str, wanted: set[str], timeout: float = 20) -> dict:
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = manager.status(self.root, task_id)
            if last["status"] in wanted: return last
            time.sleep(.1)
        self.fail(f"Task did not reach {wanted}; last={last}")

    def test_short_multistage_worker_and_structured_artifacts(self):
        task_id = self._start()
        result = self._wait(task_id, {"completed"})
        self.assertEqual(result["completed_stages"], 8)
        details = manager.result(self.root, task_id)
        self.assertEqual(details["status"], "completed")
        self.assertEqual([row["status"] for row in details["partial_results"]], ["completed"] * 8)
        events = manager.progress(self.root, task_id, 0, 500)["events"]
        self.assertIn("stage_started", {row["kind"] for row in events})
        self.assertIn("task_finished", {row["kind"] for row in events})
        event_log = store.task_dir(self.root, task_id) / "events.jsonl"
        self.assertTrue(event_log.is_file())
        self.assertTrue(json.loads(event_log.read_text(encoding="utf-8").splitlines()[-1])["task_id"] == task_id)
        self.assertEqual(store.decode_json("legacy stderr warning\nwith a second line"), "legacy stderr warning\nwith a second line")

    def test_mcp_disconnect_and_new_connection_retrieves_running_then_final_result(self):
        os.environ["FIOLA_LONG_TASK_TEST_DELAY_SECONDS"] = "3"
        first = MCPProcess(self.root)
        try:
            tools = first.call("tools/list")["tools"]
            names = {row["name"] for row in tools}
            self.assertTrue({"long_task_start", "long_task_status", "long_task_progress", "long_task_result", "long_task_resume", "long_task_cancel"} <= names)
            original_start = manager.start
            def fixture_start(root, request, options):
                return original_start(root, request, options, _worker_module="long_task_fixture_worker")
            with patch("fiola.long_tasks.manager.start", side_effect=fixture_start), \
                 patch("fiola.mcp_server.Path.cwd", return_value=self.root), \
                 patch.dict(os.environ, {"FIOLA_PROJECT_ROOT": str(self.root)}):
                started = call_tool("long_task_start", {"request": "Exercise persistent lifecycle", "mode": "feature", "provider": "codex"})
            task_id = started["task_id"]
            self.assertIn(started["status"], {"queued", "starting", "running", "completed"})
        finally:
            first.close()
        second = MCPProcess(self.root)
        try:
            status = second.tool("long_task_status", {"task_id": task_id})
            self.assertIn(status["status"], {"queued", "starting", "running", "completed"})
            progress = second.tool("long_task_progress", {"task_id": task_id, "after_seq": 0, "limit": 300})
            self.assertTrue(progress["events"])
            deadline = time.monotonic() + 15
            while status["status"] not in {"completed", "completed_with_gaps", "failed"} and time.monotonic() < deadline:
                time.sleep(.1); status = second.tool("long_task_status", {"task_id": task_id})
            result = second.tool("long_task_result", {"task_id": task_id})
            self.assertEqual(result["status"], "completed")
            self.assertTrue(result["partial_results"])
        finally:
            second.close()

    def test_task_runs_beyond_sixty_seconds_without_blocking_start_call(self):
        os.environ["FIOLA_LONG_TASK_TEST_DELAY_SECONDS"] = "61.5"
        started_at = time.monotonic()
        task_id = self._start()
        start_latency = time.monotonic() - started_at
        self.assertLess(start_latency, 5, "MCP-facing task start must return immediately")
        running = self._wait(task_id, {"running", "completed"}, timeout=10)
        self.assertIn(running["status"], {"running", "completed"})
        terminal = self._wait(task_id, {"completed"}, timeout=80)
        events = manager.progress(self.root, task_id, 0, 500)["events"]
        finish_event = next(row for row in events if row["kind"] == "task_finished")
        dispatched = next(row for row in events if row["kind"] == "worker_dispatched")
        from datetime import datetime
        elapsed = (datetime.fromisoformat(finish_event["timestamp"]) - datetime.fromisoformat(dispatched["timestamp"])).total_seconds()
        self.assertGreater(elapsed, 60, f"fixture task duration was only {elapsed:.2f}s")
        del terminal
        self.assertEqual(manager.result(self.root, task_id)["status"], "completed")

    def test_cancel_preserves_partial_stage_and_resume_does_not_repeat_completed_stages(self):
        os.environ["FIOLA_LONG_TASK_TEST_DELAY_SECONDS"] = "8"
        task_id = self._start()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if manager.status(self.root, task_id)["current_stage"] == "analysis": break
            time.sleep(.05)
        self.assertTrue(manager.cancel(self.root, task_id)["cancel_requested"])
        self._wait(task_id, {"cancelled"}, timeout=10)
        partial = manager.result(self.root, task_id)
        self.assertIn(partial["partial_results"][0]["status"], {"cancelled", "completed"})
        # Resume from the preserved checkpoint. The delay remains but the cancelled stage is retried.
        os.environ["FIOLA_LONG_TASK_TEST_DELAY_SECONDS"] = "0"
        resumed = manager.resume(self.root, task_id)
        self.assertTrue(resumed["resumed"])
        self._wait(task_id, {"completed"}, timeout=20)
        rows = store.get(self.root, task_id)["stages"]
        self.assertEqual(rows[1]["attempt"], 1)

    def test_failed_stage_resume_keeps_prior_results_and_does_not_repeat_them(self):
        os.environ["FIOLA_LONG_TASK_TEST_FAIL_ONCE"] = "research"
        task_id = self._start()
        self._wait(task_id, {"failed"})
        before = store.get(self.root, task_id)["stages"]
        self.assertEqual([row["status"] for row in before[:2]], ["completed", "completed"])
        self.assertEqual(before[2]["status"], "failed")
        self.assertTrue(manager.resume(self.root, task_id)["resumed"])
        self._wait(task_id, {"completed"}, timeout=20)
        after = store.get(self.root, task_id)["stages"]
        self.assertEqual([row["attempt"] for row in after[:2]], [1, 1])
        self.assertEqual(after[2]["attempt"], 2)
        self.assertEqual(manager.result(self.root, task_id)["status"], "completed")

    def test_dead_worker_is_detected_and_resumed_from_durable_checkpoint(self):
        os.environ["FIOLA_LONG_TASK_TEST_CRASH_AFTER_STAGE"] = "planning"
        task_id = self._start()
        interrupted = self._wait(task_id, {"interrupted"}, timeout=15)
        self.assertEqual(interrupted["stages"][0]["status"], "completed")
        self.assertEqual(interrupted["stages"][1]["status"], "completed")
        os.environ.pop("FIOLA_LONG_TASK_TEST_CRASH_AFTER_STAGE", None)
        self.assertTrue(manager.resume(self.root, task_id)["resumed"])
        final = self._wait(task_id, {"completed"}, timeout=20)
        self.assertEqual(final["stages"][0]["status"], "completed")
        self.assertEqual(final["stages"][1]["status"], "completed")
        self.assertEqual(store.get(self.root, task_id)["stages"][0]["attempt"], 1)
        self.assertEqual(store.get(self.root, task_id)["stages"][1]["attempt"], 1)

    def test_incomplete_implementation_is_archived_and_retrievable_before_clean_retry(self):
        task_id = self._start()
        self._wait(task_id, {"completed"})
        directory = store.task_dir(self.root, task_id)
        workspace = directory / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        source = workspace / "src" / "app.py"
        source.parent.mkdir()
        source.write_text("baseline = True\n", encoding="utf-8")

        self.assertIsNone(_prepare_implementation_attempt(directory, workspace, "pending", 0, 1))
        source.write_text("baseline = True\npartial = True\n", encoding="utf-8")
        (workspace / "new-file.txt").write_text("partial output\n", encoding="utf-8")

        archived = _prepare_implementation_attempt(directory, workspace, "cancelled", 1, 2)
        self.assertIsNotNone(archived)
        self.assertIn("partial = True", (archived / "src" / "app.py").read_text(encoding="utf-8"))
        self.assertTrue((archived / "new-file.txt").is_file())
        self.assertEqual(source.read_text(encoding="utf-8"), "baseline = True\n")
        self.assertFalse((workspace / "new-file.txt").exists())

        details = manager.result(self.root, task_id)
        self.assertEqual(details["partial_artifacts"][0]["path"], "artifacts/partial/implementation-attempt-1")
        self.assertIn("src/app.py", details["partial_artifacts"][0]["files"])

    def test_cancel_terminates_verified_orphan_agent_after_worker_crash(self):
        os.environ["FIOLA_LONG_TASK_TEST_ORPHAN_AFTER_STAGE"] = "analysis"
        task_id = self._start()
        blocked = self._wait(task_id, {"recovery_blocked"}, timeout=15)
        self.assertEqual(blocked["stages"][0]["status"], "completed")
        task = store.get(self.root, task_id)
        child_pid, identity = task["child_pid"], task["child_identity"]
        self.assertTrue(manager._pid_alive(child_pid, identity))
        cancelled = manager.cancel(self.root, task_id)
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertFalse(manager._pid_alive(child_pid, identity))

    def test_final_promotion_is_allowlisted_and_idempotent(self):
        from fiola.long_tasks.worker import _commit_workspace, _snapshot
        source = self.root / "src" / "calc.py"; source.parent.mkdir(); source.write_text("def add(a, b): return a + b\n", encoding="utf-8")
        task_id = store.create(self.root, "fixture commit", {"writable": True})
        task_dir = store.task_dir(self.root, task_id); workspace = task_dir / "workspace"; (workspace / "src").mkdir(parents=True)
        (workspace / "src" / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
        before = _snapshot(self.root)
        first = _commit_workspace(self.root, task_id, workspace, before, ["src/calc.py"])
        second = _commit_workspace(self.root, task_id, workspace, before, ["src/calc.py"])
        self.assertEqual(first["status"], "promoted")
        self.assertEqual(second["status"], "promoted")
        self.assertEqual(source.read_text(encoding="utf-8"), (workspace / "src" / "calc.py").read_text(encoding="utf-8"))

    def test_final_promotion_refuses_scope_violations_and_concurrent_edits(self):
        from fiola.long_tasks.worker import _commit_workspace, _snapshot
        source = self.root / "src" / "calc.py"; source.parent.mkdir(); source.write_text("original\n", encoding="utf-8")
        task_id = store.create(self.root, "fixture commit", {"writable": True})
        task_dir = store.task_dir(self.root, task_id); workspace = task_dir / "workspace"; (workspace / "src").mkdir(parents=True)
        (workspace / "src" / "calc.py").write_text("changed\n", encoding="utf-8")
        (workspace / "unexpected.txt").write_text("out of scope\n", encoding="utf-8")
        before = _snapshot(self.root)
        scope = _commit_workspace(self.root, task_id, workspace, before, ["src/calc.py"])
        self.assertEqual(scope["status"], "scope_violation")
        (workspace / "unexpected.txt").unlink()
        source.write_text("concurrent user edit\n", encoding="utf-8")
        conflict = _commit_workspace(self.root, task_id, workspace, before, ["src/calc.py"])
        self.assertEqual(conflict["status"], "source_changed_during_task")
        self.assertEqual(source.read_text(encoding="utf-8"), "concurrent user edit\n")

    def test_final_promotion_recovers_a_crash_mid_commit_from_journal(self):
        from fiola.long_tasks.worker import _commit_workspace, _snapshot, _write_json
        source = self.root / "src" / "calc.py"; source.parent.mkdir(); source.write_text("before\n", encoding="utf-8")
        task_id = store.create(self.root, "fixture recovery", {"writable": True})
        task_dir = store.task_dir(self.root, task_id); workspace = task_dir / "workspace"; (workspace / "src").mkdir(parents=True)
        staged = workspace / "src" / "calc.py"; staged.write_text("after\n", encoding="utf-8")
        before = _snapshot(self.root); after = _snapshot(workspace)
        commit_dir = task_dir / "commit"; backup = commit_dir / "backups" / "src" / "calc.py"
        backup.parent.mkdir(parents=True); backup.write_text("before\n", encoding="utf-8")
        source.write_text("after\n", encoding="utf-8")
        _write_json(commit_dir / "journal.json", {"task_id": task_id, "status": "promoting", "changed_paths": ["src/calc.py"],
                    "before": {"src/calc.py": before["src/calc.py"]}, "after": {"src/calc.py": after["src/calc.py"]}, "applied": ["src/calc.py"]})
        recovered = _commit_workspace(self.root, task_id, workspace, before, ["src/calc.py"])
        self.assertEqual(recovered["status"], "promoted")
        self.assertEqual(source.read_text(encoding="utf-8"), staged.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

