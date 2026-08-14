# Architecture

GraphRAG is a **ports-and-adapters (hexagonal)** application with a
**feature-sliced React client**. This document explains the shape, the reasoning
behind it, and where to make a given kind of change.

---

## The shape

```
                 ┌──────────────────────────────────────────────┐
                 │                  DOMAIN                      │
   depends on →  │  graph models · node catalog · category      │  ← depends on
                 │  policies · presenter · ports (Protocols)    │     nothing
                 └──────────────────────────────────────────────┘
                         ▲                          ▲
                         │ implements               │ orchestrates
     ┌───────────────────┴────────────┐   ┌─────────┴───────────────────┐
     │        INFRASTRUCTURE          │   │        APPLICATION          │
     │  Neo4j repositories · Ollama   │   │  exploration · search       │
     │  embedder · transcript reader  │   │  categorization · knowledge │
     │  document source · task runner │   │  cypher · maintenance       │
     └────────────────────────────────┘   └─────────────────────────────┘
                         ▲                          ▲
                         └──────────┬───────────────┘
                                    │ wired by
                         ┌──────────┴───────────┐
                         │   COMPOSITION ROOT   │  src/container.py
                         └──────────┬───────────┘
                                    │ used by
                    ┌───────────────┴────────────────┐
                    │           INTERFACES           │
                    │   http (FastAPI) · cli (argv)  │
                    └───────────────┬────────────────┘
                                    │ serves
                              React client (web/)
```

**Dependencies point inward.** The domain imports nothing from the layers around
it; infrastructure and application both depend on the domain; only the container
knows about all three.

| Layer | Directory | May import | Never imports |
|---|---|---|---|
| Domain | `src/domain/` | stdlib | fastapi, neo4j, requests, `src.*` outside domain |
| Application | `src/application/` | domain | fastapi, neo4j, requests |
| Infrastructure | `src/infrastructure/` | domain, third-party clients | application, interfaces |
| Interfaces | `src/interfaces/` | domain, application, container | infrastructure directly |
| Composition root | `src/container.py` | everything | — |

---

## SOLID, concretely

**Single responsibility.** Cypher lives only in `infrastructure/neo4j_store/`;
HTTP shapes only in `interfaces/http/schemas.py`; naming only in
`domain/presentation.py`. Before, `api.py` did all three in 409 lines.

**Open/closed.** `domain/catalog.py` is the extension seam. Adding a knowledge
type used to mean editing six places — the label-precedence tuple, the `_name()`
if-chain, the knowledge Cypher predicate, the re-category slot table, the colour
map in the HTML, and the legend. Now it is one `NodeType(...)` entry: the API,
the Cypher predicates, the presenter, and the React client all read their
behaviour from the registry, and the client receives it over
`GET /api/meta/node-types`. `tests/test_catalog.py::TestOpenForExtension` adds a
type and asserts the whole chain picks it up.

**Liskov substitution.** Every adapter is interchangeable with a fake. The test
suite runs the production services and routers against in-memory doubles
(`tests/fakes.py`) — 113 tests, no Docker, no network, under a second.

**Interface segregation.** `GraphReadPort`, `GraphWritePort` and `CypherPort` are
three ports even though one Neo4j class implements all three, so a service that
only reads cannot be handed a `wipe()`.

**Dependency inversion.** Services receive collaborators through their
constructors and depend on `Protocol`s. `src/container.py` is the one module that
names concrete classes.

---

## Design patterns in use

| Pattern | Where | Why it earns its place |
|---|---|---|
| Ports & Adapters | `domain/ports.py` + `infrastructure/` | Swapping Neo4j or Ollama touches one adapter |
| Repository | `Neo4jGraphRepository`, `Neo4jKnowledgeRepository` | Services ask for graph fragments, not rows |
| Registry / Catalog | `domain/catalog.py` | One declaration per node type, read by everything |
| Strategy | `LabelCategoryPolicy` vs `KindCategoryPolicy` | "Category" genuinely means two different things |
| Chain of responsibility | `CategoryResolver` | First policy that handles a node wins; a third is a new class |
| Command | `Relabel` / `SetProperty` | Policies *plan*; the repository *executes* — planning stays pure |
| Specification | `ReadOnlyQuery`, `SubgraphSpec` | The rule is stated in the domain, applied at the edge |
| Factory | `create_app()`, `MarkdownNoteFactory` | No import-time side effects; no database on `import` |
| DTO + Mapper | `interfaces/http/schemas.py` + `mappers.py` | Renaming a domain field isn't a breaking API change |
| Composition root | `container.py` | Wiring in one readable place |

