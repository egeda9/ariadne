# How GraphRAG works — loading and searching

A plain-language guide. No commands, no code. If you want the technical setup,
see [../README.md](../README.md).

---

## The problem it solves

Every conversation you have with an AI coding assistant contains hard-won
knowledge: why you chose an approach, how a system actually fits together, the
mistake that cost you an afternoon. Today that sits in files you never open
again. When you start a new conversation, it's gone.

GraphRAG reads that history and turns it into something you can **search by
meaning** — not by keyword. Ask "why did the SFTP load keep failing" and you get
the answer, even if nobody ever wrote the word "SFTP" in that sentence.

---

## Two kinds of information

This is the one idea worth understanding. Everything else follows from it.

**1. The record — what was said.**
Every message from every conversation, stored word for word. Large (tens of
thousands of messages), complete, and never edited. This is the evidence.

**2. The conclusions — what it meant.**
A much smaller set of durable items: a bug and how it was fixed, a decision and
why, a how-to, a note you wrote yourself. Perhaps a few dozen items, each one
worth more than a thousand messages.

Think of the record as the meeting transcript, and the conclusions as the
minutes. **Both are searchable.** When you search, conclusions tend to rise to
the top, because a conclusion is usually the answer you wanted.

---

## Organizations: keeping work separate

Everything belongs to an **organization** — a client, a product, a team. Pick one
in the header, and every screen, every load and every search applies only to it.

There is no "all organizations" view, deliberately. One client's history should
never appear in another client's search results.

---

## Getting information in

There are four ways to put information into an organization. They go to
different places and behave differently.

### Load transcripts
**What it does:** reads your local AI-assistant conversation history (Claude Code, Codex) and imports
every project, conversation and message.

**Use it when:** setting up an organization, or picking up conversations you've
had since last time.

**Good to know:** it only ever adds. Running it twice does not create
duplicates — existing conversations are updated in place. This is the everyday
action, and it is safe.

### Embed messages for search
**What it does:** the step that actually makes searching possible. It reads each
message and works out its *meaning*, storing that meaning as a mathematical
fingerprint.

**Use it when:** after loading transcripts. Until this runs, **search finds
nothing** — the messages are there, but nothing can compare them to your
question.

**Good to know:** this is the slow one — roughly two seconds per message, so a
large history takes hours. It runs in the background; you can close the window
and keep working. Your most recent conversations are done first, so search
becomes useful long before it finishes. It's safe to stop and restart — it picks
up exactly where it left off. Nothing is sent over the internet; it all happens
on your machine.

### Load a .md file
**What it does:** takes a document you wrote — a runbook, a summary, meeting
notes — and files it as a note.

**Use it when:** you have knowledge that never appeared in a conversation.

**Good to know:** notes are searched alongside everything else.

### Reload curated documents
**What it does:** re-applies a folder of prepared documents belonging to this
organization.

**Use it when:** you maintain a hand-written set of facts for a client and want
to refresh it.

**Good to know:** each organization has its own folder. A new organization has
none, and that's normal — it starts empty rather than inheriting someone else's
documents.

### And one that reads rather than writes: Extract
Found on the **Knowledge** screen when an organization has no conclusions yet.
It asks Claude to read your conversations and write down the fixes, decisions and
how-tos it finds.

**Good to know:** this is the only feature that sends anything outside your
machine, and the only one that costs money — roughly one request per
conversation. It requires a key to be configured, tells you how many
conversations it would read before it starts, and defaults to a small batch so
you can judge the quality before committing to hundreds.

---

## Getting information out

### Search — by meaning
Type a question in the box at the top. It compares the *meaning* of your question
against the meaning of every message and every conclusion, and returns the
closest matches ranked by similarity, with exact wording matches promoted.

You do not need the right keywords. "The load kept dying halfway" will find a
conversation about a connection timing out.

**What it searches:** messages that have been embedded, *and* every conclusion —
both at once, ranked against each other. A written-up fix and a raw message
compete on equal terms, and whichever answers your question better appears first.
In practice conclusions often win, which is the point of having them.

**What it won't find:** anything not yet embedded. If an organization has no
embeddings at all, search says so and offers to fix it, rather than pretending
there were no results.

