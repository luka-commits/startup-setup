#!/usr/bin/env -S python3 -I
"""Default-deny mail sends, replies and forwards; authorize one gated self brief.

Registered for all tools so case/schema variations cannot bypass the guard.
The case-insensitive filter requires send|reply|forward plus mail|message in
either order (a superset of mcp__.*(send|reply|forward).*mail|mail.*(send|reply|forward)).
"""
import datetime as dt
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("guard_mail", ROOT / "reference/scripts/_morning_mail.py")
mail = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mail)


# Claude Code's own agent-messaging tool; it carries no mail. Connector tools are mcp__-prefixed.
BUILT_IN = {"SendMessage"}


def protected(name):
    if name in BUILT_IN:
        return False
    return bool(re.search(r"send|reply|forward", name, re.I) and
                re.search(r"mail|message", name, re.I))


def addresses(value):
    if isinstance(value, str):
        return [value] if mail.ADDRESS.fullmatch(value) else [None]
    if isinstance(value, list):
        return [address for item in value for address in addresses(item)]
    if isinstance(value, dict):
        if set(value) == {"emailAddress"}:
            return addresses(value["emailAddress"])
        if set(value) == {"address"}:
            return addresses(value["address"])
    return [None]


def validate_arguments(arguments, recipient, entry):
    if not isinstance(arguments, dict):
        raise ValueError("Unsupported mail arguments")
    if set(arguments) == {"message"}:
        arguments = arguments["message"]
    if not isinstance(arguments, dict):
        raise ValueError("Unsupported mail message")
    seen, subject, bodies = set(), None, []
    for key, value in arguments.items():
        field = key.replace("_", "").casefold()
        if field in {"to", "torecipients", "cc", "ccrecipients", "bcc", "bccrecipients"}:
            group = field.removesuffix("recipients")
            if group in seen:
                raise ValueError("Duplicate recipient field")
            seen.add(group)
            resolved = addresses(value)
            if (group == "to" and not resolved) or any(item != recipient for item in resolved):
                raise ValueError("Every recipient must equal morning_mail.to exactly")
        elif field == "subject":
            if subject is not None:
                raise ValueError("Duplicate subject")
            subject = value
        elif field in {"body", "html", "text", "content"}:
            kind = field
            if isinstance(value, dict) and set(value) == {"content", "contentType"}:
                kind = str(value["contentType"]).casefold()
                value = value["content"]
            if not isinstance(value, str):
                raise ValueError("Unsupported mail body")
            choices = ("html",) if kind == "html" else (("text",) if kind == "text" else ("html", "text"))
            if not any(mail.digest(value) == entry.get(choice) for choice in choices):
                raise ValueError("Mail body differs from the gated brief")
            bodies.append(value)
        else:
            raise ValueError("Unsupported mail field; review connector schema before enabling")
    if "to" not in seen or not isinstance(subject, str) or mail.digest(subject) != entry.get("subject") or not bodies:
        raise ValueError("Recipient, gated subject and body are required")


def authorize(event, root=ROOT, environ=None):
    environ = os.environ if environ is None else environ
    name = event.get("tool_name", "")
    if not isinstance(name, str):
        raise ValueError("Invalid tool name")
    if not protected(name):
        return False
    token = environ.get("MORNING_SEND_TOKEN", "")
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise ValueError("Mail sending is denied; no morning one-time authorization")
    if re.search(r"reply|forward", name, re.I):
        raise ValueError("Replies and forwards are never authorized; customer mail stays a draft")
    config = mail.load_config(root)
    recipient = mail.validate_recipient(config)
    if config.get("morning_mail", {}).get("enabled") is not True:
        raise ValueError("Morning mail is disabled")
    mail.require_installation(root, recipient)
    day = dt.date.today().isoformat()
    with (Path(root) / "context/.morning-send.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        entries = [e for e in mail.load_ledger(root) if e["date"] == day]
        if mail.dispatch_status(root, day) != "pending" or len(entries) != 1:
            raise ValueError("No unused pending morning authorization today")
        entry = entries[0]
        if not secrets.compare_digest(mail.digest(token), entry.get("token", "")):
            raise ValueError("Morning authorization token does not match")
        if name != entry.get("tool") or mail.digest(recipient) != entry.get("recipient"):
            raise ValueError("Tool or own recipient differs from the gated authorization")
        validate_arguments(event.get("tool_input"), recipient, entry)
        mail.append_ledger(root, {**entry, "claimed": True})
    return True


def main():
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            raise ValueError("Invalid hook input")
        authorized = authorize(event)
        if authorized:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                "permissionDecision": "allow", "permissionDecisionReason": "One gated self brief; token consumed"}}))
        return 0
    except ValueError as exc:
        print("Mail send denied: " + str(exc) + ". Customer mail remains a draft.", file=sys.stderr)
        return 2
    except (OSError, TypeError, KeyError):
        print("Mail send denied: guard configuration or state could not be verified. Customer mail remains a draft.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