---

## Four things worth understanding

### The node catalog is the single source of truth

`src/domain/catalog.py` declares, per node type: the Neo4j label, display name,
colour, shape, size, precedence, which properties supply its title and body,
whether it belongs to the knowledge subgraph (and under what extra filter), and
which properties carry its **title / why / body** slots.

From that one declaration the system derives the Cypher predicate for
`/api/knowledge`, the neighbour-priority `CASE` for expansion, the display name
for every node, the set of re-categorizable labels, and — via
`/api/meta/node-types` — every colour and shape the React client draws. The
client hard-codes no label.

### Re-categorizing is a slot move, not a rename

Every knowledge type expresses the same three slots under different property
names:

| Slot | Fix | Decision | Procedure | Note |
|---|---|---|---|---|
| title | `problem` | `statement` | `task` | `title` |
| why | `rootCause` | `rationale` | `gotchas` | — |
| body | `fix` | `alternatives` | `steps` | `content` |

`SlotMapper` moves content slot-to-slot, converting between string and list
storage. A slot the target has no room for (a Note has no *why*) is parked on a
`carried` property and restored the moment a shape with that slot returns — so
`Fix → Note → Decision → Procedure → Fix` round-trips byte-for-byte. Entities are
a different dimension entirely: their category is the free-form `kind` property,
handled by a separate policy behind the same interface.

### Multi-tenancy is structural, not disciplinary

Neo4j Community serves a single database, so an organization is a property on
every node rather than a database of its own. That model has one well-known
failure: a query that forgets its filter silently returns another tenant's data.
Three things make forgetting hard:

1. **`OrgScope` is the only thing that renders the filter**, and it renders a
   *parameterised* predicate — the id reaches the driver as `$org`, never spliced
   into query text.
2. **Repositories take a scope at construction.** There is no unscoped
   `Neo4jGraphRepository` to write an unfiltered query in.
3. **`Workspace` is the only route to tenant-facing services.** The container
   exposes what is org-agnostic (organizations, the embedder, transcript
   parsing); everything else comes from `container.workspace(org_id)`, which
   cannot be built without an organization. The HTTP layer resolves `X-Org-Id`
   once per request; a missing header is a 400 and an unknown one a 404, before
   any router runs.

Uniqueness is per organization: constraints are composite `(natural key, orgId)`,
because the same session legitimately exists in two tenants. (`NODE KEY` would
fit better but is Enterprise-only; composite uniqueness works in Community.)
Schema lives in `infrastructure/neo4j_store/schema.py` — one owner, because a
constraint created by the provenance loader is enforced against the knowledge
loader too.

**The one gap: ad-hoc Cypher.** The query text is the user's, so tenancy cannot
be enforced *in* it. It is enforced on the way out — nodes from another
organization are dropped before anything is returned. Scalar `rows` are the
residual: a hand-written `RETURN count(*)` still counts across tenants. This is
a workspace-partitioning boundary, not a security boundary; the app has no
authentication, and anyone who can reach the API can switch organizations.

### Renaming survives re-ingestion

Sessions carry a title derived from their transcript, and plenty of them are
useless (`<command-name>/exit</command-name>`); projects carry a name derived
from a directory basename. A rename is stored in a *second* property —
`displayTitle` for a session, `displayName` for a project — never in the derived
one, because the provenance loader runs `SET sess.title = …` on every backfill,
so an override written there would vanish on the next re-ingest. The catalog
lists the override first in that type's `title_props`, which is what makes it
win everywhere at once: canvas labels, result cards, the detail panel and search
results. Clearing it restores the derived title, so "reset to the original"
needs no separate endpoint. `tests/test_renaming.py` asserts the loader never
writes either override property, which is the invariant the whole feature rests
on.

Renaming a project is also deliberately *not* re-grouping it: sessions attach to
`key`, which is derived from the ingested `name`, so a display name is a label
and nothing more.

