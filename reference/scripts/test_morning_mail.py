"""Offline morning-mail gates, preview and dispatch-ledger tests."""
import datetime as dt
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).resolve().parent
SCRATCH = SCRIPT.parents[1] / "_tmp/2026-10-26-company-module"
SPEC = importlib.util.spec_from_file_location("morning_mail_tested", SCRIPT / "_morning_mail.py")
mail = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mail)
TOOL = "mcp__claude_ai_Microsoft_365__send_email"


class MorningMailTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="morning-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "context").mkdir()
        self.config = {"user": {"email": "owner@example.invalid", "own_addresses": ["alias@example.invalid"]},
                       "morning_mail": {"enabled": True, "to": "owner@example.invalid", "time": "08:00"}}
        self.day = dt.date.today().isoformat()
        self.payload = mail.placeholder_mail(self.day)
        self.mark_installed()

    def mark_installed(self):
        (self.root / "context/.morning-installed.json").write_text(
            json.dumps(mail.installed_marker(self.root, self.config["morning_mail"]["to"])))

    def test_config_supports_block_and_inline_mappings_without_dependencies(self):
        path = self.root / "context/config.yaml"
        path.write_text('user:\n  email: "owner@example.invalid"\n  own_addresses: ["alias@example.invalid"]\nmorning_mail: {enabled: false, to: "[your address]", time: "08:00"}\ncompany:\n  accounts_source: crm # default\ninventory:\n  accounts:\n    - name: "unrelated"\n')
        result = mail.load_config(self.root)
        self.assertEqual(result["morning_mail"], {"enabled": False, "to": "[your address]", "time": "08:00"})
        self.assertEqual(result["user"]["own_addresses"], ["alias@example.invalid"])
        self.assertEqual(result["company"]["accounts_source"], "crm")
        for bad in ('user:\n  email: one@example.invalid\n  email: two@example.invalid\n',
                    'morning_mail: {to: one@example.invalid, to: two@example.invalid}\n',
                    'user:\n  email: *elsewhere\n'):
            path.write_text(bad)
            with self.assertRaises(ValueError):
                mail.load_config(self.root)

    def test_external_override_and_nonown_config_are_refused(self):
        with self.assertRaises(ValueError):
            mail.validate_recipient(self.config, "someone@else.example", dry_run=True)
        self.config["morning_mail"]["to"] = "someone@else.example"
        with self.assertRaises(ValueError):
            mail.validate_recipient(self.config, dry_run=True)
        self.config["morning_mail"]["to"] = "alias@example.invalid"
        self.assertEqual(mail.validate_recipient(self.config), "alias@example.invalid")

    def test_placeholder_preview_never_reads_ledger_or_starts_process(self):
        config = {"user": {"email": "[your.name@company.com]"}, "morning_mail": {"enabled": False, "to": "[your address]"}}
        with patch.object(mail, "load_ledger", side_effect=AssertionError("Ledger read")):
            self.assertEqual(mail.send_self(self.root, config, self.payload, dry_run=True), "dry-run")
        self.assertTrue((self.root / f"_tmp/morning-{self.day}.eml").is_file())
        with self.assertRaises(ValueError):
            mail.validate_recipient(config)
        with self.assertRaises(ValueError):
            mail.validate_recipient(config, "someone@else.example", dry_run=True)
        config["user"]["email"] = "owner@example.invalid"
        with self.assertRaises(ValueError):
            mail.validate_recipient(config, dry_run=True)

    def test_send_self_has_no_live_path(self):
        with self.assertRaisesRegex(ValueError, "dry-run only"):
            mail.send_self(self.root, self.config, self.payload)
        self.assertEqual(mail.dispatch_status(self.root, self.day), "missing")

    def test_mail_gate_rejects_empty_stale_active_or_malformed_payloads(self):
        for fields in ({"text": " "}, {"subject": "Morning brief\nBcc: someone@else.example"},
                       {"subject": "Another message"}, {"date": "2000-01-01"},
                       {"html": "<p>"}, {"html": "<p>Content</p><p"},
                       {"html": "<script>run()</script>"}, {"html": '<img src="https://example.invalid/x">'},
                       {"html": '<p onclick="run()">Content</p>'},
                       {"html": '<a href="https://example.invalid/">Link</a>'},
                       {"html": "<html><head><title>Title only</title></head><body></body></html>"},
                       {"window_end": "2000-01-01T08:00:00+00:00"},
                       {"window_end": "2026-01-01T08:00:00"},
                       {"not_checked": ["missing source not shown"]}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                mail.gate_mail({**self.payload, **fields}, self.day)
        self.assertEqual(mail.gate_mail(self.payload, self.day)["date"], self.day)

    def test_pending_requires_enabled_matching_installation(self):
        (self.root / "context/.morning-installed.json").unlink()
        with self.assertRaises(ValueError):
            mail.begin_dispatch(self.root, self.config, self.payload, TOOL)
        self.mark_installed()
        self.config["morning_mail"]["enabled"] = False
        with self.assertRaises(ValueError):
            mail.begin_dispatch(self.root, self.config, self.payload, TOOL)

    def test_pending_is_fsynced_before_dispatch_and_blocks_duplicate(self):
        with patch.object(mail.os, "fsync", wraps=mail.os.fsync) as fsync:
            token, entry = mail.begin_dispatch(self.root, self.config, self.payload, TOOL)
        self.assertGreaterEqual(fsync.call_count, 2)
        self.assertEqual(mail.dispatch_status(self.root, self.day), "pending")
        self.assertEqual(entry["token"], mail.digest(token))
        with self.assertRaisesRegex(ValueError, "pending"):
            mail.begin_dispatch(self.root, self.config, self.payload, TOOL)
        raw = (self.root / "context/.morning-ledger.jsonl").read_text()
        for private in (token, "owner@example.invalid", self.payload["text"], self.payload["html"], self.payload["subject"]):
            self.assertNotIn(private, raw)

    def test_sent_requires_guard_claim_and_receipt_and_prevents_duplicate(self):
        _, entry = mail.begin_dispatch(self.root, self.config, self.payload, TOOL)
        with self.assertRaises(ValueError):
            mail.complete_dispatch(self.root, entry, "SENT: accepted")
        mail.append_ledger(self.root, {**entry, "claimed": True})
        for receipt in ("BLOCKED: connector disabled", "SENT: accepted\nextra", "", None):
            with self.assertRaises(ValueError):
                mail.complete_dispatch(self.root, entry, receipt)
        mail.complete_dispatch(self.root, entry, "SENT: accepted")
        self.assertEqual(mail.dispatch_status(self.root, self.day), "sent")
        with self.assertRaises(ValueError):
            mail.begin_dispatch(self.root, self.config, self.payload, TOOL)

    def test_damaged_ledger_fails_closed(self):
        path = self.root / "context/.morning-ledger.jsonl"
        for raw in ('not json\n', '{}\n', '{"date":"bad", "status":"sent"}\n'):
            path.write_text(raw)
            with self.assertRaisesRegex(ValueError, "damaged"):
                mail.dispatch_status(self.root, self.day)


if __name__ == "__main__":
    unittest.main(verbosity=2)
