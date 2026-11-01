"""Offline runner tests; source and dispatch sessions are mocked."""
import contextlib
import datetime as dt
import importlib.machinery
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parent / "morning-run"
LOADER = importlib.machinery.SourceFileLoader("morning_runner", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)
REAL_PREPARE = runner.prepare
REAL_REQUIRE_GUARD = runner.require_guard
PACKAGE = SCRIPT.parents[2]
SCRATCH = PACKAGE / "_tmp/2026-10-26-company-module"
GUARD_SPEC = importlib.util.spec_from_file_location("runner_guard_tested", PACKAGE / "_claude-template/hooks/mail-send-guard.py")
guard = importlib.util.module_from_spec(GUARD_SPEC)
GUARD_SPEC.loader.exec_module(guard)
TOOL = "mcp__claude_ai_Microsoft_365__send_email"
READ = "mcp__claude_ai_Microsoft_365__list_mail"


class MorningRunTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="morning-run-test-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "context").mkdir()
        self.config = {"user": {"email": "owner@example.invalid"},
                       "morning_mail": {"enabled": True, "to": "owner@example.invalid", "time": "00:00"}}
        (self.root / "context/config.yaml").write_text(
            'user: {email: "owner@example.invalid"}\nmorning_mail: {enabled: true, to: "owner@example.invalid", time: "00:00"}\n')
        (self.root / "context/.morning-installed.json").write_text(
            json.dumps(runner.mail.installed_marker(self.root, "owner@example.invalid")))
        self.day = dt.date.today().isoformat()
        self.payload = runner.mail.placeholder_mail(self.day)
        self.addCleanup(patch.stopall)
        patch.object(runner, "ROOT", self.root).start()
        patch.object(runner.mail, "load_config", return_value=self.config).start()
        patch.object(runner.background, "host_status", return_value="runner").start()
        patch.object(runner.background, "sync_before_run", return_value=True).start()
        patch.object(runner, "require_guard").start()
        patch.dict(runner.os.environ, {"MORNING_SEND_TOOL": TOOL, "MORNING_READ_TOOLS": READ}).start()
        self.prepare = patch.object(runner, "prepare", side_effect=self.prepared).start()
        self.session = patch.object(runner, "run_session", return_value="BLOCKED: send tool unavailable").start()

    def prepared(self, config, now, since, log):
        self.payload["window_end"] = now.isoformat()
        return self.payload.copy()

    def run_main(self, *args):
        with patch.object(sys, "argv", [str(SCRIPT), *args]), contextlib.redirect_stdout(io.StringIO()):
            return runner.main()

    def ledger(self, status):
        runner.mail.append_ledger(self.root, {"date": self.day, "attempt": "a" * 32,
                                            "status": status, "window_end": self.payload["window_end"]})

    def accepted(self, prompt, tools, allowed, environ, *args, **kwargs):
        self.assertEqual(runner.mail.dispatch_status(self.root, self.day), "pending")
        self.assertEqual(tools, "ToolSearch," + TOOL)
        self.assertEqual(allowed, tools)
        event = {"tool_name": TOOL, "tool_input": {"to": "owner@example.invalid",
                 "subject": self.payload["subject"], "html": self.payload["html"]}}
        self.assertTrue(guard.authorize(event, self.root, environ))
        return "SENT: accepted"

    def test_offline_dry_run_does_not_prepare_or_send(self):
        self.assertEqual(self.run_main("--dry-run"), 1)
        self.prepare.assert_not_called()
        self.session.assert_not_called()

    def test_foreign_host_exits_before_local_runtime_writes(self):
        runner.background.host_status.return_value = "other"
        self.assertEqual(self.run_main("--dry-run"), 0)
        self.assertFalse((self.root / "_tmp").exists())
        self.prepare.assert_not_called()
        self.session.assert_not_called()
        runner.background.sync_before_run.assert_not_called()

    def test_host_reassigned_by_pull_stops_source_and_send_operations(self):
        runner.background.host_status.side_effect = ["runner", "other"]
        self.assertEqual(self.run_main(), 0)
        self.prepare.assert_not_called()
        self.session.assert_not_called()

    def test_already_sent_does_not_pull_or_prepare_again(self):
        self.ledger("sent")
        self.assertEqual(self.run_main(), 0)
        runner.background.sync_before_run.assert_not_called()
        self.prepare.assert_not_called()
        self.session.assert_not_called()

    def test_pending_blocks_preparation_and_second_send(self):
        self.ledger("pending")
        self.assertEqual(self.run_main(), 1)
        self.prepare.assert_not_called()
        self.session.assert_not_called()

    def test_blocked_connector_retains_pending_and_cannot_retry(self):
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(runner.mail.dispatch_status(self.root, self.day), "pending")
        self.assertEqual(self.prepare.call_count, 1)
        self.assertEqual(self.session.call_count, 1)
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.prepare.call_count, 1)
        self.assertEqual(self.session.call_count, 1)

    def test_claimed_send_receipt_records_sent_with_only_narrow_send_tools(self):
        self.session.side_effect = self.accepted
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(runner.mail.dispatch_status(self.root, self.day), "sent")
        self.assertEqual(self.prepare.call_count, 1)
        self.assertEqual(self.session.call_count, 1)
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.session.call_count, 1)

    def test_unclaimed_model_sent_receipt_cannot_record_success(self):
        self.session.return_value = "SENT: accepted"
        with self.assertRaisesRegex(ValueError, "guarded"):
            self.run_main()
        self.assertEqual(runner.mail.dispatch_status(self.root, self.day), "pending")

    def test_send_session_failure_leaves_pending_and_no_retry(self):
        self.session.side_effect = ValueError("Unavailable connector")
        with self.assertRaises(ValueError):
            self.run_main()
        self.assertEqual(runner.mail.dispatch_status(self.root, self.day), "pending")
        self.assertEqual(self.session.call_count, 1)
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.session.call_count, 1)

    def test_invalid_send_tool_is_blocked_before_pending(self):
        for tool in ("", "mcp__Other__send_mail", "mcp__Microsoft_365__reply_mail", "mcp__Microsoft_365__send_mail,*"):
            with patch.dict(runner.os.environ, {"MORNING_SEND_TOOL": tool}), self.assertRaises(ValueError):
                self.run_main()
        self.assertEqual(runner.mail.dispatch_status(self.root, self.day), "missing")
        self.session.assert_not_called()

    def test_altered_window_is_not_dispatched(self):
        self.prepare.side_effect = None
        self.prepare.return_value = {**self.payload, "window_end": "2000-01-01T00:00:00+00:00"}
        with self.assertRaises(ValueError):
            self.run_main()
        self.session.assert_not_called()

    def test_preparation_failure_is_not_dispatched(self):
        self.prepare.side_effect = ValueError("Malformed or unchecked preparation")
        with self.assertRaises(ValueError):
            self.run_main()
        self.session.assert_not_called()

    def test_read_tools_require_exact_nonmutating_connector_names(self):
        self.assertEqual(runner.connector_read_tools(), [READ])
        for tools in ("", TOOL, "mcp__Microsoft_365__create_draft", READ + ",*", "Read"):
            with patch.dict(runner.os.environ, {"MORNING_READ_TOOLS": tools}), self.assertRaises(ValueError):
                runner.connector_read_tools()

    def test_preparation_has_read_only_tools_and_no_send_token(self):
        now = dt.datetime.now().astimezone()
        payload = {**self.payload, "window_end": now.isoformat()}
        self.session.return_value = json.dumps(payload)
        with patch.object(runner.shutil, "which", return_value="/fixture/claude"), \
             patch.object(Path, "is_file", return_value=True), \
             patch.dict(runner.os.environ, {"MORNING_SEND_TOKEN": "private-parent-token"}):
            self.assertEqual(REAL_PREPARE(self.config, now, now.isoformat(), io.StringIO()), payload)
        prompt, tools, allowed, env = self.session.call_args.args
        self.assertEqual(tools, "Read,Grep,Glob,ToolSearch,Skill," + READ)
        self.assertEqual(allowed, tools)
        self.assertNotIn("MORNING_SEND_TOKEN", env)
        self.assertNotIn(TOOL, tools)
        self.assertIn("read-only", prompt)
        self.assertIn("Read reference/morning-mail.md", prompt)

    def test_guard_registration_is_required_exactly_once(self):
        settings = json.loads((PACKAGE / "_claude-template/settings.json").read_text())
        with patch.object(Path, "is_file", return_value=True), \
             patch.object(Path, "read_text", return_value=json.dumps(settings)):
            REAL_REQUIRE_GUARD()
        for groups in ([], settings["hooks"]["PreToolUse"] * 2):
            with patch.object(Path, "is_file", return_value=True), \
                 patch.object(Path, "read_text", return_value=json.dumps({"hooks": {"PreToolUse": groups}})), \
                 self.assertRaises(ValueError):
                REAL_REQUIRE_GUARD()
        with patch.object(Path, "is_file", return_value=False), self.assertRaises(ValueError):
            REAL_REQUIRE_GUARD()


if __name__ == "__main__":
    unittest.main(verbosity=2)
