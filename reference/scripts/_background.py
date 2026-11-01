"""Single-host, pull-only background mechanics. Call sync only in a real authorized run."""
import datetime as dt
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("background_mail_config", Path(__file__).with_name("_morning_mail.py"))
mail = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mail)
load_config = mail.load_config
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,62}")


def local_host():
    result = subprocess.run(["scutil", "--get", "LocalHostName"], capture_output=True, text=True, timeout=5)
    value = result.stdout.strip()
    if result.returncode or not HOST.fullmatch(value):
        raise ValueError("macOS LocalHostName is unavailable")
    return value


def host_status(root=ROOT, config=None):
    config = load_config(root) if config is None else config
    configured = config.get("background", {}).get("host", "")
    if configured == "":
        return "unconfigured"
    if not isinstance(configured, str) or not HOST.fullmatch(configured):
        raise ValueError("background.host must be a macOS LocalHostName")
    return "runner" if configured.casefold() == local_host().casefold() else "other"


def atomic_write(path, data):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("wb", dir=path.parent, prefix="." + path.name, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def record_host(root, host):
    if not isinstance(host, str) or not HOST.fullmatch(host):
        raise ValueError("Invalid runner host")
    root = Path(root)
    config = load_config(root)
    previous = config.get("background", {}).get("host", "")
    if previous and previous.casefold() != host.casefold():
        raise ValueError("Runner host is already another machine")
    if previous == host:
        return False
    path = root / "context/config.yaml"
    text = path.read_text()
    lines = text.splitlines(keepends=True)
    indices = [i for i, line in enumerate(lines) if re.match(r"^background:", line)]
    if not indices:
        text = text.rstrip() + "\n\nbackground:\n  host: " + json.dumps(host) + "\n"
    else:
        assert len(indices) == 1
        start = indices[0]
        inline = lines[start].split(":", 1)[1].strip()
        if inline and not inline.startswith("#"):
            if set(config["background"]) != {"host"}:
                raise ValueError("Cannot rewrite an unfamiliar inline background mapping")
            lines[start] = "background:\n  host: " + json.dumps(host) + "\n"
        else:
            end = start + 1
            while end < len(lines) and (not lines[end].strip() or lines[end].startswith((" ", "#"))):
                end += 1
            found = [i for i in range(start + 1, end) if re.match(r"^  host:", lines[i])]
            if len(found) > 1:
                raise ValueError("Ambiguous runner host field")
            if found:
                lines[found[0]] = "  host: " + json.dumps(host) + "\n"
            else:
                lines.insert(start + 1, "  host: " + json.dumps(host) + "\n")
        text = "".join(lines)
    atomic_write(path, text.encode())
    return True


def sync_before_run(root, log):
    """A failed sync never mutates user work; caller continues with named stale-state risk."""
    root = Path(root).resolve()
    def warning(reason):
        log.write("Warning: " + reason + "; pull skipped, using local knowledge.\n")
        log.flush()
        return False
    try:
        top = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=10)
        if top.returncode or Path(top.stdout.strip()).resolve() != root:
            return warning("workspace is not its own Git checkout")
        dirty = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True, timeout=10)
        if dirty.returncode or dirty.stdout.strip():
            return warning("workspace is dirty or its status is unavailable")
        result = subprocess.run(["git", "-C", str(root), "pull", "--ff-only"], capture_output=True, text=True, timeout=60)
        if result.returncode:
            return warning("fast-forward sync failed")
        log.write("Knowledge pull completed with --ff-only.\n")
        log.flush()
        return True
    except (OSError, subprocess.SubprocessError):
        return warning("fast-forward sync is unavailable")


def save_inbox_state(root, payload, status, count):
    """The model has read-only local tools; only this validator persists source progress."""
    if not isinstance(payload, dict) or set(payload) != {"cursor", "sources"}:
        raise ValueError("Inbox state must contain only cursor and opaque sources")
    if status not in {"noop", "updated", "blocked"} or type(count) is not int or count < 0:
        raise ValueError("Invalid inbox result")
    cursor, sources = payload["cursor"], payload["sources"]
    if cursor is not None:
        if not isinstance(cursor, str):
            raise ValueError("Invalid inbox cursor")
        instant = dt.datetime.fromisoformat(cursor)
        if not instant.tzinfo or instant > dt.datetime.now(dt.timezone.utc):
            raise ValueError("Inbox cursor needs a non-future timezone timestamp")
    if not isinstance(sources, dict):
        raise ValueError("Inbox sources must be opaque hashes")
    for key, record in sources.items():
        if (not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key)
                or not isinstance(record, dict) or set(record) != {"outcome"}
                or record["outcome"] not in {"completed", "excluded", "pending"}):
            raise ValueError("Inbox source state contains unsupported identity or content")
    path = Path(root) / "context/company/inbox-state.json"
    previous = json.loads(path.read_text()) if path.exists() else {"cursor": None, "sources": {}}
    if not isinstance(previous, dict) or set(previous) != {"cursor", "sources"}:
        raise ValueError("Existing inbox state needs manual review")
    if not isinstance(previous["sources"], dict):
        raise ValueError("Existing inbox source state needs manual review")
    for key, record in previous["sources"].items():
        if (not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key)
                or not isinstance(record, dict) or set(record) != {"outcome"}
                or record["outcome"] not in {"completed", "excluded", "pending"}):
            raise ValueError("Existing inbox state contains unsupported identity or content")
    if previous["cursor"] is not None:
        if not isinstance(previous["cursor"], str):
            raise ValueError("Existing inbox cursor needs manual review")
        prior = dt.datetime.fromisoformat(previous["cursor"])
        if not prior.tzinfo:
            raise ValueError("Existing inbox cursor needs a timezone")
        if cursor is not None and dt.datetime.fromisoformat(cursor) < prior:
            raise ValueError("Inbox cursor cannot move backward")
    # Never forget an old key or move the cursor on a partial scan.
    merged = {**previous["sources"], **sources}
    if status == "blocked" or count:
        cursor = previous["cursor"]
    if any(record.get("outcome") == "pending" for record in merged.values()) and status != "blocked":
        raise ValueError("Unfinished inbox sources require blocked status")
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, (json.dumps({"cursor": cursor, "sources": merged}, sort_keys=True) + "\n").encode())