**How results are ordered:** anything containing your exact words comes first,
because that is what you literally asked for. Everything after that is ordered by
how close it is in meaning.

Very short messages are left out on purpose — things like "done" or "OK" are
noise, and including them would push real answers down the list.

### Knowledge — browse the conclusions
Shows every conclusion in the organization on one canvas, with the connections
between them. Use it to see what is known, rather than to answer a specific
question.

### Projects — browse the record
Your starting point. Click any item to expand what it connects to: a project
opens into its conversations, a conversation into its messages and the files it
touched. Good for following a trail when you know roughly where to start.

---

## A typical first hour

1. **Create an organization** for the work you care about.
2. **Load transcripts** — a few minutes; you now have the full record.
3. **Embed messages for search**, choosing the most recent conversations first.
   Go and do something else. Recent work becomes searchable within the hour.
4. **Search** for something you remember dealing with. You should find it even
   with vague wording.
5. Optionally **Extract**, on a small batch, to see whether the written-up
   conclusions are worth having.

---

## What it does not do

Being clear about the edges:

- **It does not watch for new conversations.** You load them when you want them.
- **It does not answer questions in prose.** It finds the messages and
  conclusions that answer them; you read them. There is no chat box.
- **It does not merge organizations,** and there is no cross-organization search.
- **Search quality depends on what's embedded.** Half-embedded means half-searchable.

---

## Glossary

The words you'll meet in the interface, in plain terms.

**Embedding**
A list of numbers that captures what a piece of text *means*. Two texts about the
same idea get similar numbers, even with no words in common — "the load kept
dying halfway" and "the connection timed out during import" land close together.
That's what makes search work by meaning instead of by keyword. Producing them is
the slow step: about two seconds per message, done once per message, on your own
machine.

*Why it matters:* a message with no embedding is invisible to search. It's in the
system, you can browse to it, but no question will surface it.

**Ollama**
A program that runs AI models on your own computer instead of calling a service
over the internet. Here it runs one small model whose only job is turning text
into the meaning-fingerprints described above. It's why the embedding step is
free and private: your conversations are never sent anywhere to be indexed. It
also explains why the step is slow — the work is done by your CPU, not by
someone else's datacentre.

**Index**
A lookup structure that makes finding things fast. Without one, answering a
question means comparing it to every message one at a time; with one, the
database jumps to the near matches directly. There are two here — one over your
messages, one over your conclusions — which is why both can be searched at once.

*Why it matters:* it's built automatically. You never manage it, but it's the
reason search returns in a moment rather than a minute.

**Semantic search**
Searching by meaning rather than by exact words. You describe what you're after
in your own words; it returns the closest matches. The opposite is keyword
search, which only finds the literal string you typed.

**Similarity score**
How close a result is to your question, from 0 to 1. Above roughly 0.8 is a
strong match; below 0.7, loosely related. Results are ordered by this, so the
first few are the ones worth reading.

**Graph**
Storing information as things and the connections between them, rather than as
rows in a table. A conversation connects to its project, its messages, the files
it touched and the conclusions drawn from it. That's what lets you click one item
and follow the trail outward.

**Node**
One thing in the graph: a conversation, a message, a file, a fix, a note. What
you click on.

**Organization**
The boundary around a body of work — a client, a product, a team. Every load and
every search applies to exactly one, and nothing crosses between them.

**Transcript**
The saved record of one conversation with an AI assistant, as a file on your
machine. What "Load transcripts" reads.

**Backfill**
Catching up on work that hasn't been done yet — going through everything not yet
embedded and embedding it. It's resumable: stop it, restart it, and it continues
from where it stopped rather than starting over.

**Extraction**
Having Claude read a conversation and write down the durable conclusions in it —
the fixes, decisions and how-tos. The one feature that sends text off your
machine, and the one that costs money.

---

## Where your data lives

Everything is on your own machine: the database runs locally, and the
meaning-fingerprints are computed locally by a model that runs on your hardware.
No conversation content is sent anywhere.

The single exception is **Extract**, which sends conversation text to Claude to
be summarised. It is off unless you configure a key, and it never runs on its
own.
