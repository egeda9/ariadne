"""Parse Claude Code JSONL transcripts into provenance-layer records.

No LLM here — pure structural parsing of the fields observed in real
transcripts under ~/.claude/projects/<slug>/*.jsonl:

  - envelope: uuid, parentUuid, timestamp, cwd, gitBranch, version,
    sessionId, isSidechain
  - message.role in {user, assistant}
  - message.content: a string (user) OR a list of blocks
        {type: text|thinking|tool_use|tool_result, ...}

Output is grouped by sessionId so subagent files (which carry their own
sessionId) fall into place without special-casing directories.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

# Tool inputs that name a file/path we can turn into a :file Entity cheaply.
_FILE_INPUT_KEYS = ("file_path", "notebook_path", "path")


@dataclass
class Message:
    uuid: str
    session_id: str
    parent_uuid: str | None
    role: str
    ts: str | None
    text: str
    is_sidechain: bool
    tool_names: list[str]
    files: list[str]
    #: Which coding agent produced this message.
    agent: str = "claude-code"


#: Matches the rename limit (`domain.renaming.MAX_TITLE_CHARS`): a derived title
#: and a hand-typed one are the same field to a reader, so they get the same
#: room. Display surfaces shorten further as they see fit — see the catalog's
#: `title_max`, which keeps canvas labels short without cutting the stored text.
TITLE_CHARS = 120


def _derive_title(text: str) -> str:
    """A human-readable title from the first user message (first real line)."""
    line = next((l.strip() for l in text.splitlines() if l.strip()), "")
    return (line[:TITLE_CHARS] + "…") if len(line) > TITLE_CHARS else line


@dataclass
class Session:
    id: str
    #: Which coding agent produced this transcript. Sessions from different
    #: tools live side by side, so the graph has to say which is which.
    agent: str = "claude-code"
    title: str | None = None
    branch: str | None = None
    cwd: str | None = None
    version: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    message_count: int = 0
    first_user_text: str | None = None
    first_user_ts: str | None = None

    @property
    def project_path(self) -> str | None:
        return self.cwd

    @property
    def project_name(self) -> str | None:
        return os.path.basename(self.cwd.rstrip("/")) if self.cwd else None


def _extract(content, max_chars: int) -> tuple[str, list[str], list[str]]:
    """Return (text, tool_names, files) from a message.content value."""
    texts: list[str] = []
    tool_names: list[str] = []
    files: list[str] = []

    if isinstance(content, str):
        texts.append(content)
    elif isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = block.get("type")
            if btype == "text":
                texts.append(block.get("text", "") or "")
            elif btype == "tool_use":
                tool_names.append(block.get("name", "tool"))
                inp = block.get("input") or {}
                if isinstance(inp, dict):
                    for k in _FILE_INPUT_KEYS:
                        fp = inp.get(k)
                        if fp:
                            files.append(fp)
                            break
            elif btype == "tool_result":
                c = block.get("content")
                if isinstance(c, str):
                    texts.append(c)
                elif isinstance(c, list):
                    for sub in c:
                        if isinstance(sub, dict) and sub.get("type") == "text":
                            texts.append(sub.get("text", "") or "")

    text = "\n".join(t for t in texts if t).strip()
    if len(text) > max_chars:
        text = text[:max_chars] + "\n…[truncated]"
    # dedupe files while preserving order
    seen = set()
    files = [f for f in files if not (f in seen or seen.add(f))]
    return text, tool_names, files


def parse_file(path: Path, max_chars: int = 20000) -> tuple[dict[str, Session], list[Message]]:
    """Parse one JSONL file. Returns ({session_id: Session}, [Message])."""
    sessions: dict[str, Session] = {}
    messages: list[Message] = []

    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue

            sid = obj.get("sessionId") or obj.get("session_id")
            if not sid:
                continue
            sess = sessions.setdefault(sid, Session(id=sid))

            # Session-level metadata can appear on any line type.
            if obj.get("cwd") and not sess.cwd:
                sess.cwd = obj["cwd"]
            if obj.get("gitBranch") and not sess.branch:
                sess.branch = obj["gitBranch"]
            if obj.get("version") and not sess.version:
                sess.version = obj["version"]
            if obj.get("aiTitle"):
                sess.title = obj["aiTitle"]

            msg = obj.get("message")
            if not isinstance(msg, dict):
                continue
            role = msg.get("role")
            if role not in ("user", "assistant"):
                continue

            text, tools, files = _extract(msg.get("content"), max_chars)
            ts = obj.get("timestamp")
            uuid = obj.get("uuid")
            if not uuid:
                continue

            messages.append(
                Message(
                    uuid=uuid,
                    session_id=sid,
                    parent_uuid=obj.get("parentUuid"),
                    role=role,
                    ts=ts,
                    text=text,
                    is_sidechain=bool(obj.get("isSidechain")),
                    tool_names=tools,
                    files=files,
                )
            )
            sess.message_count += 1
            if role == "user" and text and (
                sess.first_user_ts is None or (ts and ts < sess.first_user_ts)
            ):
                sess.first_user_text = text
                sess.first_user_ts = ts
            if ts:
                if sess.started_at is None or ts < sess.started_at:
                    sess.started_at = ts
                if sess.ended_at is None or ts > sess.ended_at:
                    sess.ended_at = ts

    # give untitled sessions a human name from their first user message
    for sess in sessions.values():
        if not sess.title and sess.first_user_text:
            sess.title = _derive_title(sess.first_user_text)

    return sessions, messages


def resolve_projects_dirs(spec: str | None = None) -> list[Path]:
    """Turn the CLAUDE_PROJECTS_DIR setting into a list of existing project roots.

    Accepts one OR many locations, separated by comma or the OS path separator.
    Each location may be:
      - a Claude projects store (…/.claude/projects), used directly; and/or
      - any folder tree, under which we auto-discover nested '.claude/projects'
        dirs — so per-subfolder .claude folders are picked up automatically if a
        repo ever stores its transcripts locally instead of the global store.

    Note: Claude Code normally keeps ALL transcripts in the single global store
    ~/.claude/projects (one encoded-cwd slug per subfolder), so that one root
    already covers every subfolder. The auto-scan just makes local stores work
    too, with no config change.
    """
    if spec is None:
        spec = os.getenv("CLAUDE_PROJECTS_DIR", "~/.claude/projects")
    raw = [p.strip() for chunk in spec.split(os.pathsep) for p in chunk.split(",") if p.strip()]

    dirs: list[Path] = []
    seen: set[Path] = set()

    def add(p: Path) -> None:
        p = p.resolve()
        if p.is_dir() and p not in seen:
            seen.add(p)
            dirs.append(p)

    for entry in raw:
        base = Path(os.path.expanduser(entry))
        add(base)
        # Only bother auto-scanning a tree that isn't itself a projects store,
        # to avoid needlessly walking the (large, flat) global store.
        if base.name != "projects":
            for nested in base.glob("**/.claude/projects"):
                add(nested)
    return dirs


def discover(projects_dirs) -> list[Path]:
    """All .jsonl transcripts under the given root(s), including subagent files.

    Accepts a single dir (str/Path) or an iterable of dirs; de-dupes files that
    resolve to the same path (e.g. overlapping roots)."""
    if isinstance(projects_dirs, (str, Path)):
        projects_dirs = [projects_dirs]
    files: list[Path] = []
    seen: set[Path] = set()
    for d in projects_dirs:
        for f in Path(d).rglob("*.jsonl"):
            r = f.resolve()
            if r not in seen:
                seen.add(r)
                files.append(r)
    return sorted(files)


def parse_all(projects_dirs, max_chars: int = 20000, exclude=None):
    """Merge sessions/messages across every transcript file.

    `projects_dirs` is a single dir or an iterable of dirs (see resolve_projects_dirs).
    `exclude` is a set of session ids to skip entirely (e.g. the meta-session
    in which this tool is being built)."""
    exclude = set(exclude or [])
    all_sessions: dict[str, Session] = {}
    all_messages: list[Message] = []
    for f in discover(projects_dirs):
        sessions, messages = parse_file(f, max_chars)
        for sid, s in sessions.items():
            if sid in exclude:
                continue
            existing = all_sessions.get(sid)
            if existing is None:
                all_sessions[sid] = s
            else:
                # Merge partial metadata across files sharing a sessionId.
                existing.cwd = existing.cwd or s.cwd
                existing.branch = existing.branch or s.branch
                existing.version = existing.version or s.version
                existing.title = existing.title or s.title
                existing.message_count += s.message_count
                for attr, better in (("started_at", min), ("ended_at", max)):
                    a, b = getattr(existing, attr), getattr(s, attr)
                    if b and (a is None or better(a, b) == b):
                        setattr(existing, attr, b)
        all_messages.extend(m for m in messages if m.session_id not in exclude)
    return all_sessions, all_messages