### A project is a name, not a directory

`:Project` used to be MERGEd on `path`, one node per working directory. That
reads the filesystem as the org chart: the same repository cloned twice becomes
two projects, each holding half the history. Identity is now `key` — the project
name normalised — and the directories are a `paths` list on the node
(`src/domain/projects.py`). The cost is that same-named unrelated directories
group together; the benefit is that a project moving disk, or living in two
places at once, stops fragmenting its own history. `paths` keeps the merge
inspectable either way.

**Manual grouping is a stored override, not a re-derivation.** The name rule is
a guess, so `pinned` — a subset of `paths` — records the directories a human
assigned by hand, and `resolve_key` consults it *before* the rule. That is the
same shape as a rename (`displayTitle` beside `title`): the derived value stays
derived, the decision is stored next to it, and re-ingesting cannot silently
undo a decision. Grouping moves every path of one project onto another and pins
them; ungrouping lifts one path out under a key qualified by its parent
directory, since the plain name is by definition already taken. The planning is
pure (`GroupingPolicy` in `domain/projects.py`) and the repository only executes
the lists it is handed — which is why the interesting cases are unit tests, not
database fixtures.

Existing graphs are migrated in `src/infrastructure/neo4j_store/migrations.py`,
which `ensure_schema` runs on every entry point. Migrations there are
self-detecting and idempotent — they find their work with a query and do nothing
when there is none — so there is no version table to keep honest.

**Caveat:** items sourced from `examples/<org>/*.json` are re-categorized in the graph
only. A later *Reload KB* re-MERGEs the source document under its original label
and recreates the item there. Edit the JSON to make a change permanent.

---

## The client

```
web/src/
  app/            shell, styles
  entities/graph/ the catalog, client side
  features/       one folder per use case (explore, category, cypher, admin)
  widgets/        composed UI (graph canvas, panels, header)
  shared/         api client + types, reusable UI primitives
  store/          Zustand: what the user has accumulated on the canvas
```

**Server state vs client state.** TanStack Query owns anything the server can
re-fetch (fragments, node detail, category options) and handles caching,
retries and invalidation. Zustand owns only what is *not* derivable from any one
request: the accumulated canvas, the selection, the layout mode. They are never
duplicated.

**One module knows Cytoscape exists.** `widgets/graph/cytoscapeAdapter.ts`
translates the store's plain records into elements and reconciles by diffing.
Everything above works with `GraphNode`/`GraphEdge`; swapping the renderer means
rewriting that file and nothing else.

**One module calls `fetch`.** `shared/api/client.ts` turns every failure into an
`ApiError` carrying the server's `detail` and `kind`, so the backend's domain-error
taxonomy survives the network hop and components render one error shape.

---

## Where to make a change

| I want to… | Edit |
|---|---|
| add a knowledge type | `src/domain/catalog.py` — one `NodeType(...)` entry |
| change how an item is titled | that type's `title_props` / `title_prefix` |
| add a category dimension | a new policy in `domain/categories.py`, registered in `default_resolver` |
| make another type renamable | give it a `rename_prop` in the catalog — never the ingester's own field |
| migrate existing data to a new shape | add an idempotent, self-detecting step to `neo4j_store/migrations.py` |
| overrule how projects were grouped | `POST /api/projects/group` / `/ungroup` — stored as pins, so an ingest keeps them |
| change a Cypher query | the repository that owns it, in `infrastructure/neo4j_store/` |
| add an endpoint | a router in `interfaces/http/routers/`, calling an application service |
| add a CLI command | `interfaces/cli/commands.py` + one line in `main.REGISTRY` |
| swap the graph database | write one adapter satisfying the graph ports; change `container.py` |
| change a colour | `src/domain/catalog.py` — the client picks it up on next load |

---

## Running it

```bash
./start.sh                 # containers, client build, API, browser
./start.sh --dev           # + Vite dev server on :5173 with hot reload
pytest                     # 113 tests, no database required
cd web && npm run build    # production client -> web/dist (served by FastAPI)

python -m src.interfaces.cli --help    # every operator command
```

The root scripts (`backfill.py`, `reset.py`, `extract.py`, …) are thin shims over
the same CLI, kept because the documentation and muscle memory point at them.
