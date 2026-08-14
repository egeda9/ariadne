"""Claude Code transcripts (`~/.claude/projects/**/*.jsonl`)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from ..config import Settings
from .parser import discover, parse_all, resolve_projects_dirs

AGENT = "claude-code"
LABEL = "Claude Code"


class ClaudeCodeSource:
    agent = AGENT
    label = LABEL
    supported = True

    def __init__(self, settings: Settings):
        self._settings = settings
        self.files_read = 0
        self.unparsed_lines = 0

    @property
    def roots(self):
        return resolve_projects_dirs(self._settings.projects_dir_spec)

    def available(self) -> bool:
        return any(discover(root) for root in self.roots)

    def describe(self) -> str:
        roots = self.roots
        if not roots:
            return "no transcript directory found"
        excluded = len(self._settings.exclude_sessions)
        summary = ", ".join(str(r) for r in roots)
        return summary + (f"; excluding {excluded} session(s)" if excluded else "")

    def read(self) -> tuple[Mapping[str, Any], Sequence[Any]]:
        roots = self.roots
        self.files_read = sum(len(discover(root)) for root in roots)
        sessions, messages = parse_all(
            roots,
            self._settings.max_message_chars,
            exclude=self._settings.exclude_sessions,
        )
        for session in sessions.values():
            session.agent = AGENT
        for message in messages:
            message.agent = AGENT
        return sessions, messages
