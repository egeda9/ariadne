"""Embedding backfill — the batch job behind semantic search."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from ..domain.errors import DependencyUnavailableError
from ..domain.ports import EmbeddingPort, VectorIndexPort

Progress = Callable[[str], None]


@dataclass(frozen=True, slots=True)
class EmbeddingReport:
    dimensions: int
    embedded: int
    skipped: int
    remaining: int


class EmbeddingBackfillService:
    """Embeds messages that don't have a vector yet.

    Idempotent and resumable by construction: the store decides what is pending,
    so an interrupted run simply continues, and a message that keeps failing is
    flagged rather than retried forever.

    Batches are small deliberately. Vectors reach the store only when a batch
    completes, so a large batch means a progress display that sits still for
    minutes and a crash that throws away more work than it needs to. At roughly
    two seconds a message, 50 is about two minutes of visible progress.
    """

    def __init__(self, embedder: EmbeddingPort, index: VectorIndexPort, *, batch: int = 50,
                 tolerate: int = 5, pause: float = 15.0):
        self._embedder = embedder
        self._index = index
        self._batch = batch
        #: consecutive batch failures before a run is considered lost
        self._tolerate = tolerate
        #: seconds to wait before retrying after the embedder goes quiet
        self._pause = pause

    def run(
        self,
        limit: int | None = None,
        batch: int | None = None,
        progress: Progress | None = None,
        sessions: int | None = None,
    ) -> EmbeddingReport:
        say = progress or (lambda _m: None)
        batch = batch or self._batch

        probe = self._embedder.embed("probe")
        self._index.ensure_index(len(probe))
        say(f"vector index ready (dim={len(probe)}, model={self._embedder.model})")

        total = self._index.count_pending(sessions)
        target = min(total, limit) if limit else total
        scope = f" across the {sessions} most recent session(s)" if sessions else ""
        say(f"{total} messages pending{scope}; processing {target}")

        embedded = skipped = 0
        stalls = 0
        while embedded + skipped < target:
            rows = self._index.pending(
                limit=min(batch, target - embedded - skipped), sessions=sessions
            )
            if not rows:
                break
            vectors: list[dict] = []
            interrupted: Exception | None = None
            for node_id, text in rows:
                try:
                    vectors.append({"id": node_id, "vec": self._embedder.embed(text)})
                    embedded += 1
                    stalls = 0
                except DependencyUnavailableError as exc:
                    # Ollama being briefly unwell is not Ollama being absent, and
                    # this job runs unattended for hours. Dying on a single 500
                    # was losing whole overnight runs at 14%. Stop the batch,
                    # keep what it already produced, and come back to the rest —
                    # nothing was marked, so the next pass picks it up. A missing
                    # model still fails immediately, on the probe above.
                    interrupted = exc
                    break
                except Exception as exc:
                    self._index.mark_failed(node_id)  # poison input — don't stall reruns
                    skipped += 1
                    say(f"skipped a message after retries: {exc}")
                if embedded and embedded % 100 == 0:
                    say(f"embedded {embedded}/{target}")
            if vectors:
                self._index.store(vectors)
            if interrupted is not None:
                stalls += 1
                if stalls >= self._tolerate:
                    say(f"giving up after {stalls} consecutive failures — {interrupted}")
                    raise interrupted
                say(f"embedder unavailable ({interrupted}); "
                    f"retrying in {self._pause}s [{stalls}/{self._tolerate}]")
                time.sleep(self._pause)

        return EmbeddingReport(
            dimensions=len(probe),
            embedded=embedded,
            skipped=skipped,
            remaining=self._index.count_pending(sessions),
        )
