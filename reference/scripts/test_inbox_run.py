"""Offline event-runner tests; every host, sync and model operation is mocked."""
import argparse
import contextlib
import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parent / "inbox-run"
LOADER = importlib.machinery.SourceFileLoader("inbox_runner", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)
SCRATCH = SCRIPT.parents[2] / "_tmp/2026-10-26-company-module"


class InboxRunTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="inbox-run-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "context").mkdir()
        self.work = self.root / "_tmp"
        self.payload = {"cursor": None, "sources": {"a" * 64: {"outcome": "completed"}}}
        self.process = Mock(returncode=0)
        self.process.communicate.return_value = (
            "Private tool-output sentinel.\nINBOX_STATE: " + json.dumps(self.payload)
            + "\nRESULT: updated; open=0\n", None)
        self.addCleanup(patch.stopall)
        patch.object(runner, "ROOT", self.root).start()
        self.config = patch.object(runner.background, "load_config", return_value={"background": {"host": "RunnerHost"}}).start()
        self.host = patch.object(runner.background, "host_status", return_value="runner").start()
        self.sync = patch.object(runner.background, "sync_before_run", return_value=True).start()
        self.popen = patch.object(runner.subprocess, "Popen", return_value=self.process).start()
        patch.object(runner.shutil, "which", return_value="/mock/claude").start()
        original_is_file = Path.is_file
        # Simulate an installed skill without creating a package folder named .claude.
        patch.object(Path, "is_file", autospec=True, side_effect=lambda path:
                     str(path).endswith("/.claude/skills/inbox/SKILL.md") or original_is_file(path)).start()

    def run_main(self, *args):
        with patch.object(sys, "argv", [str(SCRIPT), *args]), contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = runner.main()
        return code, out.getvalue(), err.getvalue()

    def run_once(self, dry=False):
        self.work.mkdir(exist_ok=True)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return runner.run_once(argparse.Namespace(dry_run=dry, trigger="mail"), self.work)

    def test_foreign_host_exits_before_lock_state_sync_or_model(self):
        self.host.return_value = "other"
        code, out, _ = self.run_main("--trigger", "mail", "--dry-run")
        self.assertEqual((code, out.strip()), (0, "not the runner host"))
        self.assertFalse(self.work.exists())
        self.sync.assert_not_called()
        self.popen.assert_not_called()

    def test_unconfigured_live_host_blocks_before_writes(self):
        self.host.return_value = "unconfigured"
        code, _, err = self.run_main("--trigger", "mail")
        self.assertEqual(code, 1)
        self.assertIn("not configured", err)
        self.assertFalse(self.work.exists())
        self.sync.assert_not_called()
        self.popen.assert_not_called()

    def test_live_pass_syncs_restricts_tools_and_saves_only_validated_state(self):
        self.assertEqual(self.run_once(), 0)
        self.sync.assert_called_once()
        command = self.popen.call_args.args[0]
        tools = set(command[command.index("--tools") + 1].split(","))
        self.assertEqual(tools, {"Read", "Grep", "Glob", "ToolSearch", "Skill"})
        self.assertTrue(tools.isdisjoint({"Write", "Edit", "Bash"}))
        self.assertIn("--no-session-persistence", command)
        self.assertEqual(json.loads((self.root / "context/company/inbox-state.json").read_text()), self.payload)
        self.assertFalse((self.root / "context/STATUS.md").exists())
        self.assertNotIn("Private tool-output sentinel", (self.work / "inbox-run.log").read_text())

    def test_missing_state_line_blocks_success_and_state_write(self):
        self.process.communicate.return_value = ("RESULT: updated; open=0\n", None)
        self.assertEqual(self.run_once(), 1)
        self.assertFalse((self.root / "context/company/inbox-state.json").exists())

    def test_unapproved_state_fields_are_rejected_before_persistence(self):
        bad = {**self.payload, "subject": "Forbidden local source content"}
        self.process.communicate.return_value = ("INBOX_STATE: " + json.dumps(bad) + "\nRESULT: updated; open=0\n", None)
        with self.assertRaises(ValueError):
            self.run_once()
        self.assertFalse((self.root / "context/company/inbox-state.json").exists())
        self.assertNotIn("RESULT: updated", (self.work / "inbox-run.log").read_text())

    def test_pulled_host_reassignment_stops_before_model_or_state(self):
        self.host.side_effect = ["runner", "other"]
        self.assertEqual(self.run_once(), 0)
        self.sync.assert_called_once()
        self.popen.assert_not_called()
        self.assertFalse((self.root / "context/company/inbox-state.json").exists())

    def test_coalescing_caps_two_passes_and_preserves_later_pending_flag(self):
        pending = self.work / "inbox-rerun.pending"
        def incoming_event(*args):
            pending.touch()
            return 0
        with patch.object(runner, "run_once", side_effect=incoming_event) as run:
            code, _, _ = self.run_main("--trigger", "mail")
        self.assertEqual(code, 0)
        self.assertEqual(run.call_count, 2)
        self.assertTrue(pending.exists())
        self.sync.assert_not_called()
        self.popen.assert_not_called()

    def test_active_lock_contender_sets_pending_and_returns_zero(self):
        with patch.object(runner.fcntl, "flock", side_effect=BlockingIOError), patch.object(runner, "run_once") as run:
            code, _, err = self.run_main("--trigger", "mail")
        self.assertEqual(code, 0)
        self.assertIn("rerun pending", err)
        self.assertTrue((self.work / "inbox-rerun.pending").exists())
        run.assert_not_called()
        self.sync.assert_not_called()
        self.popen.assert_not_called()

    def test_dry_pass_never_syncs_or_calls_model(self):
        self.assertEqual(self.run_once(dry=True), 1)
        self.sync.assert_not_called()
        self.popen.assert_not_called()

    def test_open_sources_cannot_be_reported_as_updated(self):
        self.process.communicate.return_value = ("INBOX_STATE: " + json.dumps(self.payload) + "\nRESULT: updated; open=2\n", None)
        self.assertEqual(self.run_once(), 1)
        self.assertFalse((self.root / "context/company/inbox-state.json").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
