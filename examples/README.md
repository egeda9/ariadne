# Curated knowledge documents

One folder per organization: `examples/<org id>/*.json`.

`Reload curated documents` (and `Reset`) read **only** the active organization's
folder. That is deliberate. Both actions used to read one shared folder, which
meant every organization you created was seeded with whatever the checkout
happened to ship — so a new tenant came up already holding another one's
knowledge, and `Reset` put it back every time you tried to clear it.

An organization with no folder here simply has no curated documents. That is a
normal state, not an error: knowledge can also arrive from a Markdown upload, or
from Claude reading your sessions (see Phase 3 in the main README).

```
examples/
  default/          # the bundled sample documents — a small fictional pipeline
    pipeline_map.json       # entities + typed facts (the architecture layer)
    coverage_finding.json   # queries + findings that cite them (the evidence layer)
    import_fix.json         # one fix, as `record_fix` would write it
  <your org>/       # create this yourself; anything valid here loads into that org
```

To copy the samples into another organization, copy the files — the point of the
per-org layout is that this is a decision you make, not one the app makes for you:

```bash
mkdir -p examples/<org id> && cp examples/default/*.json examples/<org id>/
```

The document format is the same one `capture.py` accepts and the same shape the
Claude extractor emits — see `src/infrastructure/neo4j_store/knowledge_repository.py`.
