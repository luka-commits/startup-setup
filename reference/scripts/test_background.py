"""Offline single-host, pull-only and private-state regression checks."""
import datetime as dt
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent
PACKAGE = SCRIPTS.parents[1]
SCRATCH = PACKAGE / "_tmp/2026-10-26-company-module"
SCRATCH.mkdir(parents=True, exist_ok=True)
SPEC = importlib.util.spec_from_file_location("background_tested", SCRIPTS / "_background.py")
background = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(background)


class BackgroundTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="background-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        (self.root / "context").mkdir()
        self.config_path = self.root / "context/config.yaml"
        self.config = 'language: "en"\n\n# Runner identity\nbackground:\n  host: ""\n\nuser:\n  email: "owner@example.invalid"\n'
        self.config_path.write_text(self.config)
        self.state_path = self.root / "context/company/inbox-state.json"
        self.older = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)).isoformat()
        self.newer = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=1)).isoformat()

    def result(self, stdout="", code=0):
        return subprocess.CompletedProcess([], code, stdout=stdout, stderr="")

    def test_host_guard_matching_foreign_and_unconfigured(self):
        with patch.object(background, "local_host", return_value="runner-one") as local:
            self.assertEqual(background.host_status(self.root), "unconfigured")
            local.assert_not_called()
            self.assertEqual(background.host_status(self.root, {"background": {"host": "RUNNER-ONE"}}), "runner")
            self.assertEqual(background.host_status(self.root, {"background": {"host": "another-host"}}), "other")
            with self.assertRaises(ValueError):
                background.host_status(self.root, {"background": {"host": "not a hostname"}})

    def test_local_hostname_uses_only_local_scutil_and_rejects_bad_identity(self):
        with patch.object(background.subprocess, "run", return_value=self.result("runner-one\n")) as call:
            self.assertEqual(background.local_host(), "runner-one")
            self.assertEqual(call.call_args.args[0], ["scutil", "--get", "LocalHostName"])
        for result in (self.result("", 1), self.result("bad host")):
            with patch.object(background.subprocess, "run", return_value=result), self.assertRaises(ValueError):
                background.local_host()

    def test_record_host_changes_only_host_and_same_value_is_noop(self):
        self.assertTrue(background.record_host(self.root, "runner-one"))
        expected = self.config.replace('  host: ""', '  host: "runner-one"')
        self.assertEqual(self.config_path.read_text(), expected)
        with patch.object(background, "atomic_write") as write:
            self.assertFalse(background.record_host(self.root, "runner-one"))
            write.assert_not_called()
        self.assertEqual(self.config_path.read_text(), expected)

    def test_record_foreign_host_refuses_without_writing(self):
        background.record_host(self.root, "runner-one")
        before = self.config_path.read_bytes()
        with patch.object(background, "atomic_write") as write, self.assertRaises(ValueError):
            background.record_host(self.root, "another-host")
        write.assert_not_called()
        self.assertEqual(self.config_path.read_bytes(), before)

    def test_dirty_tree_skips_pull_and_preserves_a_warning(self):
        log = io.StringIO()
        with patch.object(background.subprocess, "run", side_effect=[
                self.result(str(self.root)), self.result(" M context/config.yaml\n")]) as call:
            self.assertFalse(background.sync_before_run(self.root, log))
        self.assertEqual(call.call_count, 2)
        self.assertNotIn("pull", str(call.call_args_list))
        self.assertIn("Warning:", log.getvalue())
        self.assertIn("dirty", log.getvalue())

    def test_parent_checkout_is_never_pulled(self):
        log = io.StringIO()
        with patch.object(background.subprocess, "run", return_value=self.result(str(self.root.parent))) as call:
            self.assertFalse(background.sync_before_run(self.root, log))
        self.assertEqual(call.call_count, 1)
        self.assertIn("not its own Git checkout", log.getvalue())

    def test_clean_checkout_only_pulls_fast_forward(self):
        log = io.StringIO()
        with patch.object(background.subprocess, "run", side_effect=[
                self.result(str(self.root)), self.result(), self.result()]) as call:
            self.assertTrue(background.sync_before_run(self.root, log))
        commands = [item.args[0] for item in call.call_args_list]
        self.assertEqual(commands, [
            ["git", "-C", str(self.root), "rev-parse", "--show-toplevel"],
            ["git", "-C", str(self.root), "status", "--porcelain"],
            ["git", "-C", str(self.root), "pull", "--ff-only"],
        ])
        for forbidden in ("stash", "reset", "merge", "commit", "push"):
            self.assertFalse(any(forbidden in command for command in commands))
        self.assertIn("--ff-only", log.getvalue())

    def test_failed_pull_is_warning_without_repair_commands(self):
        log = io.StringIO()
        with patch.object(background.subprocess, "run", side_effect=[
                self.result(str(self.root)), self.result(), self.result(code=1)]) as call:
            self.assertFalse(background.sync_before_run(self.root, log))
        self.assertEqual(call.call_count, 3)
        self.assertIn("fast-forward sync failed", log.getvalue())
        self.assertIn("using local knowledge", log.getvalue())

    def test_private_state_merges_opaque_outcomes_and_preserves_partial_cursor(self):
        background.save_inbox_state(self.root, {"cursor": self.older, "sources": {
            "a" * 64: {"outcome": "completed"}}}, "updated", 0)
        background.save_inbox_state(self.root, {"cursor": self.newer, "sources": {
            "b" * 64: {"outcome": "pending"}}}, "blocked", 1)
        actual = json.loads(self.state_path.read_text())
        self.assertEqual(actual, {"cursor": self.older, "sources": {
            "a" * 64: {"outcome": "completed"}, "b" * 64: {"outcome": "pending"}}})
        background.save_inbox_state(self.root, {"cursor": self.newer, "sources": {
            "b" * 64: {"outcome": "completed"}}}, "updated", 0)
        self.assertEqual(json.loads(self.state_path.read_text())["cursor"], self.newer)

    def test_state_refuses_lead_content_bad_keys_and_success_with_pending(self):
        cases = [
            {"cursor": None, "sources": {}, "company": "not permitted"},
            {"cursor": None, "sources": {"a lead identity": {"outcome": "completed"}}},
            {"cursor": None, "sources": {"a" * 64: {"outcome": "completed", "subject": "not permitted"}}},
            {"cursor": None, "sources": {"a" * 64: {"outcome": "pending"}}},
            {"cursor": "2000-01-01T00:00:00", "sources": {}},
        ]
        for payload in cases:
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                background.save_inbox_state(self.root, payload, "updated", 0)
            self.assertFalse(self.state_path.exists())

    def test_atomic_state_failure_keeps_original_and_cleans_temporary_file(self):
        background.save_inbox_state(self.root, {"cursor": self.older, "sources": {}}, "updated", 0)
        before = self.state_path.read_bytes()
        with patch.object(background.os, "replace", side_effect=OSError("fixture failure")), self.assertRaises(OSError):
            background.save_inbox_state(self.root, {"cursor": self.newer, "sources": {}}, "updated", 0)
        self.assertEqual(self.state_path.read_bytes(), before)
        self.assertEqual([p.name for p in self.state_path.parent.iterdir()], ["inbox-state.json"])

    def test_existing_state_metadata_or_bad_cursor_is_not_republished(self):
        self.state_path.parent.mkdir(parents=True)
        cases = [
            {"cursor": None, "sources": {"a" * 64: {"outcome": "completed", "subject": "not permitted"}}},
            {"cursor": {"unsupported": "object"}, "sources": {}},
        ]
        for previous in cases:
            with self.subTest(previous=previous):
                original = json.dumps(previous).encode()
                self.state_path.write_bytes(original)
                with self.assertRaises(ValueError):
                    background.save_inbox_state(self.root, {"cursor": self.newer, "sources": {}}, "updated", 0)
                self.assertEqual(self.state_path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
