"""MCP server — the recall use case, exposed as tools a coding agent can call.

The third delivery mechanism, alongside `http` and `cli`, and as thin as they
are: each tool translates arguments into a service call and the result into
text. Nothing below `interfaces/` knows this exists.

Why text rather than JSON: every caller here pays per token. `/api/search`
returns a graph fragment because a canvas draws one — about 1,800 tokens at
k=8, most of it structure. These tools return the same ranking as prose, which
is both cheaper and what a model reads best.
"""
from __future__ import annotations

import os

from mcp.server import MCPServer

from ...application.organizations import OrganizationService
from ...container import Container
from ...domain.errors import DomainError

ORG_ENV = "GRAPHRAG_ORG"

INSTRUCTIONS = """\
Searches this project's own history — past sessions, and the fixes, decisions
and how-tos distilled from them — by meaning rather than by keyword.

Use `recall` before designing something in an area that may have prior history,
or when an error looks familiar. Describe the problem in a sentence: unlike
keyword search, more words make the results better, not narrower.
"""


def build(container: Container | None = None) -> MCPServer:
    """Wire the tools. Takes a container so tests can inject fakes."""
    container = container or Container()
    server = MCPServer(
        name="graphrag",
        version="1.0.0",
        instructions=INSTRUCTIONS,
    )

    def workspace(org: str | None):
        """Resolve an organization, or explain what to pass instead.

        No implicit default: an ambiguous tenant is how one project's history
        ends up answering another project's question.
        """
        org_id = org or os.getenv(ORG_ENV)
        service = OrganizationService(container.organizations)
        if not org_id:
            available = ", ".join(o.id for o in service.list()) or "none yet"
            raise DomainError(
                f"no organization given. Pass org=..., or set {ORG_ENV}. "
                f"Available: {available}"
            )
        service.get(org_id)  # raises NotFoundError if it does not exist
        return container.workspace(org_id)

    @server.tool(
        name="recall",
        description=(
            "Search this project's history by meaning. Returns past fixes, "
            "decisions, how-tos and conversation excerpts, best match first. "
            "Describe the problem in a full sentence — more words give better "
            "results, not fewer. Use before designing something in an area with "
            "prior history, or when an error looks familiar."
        ),
    )
    def recall(question: str, k: int = 8, org: str | None = None) -> str:
        """Recall relevant past work.

        Args:
            question: What you want to know, in plain words. A sentence beats a
                keyword — "the load kept dying halfway" works better than "load".
            k: How many results to return. Default 8.
            org: Organization to search. Defaults to $GRAPHRAG_ORG.
        """
        try:
            hits = workspace(org).search.recall(question, k)
        except DomainError as exc:
            return f"cannot search: {exc.message}"
        if not hits:
            return (
                f"Nothing found for: {question}\n"
                "This is a real answer — the history may simply not contain it. "
                "Do not treat it as proof that nothing was ever done."
            )
        lines = []
        for hit in hits:
            where = f"  [session: {hit.session}]" if hit.session else ""
            lines.append(f"{hit.score:.3f}  {hit.kind}: {hit.title}{where}")
            lines.append(f"        {hit.snippet}")
        return "\n".join(lines)

    @server.tool(
        name="organizations",
        description=(
            "List the organizations (separate bodies of work) this graph holds, "
            "with how much each contains. Call this if you do not know which "
            "org to pass to `recall`."
        ),
    )
    def organizations() -> str:
        """Every organization, with what it holds."""
        orgs = OrganizationService(container.organizations).list()
        if not orgs:
            return "No organizations exist yet."
        default = os.getenv(ORG_ENV)
        lines = []
        for org in orgs:
            marker = "  (default)" if org.id == default else ""
            lines.append(
                f"{org.id}: {org.name} — {org.sessions} sessions, "
                f"{org.messages} messages, {org.knowledge} knowledge items{marker}"
            )
        return "\n".join(lines)

    @server.tool(
        name="coverage",
        description=(
            "How much of an organization is searchable. Call this when `recall` "
            "returns nothing, to tell whether the history is missing or merely "
            "not yet indexed — they look identical otherwise."
        ),
    )
    def coverage(org: str | None = None) -> str:
        """Search coverage for one organization."""
        try:
            status = workspace(org).maintenance.embedding_status()
        except DomainError as exc:
            return f"cannot report coverage: {exc.message}"
        total = status.embedded + status.pending
        percent = round(status.embedded / total * 100) if total else 0
        lines = [
            f"messages: {status.embedded} of {total} embedded ({percent}%)",
            f"knowledge items: {status.knowledge_embedded} embedded",
        ]
        if status.running:
            lines.append("a backfill is running now, so coverage is still growing")
        elif status.pending:
            lines.append(
                f"{status.pending} messages are not yet searchable — they exist in the "
                "graph but no query can surface them until they are embedded"
            )
        return "\n".join(lines)

    def _record(kind: str, org: str | None, **fields) -> str:
        try:
            result = workspace(org).knowledge.record(kind, fields)
        except DomainError as exc:
            return f"not recorded: {exc.message}"
        outcome = (
            "It is searchable now — a later session asking about this will find it."
            if result.embedded else
            "It is stored but NOT yet searchable: embedding it failed, so `recall` "
            "will not surface it until the next embedding run."
        )
        return f"Recorded {result.kind} {result.id}: {result.title}\n{outcome}"

    @server.tool(
        name="record_fix",
        description=(
            "Remember a bug and how it was fixed, so a later session finds it "
            "instead of re-deriving it. Call this after fixing something whose "
            "cause was not obvious — not for routine or self-evident changes."
        ),
    )
    def record_fix(
        problem: str,
        root_cause: str,
        fix: str,
        files: list[str] | None = None,
        org: str | None = None,
    ) -> str:
        """Record a fix.

        Args:
            problem: The symptom as it presented — how someone would describe it
                later, not the diagnosis. This is what future search matches on.
            root_cause: Why it happened.
            fix: What was actually changed.
            files: Paths involved, if any.
            org: Organization to write to. Defaults to $GRAPHRAG_ORG.
        """
        return _record("fix", org, title=problem, root_cause=root_cause,
                       detail=fix, files=files or [])

    @server.tool(
        name="record_decision",
        description=(
            "Remember a decision and why it was made, including what was "
            "rejected. Call this when a choice would be non-obvious to someone "
            "arriving later, or when you rejected an approach for a reason."
        ),
    )
    def record_decision(
        statement: str,
        rationale: str,
        alternatives: list[str] | None = None,
        org: str | None = None,
    ) -> str:
        """Record a decision.

        Args:
            statement: What was decided.
            rationale: Why — the part that stops it being re-litigated.
            alternatives: What was considered and rejected.
            org: Organization to write to. Defaults to $GRAPHRAG_ORG.
        """
        return _record("decision", org, title=statement, detail=rationale,
                       alternatives=alternatives or [])

    @server.tool(
        name="record_howto",
        description=(
            "Remember a repeatable procedure — the steps that worked, and the "
            "gotchas. Call this after working out how to do something that was "
            "fiddly and will come up again."
        ),
    )
    def record_howto(
        task: str,
        steps: list[str],
        gotchas: list[str] | None = None,
        org: str | None = None,
    ) -> str:
        """Record a how-to.

        Args:
            task: What this procedure accomplishes.
            steps: The steps, in order.
            gotchas: What bites people, if anything.
            org: Organization to write to. Defaults to $GRAPHRAG_ORG.
        """
        return _record("procedure", org, title=task, steps=steps,
                       gotchas=gotchas or [])

    return server


def main() -> None:
    """Entry point for `python -m src.interfaces.mcp`."""
    build().run(transport="stdio")
