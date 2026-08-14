"""Typed settings, read once from the environment.

Config used to be `os.getenv` calls sprinkled through modules and scripts, so
the default for a value could differ depending on which entry point you came
through. One frozen object, built in one place, removes that class of bug.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent


def _split(raw: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in raw.split(",") if x.strip())


@dataclass(frozen=True, slots=True)
class Neo4jSettings:
    uri: str = "bolt://localhost:7687"
    user: str = "neo4j"
    password: str = "graphrag-local"


@dataclass(frozen=True, slots=True)
class OllamaSettings:
    url: str = "http://localhost:11434"
    model: str = "nomic-embed-text"
    retries: int = 3
    timeout: int = 120


@dataclass(frozen=True, slots=True)
class Settings:
    neo4j: Neo4jSettings = field(default_factory=Neo4jSettings)
    ollama: OllamaSettings = field(default_factory=OllamaSettings)
    root: Path = ROOT
    projects_dir_spec: str = "~/.claude/projects"
    codex_dir_spec: str = "~/.codex/sessions"
    windsurf_dir_spec: str | None = None
    max_message_chars: int = 20_000
    exclude_sessions: tuple[str, ...] = ()
    knowledge_dir: Path = ROOT / "examples"
    web_dist: Path = ROOT / "web" / "dist"
    expand_limit: int = 40
    search_k: int = 12
    # Below this, a message is boilerplate rather than content — see
    # `domain/messages.py`. Raise to hide more, set to 0 to show everything.
    min_message_chars: int = 120
    cypher_node_limit: int = 500
    cypher_row_limit: int = 200

    @classmethod
    def from_env(cls, *, load_dotenv_file: bool = True) -> "Settings":
        if load_dotenv_file:
            load_dotenv()
        root = Path(os.getenv("GRAPHRAG_ROOT", str(ROOT))).resolve()
        return cls(
            neo4j=Neo4jSettings(
                uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
                user=os.getenv("NEO4J_USER", "neo4j"),
                password=os.getenv("NEO4J_PASSWORD", "graphrag-local"),
            ),
            ollama=OllamaSettings(
                url=os.getenv("OLLAMA_URL", "http://localhost:11434"),
                model=os.getenv("EMBED_MODEL", "nomic-embed-text"),
            ),
            root=root,
            projects_dir_spec=os.getenv("CLAUDE_PROJECTS_DIR", "~/.claude/projects"),
            codex_dir_spec=os.getenv("CODEX_SESSIONS_DIR", "~/.codex/sessions"),
            windsurf_dir_spec=os.getenv("WINDSURF_DIR") or None,
            max_message_chars=int(os.getenv("MAX_MESSAGE_CHARS", "20000")),
            min_message_chars=int(os.getenv("MIN_MESSAGE_CHARS", "120")),
            exclude_sessions=_split(os.getenv("EXCLUDE_SESSIONS", "")),
            knowledge_dir=root / "examples",
            web_dist=root / "web" / "dist",
        )
