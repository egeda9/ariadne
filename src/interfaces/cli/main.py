"""Command dispatch.

Commands are registered in a table rather than an if-chain, so adding one is an
entry plus a function (Open/Closed, same idea as the node catalog).
"""
from __future__ import annotations

import argparse
import sys
from typing import Callable, Sequence

from ...container import Container
from ...domain.errors import DomainError
from . import commands

Command = Callable[[argparse.Namespace, Container], int]

REGISTRY: dict[str, tuple[Command, Callable[[argparse.ArgumentParser], None], str]] = {
    "backfill": (commands.backfill, commands.backfill_args,
                 "parse transcripts into the provenance graph"),
    "embed": (commands.embed, commands.embed_args,
              "embed pending messages and build the vector index"),
    "ask": (commands.ask, commands.ask_args,
            "recall from this org as plain text (for agents and terminals)"),
    "capture": (commands.capture, commands.capture_args,
                "load a knowledge document (JSON) into the graph"),
    "load-md": (commands.load_md, commands.load_md_args,
                "load Markdown file(s) as Note knowledge"),
    "reload-kb": (commands.reload_kb, commands.org_arg,
                  "re-apply every examples/*.json"),
    "reset": (commands.reset, commands.reset_args,
              "DESTRUCTIVE: wipe and rebuild the whole graph"),
    "extract": (commands.extract, commands.extract_args,
                "have Claude distil knowledge from sessions"),
    "sources": (commands.sources, commands.sources_args,
                "list transcript sources (Claude Code, Codex, Windsurf)"),
    "orgs": (commands.orgs, commands.orgs_args,
             "manage organizations (list/create/rename/delete/adopt)"),
    "serve": (commands.serve, commands.serve_args, "run the API + UI server"),
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.interfaces.cli",
        description="GraphRAG over your AI coding sessions",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, (_run, add_args, help_text) in REGISTRY.items():
        sub = subparsers.add_parser(name, help=help_text, description=help_text)
        add_args(sub)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run, _add_args, _help = REGISTRY[args.command]
    container = Container()
    try:
        return run(args, container) or 0
    except DomainError as exc:
        # An expected failure — a missing org, a bad name. Print what went wrong
        # and what to do about it; a stack trace helps nobody here.
        print(f"error: {exc.message}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\naborted", file=sys.stderr)
        return 130
    finally:
        container.close()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
