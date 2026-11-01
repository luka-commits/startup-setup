"""Offline regression checks for the offer renderer; all artifacts stay in the package."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
SKILL = Path(__file__).resolve().parent
PACKAGE = SKILL.parents[2]
SCRATCH = PACKAGE / "_tmp" / "2026-10-26-company-module"
SCRATCH.mkdir(parents=True, exist_ok=True)
SPEC = importlib.util.spec_from_file_location("offer_render", SKILL / "render.py")
renderer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renderer)

# Deliberately unbranded test layout, never installed as the company's design.
TEST_DESIGN = """body { font-family: sans-serif; color: black; background: white; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; border-bottom: 1px solid; padding: 0.5em; }
"""


class OfferRenderTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=SCRATCH, prefix="offer-test-")
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.design = self.directory / "document.css"
        self.design.write_text(TEST_DESIGN)
        self.output = self.directory / "existing.html"
        self.output.write_text("Human reviewed original")

    def values(self, template="enterprise-pilot"):
        data = {field: "[CONFIRMED INPUT]" for field in renderer.template_fields(template)}
        for key in renderer.OPTIONAL_FIELDS:
            if key in data:
                data[key] = ""
        return data

    def render(self, template="enterprise-pilot", data=None):
        renderer.render(template, data if data is not None else self.values(template),
                        str(self.output), self.design)
        return self.output.read_text()

    def test_both_templates_embed_only_supplied_claims_and_offline_design(self):
        font = self.directory / "fixture.woff2"
        font.write_bytes(b"placeholder font fixture")
        self.design.write_text(TEST_DESIGN + '@font-face {font-family: fixture; src: url("fixture.woff2");}')
        for template in renderer.TEMPLATES:
            with self.subTest(template=template):
                result = self.render(template)
                self.assertEqual(result.count("<!-- company-design -->"), 1)
                self.assertIn("data:font/woff2;base64,", result)
                self.assertIn("[CONFIRMED INPUT]", result)
                self.assertNotIn("{{", result)
                self.assertNotIn("fixture.woff2", result)
                self.assertIn('class="doc pricing-document"', result)

    def test_scalar_html_is_escaped_and_reviewed_fragments_preserved(self):
        data = self.values()
        data["CLIENT_NAME"] = '</title><script>alert(1)</script>'
        data["INTRO_PARAGRAPHS"] = '<p class="lead">Confirmed &amp; reviewed <strong>scope</strong>.</p>'
        data["SCOPE_ROWS"] = '<tr><td colspan="2">[SCOPE]</td><td>[PRICE]</td></tr>'
        result = self.render(data=data)
        self.assertNotIn('<script>alert(1)</script>', result)
        self.assertIn('&lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;', result)
        self.assertIn(data["INTRO_PARAGRAPHS"], result)
        self.assertIn(data["SCOPE_ROWS"], result)

    def test_active_or_unbalanced_fragments_fail_before_output_write(self):
        for fragment in ('<script>alert(1)</script>', '<p onclick="alert(1)">Terms</p>',
                         '<a href="javascript:alert(1)">Scope</a>',
                         '<p style="color:red">Scope</p>', '<p>Unclosed', '<!-- hidden -->'):
            with self.subTest(fragment=fragment):
                data = self.values()
                data["TERMS"] = fragment
                with self.assertRaises(ValueError):
                    self.render(data=data)
                self.assertEqual(self.output.read_text(), "Human reviewed original")

    def test_missing_blank_nonstring_and_unresolved_inputs_preserve_output(self):
        cases = [{}, self.values(), self.values(), self.values(), self.values()]
        cases[1]["TOTAL"] = " "
        cases[2]["TOTAL"] = 0
        cases[3]["TOTAL"] = "{{UNCONFIRMED}}"
        cases[4]["TERMS"] = "<p> </p>"
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    self.render(data=data)
                self.assertEqual(self.output.read_text(), "Human reviewed original")

    def test_late_write_failure_preserves_previous_output_and_removes_temp(self):
        for failure in ("fsync", "replace"):
            with self.subTest(failure=failure):
                with patch.object(renderer.os, failure, side_effect=OSError("Simulated failure")):
                    with self.assertRaises(OSError):
                        self.render()
                self.assertEqual(self.output.read_text(), "Human reviewed original")
                self.assertEqual(sorted(p.name for p in self.directory.iterdir()), ["document.css", "existing.html"])

    def test_missing_empty_remote_or_escaping_design_fails_before_write(self):
        self.design.unlink()
        with self.assertRaises(OSError):
            self.render()
        for css in ("", '@import "remote.css";', 'p{background:url(https://example.invalid/x)}',
                    'p{background:url(../outside.png)}', '</style><script>alert(1)</script>'):
            with self.subTest(css=css):
                self.design.write_text(css)
                with self.assertRaises(ValueError):
                    self.render()
                self.assertEqual(self.output.read_text(), "Human reviewed original")

    def test_placeholder_sample(self):
        sample = SCRATCH / "offer-sample.html"
        values = self.values()
        values["DOCUMENT_TITLE"] = "[OFFER TITLE — PLACEHOLDER TEST]"
        values["INTRO_PARAGRAPHS"] = "<p>[PLACEHOLDER DATA — NOT A CUSTOMER OFFER]</p>"
        values["SCOPE_ROWS"] = "<tr><td>[SCOPE]</td><td>[QUANTITY]</td><td>[PRICE]</td></tr>"
        renderer.render("enterprise-pilot", values, str(sample), self.design)
        self.assertIn("[PLACEHOLDER DATA", sample.read_text())
        print("Sample: _tmp/2026-10-26-company-module/offer-sample.html")


if __name__ == "__main__":
    unittest.main(verbosity=2)
