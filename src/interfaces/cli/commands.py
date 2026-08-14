"""The commands themselves. Each one: parse, call a service, print."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from ...application.maintenance import RESET_CONFIRMATION
from ...application.organizations import OrganizationService
from ...container import Container
from ...domain.errors import DomainError, ValidationError

say = print  # the CLI's progress sink; services take it as a callback

ORG_ENV = "GRAPHRAG_ORG"


def no_args(_parser: argparse.ArgumentParser) -> None:
    return None


def org_arg(parser: argparse.ArgumentParser) -> None:
    """Every data command needs a target organization — no implicit default."""
    parser.add_argument(
        "--org",
        help=f"organization id to work in (or set {ORG_ENV})",
    )


def _workspace(args: argparse.Namespace, container: Container):
    """Resolve --org (or the env var) into a scoped workspace, or explain why not."""
    import os

    org_id = getattr(args, "org", None) or os.getenv(ORG_ENV)
    service = OrganizationService(container.organizations)
    if not org_id:
        existing = service.list()
        hint = (
            "  available: " + ", ".join(o.id for o in existing)
            if existing
            else "  none exist yet — create one with: python -m src.interfaces.cli orgs create <name>"
        )
        raise ValidationError(
            f"no organization given. Pass --org <id> or set {ORG_ENV}.\n{hint}"
        )
    service.get(org_id)  # fails loudly if it doesn't exist
    return container.workspace(org_id)


# --------------------------------------------------------------------- backfill
def backfill_args(parser: argparse.ArgumentParser) -> None:
    org_arg(parser)
    parser.add_argument(
        "--source", action="append", dest="sources", metavar="AGENT",
        help="ingest only this agent (repeatable); default is every available one",
    )
    parser.add_argument("--dry-run", action="store_true", help="parse only; no writes")


def backfill(args: argparse.Namespace, container: Container) -> int:
    workspace = _workspace(args, container)
    source = container.build_transcripts(getattr(args, "sources", None))
    say(f"parsing transcripts from {source.describe()}")
    sessions, messages = source.read()
    live = [s for s in sessions.values() if s.message_count > 0]
    # Directories, not projects: which directories are one project is decided by
    # the graph (names group, pins overrule — see domain/projects.py), and the
    # load reports that count itself. Claiming "projects" here would contradict
    # the very next line whenever a grouping is in play.
    directories = {s.project_path or "unknown" for s in live}
    say(f"  parsed {len(live)} sessions, {len(messages)} messages "
        f"from {len(directories)} directories")

    if args.dry_run:
        for session in sorted(live, key=lambda s: s.started_at or ""):
            say(f"  - {session.project_name or '?':30s} {session.message_count:4d} msgs  "
                f"{(session.title or '')[:50]}")
        return 0

    workspace.provenance.setup()
    stats = workspace.provenance.load(sessions, messages)
    for report in getattr(source, "reports", []):
        if report.error:
            say(f"  {report.agent}: FAILED — {report.error}")
        else:
            extra = f", {report.unparsed_lines} unreadable line(s)" if report.unparsed_lines else ""
            say(f"  {report.agent}: {report.sessions} sessions, {report.messages} "
                f"messages from {report.files_read} file(s){extra}")
    say(f"loaded into Neo4j (organization: {workspace.org_id}):")
    for key, value in stats.items():
        say(f"  {key:14s} {value}")
    return 0


# ------------------------------------------------------------------------ embed
def embed_args(parser: argparse.ArgumentParser) -> None:
    org_arg(parser)
    parser.add_argument("--limit", type=int, default=None, help="cap messages embedded")
    parser.add_argument("--batch", type=int, default=50, help="messages per write")
    parser.add_argument("--sessions", type=int, default=None,
                        help="only the N most recent sessions (a full history can take hours)")


def embed(args: argparse.Namespace, container: Container) -> int:
    workspace = _workspace(args, container)
    report = workspace.embedding_backfill.run(
        limit=args.limit, batch=args.batch, progress=say, sessions=args.sessions
    )
    say(f"done — embedded {report.embedded}"
        + (f", skipped {report.skipped}" if report.skipped else "")
        + f", {report.remaining} still pending")

    # The distilled layer too, unless this was an explicitly bounded slice of
    # transcripts. It is a handful of items next to tens of thousands of
    # messages, so it costs seconds — and leaving it out is what made notes and
    # fixes invisible to search.
    if not args.limit:
        say("knowledge items:")
        knowledge = workspace.knowledge_backfill.run(batch=args.batch, progress=say)
        say(f"done — embedded {knowledge.embedded}, {knowledge.remaining} still pending")
    return 0


# -------------------------------------------------------------------------- ask
def ask_args(parser: argparse.ArgumentParser) -> None:
    org_arg(parser)
    parser.add_argument("question", nargs="+", help="what you want to recall")
    parser.add_argument("-k", type=int, default=8, help="how many results (default 8)")


def ask(args: argparse.Namespace, container: Container) -> int:
    """Recall, as plain text — the shape an agent or a terminal wants.

    Exists so anything that can run a command can query the graph, without an
    HTTP client, a port, an org header, or 3,000 tokens of JSON to wade through.
    """
    question = " ".join(args.question)
    hits = _workspace(args, container).search.recall(question, args.k)
    if not hits:
        say(f"nothing found for: {question}")
        return 0
    for hit in hits:
        where = f"  [{hit.session}]" if hit.session else ""
        say(f"\n{hit.score:.3f}  {hit.kind}: {hit.title}{where}")
        say(f"        {hit.snippet}")
    return 0


# ---------------------------------------------------------------------- capture
def capture_args(parser: argparse.ArgumentParser) -> None:
    org_arg(parser)
    parser.add_argument("document", nargs="+", help="knowledge document(s) (.json)")


def capture(args: argparse.Namespace, container: Container) -> int:
    repository = _workspace(args, container).knowledge_repository
    for path in args.document:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
        stats = repository.load(document)
        kept = ", ".join(f"{v} {k}" for k, v in stats.counts.items() if v) or "nothing"
        say(f"  {Path(path).name}: {kept}")
    return 0


# ---------------------------------------------------------------------- load-md
def load_md_args(parser: argparse.ArgumentParser) -> None:
    org_arg(parser)
    parser.add_argument("file", nargs="+", help="Markdown file(s)")


def load_md(args: argparse.Namespace, container: Container) -> int:
    service = _workspace(args, container).knowledge
    loaded = 0
    for name in args.file:
        path = Path(name)
        if not path.exists():
            say(f"  skip (not found): {name}")
            continue
        try:
            result = service.ingest_markdown(path.name, path.read_text(encoding="utf-8",
                                                                      errors="replace"))
        except DomainError as exc:
            say(f"  skip ({exc.message}): {name}")
            continue
        say(f"  loaded {path.name} -> {result.title}")
        loaded += 1
    say(f"done — {loaded} note(s)")
    return 0


# -------------------------------------------------------------------- reload-kb
def reload_kb(args: argparse.Namespace, container: Container) -> int:
    result = _workspace(args, container).knowledge.reload_curated()
    counts = ", ".join(f"{v} {k}" for k, v in result.stats.counts.items() if v)
    if not result.files:
        say(f"no curated documents for this organization — {result.location}/ is empty or absent")
        return 0
    say(f"reloaded {result.files} document(s) from {result.location}: {counts or 'nothing'}")
    return 0


# ------------------------------------------------------------------------ reset
def reset_args(parser: argparse.ArgumentParser) -> None:
    org_arg(parser)
    parser.add_argument("--embed", action="store_true", help="also rebuild embeddings")
    parser.add_argument("--no-backfill", action="store_true", help="skip provenance rebuild")
    parser.add_argument("--force", action="store_true", help="skip the confirmations")


def reset(args: argparse.Namespace, container: Container) -> int:
    workspace = _workspace(args, container)
    nodes, rels = workspace.graph.counts()
    custom = dict(workspace.maintenance.customizations())
    if not args.force and not _confirm(workspace.org_id, nodes, rels, custom):
        say("\naborted — nothing was deleted.")
        return 1
    if args.force:
        say(f"--force: wiping {nodes} nodes / {rels} relationships without prompting")

    report = workspace.maintenance.reset(
        RESET_CONFIRMATION,
        rebuild_provenance=not args.no_backfill,
        embed=args.embed,
        progress=say,
    )
    say("knowledge: " + (", ".join(f"{v} {k}" for k, v in report.knowledge.counts.items() if v)
                         or "nothing"))
    say(f"embeddings: {report.embedding}")
    if not args.embed:
        say("run `python embed_backfill.py` to enable search.")
    return 0


def _confirm(org_id: str, nodes: int, rels: int, custom: dict[str, int]) -> bool:
    say("\n" + "=" * 60)
    say("⚠️  WARNING 1/2 — DESTRUCTIVE OPERATION")
    say(f"   Organization: {org_id}")
    say(f"   This permanently DELETES its graph: {nodes} nodes, {rels} relationships.")
    say("   Other organizations are untouched.")
    say("   This cannot be undone.")
    if sum(custom.values()):
        say("")
        say("   You will also lose these edits you made by hand:")
        if custom.get("renamedNodes"):
            say(f"     · {custom['renamedNodes']} renamed session(s)/project(s)")
        if custom.get("recategorizedItems"):
            say(f"     · {custom['recategorizedItems']} re-categorized item(s)")
        say("     · any entity kinds you changed")
        say("   They revert to whatever the transcripts and examples/*.json say.")
    say("=" * 60)
    if input("   Type 'yes' to continue (anything else aborts): ").strip() != "yes":
        return False
    say("\n" + "!" * 60)
    say("⚠️  WARNING 2/2 — FINAL CONFIRMATION")
    say("!" * 60)
    return input("   Type 'DELETE' to confirm the wipe: ").strip() == "DELETE"


# ---------------------------------------------------------------------- extract
def extract_args(parser: argparse.ArgumentParser) -> None:
    org_arg(parser)
    parser.add_argument("--session", help="a specific session id")
    parser.add_argument("--limit", type=int, help="only the N most recent sessions")
    parser.add_argument("--all", action="store_true", help="every session")


def extract(args: argparse.Namespace, container: Container) -> int:
    if not (args.session or args.limit or args.all):
        say("pick one: --limit N, --session <id>, or --all")
        return 2
    workspace = _workspace(args, container)
    # Through the workspace, so the sessions read are this org's sessions —
    # the extractor writes back into the same org it read from.
    extractor = workspace.knowledge_extractor()
    for title, stats in extractor.run(
        session_id=args.session, limit=None if args.all else args.limit,
        load=workspace.knowledge_repository.load,
    ):
        kept = ", ".join(f"{v} {k}" for k, v in stats.counts.items() if v) or "nothing durable"
        say(f"  {title[:48]:48s} -> {kept}")
    return 0


# ------------------------------------------------------------------------ serve
def serve_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8084)
    parser.add_argument("--reload", action="store_true", help="auto-reload on code changes")


def serve(args: argparse.Namespace, _container: Container) -> int:
    import uvicorn

    uvicorn.run("src.api:app", host=args.host, port=args.port,
                reload=args.reload, log_level="warning")
    return 0


# ----------------------------------------------------------------- orgs
def orgs_args(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("list", help="every organization, with what it holds")

    create = sub.add_parser("create", help="create an organization")
    create.add_argument("name")
    create.add_argument("--id", help="explicit slug (derived from the name otherwise)")

    rename = sub.add_parser("rename", help="change an organization's display name")
    rename.add_argument("org")
    rename.add_argument("name")

    delete = sub.add_parser("delete", help="DESTRUCTIVE: remove an org and its data")
    delete.add_argument("org")
    delete.add_argument("--confirm", help="the organization's exact name")

    adopt = sub.add_parser(
        "adopt", help="assign pre-tenancy data to an organization (one-time migration)"
    )
    adopt.add_argument("org")
    adopt.add_argument("--dry-run", action="store_true", help="count only; write nothing")


def orgs(args: argparse.Namespace, container: Container) -> int:
    service = OrganizationService(container.organizations)

    if args.action == "list":
        found = service.list()
        if not found:
            say("no organizations yet — create one:")
            say("  python -m src.interfaces.cli orgs create 'Acme'")
            return 0
        say(f"{'ID':<24} {'NAME':<28} SESSIONS  MESSAGES  KNOWLEDGE")
        for org in found:
            say(f"{org.id:<24} {org.name[:28]:<28} {org.sessions:>8}  "
                f"{org.messages:>8}  {org.knowledge:>9}")
        return 0

    if args.action == "create":
        org = service.create(args.name, args.id)
        say(f"created '{org.name}' with id: {org.id}")
        say(f"  load data into it:  python backfill.py --org {org.id}")
        return 0

    if args.action == "rename":
        org = service.rename(args.org, args.name)
        say(f"renamed to '{org.name}' (id stays {org.id})")
        return 0

    if args.action == "delete":
        result = service.delete(args.org, args.confirm)
        say(f"deleted '{result.name}' and {result.nodes_deleted} node(s)")
        return 0

    if args.action == "adopt":
        return _adopt(args, container, service)

    return 2


def _adopt(args: argparse.Namespace, container: Container, service) -> int:
    """Stamp data that predates tenancy so an existing graph stays usable.

    Data loaded before organizations existed carries no `orgId`, which means
    every scoped query now ignores it. This assigns all of it to one org in a
    single batched pass.
    """
    org = service.get(args.org)
    with container.connection.session() as session:
        orphans = session.run(
            "MATCH (n) WHERE n.orgId IS NULL AND NOT n:Org RETURN count(n) AS c"
        ).single()["c"]
        say(f"{orphans} node(s) have no organization")
        if not orphans:
            return 0
        if args.dry_run:
            say(f"--dry-run: would assign them to '{org.name}' ({org.id})")
            return 0
        session.run(
            "MATCH (n) WHERE n.orgId IS NULL AND NOT n:Org "
            "CALL (n) { SET n.orgId = $org } IN TRANSACTIONS OF 1000 ROWS",
            org=org.id,
        )
    say(f"assigned {orphans} node(s) to '{org.name}' ({org.id})")
    return 0


# --------------------------------------------------------------- sources
def sources_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--probe", metavar="AGENT",
        help="hunt for an unsupported agent's data and report what is there",
    )
    parser.add_argument(
        "--sniff", metavar="FILE",
        help="check how much of a transcript file the parser understands",
    )


def sources(args: argparse.Namespace, container: Container) -> int:
    if args.sniff:
        return _sniff(args.sniff)
    if args.probe:
        return _probe(args.probe, container)

    say(f"{'AGENT':<14} {'STATUS':<16} LOCATION")
    for source in container.transcript_sources:
        if not getattr(source, "supported", True):
            status = "unsupported"
        elif source.available():
            status = "ready"
        else:
            status = "no data"
        say(f"{source.agent:<14} {status:<16} {source.describe()}")
        reason = getattr(source, "reason", None)
        if reason and status == "unsupported":
            say(f"{'':<14} {'':<16} {reason}")
    say("")
    say("Load from a chosen source:  python backfill.py --org <id> --source codex")
    return 0


def _probe(agent: str, container: Container) -> int:
    """Report what an unreadable agent has on disk, so a parser can be written."""
    import json as _json

    source = next((s for s in container.transcript_sources if s.agent == agent), None)
    if source is None:
        say(f"unknown agent '{agent}'")
        return 2
    if not hasattr(source, "probe"):
        say(f"{agent} is already supported — nothing to probe")
        return 0

    result = source.probe()
    say(f"searched for {agent} data in:")
    for path in result["searched"]:
        say(f"  {path}")
    if not result["found"]:
        say("\nnothing found. If it lives elsewhere, set WINDSURF_DIR and re-run.")
        return 0
    say("\nfound:")
    say(_json.dumps(result["found"], indent=2))
    say("\nShare this output (or one of the files) to have the parser written.")
    return 0


def _sniff(path_str: str) -> int:
    """How much of a transcript file does the Codex parser recognise?"""
    from pathlib import Path as _Path

    from ...infrastructure.transcripts.codex import sniff

    path = _Path(path_str)
    if not path.is_file():
        say(f"not a file: {path}")
        return 2
    with path.open(encoding="utf-8", errors="replace") as handle:
        result = sniff(handle)
    say(f"{path.name}: read {result['lines']} line(s), "
        f"recognised {result['recognised']} as conversation")
    if result["lines"] and not result["recognised"]:
        say("\nThe parser does not understand this format. Share a few lines and "
            "the field accessors in infrastructure/transcripts/codex.py can be "
            "adjusted — that is the only place that needs to change.")
    return 0
