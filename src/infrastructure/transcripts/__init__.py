"""Reading coding-agent transcripts off disk.

One source per agent, composed into a single ingest. Adding an agent is a new
module implementing `AgentTranscriptSource` plus one line in `build_sources` —
the maintenance service, the CLI and the UI all read the registry.
"""
from __future__ import annotations

from .claude_code import ClaudeCodeSource
from .codex import CodexSource
from .parser import Message, Session, discover, parse_all, parse_file, resolve_projects_dirs
from .sources import AgentTranscriptSource, CompositeTranscriptSource, SourceReport
from .windsurf import WindsurfSource

#: Every agent the app knows about, in the order the UI should list them.
SOURCE_TYPES = (ClaudeCodeSource, CodexSource, WindsurfSource)


def build_sources(settings) -> list[AgentTranscriptSource]:
    return [source(settings) for source in SOURCE_TYPES]


def build_composite(settings, agents: list[str] | None = None) -> CompositeTranscriptSource:
    """All sources, or only the agents named.

    Selecting explicitly is what the UI does when it asks "load from which
    source?" — an empty selection means every available one.
    """
    sources = build_sources(settings)
    if agents:
        wanted = set(agents)
        sources = [s for s in sources if s.agent in wanted]
    return CompositeTranscriptSource(sources)


__all__ = [
    "SOURCE_TYPES",
    "AgentTranscriptSource",
    "ClaudeCodeSource",
    "CodexSource",
    "CompositeTranscriptSource",
    "Message",
    "Session",
    "SourceReport",
    "WindsurfSource",
    "build_composite",
    "build_sources",
    "discover",
    "parse_all",
    "parse_file",
    "resolve_projects_dirs",
]
