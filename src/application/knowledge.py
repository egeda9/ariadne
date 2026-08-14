"""Getting knowledge *into* the graph: curated documents and Markdown notes."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping

from ..domain.errors import ValidationError
from ..domain.graph import LoadStats
from ..domain.ports import DocumentSourcePort, KnowledgeWritePort


@dataclass(frozen=True, slots=True)
class NoteIngested:
    id: str
    title: str
    stats: LoadStats


@dataclass(frozen=True, slots=True)
class Recorded:
    """One knowledge item written back, and whether it is searchable yet."""

    id: str
    kind: str
    title: str
    stats: LoadStats
    embedded: bool = False


@dataclass(frozen=True, slots=True)
class CuratedReloaded:
    """A reload, and the folder it read.

    The folder is part of the result because it is per-organization: "loaded
    nothing" is only actionable if you can see which directory was empty.
    """

    stats: LoadStats
    location: str
    files: int = 0


class MarkdownNoteFactory:
    """Builds a knowledge document from a Markdown file (Factory).

    Isolated from the service so the "what makes a note" rules — the title is
    the first heading, the id is a slug of the filename — can be unit-tested and
    reused by both the upload endpoint and the CLI.
    """

    def __init__(self, max_chars: int = 20_000):
        self._max_chars = max_chars

    @staticmethod
    def _slug(stem: str) -> str:
        return re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-") or "note"

    @staticmethod
    def _title(content: str, fallback: str) -> str:
        for line in content.splitlines():
            match = re.match(r"#\s+(.+)", line.strip())
            if match:
                return match.group(1).strip()
        return fallback

    def build(self, filename: str, content: str) -> tuple[str, Mapping[str, Any]]:
        name = (filename or "").strip()
        if not name.lower().endswith(".md"):
            raise ValidationError("only .md files are accepted")
        if not (content or "").strip():
            raise ValidationError("file is empty")

        stem = name.rsplit("/", 1)[-1][:-3]
        note_id = "note-" + self._slug(stem)
        title = self._title(content, stem)
        document = {
            "source": f"md:{stem}.md",
            "notes": [{
                "id": note_id,
                "title": title,
                "content": content[: self._max_chars],
                "path": name,
            }],
        }
        return title, document


class RecordFactory:
    """Builds a knowledge document from what an agent observed (Factory).

    Ids are generated here rather than accepted from the caller. An agent asked
    to invent one will reuse `fix-1` across unrelated findings and silently
    overwrite earlier work — the loader MERGEs on id, so a collision is a lost
    item, not an error.
    """

    #: kind -> the document key the loader reads. Written out because naive
    #: pluralisation gives "fixs", and the loader ignores keys it does not
    #: recognise — so the mistake reported success while writing nothing.
    KIND_KEYS = {
        "fix": "fixes",
        "decision": "decisions",
        "procedure": "procedures",
        "note": "notes",
    }
    KINDS = tuple(KIND_KEYS)

    def __init__(self, clock=None):
        # Injected so a test can assert on the generated id.
        self._clock = clock or (lambda: __import__("time").time())

    def _new_id(self, kind: str, title: str) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")[:40] or kind
        # Time-suffixed: two findings with the same title are two findings.
        stamp = format(int(self._clock() * 1000) % 0xFFFFFFF, "x")
        return f"{kind}-{slug}-{stamp}"

    def build(self, kind: str, fields: Mapping[str, Any],
              session_id: str | None = None) -> tuple[str, str, Mapping[str, Any]]:
        """Returns (id, title, document)."""
        if kind not in self.KINDS:
            raise ValidationError(
                f"unknown kind '{kind}' — expected one of {', '.join(self.KINDS)}"
            )
        title = str(fields.get("title") or "").strip()
        if not title:
            raise ValidationError("a title is required — it is how the item is found later")

        item_id = self._new_id(kind, title)
        shapes = {
            "fix": lambda f: {
                "problem": title, "root_cause": f.get("root_cause") or "",
                "fix": f.get("detail") or "", "status": f.get("status") or "resolved",
                "files": list(f.get("files") or []),
            },
            "decision": lambda f: {
                "statement": title, "rationale": f.get("detail") or "",
                "alternatives": list(f.get("alternatives") or []),
            },
            "procedure": lambda f: {
                "task": title, "steps": list(f.get("steps") or []),
                "gotchas": list(f.get("gotchas") or []),
            },
            "note": lambda f: {"title": title, "content": f.get("detail") or ""},
        }
        item = {"id": item_id, **shapes[kind](fields)}
        if session_id:
            item["session_id"] = session_id
        return item_id, title, {
            # Marks provenance: distinguishes agent-written items from the
            # curated folder and from Claude extraction.
            "source": f"agent:{kind}",
            self.KIND_KEYS[kind]: [item],
        }


class KnowledgeService:
    def __init__(
        self,
        writer: KnowledgeWritePort,
        documents: DocumentSourcePort,
        notes: MarkdownNoteFactory,
        records: "RecordFactory | None" = None,
        embed=None,
    ):
        self._writer = writer
        self._documents = documents
        self._notes = notes
        self._records = records or RecordFactory()
        #: Callable returning how many items it embedded. Optional so the
        #: service still works where there is no embedder to hand.
        self._embed = embed

    def reload_curated(self) -> CuratedReloaded:
        """Re-apply this organization's curated documents. Idempotent."""
        stats = LoadStats()
        files = 0
        for _name, document in self._documents.documents():
            files += 1
            stats = stats.merge(self._writer.load(document))
        return CuratedReloaded(
            stats=stats,
            location=getattr(self._documents, "location", "the knowledge base"),
            files=files,
        )

    def record(self, kind: str, fields: Mapping[str, Any],
               session_id: str | None = None) -> "Recorded":
        """Write one observation into the knowledge layer, and make it findable.

        Embedding happens here rather than being left to the next backfill.
        Knowledge written but not embedded is invisible to search — the item
        would sit in the graph looking recorded while no question could ever
        surface it, which is the least useful possible outcome for a memory.
        It is a single item, so the cost is one embedding call.
        """
        item_id, title, document = self._records.build(kind, fields, session_id)
        stats = self._writer.load(document)
        if not stats.total:
            # The loader skips document keys it does not recognise rather than
            # rejecting them, so a shape mistake here is silent. Refuse to
            # report a write that did not happen — "recorded" has to mean it.
            raise ValidationError(
                f"nothing was written for kind '{kind}' — the document shape was not "
                "recognised by the loader"
            )
        embedded = False
        if self._embed is not None:
            try:
                embedded = self._embed() > 0
            except Exception:  # noqa: BLE001 - the write already succeeded
                embedded = False
        return Recorded(id=item_id, kind=kind, title=title, stats=stats, embedded=embedded)

    def ingest_markdown(self, filename: str, content: str) -> NoteIngested:
        title, document = self._notes.build(filename, content)
        stats = self._writer.load(document)
        return NoteIngested(id=document["notes"][0]["id"], title=title, stats=stats)
