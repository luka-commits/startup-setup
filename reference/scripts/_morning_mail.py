"""Shared offline-first morning-mail mechanics; no third-party dependencies."""

from __future__ import annotations

import datetime as dt
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
import fcntl
import hashlib
import html as html_module
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import secrets
import uuid

ROOT = Path(__file__).resolve().parents[2]
ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}")


def _split_flow(value, delimiter=","):
    parts, start, quote, depth = [], 0, None, 0
    escaped = False
    for index, char in enumerate(value):
        if quote:
            if char == quote and not escaped:
                quote = None
            escaped = char == "\\" and not escaped
            continue
        if char in "\"'":
            quote = char
        elif char in "[{":
            depth += 1
        elif char in "]}":
            depth -= 1
        elif char == delimiter and depth == 0:
            parts.append(value[start:index].strip())
            start = index + 1
    if quote or depth:
        raise ValueError("Unsupported or malformed quoted config value")
    parts.append(value[start:].strip())
    return parts


def _without_comment(value):
    quote, escaped = None, False
    for index, char in enumerate(value):
        if quote:
            if char == quote and not escaped:
                quote = None
            escaped = char == "\\" and not escaped
        elif char in "\"'":
            quote = char
        elif char == "#" and (index == 0 or value[index - 1].isspace()):
            return value[:index].rstrip()
    return value.strip()


def _scalar(value):
    value = _without_comment(value).strip()
    if value.startswith('"'):
        try:
            return json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("Malformed double-quoted config scalar") from exc
    if value.startswith("'"):
        if not value.endswith("'"):
            raise ValueError("Malformed single-quoted config scalar")
        return value[1:-1].replace("''", "'")
    if value in {"true", "false"}:
        return value == "true"
    if value in {"null", "~", ""}:
        return None
    if value.startswith("["):
        if not value.endswith("]"):
            raise ValueError("Malformed config list")
        return [_scalar(part) for part in _split_flow(value[1:-1])] if value[1:-1].strip() else []
    if value.startswith("{"):
        if not value.endswith("}"):
            raise ValueError("Malformed config mapping")
        result = {}
        for part in _split_flow(value[1:-1]) if value[1:-1].strip() else []:
            if ":" not in part:
                raise ValueError("Malformed config mapping field")
            key, raw = part.split(":", 1)
            key = key.strip()
            if not re.fullmatch(r"[a-z_]+", key) or key in result:
                raise ValueError("Duplicate or unsupported config mapping field")
            result[key] = _scalar(raw)
        return result
    if value.startswith(("&", "*", "!", "|", ">")):
        raise ValueError("Config aliases, tags and multiline scalars are unsupported")
    return value


def load_config(root=ROOT):
    """Read the package's scalar/list config subset, rejecting ambiguous mail fields.

    Unrelated nested inventory data is ignored. The mail fields support two-space
    block mappings and inline mappings/lists; no YAML execution or dependency.
    """
    sections = {"user", "morning_mail", "company", "company_module", "location", "background"}
    result, active, roots = {}, None, set()
    for line in (Path(root) / "context/config.yaml").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "\t" in line[:len(line) - len(line.lstrip())]:
            raise ValueError("Config indentation must use spaces")
        top = re.fullmatch(r"([a-z_]+):\s*(.*)", line)
        if top:
            key, raw = top.groups()
            active = None
            if key not in sections and key != "language":
                continue
            if key in roots:
                raise ValueError("Duplicate relevant config section")
            roots.add(key)
            value = _scalar(raw)
            if key in sections:
                if value is not None and not isinstance(value, dict):
                    raise ValueError("Relevant config section must be a mapping")
                result[key] = value or {}
                active = key if value is None else None
            else:
                result[key] = value
            continue
        if active and line.startswith("  ") and not line.startswith("   "):
            field = re.fullmatch(r"  ([a-z_]+):\s*(.*)", line)
            if not field:
                raise ValueError("Unsupported relevant config field")
            key, raw = field.groups()
            if key in result[active]:
                raise ValueError("Duplicate relevant config field")
            result[active][key] = _scalar(raw)
        elif active and line.startswith("   "):
            raise ValueError("Use inline lists for relevant config fields")
    return result


def own_addresses(config):
    user = config.get("user", {})
    aliases = user.get("own_addresses", [])
    if not isinstance(aliases, list) or any(not isinstance(item, str) for item in aliases):
        raise ValueError("user.own_addresses must be a list of addresses")
    email = user.get("email", "")
    return {item.casefold() for item in [email, *aliases] if isinstance(item, str) and ADDRESS.fullmatch(item)}


