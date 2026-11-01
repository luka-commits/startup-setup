"""Offline PreToolUse authorization tests; no connector is called."""
import datetime as dt
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
PACKAGE = Path(__file__).resolve().parents[2]
SCRATCH = PACKAGE / "_tmp/2026-10-26-company-module"
SPEC = importlib.util.spec_from_file_location("mail_send_guard", PACKAGE / "_claude-template/hooks/mail-send-guard.py")
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)
TOOL = "mcp__claude_ai_Microsoft_365__send_email"


class MailSendGuardTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="guard-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "context").mkdir()
        self.config = {"user": {"email": "owner@example.invalid"},
                       "morning_mail": {"enabled": True, "to": "owner@example.invalid"}}
        (self.root / "context/config.yaml").write_text(
            'user: {email: "owner@example.invalid"}\nmorning_mail: {enabled: true, to: "owner@example.invalid"}\n')
        (self.root / "context/.morning-installed.json").write_text(
            json.dumps(guard.mail.installed_marker(self.root, "owner@example.invalid")))
        self.day = dt.date.today().isoformat()
        self.payload = guard.mail.placeholder_mail(self.day)
        self.token, self.entry = guard.mail.begin_dispatch(self.root, self.config, self.payload, TOOL)
        self.env = {"MORNING_SEND_TOKEN": self.token}
        self.event = {"tool_name": TOOL, "tool_input": {
            "to": ["owner@example.invalid"], "subject": self.payload["subject"],
            "body": self.payload["html"]}}

    def call(self, event=None, env=None):
        return guard.authorize(self.event if event is None else event, self.root,
                               self.env if env is None else env)

    def test_deny_without_token(self):
        with self.assertRaisesRegex(ValueError, "no morning"):
            self.call(env={})

    def test_deny_token_with_second_recipient_in_cc(self):
        self.event["tool_input"]["cc"] = ["customer@example.invalid"]
        with self.assertRaisesRegex(ValueError, "recipient"):
            self.call()
        self.assertEqual(len(guard.mail.load_ledger(self.root)), 1)

    def test_deny_token_with_different_subject(self):
        self.event["tool_input"]["subject"] += " changed"
        with self.assertRaisesRegex(ValueError, "subject"):
            self.call()

    def test_deny_reply_tool_to_customer_even_with_token(self):
        self.event["tool_name"] = "mcp__claude_ai_Microsoft_365__reply_mail"
        self.event["tool_input"]["to"] = ["customer@example.invalid"]
        with self.assertRaisesRegex(ValueError, "Replies and forwards"):
            self.call()

    def test_allow_exactly_one_matching_call(self):
        self.assertTrue(self.call())
        self.assertTrue(guard.mail.load_ledger(self.root)[-1]["claimed"])
        with self.assertRaisesRegex(ValueError, "unused"):
            self.call()
        self.assertEqual(guard.mail.dispatch_status(self.root, self.day), "pending")

    def test_deny_wrong_token_body_tool_and_recipient_schema(self):
        with self.assertRaises(ValueError):
            self.call(env={"MORNING_SEND_TOKEN": "0" * 64})
        cases = (
            {"body": "modified content"},
            {"to": ["owner@example.invalid", "customer@example.invalid"]},
            {"bcc": "customer@example.invalid"},
            {"replyTo": "customer@example.invalid"},
            {"to": "Owner <owner@example.invalid>"},
            {"attachments": []},
            {"to": ["OWNER@example.invalid"]},
        )
        for fields in cases:
            event = {**self.event, "tool_input": {**self.event["tool_input"], **fields}}
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.call(event)
        with self.assertRaises(ValueError):
            self.call({**self.event, "tool_name": "mcp__another__send_mail"})

    def test_graph_recipient_and_html_body_envelope_is_supported(self):
        event = {"tool_name": TOOL, "tool_input": {"message": {
            "toRecipients": [{"emailAddress": {"address": "owner@example.invalid"}}],
            "ccRecipients": [], "bccRecipients": [], "subject": self.payload["subject"],
            "body": {"contentType": "HTML", "content": self.payload["html"]}}}}
        self.assertTrue(self.call(event))

    def test_stale_day_disabled_and_uninstalled_are_denied(self):
        tomorrow = dt.date.today() + dt.timedelta(days=1)
        class FutureDate(dt.date):
            @classmethod
            def today(cls):
                return tomorrow
        with patch.object(guard.dt, "date", FutureDate), self.assertRaises(ValueError):
            self.call()
        with patch.object(guard.mail, "load_config", return_value={**self.config, "morning_mail": {
                "enabled": False, "to": "owner@example.invalid"}}), self.assertRaises(ValueError):
            self.call()
        (self.root / "context/.morning-installed.json").unlink()
        with self.assertRaises(ValueError):
            self.call()

    def test_matcher_covers_case_order_and_message_variants(self):
        for name in (TOOL, "MCP__OTHER__FORWARD_MAIL", "mail_send", "mail_reply", "sendMessage", "messages_forward"):
            self.assertTrue(guard.protected(name), name)
        self.assertFalse(guard.protected("mcp__Microsoft_365__list_mail"))
        self.assertFalse(guard.protected("SendMessage"))
        self.assertTrue(guard.protected("mcp__x__SendMessage"))
        self.assertFalse(self.call({"tool_name": "Read", "tool_input": {}}, env={}))
        settings = json.loads((PACKAGE / "_claude-template/settings.json").read_text())
        guards = [item for item in settings["hooks"]["PreToolUse"]
                  if any("mail-send-guard.py" in hook["command"] for hook in item["hooks"])]
        self.assertEqual(len(guards), 1)
        self.assertEqual(guards[0]["matcher"], "*")


if __name__ == "__main__":
    unittest.main(verbosity=2)
