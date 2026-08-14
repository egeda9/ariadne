"""Codex CLI transcripts.

Codex writes JSONL rollout files, one per session, under a sessions directory
(by default `~/.codex/sessions`, commonly nested by date). Each line is an
event; the ones we care about carry a role and some content.

**This parser has not been validated against a real Codex installation** — there
was none on the machine where it was written. It is therefore deliberately
tolerant about *shape* and deliberately loud about *failure*: every line it
cannot interpret is counted, and `python -m src.interfaces.cli sources` reports
the tally. A source that reads 400 lines and produces nothing is a bug report,
not a silent empty result.

If your rollout files use fields this misses, the accessors below are the only
place to change — see `_role`, `_text`, `_timestamp`.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .parser import Message, Session

AGENT = "codex"
LABEL = "Codex CLI"
DEFAULT_DIR = "~/.codex/sessions"

#: Line kinds that carry conversation content. Anything else is metadata.
_CONTENT_TYPES = {"message", "response_item", "turn", "event_msg"}
_ROLES = {"user", "assistant", "system", "tool"}


def _first(mapping: Mapping[str, Any], *names: str) -> Any:
    for name in names:
        if name in mapping and mapping[name] not in (None, ""):
            return mapping[name]
    return None


def _role(record: Mapping[str, Any]) -> str | None:
    """Roles appear at the top level or nested under a payload."""
    for holder in (record, record.get("payload"), record.get("message")):
        if isinstance(holder, Mapping):
            value = _first(holder, "role", "author", "speaker")
            if isinstance(value, str) and value.lower() in _ROLES:
                return value.lower()
    return None


def _text(value: Any, depth: int = 0) -> str:
    """Flatten a content value that may be a string, a list of blocks, or nested.

    Written structurally rather than against a fixed schema: the shapes differ
    between Codex versions, but "text lives under a `text`/`content` key, maybe
    inside a list" has held across all of them.
    """
    if depth > 6:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        if isinstance(value.get("text"), str):
            return value["text"]
        for key in ("content", "input_text", "output_text", "value", "parts"):
            if key in value:
                return _text(value[key], depth + 1)
        return ""
    if isinstance(value, (list, tuple)):
        parts = [_text(item, depth + 1) for item in value]
        return "\n".join(p for p in parts if p)
    return ""


def _timestamp(record: Mapping[str, Any]) -> str | None:
    value = _first(record, "timestamp", "ts", "created_at", "time")
    return str(value) if value is not None else None


@dataclass
class _Parsed:
    sessions: dict[str, Session]
    messages: list[Message]
    unparsed: int
    files: int


def discover(root: Path) -> list[Path]:
    return sorted(p.resolve() for p in Path(root).rglob("*.jsonl"))


def parse_file(path: Path, max_chars: int) -> tuple[Session | None, list[Message], int]:
    """One rollout file. Returns (session, messages, lines we could not read)."""
    session_id = path.stem
    session = Session(id=session_id, agent=AGENT)
    messages: list[Message] = []
    unparsed = 0
    previous: str | None = None

    with path.open(encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                unparsed += 1
                continue
            if not isinstance(record, Mapping):
                unparsed += 1
                continue

            # Session metadata can arrive on any line.
            cwd = _first(record, "cwd", "workdir", "working_directory")
            if cwd and not session.cwd:
                session.cwd = str(cwd)
            version = _first(record, "version", "cli_version")
            if version and not session.version:
                session.version = str(version)
            identifier = _first(record, "session_id", "id", "conversation_id")
            if identifier and record.get("type") in (None, "session_meta", "meta"):
                session.id = str(identifier)

            kind = record.get("type")
            role = _role(record)
            if role is None:
                # Not a conversation line. Only count it as unreadable if it
                # claimed to be one.
                if kind in _CONTENT_TYPES:
                    unparsed += 1
                continue

            body = _first(record, "content", "text", "message", "payload")
            text = _text(body).strip()
            if len(text) > max_chars:
                text = text[:max_chars] + "\n…[truncated]"

            timestamp = _timestamp(record)
            uuid = f"{AGENT}:{session_id}:{number}"
            messages.append(
                Message(
                    uuid=uuid,
                    session_id=session.id,
                    parent_uuid=previous,
                    role="assistant" if role == "assistant" else "user",
                    ts=timestamp,
                    text=text,
                    is_sidechain=False,
                    tool_names=[],
                    files=[],
                    agent=AGENT,
                )
            )
            previous = uuid
            session.message_count += 1
            if timestamp:
                if session.started_at is None or timestamp < session.started_at:
                    session.started_at = timestamp
                if session.ended_at is None or timestamp > session.ended_at:
                    session.ended_at = timestamp
            if role == "user" and text and session.first_user_text is None:
                session.first_user_text = text

    if session.first_user_text and not session.title:
        line = next((l.strip() for l in session.first_user_text.splitlines() if l.strip()), "")
        session.title = (line[:70] + "…") if len(line) > 70 else line

    # Messages are keyed to the final session id, which a meta line may have set
    # after the first message was read.
    for message in messages:
        message.session_id = session.id

    return (session if messages else None), messages, unparsed


class CodexSource:
    agent = AGENT
    label = LABEL
    supported = True

    def __init__(self, settings, directory: str | None = None):
        self._settings = settings
        self._spec = directory or getattr(settings, "codex_dir_spec", None) or DEFAULT_DIR
        self.files_read = 0
        self.unparsed_lines = 0

    @property
    def root(self) -> Path:
        return Path(os.path.expanduser(self._spec))

    def available(self) -> bool:
        return self.root.is_dir() and bool(discover(self.root))

    def describe(self) -> str:
        if not self.root.is_dir():
            return f"{self.root} (not found)"
        return f"{self.root} ({len(discover(self.root))} rollout files)"

    def read(self) -> tuple[Mapping[str, Any], Sequence[Any]]:
        sessions: dict[str, Session] = {}
        messages: list[Message] = []
        self.unparsed_lines = 0
        files = discover(self.root)
        self.files_read = len(files)

        excluded = set(self._settings.exclude_sessions)
        for path in files:
            session, produced, unparsed = parse_file(path, self._settings.max_message_chars)
            self.unparsed_lines += unparsed
            if session is None or session.id in excluded:
                continue
            sessions[session.id] = session
            messages.extend(produced)

        return sessions, messages


def sniff(lines: Iterable[str], limit: int = 50) -> dict[str, int]:
    """Diagnostic: how many of these lines would this parser understand?

    Point it at a real rollout file to check the parser before trusting an
    ingest — `python -m src.interfaces.cli sources --sniff <file>`.
    """
    seen = usable = 0
    for line in lines:
        if seen >= limit:
            break
        line = line.strip()
        if not line:
            continue
        seen += 1
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, Mapping) and _role(record):
            usable += 1
    return {"lines": seen, "recognised": usable}