def validate_recipient(config, requested=None, dry_run=False):
    configured = config.get("morning_mail", {}).get("to", "")
    if not isinstance(configured, str) or not configured.strip() or configured != configured.strip():
        raise ValueError("Morning recipient is not configured")
    if requested is not None and (not isinstance(requested, str) or requested.casefold() != configured.casefold()):
        raise ValueError("Recipient refused: only the configured own address is allowed")
    if dry_run and configured == "[your address]":
        primary = config.get("user", {}).get("email", "")
        if not primary or (isinstance(primary, str) and primary.startswith("[") and primary.endswith("]")):
            return configured
    if not ADDRESS.fullmatch(configured) or configured.casefold() not in own_addresses(config):
        raise ValueError("Recipient refused: configured address must be one of the user's own addresses")
    return configured


class _MailHTML(HTMLParser):
    tags = {"html", "head", "body", "main", "section", "title", "meta", "h1", "h2", "h3", "h4", "h5", "h6",
            "p", "br", "hr", "div", "span", "table", "thead", "tbody", "tr", "td", "th",
            "ul", "ol", "li", "strong", "b", "em", "i"}
    void = {"meta", "br", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.stack, self.visible = [], []
        self.tags_seen = 0

    def handle_starttag(self, tag, attrs):
        if tag not in self.tags:
            raise ValueError("Mail HTML contains unsupported active or unknown markup")
        self.tags_seen += 1
        seen = set()
        for key, value in attrs:
            if key in seen or value is None:
                raise ValueError("Mail HTML contains invalid attributes")
            seen.add(key)
            if ((key == "lang" and tag == "html") or (key == "charset" and tag == "meta")) and re.fullmatch(r"[A-Za-z0-9_-]+", value):
                continue
            raise ValueError("Mail HTML contains unsupported attributes")
        if tag not in self.void:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in self.void:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            raise ValueError("Mail HTML is not balanced")

    def handle_data(self, data):
        if "<" in data or ">" in data:
            raise ValueError("Mail HTML text must escape angle brackets")
        if "head" not in self.stack:
            self.visible.append(data)

    def handle_entityref(self, name):
        if "head" not in self.stack:
            self.visible.append(html_module.unescape("&" + name + ";"))

    def handle_charref(self, name):
        if "head" not in self.stack:
            self.visible.append(html_module.unescape("&#" + name + ";"))

    def handle_decl(self, decl):
        if decl.casefold() != "doctype html":
            raise ValueError("Mail HTML contains unsupported declaration")

    def handle_pi(self, data):
        raise ValueError("Mail HTML contains a processing instruction")


def gate_mail(payload, day):
    dt.date.fromisoformat(day)
    if not isinstance(payload, dict) or payload.get("date", day) != day:
        raise ValueError("Mail payload has the wrong date or structure")
    fields = {}
    for key in ("subject", "text", "html", "window_end"):
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Mail payload needs non-empty " + key)
        fields[key] = value
    if any(char in fields["subject"] for char in "\r\n\x00"):
        raise ValueError("Mail subject must be a single safe header")
    if not fields["subject"].casefold().startswith(("morning brief", "morgenbrief")):
        raise ValueError("Only a morning-brief subject is allowed")
    if "\x00" in fields["text"] or "\x00" in fields["html"]:
        raise ValueError("Mail body contains invalid control data")
    window_end = dt.datetime.fromisoformat(fields["window_end"])
    if window_end.tzinfo is None or window_end.utcoffset() is None:
        raise ValueError("Mail source-window end needs a timezone")
    if window_end.astimezone().date().isoformat() != day:
        raise ValueError("Mail source-window end must be on the current local day")
    unchecked = payload.get("not_checked")
    if not isinstance(unchecked, list) or any(not isinstance(item, str) or not item.strip() for item in unchecked):
        raise ValueError("Mail payload needs a not_checked list")
    parser = _MailHTML()
    parser.feed(fields["html"])
    parser.close()
    if parser.stack or not parser.tags_seen or not "".join(parser.visible).strip():
        raise ValueError("Mail HTML must be balanced and visibly non-empty")
    if unchecked:
        visible = " ".join("".join(parser.visible).split()).casefold()
        plain = " ".join(fields["text"].split()).casefold()
        if any(" ".join(item.split()).casefold() not in visible or
               " ".join(item.split()).casefold() not in plain for item in unchecked):
            raise ValueError("Every not_checked source must appear in both mail bodies")
    fields.update(date=day, not_checked=unchecked)
    return fields


def load_ledger(root=ROOT):
    path = Path(root) / "context/.morning-ledger.jsonl"
    entries = []
    if not path.exists():
        return entries
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
            if not isinstance(entry, dict) or entry.get("status") not in {"pending", "sent"}:
                raise ValueError("Bad entry")
            dt.date.fromisoformat(entry["date"])
            if not isinstance(entry.get("attempt"), str) or not re.fullmatch(r"[a-f0-9]{32}", entry["attempt"]):
                raise ValueError("Bad attempt")
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError("Morning send ledger is damaged; manual review required") from exc
        entries.append(entry)
    return entries


def dispatch_status(root, day):
    entries = [item for item in load_ledger(root) if item["date"] == day]
    if any(item["status"] == "sent" for item in entries):
        return "sent"
    return "pending" if entries else "missing"


def append_ledger(root, entry):
    directory = Path(root) / "context"
    directory.mkdir(exist_ok=True)
    with (directory / ".morning-ledger.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def installed_marker(root, recipient):
    return {"workspace": hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest(),
            "recipient": hashlib.sha256(recipient.casefold().encode()).hexdigest()}


def require_installation(root, recipient):
    try:
        value = json.loads((Path(root) / "context/.morning-installed.json").read_text())
    except (OSError, ValueError) as exc:
        raise ValueError("Morning mail is not installed for this workspace and address") from exc
    if value != installed_marker(root, recipient):
        raise ValueError("Morning installation consent does not match this workspace and address")


def placeholder_mail(day):
    return {"date": day, "subject": "Morning brief - placeholder dry run",
            "text": "Placeholder dry run. Calendar, mailbox and CRM were not checked. Nothing was sent.",
            "html": "<html><body><h1>Placeholder dry run</h1><p>Calendar, mailbox and CRM were not checked. Nothing was sent.</p></body></html>",
            "not_checked": ["calendar", "mailbox", "CRM"],
            "window_end": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


def send_self(root, config, payload, dry_run=False, requested=None):
    root = Path(root)
    recipient = validate_recipient(config, requested, dry_run)
    day = dt.date.today().isoformat()
    fields = gate_mail(payload, day)
    if not dry_run:
        raise ValueError("send-self supports --dry-run only; live mail requires the guarded morning session")
    message = EmailMessage()
    message["To"] = recipient
    message["Subject"] = fields["subject"]
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain="localhost")
    message.set_content(fields["text"])
    message.add_alternative(fields["html"], subtype="html")
    if dry_run:
        temporary = root / "_tmp"
        temporary.mkdir(exist_ok=True)
        (temporary / f"morning-{day}.eml").write_bytes(message.as_bytes())
        (temporary / f"morning-{day}.html").write_text(fields["html"], encoding="utf-8")
        (temporary / f"morning-{day}.txt").write_text(fields["text"], encoding="utf-8")
        return "dry-run"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def begin_dispatch(root, config, payload, tool):
    """Fsync the single daily authorization before starting the isolated send session."""
    recipient = validate_recipient(config)
    if config.get("morning_mail", {}).get("enabled") is not True:
        raise ValueError("Morning mail is disabled")
    require_installation(root, recipient)
    day = dt.date.today().isoformat()
    fields = gate_mail(payload, day)
    with (Path(root) / "context/.morning-send.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if dispatch_status(root, day) != "missing":
            raise ValueError("Today's send is already sent or unresolved pending")
        token = secrets.token_hex(32)
        entry = {"date": day, "attempt": uuid.uuid4().hex, "status": "pending",
                 "token": digest(token), "recipient": digest(recipient),
                 "subject": digest(fields["subject"]), "html": digest(fields["html"]),
                 "text": digest(fields["text"]), "tool": tool,
                 "window_end": fields["window_end"],
                 "timestamp": dt.datetime.now(dt.timezone.utc).isoformat()}
        append_ledger(root, entry)
    return token, entry


def complete_dispatch(root, entry, receipt):
    """Only a claimed matching tool call and a SENT receipt can complete the pending entry."""
    with (Path(root) / "context/.morning-send.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        claimed = [e for e in load_ledger(root) if e.get("attempt") == entry["attempt"] and e.get("claimed") is True]
        if not claimed or dispatch_status(root, entry["date"]) != "pending":
            raise ValueError("No guarded send call was authorized")
        if not isinstance(receipt, str) or not re.fullmatch(r"SENT: [^\r\n]+", receipt):
            raise ValueError("Connector acceptance receipt is missing")
        append_ledger(root, {**entry, "status": "sent", "receipt": digest(receipt),
                             "timestamp": dt.datetime.now(dt.timezone.utc).isoformat()})
