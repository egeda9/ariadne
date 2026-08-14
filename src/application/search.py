"""Semantic search over messages.

The ranking rule — literal text matches first, then vector similarity — lives
here rather than in the store, because it is a product decision, not a storage
one. The store just returns nearest neighbours.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..domain.errors import DependencyUnavailableError, NotEmbeddedError, ValidationError
from ..domain.graph import GraphEdge, GraphFragment, GraphNode
from ..domain.ports import EmbeddingPort, VectorIndexPort
from ..domain.presentation import NodePresenter

#: How much of a hit to quote back. Long enough to judge relevance, short enough
#: that a dozen results still fit comfortably in a working context window.
SNIPPET_CHARS = 260


@dataclass(frozen=True, slots=True)
class RecallHit:
    """One result, flattened for a reader rather than for a canvas.

    The graph fragment `search` returns is the right shape for the explorer and
    the wrong shape for anything with a context window: at k=12 it runs to about
    3,000 tokens of nested JSON, most of it structure. This is the same ranking,
    projected down to what a reader actually needs.
    """

    kind: str            # Fix / Decision / Note / Message …
    title: str
    snippet: str
    score: float
    session: str | None = None
    when: str | None = None
    id: str = ""


class SearchService:
    def __init__(
        self,
        embedder: EmbeddingPort,
        index: VectorIndexPort,
        presenter: NodePresenter,
        *,
        default_k: int = 12,
        knowledge_index: VectorIndexPort | None = None,
    ):
        self._embedder = embedder
        self._index = index
        self._presenter = presenter
        self._default_k = default_k
        #: The distilled layer, searched alongside the raw one. Optional so a
        #: caller that only cares about transcripts can leave it out.
        self._knowledge_index = knowledge_index

    def _retrieve(self, query: str, k: int | None) -> tuple[str, int, list]:
        """Query both layers and rank the result. Shared by `search` (which
        builds a canvas fragment) and `recall` (which builds compact text), so
        the two can never disagree about what the best answers are."""
        text = (query or "").strip()
        if not text:
            raise ValidationError("search query is empty")

        limit = k or self._default_k
        try:
            vector = self._embedder.embed(text)
            hits = list(self._index.search(vector, limit))
        except DependencyUnavailableError:
            raise
        except Exception as exc:  # the index may not be built yet
            raise DependencyUnavailableError(
                f"search unavailable — have you run the embedding backfill? ({exc})"
            ) from exc

        # Both layers answer the same question differently: the transcript says
        # what was discussed, the knowledge layer says what was concluded. A
        # conclusion is usually the better answer, so it is searched too — but
        # never at the cost of the transcript results, hence its own budget.
        if self._knowledge_index is not None:
            try:
                hits += list(self._knowledge_index.search(vector, limit))
            except Exception:  # noqa: BLE001
                # Nothing distilled has been embedded yet, or the index is not
                # built. That must not take the message results down with it.
                pass

        # An org with no vectors returns zero hits for *every* query, which is
        # indistinguishable from a genuine miss and sends you looking for the
        # wrong problem. Only asked when there is nothing to show, so the normal
        # path costs nothing.
        if not hits and self._index.count_embedded() == 0:
            pending = self._index.count_pending()
            raise NotEmbeddedError(
                "this organization has no embedded messages yet, so semantic search "
                f"has nothing to match against. {pending} message(s) are waiting — "
                "start the backfill from the menu, or run `python embed_backfill.py "
                "--org <id>`.",
                detail={"pending": pending},
            )

        # Rank before trimming, not after. Each index is queried for `limit`
        # candidates, so the two together can offer twice what was asked for;
        # ordering first is what lets the better layer win a place rather than
        # each layer being guaranteed one.
        #
        # Literal matches lead — they are the words the caller actually typed —
        # then similarity. So a message quoting the query beats a more loosely
        # related conclusion, and among the rest the best match wins whichever
        # layer it came from.
        needle = text.lower()
        hits.sort(key=lambda h: (needle not in (h.text or "").lower(), -h.score))
        return needle, limit, hits[:limit]

    def recall(self, query: str, k: int | None = None) -> tuple[RecallHit, ...]:
        """The same answers as `search`, projected for reading rather than drawing.

        Built for callers that pay per token — a coding agent asking "have I hit
        this before?" — so it returns titles, scores and short quotes instead of
        nodes, edges and full message bodies.
        """
        needle, _limit, hits = self._retrieve(query, k)
        return tuple(self._recall_hit(hit, needle) for hit in hits)

    @staticmethod
    def _recall_hit(hit, needle: str) -> RecallHit:
        text = (hit.text or "").strip()
        props = dict(hit.props)
        if hit.labels:
            kind = next((label for label in hit.labels if label != "Knowledge"), "Knowledge")
            title = str(props.get("title") or props.get("problem") or props.get("statement")
                        or props.get("task") or props.get("id") or kind)
        else:
            kind = "Message"
            title = f"{hit.role}: {text[:60]}" if hit.role else text[:60]

        # Quote around the match when the caller's words appear, so the snippet
        # shows *why* this was returned rather than just how the text opens.
        position = text.lower().find(needle) if needle else -1
        if position > SNIPPET_CHARS // 2:
            start = position - SNIPPET_CHARS // 3
            snippet = "…" + text[start:start + SNIPPET_CHARS]
        else:
            snippet = text[:SNIPPET_CHARS]
        if len(text) > len(snippet.lstrip("…")):
            snippet = snippet.rstrip() + "…"

        return RecallHit(
            kind=kind,
            title=" ".join(title.split())[:120],
            snippet=" ".join(snippet.split()),
            score=round(hit.score, 3),
            session=hit.session_title,
            when=str(props.get("startedAt") or "") or None,
            id=hit.id,
        )

    def search(self, query: str, k: int | None = None) -> GraphFragment:
        needle, _limit, hits = self._retrieve(query, k)
        nodes: list[GraphNode] = []
        edges: list[GraphEdge] = []
        sessions: dict[str, GraphNode] = {}

        for hit in hits:
            direct = needle in (hit.text or "").lower()
            if hit.labels:
                # A knowledge hit keeps its own identity, so a Fix arrives
                # labelled Fix and the canvas colours and renders it as one.
                nodes.append(GraphNode(
                    id=hit.id,
                    labels=hit.labels,
                    props={**dict(hit.props),
                           "score": round(hit.score, 3), "direct": direct},
                    score=round(hit.score, 3),
                    direct=direct,
                ))
                continue
            nodes.append(GraphNode(
                id=hit.id,
                labels=("Message",),
                props={
                    "role": hit.role,
                    "text": hit.text,
                    "session": hit.session_title,
                    "session_id": hit.session_id,
                    "score": round(hit.score, 3),
                    "direct": direct,
                },
                score=round(hit.score, 3),
                direct=direct,
            ))
            if hit.session_node_id:
                sessions.setdefault(hit.session_node_id, GraphNode(
                    id=hit.session_node_id,
                    labels=("Session",),
                    props={"title": hit.session_title, "id": hit.session_id},
                ))
                edges.append(GraphEdge(hit.id, hit.session_node_id, "IN_SESSION"))

        # literal matches first (they are what the user typed), then by score
        nodes.sort(key=lambda n: (not n.direct, -(n.score or 0)))
        return self._presenter.fragment(
            GraphFragment.of(nodes + list(sessions.values()), edges)
        )
