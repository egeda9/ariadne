"""Ollama embeddings (`EmbeddingPort`).

Local by design: the transcripts never leave the machine. A missing model is a
configuration problem, not a transient one, so it fails immediately with the
command that fixes it instead of being retried.
"""
from __future__ import annotations

import time
from typing import Sequence

import requests

from ..domain.errors import DependencyUnavailableError
from .config import OllamaSettings


#: nomic-embed-text processes 2048 tokens at once. 4000 characters of dense
#: text (code, JSON, logs — most of a transcript) comes to ~2080 tokens, which
#: the server rejects outright. Anything past the limit is discarded by the
#: model anyway, so a smaller cap costs no quality and avoids the cliff.
MAX_CHARS = 2400

#: Below this there is nothing left to salvage by halving the input again.
MIN_CHARS = 200


class TextTooLargeError(Exception):
    """This one input cannot be embedded, however many times we ask.

    Deliberately *not* a `DependencyUnavailableError`: the backfill treats that
    as "the embedder is down" and stops the whole run, which is how a single
    oversized message used to kill an eight-hour job. This is a bad input, and
    the caller should set it aside and carry on.
    """


class OllamaEmbedder:
    def __init__(self, settings: OllamaSettings, session: requests.Session | None = None):
        self._base = settings.url.rstrip("/")
        self.model = settings.model
        self._retries = settings.retries
        self._timeout = settings.timeout
        self._http = session or requests.Session()

    def embed(self, text: str) -> Sequence[float]:
        last: Exception | None = None
        payload = text[:MAX_CHARS]
        # Shrinking an oversized input is not a retry: it is a different, smaller
        # request. Counting it against the retry budget meant a long message ran
        # out of attempts before it ever got small enough to accept.
        attempts = 0
        while True:
            try:
                response = self._http.post(
                    f"{self._base}/api/embeddings",
                    json={"model": self.model, "prompt": payload},
                    timeout=self._timeout,
                )
                if response.status_code == 404:
                    raise DependencyUnavailableError(
                        f"Ollama model '{self.model}' is not pulled. Run once:\n"
                        f"  docker exec -it graphrag-ollama ollama pull {self.model}"
                    )
                if response.status_code == 500 and "too large" in response.text:
                    # Token count isn't knowable from character count — the ratio
                    # depends entirely on the text. Halve and retry rather than
                    # lose the message: the first 1200 characters of a long tool
                    # dump still say what it was about.
                    if len(payload) > MIN_CHARS:
                        payload = payload[: len(payload) // 2]
                        continue
                    raise TextTooLargeError(
                        f"still too large for {self.model} at {len(payload)} chars"
                    )
                response.raise_for_status()
                return response.json()["embedding"]
            except (DependencyUnavailableError, TextTooLargeError):
                raise
            except requests.exceptions.RequestException as exc:
                last = exc
                attempts += 1
                if attempts >= self._retries:
                    break
                time.sleep(1.5 * attempts)  # transient — back off and retry
        raise DependencyUnavailableError(
            f"Ollama did not respond after {self._retries} attempts: {last}"
        )
