#!/usr/bin/env python3
"""
Company offer renderer
Substitutes {{VARIABLE}} placeholders in HTML templates with values from a JSON data file.

Usage:
  python3 render.py --template enterprise-pilot --data /path/to/data.json --output /path/to/output.html
  python3 render.py --template standard-tiered  --data /path/to/data.json --output /path/to/output.html
"""

import json
import argparse
import sys
import re
import html
from html.parser import HTMLParser
import os
import tempfile
from pathlib import Path


TEMPLATES = ["enterprise-pilot", "standard-tiered"]
OPTIONAL_FIELDS = {"PILOT_SECTION", "ANNUAL_CONFIG_BLOCK"}
# These fields carry reviewed document structure; every other field is plain text.
HTML_FIELDS = {"INTRO_PARAGRAPHS", "CLIENT_META_BLOCK", "SCOPE_ROWS",
               "OPTION_ROWS", "TIER_ROWS",
               "PILOT_SECTION", "ANNUAL_CONFIG_BLOCK", "TERMS"}


class DocumentFragment(HTMLParser):
    tags = {"p", "div", "span", "strong", "em", "b", "i", "ul", "ol", "li",
            "table", "thead", "tbody", "tr", "th", "td", "h2", "h3", "h4", "br", "hr"}
    void = {"br", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.stack, self.text = [], [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.tags:
            raise ValueError("Unsupported pricing HTML tag: " + tag)
        rendered, seen = [], set()
        for name, value in attrs:
            if name in seen or value is None:
                raise ValueError("Invalid pricing HTML attribute: " + name)
            seen.add(name)
            if name == "class" and re.fullmatch(r"[A-Za-z0-9_ -]+", value):
                pass
            elif name in {"colspan", "rowspan"} and tag in {"td", "th"} and re.fullmatch(r"[1-9][0-9]?", value):
                pass
            else:
                raise ValueError("Unsupported pricing HTML attribute: " + name)
            rendered.append(' ' + name + '="' + html.escape(value, quote=True) + '"')
        self.parts.append('<' + tag + ''.join(rendered) + '>')
        if tag not in self.void:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError("Unbalanced pricing HTML tag: " + tag)
        self.parts.append('</' + tag + '>')

    def handle_data(self, data):
        self.text.append(data)
        self.parts.append(html.escape(data))

    def handle_comment(self, data):
        raise ValueError("Pricing HTML comments are unsupported")

    def handle_decl(self, decl):
        raise ValueError("Pricing HTML declarations are unsupported")

    def handle_pi(self, data):
        raise ValueError("Pricing HTML processing instructions are unsupported")


def input_html(field, value):
    if field not in HTML_FIELDS:
        return html.escape(value, quote=True)
    parser = DocumentFragment()
    try:
        parser.feed(value)
        parser.close()
        if parser.stack:
            raise ValueError("Unclosed pricing HTML tag: " + parser.stack[-1])
        if field not in OPTIONAL_FIELDS and not ''.join(parser.text).strip():
            raise ValueError("Empty confirmed pricing input")
    except ValueError as exc:
        raise ValueError(field + ': ' + str(exc)) from exc
    return ''.join(parser.parts)


def write_atomic(out, content):
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=out.parent,
                                         prefix='.' + out.name + '.', delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, out)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def template_fields(template_name: str) -> list:
    if template_name not in TEMPLATES:
        raise ValueError(f"Unknown pricing template: {template_name}")
    template = Path(__file__).parent / "templates" / f"{template_name}.html"
    return sorted(set(re.findall(r"\{\{([A-Z0-9_]+)\}\}", template.read_text(encoding="utf-8"))))


def render(template_name: str, data: dict, output_path: str, design_path=None) -> None:
    skill_dir = Path(__file__).parent
    template_path = skill_dir / "templates" / f"{template_name}.html"

    fields = template_fields(template_name)
    if not isinstance(data, dict):
        raise ValueError("Pricing inputs must be a JSON object")
    missing = [key for key in fields if key not in data]
    if missing:
        raise ValueError("Missing confirmed pricing inputs: " + ", ".join(missing))
    invalid = [key for key in fields if not isinstance(data[key], str)]
    if invalid:
        raise ValueError("Pricing fields must be strings: " + ", ".join(invalid))
    blank = [key for key in fields if key not in OPTIONAL_FIELDS and not data[key].strip()]
    if blank:
        raise ValueError("Empty confirmed pricing inputs: " + ", ".join(blank))
    content = template_path.read_text(encoding="utf-8")

    content = re.sub(r"\{\{([A-Z0-9_]+)\}\}",
                     lambda match: input_html(match.group(1), data[match.group(1)]), content)

    unfilled = re.findall(r"\{\{[A-Z0-9_]+\}\}", content)
    if unfilled:
        unique = sorted(set(unfilled))
        raise ValueError("Unresolved pricing inputs: " + ", ".join(unique))

    layout = (skill_dir / "templates" / "pricing.css").read_text(encoding="utf-8")
    marker = "<!-- offer-layout -->"
    if content.count(marker) != 1:
        raise ValueError("Pricing template needs exactly one layout marker")
    content = content.replace(marker, "<style>\n" + layout + "\n</style>", 1)
    design_path = Path(design_path) if design_path else skill_dir.parents[2] / "context" / "company" / "design" / "assets" / "document.css"
    design = design_path.read_text(encoding="utf-8")
    if not design.strip():
        raise ValueError("Company document design is empty; ask for assets")
    def embed_asset(match):
        import base64
        import mimetypes
        value = match.group(1).strip().strip("\"'")
        if value.startswith("data:"):
            return match.group(0)
        if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:|//|/", value):
            raise ValueError("Company design assets must be local relative files")
        asset = (design_path.parent / value).resolve()
        if not asset.is_relative_to(design_path.parent.resolve()):
            raise ValueError("Design asset escapes its folder")
        mime = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
        return 'url("data:' + mime + ';base64,' + base64.b64encode(asset.read_bytes()).decode("ascii") + '")'
    if re.search(r"@import|</style", design, re.I):
        raise ValueError("Company design must contain CSS only, without imports")
    design = re.sub(r"url\(([^)]+)\)", embed_asset, design)
    content = content.replace("</head>", "<!-- company-design -->\n<style>\n" + design + "\n</style>\n</head>", 1)

    out = Path(output_path)
    write_atomic(out, content)
    try:
        display_path = out.resolve().relative_to(skill_dir.parents[2].resolve())
    except ValueError:
        display_path = out.name
    print(f"Saved: {display_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Render an offer HTML from confirmed JSON inputs and company design.")
    parser.add_argument("--template", required=True, choices=TEMPLATES,
                        help="Template name (enterprise-pilot or standard-tiered)")
    parser.add_argument("--schema", action="store_true", help="List required template fields without rendering")
    parser.add_argument("--data",
                        help="Path to JSON file containing placeholder values")
    parser.add_argument("--output",
                        help="Output HTML file path")
    args = parser.parse_args()

    if args.schema:
        print(json.dumps({"template": args.template, "required_fields": template_fields(args.template)}, indent=2))
        return
    if not args.data or not args.output:
        parser.error("rendering requires --data and --output")

    data_path = Path(args.data)
    if not data_path.exists():
        print(f"Error: data file not found: {args.data}", file=sys.stderr)
        sys.exit(1)

    with open(data_path, encoding="utf-8") as f:
        data = json.load(f)

    try:
        render(args.template, data, args.output)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
