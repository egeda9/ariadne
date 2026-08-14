# Ariadne

Turn your local AI coding history into a **queryable, connected knowledge
graph** — then search it semantically and explore it visually by clicking nodes
to expand their relationships. Reads Claude Code and Codex transcripts today
(`sources` lists what each reader found), and exposes the result to any
MCP-capable AI session.

Everything runs locally. The only outbound calls are to the Anthropic API for
the (optional) knowledge-extraction phase; embeddings and the graph stay on your
machine.

---

## Why the name

In the myth, Ariadne gives Theseus a thread to carry into the Labyrinth — not to
find the Minotaur, but to find his way back out once the fighting's done. The
thread doesn't remove the maze; it means the path he already walked is never
lost, and he can retrace it from anywhere inside.

That's the bet this project makes about your session history. Every AI coding
session you have is another turn in a labyrinth you don't notice you're
building — a fix here, a decision there, a dead end you won't remember avoiding
next time. Nothing about that history is naturally connected; it's just a pile
of transcripts, one per session, going nowhere. Ariadne is the thread through
it: every node you click expands the relationships around it, the same way
paying out thread lets you walk a maze without losing the way you came. The
graph doesn't make the underlying work simpler — it just guarantees you're
never starting over from the entrance.

(The code, directories, and env vars — `GRAPHRAG_ORG`, the `graphrag` MCP
server name, `~/graphrag/` as a checkout path — keep the project's original
working name, `graphrag`, to avoid a breaking rename across configs already
pointing at it. "Ariadne" is the project's name; `graphrag` is its handle.)

---

## Why this exists

Every AI coding session is full of hard-won knowledge — _why_ you chose an
approach, how a subsystem actually connects, the gotcha that cost you an hour,
the command that finally worked. Today that lives in ~21 MB of JSONL transcripts
under `~/.claude/projects/` that you never read again. When you start a new
session, it's gone.

This project captures that knowledge as a graph so it **outlives the session it
came from** and **connects across sessions**:

- **Decisions & rationale** — "why did we choose X, and did we change our mind?"
- **Entity / project memory** — "everything I know about `my-project`, this file, that service"
- **How-to / procedures** — "how did I do Z last time?"
- **Semantic Q&A** — natural-language questions grounded in your whole history

A plain vector store flattens all of this into loose text chunks. A **graph**
keeps the structure — the directed relationships, the supersession of old
decisions, the data-flow lineage — which is exactly what makes the answers
useful. It's the auto-populated big brother of your hand-written `MEMORY.md`.

---

## What it does

| Capability                               | How                                                                                                               |
| ---------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| **Ingest** every transcript into a graph | Deterministic parser → Neo4j (no LLM)                                                                             |
| **Semantic search** over your messages   | Local embeddings (Ollama) + Neo4j vector index                                                                    |
| **Visual exploration**                   | FastAPI + Cytoscape.js: click a node → expand its edges                                                           |
| **Capture structured knowledge**         | Entities + typed, directed facts with confirmed/tentative status                                                  |
| **Extract knowledge from sessions**      | Claude reads a session and emits the fixes, decisions and how-tos in it — from the Knowledge view or `extract.py` |

---

## How it works

```mermaid
flowchart TD
    A["Claude Code transcripts<br/>(~/.claude/projects/*.jsonl)"] --> B["Parse — plain Python, no LLM"]
    B --> C[("Provenance graph<br/>Project · Session · Message · File")]
    C --> D["Embed each message<br/>Ollama nomic-embed-text (local)"]
    D --> E[("Vectors + Neo4j vector index")]

    C --> F{"Search or explore?"}
    E --> F
    F -->|explore| G["Explorer UI —<br/>click a node to expand it as a tree"]
    F -->|semantic search| G

    J["capture.py<br/>(manual, JSON)"] --> I[("Knowledge layer<br/>Entities · Facts · Findings · Queries")]
    C -.session text.-> H["Phase 3: Claude reads a session and<br/>emits fixes, decisions, how-tos<br/>(claude-opus-5)"]
    H --> I
    I --> C

    E --> K["Phase 5: retrieve subgraph, then<br/>Claude writes a cited answer<br/>(claude-opus-5)"]
    I --> K
    K --> L["Grounded, cited answer"]

    classDef llm fill:#f6c453,stroke:#c08a3e,color:#111;
    class H,K llm;
```

**Gold boxes are the LLM (Claude) steps.** Everything else — parse, embed,
search, explore, manual capture — is deterministic and fully local, and works
with no key at all. Phase 3 is built and needs `ANTHROPIC_API_KEY`; Phase 5 is
still planned. Nothing calls Claude unless you ask it to.

## Architecture

Two layers, kept separate on purpose:

```mermaid
flowchart TD
    subgraph PROV["PROVENANCE — verbatim, deterministic, large (the source of truth)"]
        direction LR
        Project(["Project"])
        Session(["Session"])
        Message(["Message"])
        FileEnt(["Entity<br/>kind: file"])
        Project -.->|IN_PROJECT| Session
        Session -.->|IN_SESSION| Message
        Message -->|REPLY_TO<br/>the thread DAG| Message
        Session -->|NEXT<br/>chronological| Session
        Message -->|TOUCHED| FileEnt
    end

    subgraph KNOW["KNOWLEDGE — distilled, small, curated"]
        direction LR
        K(["Fix · Decision<br/>Procedure · Note<br/>(:Knowledge)"])
        Entity(["Entity"])
        Finding(["Finding"])
        Entity -->|FLOWS_TO · FORWARDED_TO<br/>TRIGGERS · … typed facts| Entity
        Finding -->|ABOUT| Entity
    end

    K -->|FROM_SESSION| Session
    K -->|VERIFIED_BY<br/>the evidence| Message
    K -->|TOUCHES| FileEnt

    Message -.->|.embedding| MsgIdx[["message_embedding<br/>vector index"]]
    K -.->|.embedding| KnIdx[["knowledge_embedding<br/>vector index"]]
    MsgIdx --> Search{{"one search,<br/>both layers ranked together"}}
    KnIdx --> Search

    classDef idx fill:#2a2f38,stroke:#6ea8fe,color:#e6e9ef;
    classDef ask fill:#1c2027,stroke:#4fd1a5,color:#e6e9ef;
    class MsgIdx,KnIdx idx;
    class Search ask;
```

Solid arrows are relationships in the graph; dotted ones show containment and
which vector index a node feeds. The same patterns, as Cypher — this is what you
write queries against:

```
PROVENANCE
  (:Project {key, name, paths})<-[:IN_PROJECT]-(:Session)<-[:IN_SESSION]-(:Message)
  (:Message)-[:REPLY_TO]->(:Message)                # the conversation thread DAG
  (:Message)-[:TOUCHED]->(:Entity {kind:'file'})
  (:Session)-[:NEXT]->(:Session)                    # chronological, per project
  (:Message).embedding                              # message_embedding index

KNOWLEDGE
  (:Fix|:Decision|:Procedure|:Note :Knowledge)      # the four knowledge kinds
  (:Knowledge)-[:FROM_SESSION]->(:Session)          # which session it came from
  (:Knowledge)-[:TOUCHES]->(:Entity {kind:'file'})  # files it concerns
  (:Knowledge)-[:VERIFIED_BY]->(:Message)           # the evidence for it
  (:Knowledge).embedding                            # knowledge_embedding index
  (:Entity)-[:FLOWS_TO|FORWARDED_TO|TRIGGERS|…]->(:Entity)   # typed facts
      edge props: status (confirmed|tentative), note, source
  (:Finding)-[:ABOUT]->(:Entity)                    # observations about a thing
```

Every node carries `orgId`, and every query filters on it — that is the tenancy
guarantee, not a convention. `Knowledge.source` records where an item came from:
`manual` for a curated document, `md:<file>` for an uploaded note, `session:<id>`
for Claude extraction, `agent:<kind>` for something an AI session recorded while
working.

**Design invariant:** the provenance layer is verbatim and cheap; the knowledge
layer is distilled and always points back to the `:Message` it came from. No
knowledge node exists without evidence — that's the guardrail against
hallucinated facts creeping into your memory.

**Idempotent by construction:** every write is a `MERGE` on a stable key
(`Project.key`, `Session.id`, `Message.uuid`, `Entity.canonicalId`, or an
edge's endpoints + type). Re-running any command leaves the graph identical —
no duplicates. Embeddings additionally skip anything already embedded.

---

## Tech stack

| Layer        | Choice                                                                                | Why                                                                           |
| ------------ | ------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- |
| Graph DB     | **Neo4j 5 Community** (Docker)                                                        | Native vector index — search + graph in one store                             |
| Embeddings   | **Ollama `nomic-embed-text`**                                                         | Local, free, on-box; no data leaves the machine                               |
| Backend      | **Python + FastAPI**, ports & adapters                                                | Layered: domain → application → infrastructure, wired in one composition root |
| Frontend     | **React 19 + TypeScript + Vite**                                                      | Feature-sliced; TanStack Query for server state, Zustand for canvas state     |
| Graph canvas | **Cytoscape.js** (+ dagre)                                                            | Click-to-expand, tree or force layout; isolated behind one adapter module     |
| Ingest       | `neo4j` driver + stdlib parser                                                        | Idempotent, batched `MERGE` via `UNWIND`                                      |
| Extraction   | **Claude** `claude-opus-5` (set `EXTRACT_MODEL=claude-haiku-4-5` for cheap bulk runs) | Structured output → the same loader as manual capture                         |

The layering, the design patterns behind it, and where to make a given change
are documented in **[ARCHITECTURE.md](ARCHITECTURE.md)**.

For a non-technical explanation of what each action loads and how search works,
see **[docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md)**.

---

## Setup

### From scratch — a fresh clone

Everything below is required, in this order. Two of the steps are easy to miss
and both leave you with an app that looks broken: **you must create an
organization** (there is deliberately no default), and **you must embed** before
search returns anything.

**Prerequisites**

|        | Need                | Notes                                                                 |
| ------ | ------------------- | --------------------------------------------------------------------- |
| Docker | Engine + Compose v2 | runs Neo4j and Ollama; your user should be in the `docker` group      |
| Python | 3.11+               | 3.14 is what this is developed against                                |
| Node   | 18+                 | 22 is what this is developed against; only needed to build the client |
| Disk   | ~2 GB               | container images plus the 275 MB embedding model                      |
| RAM    | ~4 GB free          | Neo4j is configured for a 2 GB heap + 1 GB page cache                 |

**1. Clone and configure**

```bash
git clone <repo> graphrag && cd graphrag
cp .env.example .env
```

The defaults in `.env` match `docker-compose.yml`, so it works unedited. Change
`NEO4J_PASSWORD` there and the database and its healthcheck both follow.

**2. Boot everything**

```bash
./start.sh
```

One command, idempotent, safe to re-run. It starts the containers and waits on
their healthchecks, pulls the embedding model if missing, creates the virtualenv
and installs dependencies, installs and builds the React client, starts the API
on :8084 and opens the browser.

**First run takes a while** — it is pulling ~1 GB of images, a 275 MB model, and
an npm tree. Later runs are seconds. If it fails on `docker.sock` permissions,
see the note under step 1 of the step-by-step section below.

**3. Create an organization**

Nothing can be loaded or searched until you do. There is no implicit default —
an ambiguous tenant is how one client's data ends up in another's.

In the app, use the picker in the header. Or:

```bash
python -m src.interfaces.cli orgs create "My Project"       # id derived from the name
python -m src.interfaces.cli orgs create "My Project" --id myproj
```

**4. Load your history**

_More actions → Load transcripts_ in the app, or:

```bash
python backfill.py --org myproj --dry-run    # preview what would load
python backfill.py --org myproj
```

Reads `~/.claude/projects` by default (`CLAUDE_PROJECTS_DIR` in `.env`). Adds
only — re-running picks up new sessions and leaves the rest alone. You can browse
immediately after this, but **search still finds nothing**: that's step 5.

**5. Make it searchable**

_More actions → Embed messages for search_, or:

```bash
python embed_backfill.py --org myproj --sessions 10   # recent sessions first
python embed_backfill.py --org myproj                 # everything
```

This is the slow step: **2–3 seconds per message** on a 4-core CPU with no GPU,
so a ten-thousand-message history is an overnight job. The dialog estimates it
for you from your actual counts. It runs in the background, does newest sessions
first, and is resumable — stop it and restart whenever. Nothing leaves your
machine.

Start with `--sessions 10` — a few hundred to a couple of thousand messages
depending on how long your sessions are, so under an hour — to get something
useful quickly, then run it unbounded when you're done with the laptop for the
day.

Batching and parallelism don't help; it is compute-bound, and Ollama already
uses every core. Measured on this machine: batching through `/api/embed` gave
1.0×, and 4 or 8 concurrent workers were _slower_ than serial.

**6. Check it works**

```bash
curl localhost:8084/api/health                       # {"status":"ok",…}
python -m src.interfaces.cli ask --org myproj "something you remember doing"
```

If `ask` reports that the organization has no embedded messages, step 5 hasn't
finished — that message is the app telling you which step is missing rather than
pretending there were no results.

**Optional — knowledge extraction.** Set `ANTHROPIC_API_KEY` in `.env` to let
Claude distil fixes, decisions and how-tos out of your conversations. This is the
only feature that leaves your machine or costs money, and it does nothing until
the key is set. See _Phase 3_ below.

**Running project commands**

`./py` is this checkout's Python, wherever its virtualenv lives. Use it instead
of activating anything:

```bash
./py backfill.py --org myproj
./py -m pytest                              # 236 tests
./py -m src.interfaces.cli ask --org myproj "why did the load fail"
```

It creates the virtualenv on first use. Normally that is `.venv/` in the project.
On a filesystem that cannot host one — exFAT/FAT, i.e. most external drives,
which support neither the symlinks `venv` needs nor the `chmod` `pip` needs — it
goes under `$HOME` instead, keyed to this checkout's path so two clones never
share dependencies. Detection is automatic; override it if you disagree:

```bash
./start.sh --venv=in-tree           # force .venv/ here
./start.sh --venv=out-of-tree       # force $HOME
./start.sh --venv=/path/to/venv     # somewhere specific
VENV_MODE=in-tree ./py -m pytest    # same knobs as env vars
```

**Development**

```bash
./py -m pip install -r requirements-dev.txt   # test dependencies
./py -m pytest
./start.sh --dev                              # Vite on :5173, hot reload
./stop.sh                                     # stop the API; --all also stops containers
```

The step-by-step version of the same thing follows, if you'd rather do it by hand.

### 1. Start the datastores

```bash
cd graphrag
cp .env.example .env          # defaults match compose; edit if you change them
docker compose up -d          # Neo4j (:7474 UI, :7687 Bolt) + Ollama (:11434)
```

> **Docker permission error?** If you see `permission denied … docker.sock`,
> your user isn't in the `docker` group. Fastest fix: prefix with `sudo`
> (`sudo docker compose up -d`). Persistent fix: `sudo usermod -aG docker $USER`
> then restart your terminal. On Fedora you can also use rootless
> `podman compose up -d`.

### 2. Python environment

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-dev.txt   # optional: to run the tests
```

### 3. The client

```bash
cd web && npm install && npm run build   # emits web/dist, which FastAPI serves
```

Skip this if you use `./start.sh` — it builds the client for you. For UI work,
`npm run dev` gives hot reload on :5173 and proxies `/api` to the backend.

### 4. Neo4j login

Browser at **http://localhost:7474** — user `neo4j`, password `graphrag-local`
(set in `docker-compose.yml` / `.env`; change both together if you edit it).

---

## Usage

### Phase 1 — build the provenance graph

```bash
python backfill.py --dry-run   # parse only; preview what will load
python backfill.py             # load into Neo4j (idempotent — re-run anytime)
```

Loads Projects, Sessions, Messages, the reply thread, file-touch entities, and
chronological session links. (Validated against the local transcripts: **17
sessions, 5,595 messages, 4 projects, 5,574 thread edges**.)

### Phase 2 — semantic search + the explorer UI

```bash
docker exec -it graphrag-ollama ollama pull nomic-embed-text   # one-time
python embed_backfill.py --org <id>          # embed everything (resumable)
python embed_backfill.py --org <id> --sessions 10   # …or just recent sessions
uvicorn src.api:app --port 8084 # start the explorer
# open http://localhost:8084   (API reference at /docs)
```

**Or from the explorer:** _More actions → Embed messages for search_. It shows
what fraction of the organization is searchable, starts the backfill in the
background, and reports progress as it runs. Searching an organization that has
no embeddings at all offers the same dialog rather than claiming no results.

Embedding is local and free but **CPU-bound and slow — roughly two seconds per
message**, so a large history is measured in hours. Newest sessions are embedded
first, so search becomes useful long before a run finishes, and everything is
resumable: stop it whenever, restart later, nothing is redone. Starting it twice
is a no-op — the second request finds the first still running.

Every command above is also a subcommand of one CLI, if you prefer it:

```bash
python -m src.interfaces.cli --help
python -m src.interfaces.cli backfill --dry-run
python -m src.interfaces.cli embed --limit 50
python -m src.interfaces.cli serve --reload
```

The root scripts are thin shims over exactly these commands, so the two can't
drift apart.

**In the explorer:**

- Opens on your **Projects**. Click any node to **expand its relationships**;
  the graph grows outward (Project → Sessions → Messages / touched files).
- Type a natural-language query → semantic matches drop onto the canvas as
  Message nodes you can then expand into their context.
- Click / double-click a node for details in the side panel.

### Phase 3 — extracting knowledge from sessions

Everything above is deterministic and local. This step is neither: Claude reads
a session and emits the fixes, decisions and how-tos worth keeping. It is the
only outbound call the app makes, and the only one that costs money — one
request per session.

Set a key first, or the step reports itself unavailable and does nothing:

```bash
# .env
ANTHROPIC_API_KEY=sk-ant-...
EXTRACT_MODEL=claude-haiku-4-5   # optional; the default is claude-opus-5
```

**From the explorer:** open **Knowledge**. If the organization has none yet, it
offers to extract, showing how many sessions are waiting and which model will
read them. It defaults to 10 — enough to judge the quality against your own
transcripts before committing to hundreds.

**From the CLI:**

```bash
python extract.py --limit 1              # try one session first (cheap)
python extract.py --session <id>         # a specific session
python extract.py --all --org <id>       # every session in that org
```

Extraction is scoped to one organization: it reads that org's sessions and
writes the result back into the same org. Re-running is safe — the count of
"pending" sessions only includes ones nothing has been extracted from yet.

Quality is the reason the default model is the expensive one: what this writes
becomes long-term memory, and a wrong fix captured once is read back for months.
For a bulk first pass over hundreds of sessions, set `EXTRACT_MODEL` to the
cheap model and review what it keeps.

### Recall — querying from a coding agent

`/api/search` returns a graph fragment because the explorer draws one. That shape
costs ~1,800 tokens at k=8, nearly all of it structure. For anything with a
context window there is a flattened projection over the same retrieval and
ranking:

```bash
python -m src.interfaces.cli ask --org <id> "why did the sftp load keep failing"
```

```
0.850  Fix: Connecting to SFTP for a supplier could throw and blow up the load
        …the SFTP connect + ListDirectory call ran without exception handling…
0.794  Message: assistant: Job **FAILED within 15 seconds**…  [Search the repo…]
```

Or `GET /api/recall?q=…&k=8` for the same thing as JSON — **488 tokens at k=8**
versus 1,823 for `/api/search`. Snippets quote _around_ the match rather than
from the start, so you can see why a hit came back.

A skill in `.claude/skills/recall/` tells an agent when this is worth doing
(before designing in an area with history; when an error looks familiar) and how
to read the scores. Clients other than Claude Code take the same guidance in
whatever context file they load. The retrieval is shared with `/api/search` — one
`_retrieve` method — so the canvas and the agent can never disagree about what
the best answers are.

### MCP — wiring it into any AI session

`recall` and the write-back tools are exposed over the
[Model Context Protocol](https://modelcontextprotocol.io), an open standard.
Any MCP-capable client can use them — Claude Code, OpenAI Codex, Cursor, Zed,
Continue, Windsurf, or your own agent built on an MCP SDK. Nothing here is
specific to one vendor: the server speaks JSON-RPC over stdin/stdout and does not
know or care which model is on the other end.

```mermaid
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant Agent as AI session<br/>(any MCP client)
    participant MCP as graphrag MCP server<br/>(stdio subprocess)
    participant Svc as Services<br/>(same code as the API and CLI)
    participant DB as Neo4j + Ollama<br/>(local)

    Note over Agent,MCP: On startup the client spawns<br/>`./py -m src.interfaces.mcp`
    Agent->>MCP: initialize / tools/list
    MCP-->>Agent: recall · organizations · coverage · record_fix · record_decision · record_howto

    Dev->>Agent: "add retry to the SFTP loader"
    Agent->>MCP: recall("sftp load keeps failing")
    MCP->>Svc: SearchService.recall
    Svc->>DB: embed the question, search both vector indexes
    DB-->>Svc: ranked hits (messages + knowledge)
    Svc-->>MCP: compact hits (~490 tokens at k=8)
    MCP-->>Agent: "0.850 Fix: SFTP connect had no try/catch…"
    Agent->>Dev: "We hit this before — reusing that fix."

    Note over Agent: later, having solved something new
    Agent->>MCP: record_fix(problem, root_cause, fix)
    MCP->>Svc: KnowledgeService.record
    Svc->>DB: write the item, then embed it immediately
    DB-->>Svc: stored and searchable
    Svc-->>MCP: id + searchable flag
    MCP-->>Agent: "Recorded fix … It is searchable now."
    Note over MCP,DB: the next session's recall finds it —<br/>the loop is closed
```

Everything stays on the machine: the client spawns the server as a child process
and talks over its stdin/stdout — no port, no network, no auth to configure.
**Only stdout carries protocol traffic**, so diagnostics go to stderr; a stray
`print()` would corrupt the stream.

**Registering it.** Every client takes the same three fields — a command, its
arguments, and environment. The file they live in differs:

```json
{
  "mcpServers": {
    "graphrag": {
      "command": "./py",
      "args": ["-m", "src.interfaces.mcp"],
      "env": { "GRAPHRAG_ORG": "default" }
    }
  }
}
```

| Client                          | Where this goes                                                               |
| ------------------------------- | ----------------------------------------------------------------------------- |
| Claude Code                     | `.mcp.json` in the project root (already committed here), or `claude mcp add` |
| Claude Desktop                  | `claude_desktop_config.json`                                                  |
| Codex / Cursor / Zed / Continue | that client's own MCP settings, same three fields                             |
| Your own agent                  | pass the command to your MCP SDK's stdio client                               |

`./py` is used rather than `python` so the client does not need to know where this
checkout's virtualenv lives.

**The tools:**

| Tool                                                    | Does                                      | Call it when                                                              |
| ------------------------------------------------------- | ----------------------------------------- | ------------------------------------------------------------------------- |
| `recall(question, k=8, org=?)`                          | searches both layers by meaning           | before designing in an area with history; when an error looks familiar    |
| `organizations()`                                       | lists orgs and their counts               | you don't know which `org` to pass                                        |
| `coverage(org=?)`                                       | embedded vs pending counts                | `recall` came back empty — distinguishes _missing_ from _not yet indexed_ |
| `record_fix(problem, root_cause, fix, files=?)`         | remembers a non-obvious bug and its cause | after fixing something whose cause wasn't obvious                         |
| `record_decision(statement, rationale, alternatives=?)` | remembers a choice and why                | when a decision would puzzle someone arriving later                       |
| `record_howto(task, steps, gotchas=?)`                  | remembers a repeatable procedure          | after working out something fiddly that will recur                        |

`org` defaults to `$GRAPHRAG_ORG`. There is no implicit fallback: an ambiguous
tenant is how one project's history ends up answering another project's question.

**Write-back closes the loop.** The three `record_*` tools are what turn this from
an archive into a memory that grows on its own — until they existed, knowledge
only ever arrived after the fact, from a curated folder or from Claude reading a
finished session. Two details make them trustworthy:

- **Ids are generated server-side.** An agent asked to invent one reuses `fix-1`
  across unrelated findings, and the loader MERGEs on id — so a collision is a
  lost item, not an error.
- **Each item is embedded on write.** Knowledge that is stored but not embedded is
  invisible to search: it sits in the graph looking recorded while no question can
  surface it. It's one item, so it costs one embedding call, and the tool tells the
  agent plainly if that step failed.

**Knowing when to call these** is a separate problem from being able to. For
Claude Code, the skill in `.claude/skills/recall/` says when recall is worth the
tokens and how to read the scores. For other clients, put the same guidance in
whatever context file they load — `AGENTS.md`, a system prompt, or the client's
own rules file. Without it the tools exist and never get used.

### Modes — four ways to reach the graph

The same retrieval, reached four ways. They differ in **who decides to look**,
which is the thing that actually determines whether a memory gets used:

| Mode                    | Who decides       | Reach it with                              | Costs per use                |
| ----------------------- | ----------------- | ------------------------------------------ | ---------------------------- |
| **Explorer UI**         | you, visually     | `./start.sh` → <http://localhost:8084>     | nothing — you are reading it |
| **CLI**                 | you, in a shell   | `python -m src.interfaces.cli ask --org …` | ~0.8 s                       |
| **MCP tools**           | the model, if it thinks of it | `recall` and friends over MCP  | ~490 tokens at k=8           |
| **Automatic recall**    | nobody — every prompt | a `UserPromptSubmit` hook              | ~0.8 s + ~400 tokens a turn  |

The first three are pull. The fourth is push, and it exists because of a gap the
other three cannot close: **the moment recall is worth most is the moment the
model does not yet know there is any prior work** — which is exactly when it has
no reason to go looking. A skill improves the odds; a hook removes the question.

### Automatic recall — a hook, not a suggestion

`.claude/hooks/recall-context.sh` is a `UserPromptSubmit` hook. The harness runs
it on every prompt you submit, before the model sees anything, and its output is
injected as context.

It calls the **CLI, not MCP** — a hook is a subprocess of the harness and has no
MCP client. Both entry points drive the same `SearchService`, so the ranking is
identical either way.

Point any project's `.claude/settings.json` (or `~/.claude/settings.json`, for
every project at once) at it with an absolute path. The script resolves its own
location, so one copy serves every project on the machine:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "/absolute/path/to/graphrag/.claude/hooks/recall-context.sh",
            "timeout": 15,
            "statusMessage": "recalling prior work…"
          }
        ]
      }
    ]
  },
  "env": { "GRAPHRAG_ORG": "default" }
}
```

Tune it by environment variable rather than by editing it:

| Variable                    | Default   | Why you'd change it                                     |
| --------------------------- | --------- | ------------------------------------------------------- |
| `GRAPHRAG_ORG`              | `default` | point a project at its own organization                 |
| `GRAPHRAG_RECALL_K`         | `5`       | fewer hits per turn if the context cost bites           |
| `GRAPHRAG_RECALL_MIN_CHARS` | `25`      | "yes" and "go on" carry no searchable intent — skip them |
| `GRAPHRAG_RECALL_TIMEOUT`   | `10`      | seconds before it gives up                              |

**It can never block a prompt.** Neo4j down, Ollama slow, nothing found, malformed
input — every path exits 0 silently. A memory that can stop you working is worse
than no memory.

Two things to know before enabling it:

- It costs **~0.8 s and ~400 tokens on every qualifying prompt**. Cheap per turn,
  but it is every turn. `GRAPHRAG_RECALL_K` is the dial.
- Retrieval is automatic, so **relevance is not guaranteed** — the injected block
  says so out loud, and tells the model to ignore hits that do not apply. Scores
  are cosine similarity: >0.8 is a strong match, <0.7 is usually coincidence.

### Capturing structured knowledge

Architecture / data-flow facts are captured as **directed, typed edges between
entities**, each with a `status` (`confirmed` / `tentative`), a `note`, and a
`source`:

```bash
python capture.py examples/default/pipeline_map.json
```

The bundled example encodes a real flow:

```
survey_responses_completes --FLOWS_TO--> processing_queue --FORWARDED_TO--> QC
Legacy Connector (alias "Connector") --IS_THE_PATH_FOR--> QC
process-queue scheduled job --TRIGGERS--> processing_queue   [tentative]
```

Then click **Knowledge** in the explorer. Tentative facts (an unconfirmed
trigger) render as **dashed** edges; aliases resolve on load, so a fact that
says `"Connector"` attaches to the `Legacy Connector` node instead of making a
duplicate. The document shape (`{entities:[…], facts:[…]}`, see
`src/infrastructure/neo4j_store/knowledge_repository.py`) is the **same structured output the Claude extractor
will emit** — manual and automated capture share one loader.

### Transcript sources

The app reads history from more than one coding agent. Which ones are available
is discovered, not assumed:

```bash
python -m src.interfaces.cli sources
python backfill.py --org acme --source claude-code --source codex
```

| Agent                  | Status                                                                                                                                                                                                                              |
| ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Claude Code**        | Supported — `~/.claude/projects/**/*.jsonl` (`CLAUDE_PROJECTS_DIR`)                                                                                                                                                                 |
| **Codex CLI**          | Supported — `~/.codex/sessions/**/*.jsonl` (`CODEX_SESSIONS_DIR`). **Written against the documented rollout shape but never run against a real installation**; check yours with `sources --sniff <file>` before trusting an import. |
| **Windsurf / Cascade** | Not yet — history lives in editor storage, not transcript files, and the schema is unconfirmed. `sources --probe windsurf` reports what is on your disk.                                                                            |

Every session records which agent produced it, and session ids are namespaced
per agent so two tools cannot collide. The reset dialog asks which sources to
load from, and reports what each one contributed — a source that reads files but
imports nothing says so rather than looking like an empty directory.

### Organizations

Everything in the app is relative to one **organization**. Pick one in the header
dropdown — until you do, every operation is disabled, because loading data into
the wrong tenant is not a mistake worth making convenient.

```bash
python -m src.interfaces.cli orgs create "Acme Motors"   # -> id: acme-motors
python backfill.py --org acme-motors                     # load transcripts into it
python -m src.interfaces.cli orgs list                   # what each one holds
```

Every data command takes `--org` (or set `GRAPHRAG_ORG`). Reset is per
organization: it clears the one you name and leaves the others untouched.

**Upgrading an existing graph?** Data loaded before organizations existed has no
owner, so scoped queries ignore it. Adopt it in one pass:

```bash
python -m src.interfaces.cli orgs create "Default"
python -m src.interfaces.cli orgs adopt default --dry-run   # count first
python -m src.interfaces.cli orgs adopt default
```

Isolation is a **workspace boundary, not a security boundary** — there is no
authentication, and ad-hoc Cypher aggregates can still count across tenants. See
[ARCHITECTURE.md](ARCHITECTURE.md) → Multi-tenancy.

### Renaming a session or a project

Session titles come from the transcript — usually the first user message, which
is often noise like `<command-name>/exit</command-name>`. Project names come from
a directory basename, which is rarely what you call the thing. Select either and
click **Rename** in the side panel. Leave the box empty to restore the original.

The new name is stored separately from the derived one, so **it survives
`python backfill.py`** and any later re-ingest. For a project it is also stored
separately from the `key` that groups it, so renaming never scatters its
sessions. Sessions and projects can be renamed; the API rejects anything else.

### One project, many directories

A project is identified by its **name**, not by its working directory. The same
repository worked on from two places —

```
/home/me/work/graphrag
/mnt/backup/checkouts/graphrag
```

— is **one** `:Project` node holding both:

```cypher
(:Project {key: "graphrag", name: "graphrag",
           paths: ["/home/me/work/graphrag", "/mnt/backup/checkouts/graphrag"]})
```

so its sessions, its `:NEXT` chronology and its knowledge sit together instead of
being split down the middle by a filesystem detail. `key` is the name normalised
for case and separators; `paths` is every directory the work has happened in,
sorted, and grows on its own as new ones turn up.

Grouping by name is a good guess, not a fact, so you can overrule it — see
**Grouping projects by hand** below.

Graphs created before this existed are migrated on first connect: same-named
projects are folded into one, their paths unioned and their sessions relinked.
Nothing is lost — the migration only ever removes an emptied duplicate node.

### Grouping projects by hand

Two directories called `api` are probably not one project; one project moved to
a new disk is not two. Select a project and the side panel lists its
directories:

- **split out** — next to each directory, when there is more than one. It leaves
  for a project of its own, taking its sessions with it. The new project is
  named after enough of its path to be unambiguous (`site/api`), and you can
  rename it from there.
- **group into** — pick another project and this one is folded into it. Every
  directory and every session moves; this project disappears.

Both are stored as **pins** on the project (`pinned`, a subset of `paths`), and
the ingester checks pins before it applies the name rule. So a grouping you made
by hand **survives `python backfill.py`** — you never have to redo it. A pinned
directory is marked as such in the panel.

The same two operations over HTTP:

```bash
curl -X POST localhost:8084/api/projects/ungroup -H 'X-Org-Id: default' \
     -H 'Content-Type: application/json' \
     -d '{"id": "<project node id>", "path": "/site/api"}'

curl -X POST localhost:8084/api/projects/group -H 'X-Org-Id: default' \
     -H 'Content-Type: application/json' \
     -d '{"source": "<project that disappears>", "target": "<project that absorbs>"}'
```

### Re-categorizing an item

Extraction guesses wrong sometimes — a fix that's really a how-to, an entity
typed `component` that's a `datastore`. Click the item, and the side panel's
**category** dropdown changes it in place:

- **Fix / Decision / Procedure / Note** — the category _is_ the node label. The
  content moves onto the new shape's properties (`Fix.problem` → `Procedure.task`,
  `Fix.fix` → `Procedure.steps`, …). A slot the target has no room for (a Note
  has no "why") is parked on a `carried` property and restored the moment a
  category that has that slot comes back — so switching around is lossless.
  Relationships (`FROM_SESSION`, `EVIDENCE`, `TOUCHES`) are untouched.
- **Entity** — sets the free-form `kind`; pick an existing one or _＋ new kind…_.
  (`kind: file` entities are provenance, and are hidden from the Knowledge view.)
- **Finding / Query** — not re-categorizable; their shape _is_ their meaning.

⚠️ Items that came from `examples/<org>/*.json` are re-categorized **in the
graph only**. A later **Reload curated documents** (or `reset.py`) re-MERGEs the
source document under its original label and recreates the item there — edit the
JSON to make it stick.

### Reset — wipe and rebuild from scratch

`reset.py` deletes the **entire** graph and rebuilds it: provenance from the
transcripts, then this organization's documents from `examples/<org id>/*.json`.
Because it's
irreversible it requires **two separate confirmations** (`yes`, then `DELETE`).

```bash
python reset.py                 # interactive double confirmation, then rebuild
python reset.py --embed         # also rebuild embeddings (slow, ~minutes)
python reset.py --no-backfill   # wipe + reload knowledge only
python reset.py --force         # skip the prompts (automation) — still destructive
```

Embeddings are **not** rebuilt unless you pass `--embed` (it's the slow step);
run `python embed_backfill.py` afterwards to re-enable search.

### Search vs Cypher — and why longer queries behave backwards

The two ways of finding things answer different questions, and they respond to
query length in **opposite directions**. Measured on a real organization:

| your query                                              | Cypher `CONTAINS` | Search (top score)              |
| ------------------------------------------------------- | ----------------- | ------------------------------- |
| `shell`                                                 | 1,125 hits        | 0.783 — lands on a _shell test_ |
| `empty shell created`                                   | 0 hits            | 0.802 — empty-value territory   |
| `can a shell be produced with every box left untouched` | 0 hits            | **0.814 — the actual answer**   |

**`CONTAINS` is Ctrl-F.** It compares characters: _do these exact characters
appear, in this order?_ Every word you add is another constraint, so a sentence
needs someone to have typed that sentence. One word survives because short
strings are common; three words already match nothing — not because those
messages became irrelevant, but because nobody wrote them in that order.

**Search never compares your characters to anything.** Your text becomes 768
numbers describing what it is _about_; every message was converted the same way,
and the comparison happens between those numbers. The words are gone by then.
Each word you add is more _evidence about the topic_, not another constraint —
"with every box left untouched" tells the model which sense of "shell" you mean
without that phrase existing anywhere in the data.

So:

|              | Cypher `CONTAINS`                    | Search                    |
| ------------ | ------------------------------------ | ------------------------- |
| Matches      | exact strings                        | related meaning           |
| Needs        | the original wording                 | your own wording          |
| Longer query | fewer results, fast to zero          | better results            |
| Use for      | an error code, a filename, `EU-0384` | "why did the thing break" |

**The counter-intuitive part:** for search, a short query is the _weak_ case, not
the safe one. The keyword-search instinct — type fewer words to get more hits —
makes semantic search worse. Describe the whole problem in a sentence.

To find something with `CONTAINS` you must already know how it was written down.
If you knew that, you would not be searching.

### Querying relationships (Cypher)

Semantic search finds nodes by _meaning_; **Cypher** finds and infers data from
_relationships_ (the graph analog of SPARQL). Two places to run it:

- **In the explorer** — click **Cypher**, type a read-only query, Run. Results
  render as a graph (relationships among the returned nodes are auto-drawn) or as
  a table for scalar columns, shown in the right-hand panel. Writes
  (`CREATE`/`DELETE`/`SET`/…) are refused.
- **Neo4j Browser** at http://localhost:7474 — a full Cypher IDE.

**`$org` is bound to the active organization**, so scope your queries with it
rather than writing an id: `WHERE m.orgId = $org`. This matters more than it
looks. Node results are filtered to the active organization only _after_ the
query runs, which spends part of your `LIMIT` on rows that are then discarded —
and a table of scalars (`RETURN count(*)`) has no node to attribute, so it is not
filtered at all. `$org` scopes correctly from the start, and the same query text
stays correct when you switch organizations.

### Example Cypher

```cypher
// Sessions per project
MATCH (p:Project)<-[:IN_PROJECT]-(s:Session)
RETURN p.name, count(s) AS sessions ORDER BY sessions DESC;

// Most-touched files across all sessions
MATCH (:Message)-[:TOUCHED]->(f:Entity {kind:'file'})
RETURN f.name, count(*) AS touches ORDER BY touches DESC LIMIT 20;

// A data-flow chain (knowledge layer)
MATCH path = (:Entity {name:'survey_responses_completes'})-[*1..4]->(:Entity {name:'QC'})
RETURN path;

// A session's conversation thread, in order
MATCH (s:Session {id:'<sessionId>'})<-[:IN_SESSION]-(m:Message)
RETURN m.role, m.ts, left(m.text,120) AS text ORDER BY m.ts;
```

---

## Security & privacy

Read this before pointing it at anything you care about.

**Your history is the input, and it stays on your machine.** Transcripts are read
from `~/.claude/projects/` and friends, embedded locally by Ollama, and stored in
your own Neo4j. Nothing here uploads them. The single exception is **Phase 3
knowledge extraction**, which sends session text to the Anthropic API — it is
opt-in, needs `ANTHROPIC_API_KEY`, and everything else works without it.

**There is no authentication.** The API binds to `127.0.0.1` and assumes one
trusted user on one machine. Organizations are a *workspace* boundary, not a
security boundary — they keep two bodies of work from bleeding into each other's
results, and a hand-written Cypher aggregate can still count across them (see
[ARCHITECTURE.md](ARCHITECTURE.md) → Multi-tenancy). Do not expose the port. If
you must reach it from another machine, put it behind something that
authenticates.

**Change the Neo4j password if it is reachable by anyone else.** `.env.example`
ships `graphrag-local` because the compose file is a localhost dev stack. It is a
default, not a secret.

**What is deliberately not in this repository:**

| Not committed              | Why                                                        |
| -------------------------- | ---------------------------------------------------------- |
| `.env`                     | your real credentials — `.env.example` is the template     |
| `*.log`, `*.pid`           | runtime noise, and logs can quote your transcript content  |
| `.claude/settings.local.json` | personal permission grants and machine-specific paths   |
| your graph                 | lives in a Docker volume, never in the tree                |
| `examples/<your org>/`     | only `examples/default/` ships, and it is fictional        |
| `*.jsonl`                  | one stray transcript would publish a whole session verbatim |
| `_reqs/`                   | raw working notes about whatever you are actually building |

**The bundled examples are made up.** `examples/default/*.json` describes an
invented order pipeline. It exists to show the document schema — entities, typed
facts, queries, findings, a fix — not to describe anything real. Your own curated
documents go in `examples/<your org id>/`, which is yours to keep private.

**Recorded knowledge is as trustworthy as its source.** The `record_*` MCP tools
let an agent write into the graph, and a later session reads that back as fact.
Ids are generated server-side so a hallucinated id cannot overwrite a real item,
but nothing validates the *content*. Treat the knowledge layer as notes you wrote,
not as verified truth.

---

## License

MIT — see [LICENSE](LICENSE).

---

## Project layout

Dependencies point inward: `domain` knows nothing about the layers around it,
and only `container.py` knows which concrete adapter satisfies which port. See
[ARCHITECTURE.md](ARCHITECTURE.md) for the reasoning.

```
graphrag/
├── docker-compose.yml          # Neo4j + Ollama, with healthchecks
├── start.sh                    # boots the stack, builds the client, opens the UI
├── requirements.txt / -dev.txt
├── backfill.py  embed_backfill.py  capture.py  load_md.py  reset.py  extract.py
│                               # thin shims over `python -m src.interfaces.cli`
├── examples/<org id>/          # curated documents, one folder per organization
├── .claude/
│   ├── skills/recall/          # tells an agent *when* recall is worth the tokens
│   └── hooks/recall-context.sh # UserPromptSubmit hook: recall on every prompt
├── src/
│   ├── domain/                 # pure core — no I/O, no framework
│   │   ├── catalog.py          #   node types: the single source of truth
│   │   ├── categories.py       #   re-categorization policies + slot mapping
│   │   ├── graph.py            #   GraphNode / GraphEdge / GraphFragment
│   │   ├── ports.py            #   the interfaces the outside world satisfies
│   │   ├── presentation.py     #   how a node is named and cleaned
│   │   └── errors.py           #   the error taxonomy the API maps to statuses
│   ├── application/            # one module per use case
│   │   ├── exploration.py  search.py  categorization.py
│   │   └── knowledge.py    cypher.py  maintenance.py  embedding.py
│   ├── infrastructure/         # adapters — the only place third parties appear
│   │   ├── neo4j_store/        #   every line of Cypher lives here
│   │   ├── transcripts/        #   JSONL parser + filesystem source
│   │   ├── ollama.py  documents.py  tasks.py  extraction.py  config.py
│   ├── interfaces/
│   │   ├── http/               # FastAPI: routers, schemas, mappers, error handlers
│   │   └── cli/                # operator commands over the same services
│   ├── container.py            # the composition root — all wiring, one file
│   └── api.py                  # ASGI entry point (`uvicorn src.api:app`)
├── tests/                      # 113 tests over in-memory fakes; no DB required
└── web/                        # React + TypeScript client (Vite)
    └── src/{app,entities,features,widgets,shared,store}/
```

---

## Status & roadmap

| Phase | What                                                                                               | State                                 |
| ----- | -------------------------------------------------------------------------------------------------- | ------------------------------------- |
| 1     | Provenance graph (Project/Session/Message/file-Entity)                                             | **Built**                             |
| 2     | Semantic search (embeddings + vector index) + explorer UI                                          | **Built**                             |
| —     | Knowledge layer (entities + typed facts, manual capture)                                           | **Built**                             |
| 3     | Claude extracts fixes/decisions/procedures per session, org-scoped, from the UI or the CLI         | **Built** (needs `ANTHROPIC_API_KEY`) |
| 3b    | …extending that to `{entities, facts}` and evidence links, and running unattended                  | Planned                               |
| 4     | Entity resolution + `SUPERSEDES` edges between decisions                                           | Planned                               |
| 5     | Hybrid retrieval (vector seed → graph expansion) answered with `claude-opus-5` + live file watcher | Planned                               |

> **Note:** Phases 1–3 run live against Neo4j + Ollama, not just in tests: the
> ingest, embedding, explorer, search, MCP server and knowledge write-back are
> all exercised end to end. The 300-test suite runs on in-memory fakes and needs
> no database, so `pytest` passes on a fresh clone before you start anything.
