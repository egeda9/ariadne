---
name: recall
description: Search this project's accumulated history — past fixes, decisions, how-tos and conversation transcripts — before designing something new or debugging something that feels familiar. Use when the user references past work ("like we did before", "didn't we fix this?", "what did we decide about X"), when an error resembles one seen before, or before proposing a design in an area with prior history. Also use to check whether a decision has already been made and why.
---

# Recall past work from the knowledge graph

This project indexes its own history — every past AI-assistant conversation plus
the fixes, decisions and how-tos distilled from them — and can search it by
meaning. Querying it takes one command and a few hundred tokens. Repeating a
mistake that was already solved costs far more.

## When to use this

Reach for it **before** you produce an answer, not after:

- The user refers to previous work: *"like last time"*, *"didn't we already fix
  this?"*, *"what did we decide about X?"*
- You are about to design or refactor something in an area that plausibly has
  history — auth, a data pipeline, a deployment, an integration.
- An error message or symptom feels familiar, or is the kind of thing that
  usually has a known cause in a given codebase.
- You are about to say "I'd suggest X" about a decision that may already have
  been made and rejected for a reason.

Skip it for self-contained mechanical work — a rename, a typo, a formatting pass,
a question about code you can just read.

## How to use it

```bash
./py -m src.interfaces.cli ask --org <org> "your question in plain words" -k 8
```

`./py` resolves this checkout's interpreter for you, so the command is the same
whether the virtualenv is in the tree or under `$HOME`. Set `GRAPHRAG_ORG` to
skip `--org`.

Search is **semantic**, so ask in your own words. You do not need the original
phrasing: *"the load kept dying halfway"* will find a message about a connection
timing out. Describing the symptom works better than guessing keywords.

Output is one block per hit — a similarity score, the type (`Fix`, `Decision`,
`Note`, `Message`), a title, and a quote:

```
0.850  Fix: Connecting to SFTP for a supplier could throw and blow up the load
        …the SFTP connect + ListDirectory call ran without exception handling…
```

Over HTTP, if the server is running: `GET /api/recall?q=…&k=8` with an
`X-Org-Id` header. Same ranking, same shape as JSON.

## Reading the results

- **Score above ~0.8** is a strong match and worth reading properly. **Below
  ~0.7** is loosely related — usually noise for a specific question.
- **`Fix` / `Decision` / `Note` beat `Message`.** A conclusion was written down
  deliberately; a message is raw conversation that may have been wrong at the
  time or later reversed.
- **Cite what you use.** If you act on a recalled item, say so — "we hit this in
  a previous session: the SFTP connect wasn't wrapped in try/catch". The point is
  for the user to see the continuity, and to be able to correct you if the
  recalled item is stale.
- **Nothing found is a real answer.** Say so and move on. Do not pad the response
  with loosely-related hits, and do not treat an empty result as proof that
  nothing was ever done — the history may simply not be indexed yet (see below).

## When it can't answer

If the command reports that the organization has no embedded messages, the
history exists but has not been indexed for search yet. Tell the user, and point
them at **Embed messages for search** in the app's ⋯ menu, or
`python embed_backfill.py --org <org>`. Don't silently return nothing.

Coverage can also be partial — a long history indexes newest-first over several
hours. A miss on old work may mean "not indexed yet" rather than "never
happened", so avoid asserting that something has no precedent.
