"""Offline installer checks; fixtures and mocked home stay inside this package."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
from pathlib import Path
import plistlib
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

sys.dont_write_bytecode = True
SCRIPTS = Path(__file__).resolve().parent
PACKAGE = SCRIPTS.parents[1]
SCRATCH = PACKAGE / "_tmp/2026-10-26-company-module"
SCRATCH.mkdir(parents=True, exist_ok=True)
LOADER = importlib.machinery.SourceFileLoader("inbox_installer_tested", str(SCRIPTS / "inbox-install"))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
installer = importlib.util.module_from_spec(SPEC)
with patch.object(Path, "home", return_value=SCRATCH / "unused-mock-home"):
    SPEC.loader.exec_module(installer)


class Output:
    """Capture both print() and stdout.buffer plist bytes without a real file."""
    def __init__(self):
        self.buffer = io.BytesIO()

    def write(self, value):
        return self.buffer.write(value.encode())

    def flush(self):
        pass


class InboxInstallTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="install-test-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "context").mkdir()
        self.config_path = self.root / "context/config.yaml"
        self.original_config = b'background:\n  host: ""\n'
        self.config_path.write_bytes(self.original_config)
        self.home = self.root / "mock-home"
        self.marker = self.root / "context/.morning-installed.json"
        self.mail_script = self.home / "Library/Application Scripts/com.apple.mail/mail-trigger.applescript"
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        workspace = hashlib.sha256(str(self.root.resolve()).encode()).hexdigest()
        for name, value in (("ROOT", self.root), ("WORKSPACE", workspace),
                            ("MARKER", self.marker), ("MAIL_SCRIPT", self.mail_script),
                            ("MAIL_OWNER", f"-- startup-setup Mail trigger: {workspace}\n")):
            self.stack.enter_context(patch.object(installer, name, value))
        self.stack.enter_context(patch.object(Path, "home", return_value=self.home))
        self.stack.enter_context(patch.object(installer.shutil, "which", return_value="/fixture/bin/python3"))
        self.ctl = self.stack.enter_context(patch.object(
            installer, "ctl", side_effect=AssertionError("Real launchctl was attempted")))
        self.config = {"background": {"host": ""}, "morning_mail": {"time": "08:00", "enabled": False},
                       "company_module": {"enabled": False, "background_inbox": False}}
        self.mail = types.SimpleNamespace(load_config=Mock(return_value=self.config))
        self.background = types.SimpleNamespace(host_status=Mock(return_value="unconfigured"),
                                                local_host=Mock(return_value="fixture-runner"),
                                                record_host=Mock(side_effect=self.record_host))
        self.stack.enter_context(patch.object(installer, "helper", return_value=self.mail))
        self.stack.enter_context(patch.object(installer, "background_helper", return_value=self.background))
        self.stack.enter_context(patch.object(sys, "platform", "darwin"))

    def record_host(self, root, host):
        (root / "context/config.yaml").write_text('background:\n  host: "' + host + '"\n')

    def invoke(self, *args):
        stdout, stderr = Output(), io.StringIO()
        with patch.object(sys, "argv", ["inbox-install", *args]), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = installer.main()
        return code, stdout.buffer.getvalue(), stderr.getvalue()

    def test_inbox_has_one_sweep_per_weekday_without_polling(self):
        jobs = installer.make_jobs(self.config)
        inbox = plistlib.loads(jobs["inbox"]["data"])
        self.assertEqual(inbox["StartCalendarInterval"], [
            {"Weekday": day, "Hour": 7, "Minute": 50} for day in range(1, 6)])
        self.assertNotIn("StartInterval", inbox)
        self.assertNotIn("RunAtLoad", inbox)
        self.assertEqual(inbox["ProgramArguments"][-2:], ["--trigger", "sweep"])
        self.assertIn("-I", inbox["ProgramArguments"])
        self.assertTrue(jobs["inbox"]["path"].is_relative_to(self.home))

    def test_midnight_sweep_rolls_back_from_each_intended_morning(self):
        self.config["morning_mail"]["time"] = "00:05"
        inbox = plistlib.loads(installer.make_jobs(self.config)["inbox"]["data"])
        self.assertEqual(inbox["StartCalendarInterval"], [
            {"Weekday": day, "Hour": 23, "Minute": 55} for day in range(0, 5)])
        self.config["morning_mail"]["time"] = "24:00"
        with self.assertRaises(ValueError):
            installer.make_jobs(self.config)

    def test_dry_preview_is_valid_array_and_rule_targets_are_stderr_only(self):
        code, raw, text = self.invoke("--dry-run")
        self.assertEqual(code, 0)
        jobs = plistlib.loads(raw)
        self.assertEqual(len(jobs), 2)
        self.assertIn("Target inbox agent:", text)
        self.assertIn("Target Mail script:", text)
        self.assertIn('Mail → Settings → Rules → Add Rule → "Every Message" → "Run AppleScript" → mail-trigger', text)
        self.assertNotIn(b"Target", raw)
        self.ctl.assert_not_called()
        self.background.host_status.assert_not_called()
        self.background.record_host.assert_not_called()
        self.assertEqual(self.config_path.read_bytes(), self.original_config)
        self.assertFalse(self.home.exists())

    def test_standalone_preview_filters_each_job_without_installing(self):
        for job in ("inbox", "morning"):
            with self.subTest(job=job):
                code, raw, text = self.invoke("--dry-run", "--job", job)
                self.assertEqual(code, 0)
                self.assertIn("company-" + job, plistlib.loads(raw)["Label"])
                self.assertIn("Target " + job + " agent:", text)
        self.ctl.assert_not_called()
        self.background.record_host.assert_not_called()

    def test_rendered_mail_uses_absolute_interpreter_and_escaped_paths(self):
        root = self.root / 'workspace "quoted" \\ folder'
        python = '/fixture/python "quoted" \\ folder/python3'
        with patch.object(installer, "ROOT", root), patch.object(installer.shutil, "which", return_value=python):
            source = installer.mail_script_data().decode()
        self.assertTrue(source.startswith(installer.MAIL_OWNER))
        self.assertNotIn("__WORKSPACE_ROOT__", source)
        self.assertNotIn("__PYTHON_EXECUTABLE__", source)
        self.assertIn(root.as_posix().replace("\\", "\\\\").replace('"', '\\"'), source)
        self.assertIn(python.replace("\\", "\\\\").replace('"', '\\"'), source)
        self.assertIn('" -I "', source)

    def test_missing_interpreter_or_unresolved_template_is_refused(self):
        with patch.object(installer.shutil, "which", return_value=None):
            with self.assertRaises(ValueError):
                installer.mail_script_data()
        source = installer.MAIL_SOURCE.read_text()
        for bad in (source.replace("__PYTHON_EXECUTABLE__", "/fixture/python3"),
                    source + '\nproperty extra : "__UNRESOLVED__"'):
            with self.subTest(source=bad), patch.object(
                    installer, "MAIL_SOURCE", types.SimpleNamespace(read_text=lambda **kwargs: bad)):
                with self.assertRaises(ValueError):
                    installer.mail_script_data()
        with patch.object(installer, "ROOT", Path("/fixture/workspace\ninvalid")):
            with self.assertRaises(ValueError):
                installer.mail_script_data()

    def test_foreign_host_refuses_install_and_remove_before_any_write(self):
        self.background.host_status.return_value = "other"
        for arguments in ([], ["--uninstall"]):
            with self.subTest(arguments=arguments), patch.object(sys, "argv", ["inbox-install", *arguments]):
                with self.assertRaisesRegex(ValueError, "not the runner host"):
                    installer.main()
        self.ctl.assert_not_called()
        self.background.local_host.assert_not_called()
        self.background.record_host.assert_not_called()
        self.assertEqual(self.config_path.read_bytes(), self.original_config)
        self.assertFalse(self.home.exists())

    def test_mail_script_owned_by_someone_else_is_preserved(self):
        self.mail_script.parent.mkdir(parents=True)
        original = b"-- an unrelated script\nreturn 1\n"
        self.mail_script.write_bytes(original)
        with self.assertRaisesRegex(ValueError, "not owned"):
            installer.verify_mail_ownership()
        self.assertEqual(self.mail_script.read_bytes(), original)

    def test_failure_after_both_jobs_restores_config_script_marker_and_jobs(self):
        jobs = installer.make_jobs(self.config)
        previous_jobs = {}
        for name, job in jobs.items():
            job["path"].parent.mkdir(parents=True, exist_ok=True)
            previous_jobs[name] = plistlib.dumps({"fixture": "old " + name})
            job["path"].write_bytes(previous_jobs[name])
        self.marker.write_bytes(b'{"fixture":"old marker"}\n')
        self.mail_script.parent.mkdir(parents=True)
        previous_script = installer.MAIL_OWNER.encode() + b"-- previous generated script\n"
        self.mail_script.write_bytes(previous_script)
        write = installer.atomic_write
        failed = False

        def fail_after_script_write(path, data):
            nonlocal failed
            write(path, data)
            if path == self.mail_script and not failed:
                failed = True
                raise OSError("Simulated post-replacement failure")

        with patch.object(installer, "loaded", return_value=True), patch.object(installer, "unload"), \
                patch.object(installer, "ctl", return_value=types.SimpleNamespace(returncode=0)), \
                patch.object(installer, "atomic_write", side_effect=fail_after_script_write):
            with self.assertRaisesRegex(RuntimeError, "previous config"):
                installer.install(jobs, ["inbox", "morning"], "owner@example.invalid",
                                  self.background, "fixture-runner")
        self.assertEqual(self.config_path.read_bytes(), self.original_config)
        self.assertEqual(self.marker.read_bytes(), b'{"fixture":"old marker"}\n')
        self.assertEqual(self.mail_script.read_bytes(), previous_script)
        for name, job in jobs.items():
            self.assertEqual(job["path"].read_bytes(), previous_jobs[name])

    def test_morning_tool_names_are_persisted_for_launchd_without_token(self):
        with patch.dict(installer.os.environ, {"MORNING_READ_TOOLS": "mcp__Microsoft_365__list_mail",
                "MORNING_SEND_TOOL": "mcp__Microsoft_365__send_mail", "MORNING_SEND_TOKEN": "never-copy"}):
            jobs = installer.make_jobs(self.config)
        morning = plistlib.loads(jobs["morning"]["data"])
        self.assertEqual(morning["EnvironmentVariables"], {
            "MORNING_READ_TOOLS": "mcp__Microsoft_365__list_mail",
            "MORNING_SEND_TOOL": "mcp__Microsoft_365__send_mail"})
        self.assertNotIn("never-copy", jobs["morning"]["data"].decode())
        self.assertNotIn("EnvironmentVariables", plistlib.loads(jobs["inbox"]["data"]))

    def test_failed_new_job_is_removed_and_host_config_is_restored(self):
        jobs = installer.make_jobs(self.config)
        with patch.object(installer, "loaded", return_value=False), patch.object(installer, "unload"), \
                patch.object(installer, "ctl", return_value=types.SimpleNamespace(returncode=1)):
            with self.assertRaisesRegex(RuntimeError, "previous config"):
                installer.install(jobs, ["morning"], "owner@example.invalid",
                                  self.background, "fixture-runner")
        self.assertEqual(self.config_path.read_bytes(), self.original_config)
        self.assertFalse(jobs["morning"]["path"].exists())
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.mail_script.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
