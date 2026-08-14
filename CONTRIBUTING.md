# Contributing

Thanks for looking at Ariadne. This is a young, mostly solo-maintained project —
issues and PRs are welcome, but read this first so your PR doesn't sit idle.

## Before you start

For anything more than a typo fix, **open an issue first** and describe what
you want to change. This project has an opinionated architecture (see
[ARCHITECTURE.md](ARCHITECTURE.md)) and a few deliberate constraints — local-first,
no auth, multi-tenant by `orgId` — so it's worth confirming a change fits before
you spend time on it.

## Workflow

`main` is protected: pull requests are required, force-pushes and deletions are
blocked. That protection is enforced for everyone *except* the repo owner, who
can still push directly — so if you're not @egeda9, everything goes through a
pull request.

1. Fork the repo and branch from `main`.
2. Make your change. Match the style of the surrounding code — see
   [ARCHITECTURE.md](ARCHITECTURE.md) for where things belong: `domain/` is
   pure and dependency-free, `application/` holds use cases, `infrastructure/`
   is where third-party clients (Neo4j, Ollama, Anthropic) live, `interfaces/`
   exposes them over HTTP/CLI/MCP.
3. Add or update tests. The suite runs against in-memory fakes
   (`tests/fakes.py`) — no Docker, no network, under a couple of seconds.
4. Run the checks locally before opening the PR:

   ```bash
   ./py -m pip install -r requirements-dev.txt   # first time only
   ./py -m pytest
   ./py -m pip install ruff && ./py -m ruff check .   # not yet gated in CI — see below
   ```

5. Open the PR against `main`. CI runs `pytest` on 3.11/3.12/3.13; it needs to
   pass before the PR can be merged.

`ruff check .` isn't wired into CI yet — the existing tree has ~100 pre-existing
findings against its own `pyproject.toml` config, mostly unsorted imports, that
need a deliberate cleanup pass first. Run it locally anyway and keep your own
diff clean; don't let a PR add to the pile.

## Scope

Good PRs:
- Bug fixes with a test that would have caught the bug.
- A new transcript source under `src/infrastructure/transcripts/` (see how
  `claude_code.py` and `codex.py` are structured — `windsurf.py` is the
  documented-but-unverified template for the next one).
- Documentation fixes — README, ARCHITECTURE.md, `docs/HOW_IT_WORKS.md`.

Talk to me first:
- New knowledge types or catalog entries (`src/domain/catalog.py`) — the
  registry is the extension seam, but the shape of a new type matters.
- Anything touching multi-tenancy (`OrgScope`, `Workspace`) — see
  ARCHITECTURE.md → Multi-tenancy before changing how scoping works.
- New third-party dependencies, especially anything that calls out to a
  network service — this project's whole pitch is "runs locally."

## Reporting a security issue

There's no separate security contact yet — open an issue, or if it's
sensitive, flag it in the PR/issue title as such and I'll follow up privately.
This app has no authentication by design (see README → Security & privacy);
issues about *that* specific fact aren't news, but a real vulnerability in the
scoping or the extraction pipeline is.
