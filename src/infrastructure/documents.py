"""`DocumentSourcePort` — the curated knowledge base on disk (`examples/*.json`)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..domain.errors import ValidationError


class JsonDocumentSource:
    def __init__(self, directory: Path, pattern: str = "*.json"):
        self._directory = Path(directory)
        self._pattern = pattern

    @property
    def location(self) -> str:
        """Named in the result, so "nothing loaded" says *where* it looked."""
        return str(self._directory)

    def documents(self) -> Iterable[tuple[str, Mapping[str, Any]]]:
        for path in sorted(self._directory.glob(self._pattern)):
            try:
                yield path.name, json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise ValidationError(f"{path.name} is not valid JSON: {exc}") from exc
