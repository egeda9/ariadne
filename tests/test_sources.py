"""Multi-agent transcript ingestion.

The Codex fixtures below are *synthetic* — no Codex installation was available
when the parser was written, so these prove the parser handles the shapes it
claims to, not that those shapes match a real rollout file. `sniff()` is the
tool for checking that against real data.
"""
from __future__ import annotations

import json

import pytest

from src.infrastructure.config import Settings
from src.infrastructure.transcripts.codex import CodexSource, parse_file, sniff
from src.infrastructure.transcripts.sources import CompositeTranscriptSource, SourceReport
from src.infrastructure.transcripts.windsurf import WindsurfSource


def write(path, lines):
    path.write_text("\n".join(json.dumps(line) for line in lines), encoding="utf-8")
    return path


class FakeSource:
    def __init__(self, agent, sessions=None, messages=(), fail=None, ok=True):
        self.agent = agent
        self._sessions = sessions or {}
        self._messages = list(messages)
        self._fail = fail
        self._ok = ok
        self.files_read = len(self._messages)
        self.unparsed_lines = 0

    def available(self):
        return self._ok

    def describe(self):
        return f"{self.agent} fixture"

    def read(self):
        if self._fail:
            raise RuntimeError(self._fail)
        return self._sessions, self._messages


class TestComposite:
    def test_merges_every_available_source(self):
        composite = CompositeTranscriptSource([
            FakeSource("claude-code", {"a": object()}, ["m1", "m2"]),
            FakeSource("codex", {"b": object()}, ["m3"]),
        ])
        sessions, messages = composite.read()

        assert set(sessions) == {"a", "codex:b"}
        assert len(messages) == 3

    def test_namespaces_ids_so_agents_cannot_collide(self):
        """Two tools can mint the same session id; merging them would splice
        unrelated conversations into one thread."""
        composite = CompositeTranscriptSource([
            FakeSource("claude-code", {"shared": "claude"}, ["m1"]),
            FakeSource("codex", {"shared": "codex"}, ["m2"]),
        ])
        sessions, _ = composite.read()

        assert sessions["shared"] == "claude"      # Claude keeps bare ids
        assert sessions["codex:shared"] == "codex"

    def test_skips_sources_with_nothing_to_read(self):
        composite = CompositeTranscriptSource([
            FakeSource("claude-code", {"a": 1}, ["m"]),
            FakeSource("codex", ok=False),
        ])
        sessions, _ = composite.read()

        assert set(sessions) == {"a"}
        assert [r.agent for r in composite.reports] == ["claude-code"]

    def test_one_broken_source_does_not_sink_the_others(self):
        """Losing Codex history should not cost you Claude's."""
        composite = CompositeTranscriptSource([
            FakeSource("claude-code", {"a": 1}, ["m1", "m2"]),
            FakeSource("codex", fail="disk on fire"),
        ])
        sessions, messages = composite.read()

        assert len(sessions) == 1 and len(messages) == 2
        failed = next(r for r in composite.reports if r.agent == "codex")
        assert failed.error == "disk on fire"
        assert failed.healthy is False

    def test_describe_names_the_active_sources(self):
        composite = CompositeTranscriptSource([
            FakeSource("claude-code", {"a": 1}, ["m"]),
            FakeSource("codex", ok=False),
        ])
        assert "claude-code" in composite.describe()
        assert "codex" not in composite.describe()

    def test_describe_is_explicit_when_there_is_nothing(self):
        composite = CompositeTranscriptSource([FakeSource("codex", ok=False)])
        assert composite.describe() == "no transcript sources found"


class TestSourceReport:
    def test_a_source_that_read_files_but_produced_nothing_is_unhealthy(self):
        """The whole point: silence and success must look different."""
        assert SourceReport("codex", files_read=12, messages=0).healthy is False
        assert SourceReport("codex", files_read=0, messages=0).healthy is True
        assert SourceReport("codex", files_read=12, messages=40).healthy is True


class TestCodexParser:
    def test_reads_a_plausible_rollout(self, tmp_path):
        path = write(tmp_path / "rollout-01.jsonl", [
            {"type": "session_meta", "session_id": "sess-9", "cwd": "/repo/app"},
            {"type": "message", "role": "user", "content": "add retries to the client",
             "timestamp": "2026-05-01T10:00:00Z"},
            {"type": "message", "role": "assistant",
             "content": [{"type": "output_text", "text": "Added a retry loop."}],
             "timestamp": "2026-05-01T10:00:09Z"},
        ])
        session, messages, unparsed = parse_file(path, 20_000)

        assert unparsed == 0
        assert session.id == "sess-9"
        assert session.agent == "codex"
        assert session.cwd == "/repo/app"
        assert session.title == "add retries to the client"
        assert [m.role for m in messages] == ["user", "assistant"]
        assert messages[1].text == "Added a retry loop."
        assert all(m.agent == "codex" for m in messages)
        assert messages[1].parent_uuid == messages[0].uuid  # thread is linked

    def test_handles_nested_and_string_content_alike(self, tmp_path):
        path = write(tmp_path / "r.jsonl", [
            {"type": "message", "role": "user", "content": "plain"},
            {"type": "message", "role": "user",
             "content": [{"type": "input_text", "text": "block"}]},
            {"type": "response_item",
             "payload": {"role": "assistant", "content": {"text": "nested"}}},
        ])
        _session, messages, unparsed = parse_file(path, 20_000)

        assert [m.text for m in messages] == ["plain", "block", "nested"]
        assert unparsed == 0

    def test_counts_lines_it_cannot_read(self, tmp_path):
        """A format change must surface as a number, not as an empty import."""
        path = tmp_path / "r.jsonl"
        path.write_text(
            '{"type": "message", "role": "user", "content": "ok"}\n'
            "not json at all\n"
            '{"type": "message", "surprise": true}\n',
            encoding="utf-8",
        )
        _session, messages, unparsed = parse_file(path, 20_000)

        assert len(messages) == 1
        assert unparsed == 2

    def test_metadata_lines_are_not_counted_as_failures(self, tmp_path):
        path = write(tmp_path / "r.jsonl", [
            {"type": "session_meta", "session_id": "s"},
            {"type": "token_count", "tokens": 91},
            {"type": "message", "role": "user", "content": "hello there"},
        ])
        _session, messages, unparsed = parse_file(path, 20_000)
        assert len(messages) == 1
        assert unparsed == 0

    def test_a_file_with_no_conversation_yields_no_session(self, tmp_path):
        path = write(tmp_path / "r.jsonl", [{"type": "session_meta", "session_id": "s"}])
        session, messages, _ = parse_file(path, 20_000)
        assert session is None and messages == []

    def test_truncates_at_the_configured_limit(self, tmp_path):
        path = write(tmp_path / "r.jsonl", [
            {"type": "message", "role": "user", "content": "x" * 500},
        ])
        _session, messages, _ = parse_file(path, 100)
        assert messages[0].text.startswith("x" * 100)
        assert messages[0].text.endswith("…[truncated]")


class TestSniff:
    def test_reports_how_much_it_understands(self):
        lines = [
            json.dumps({"type": "message", "role": "user", "content": "a"}),
            json.dumps({"type": "token_count", "n": 1}),
            "garbage",
        ]
        assert sniff(lines) == {"lines": 3, "recognised": 1}

    def test_an_unrecognised_format_scores_zero(self):
        """Which is the signal to adjust the field accessors."""
        lines = [json.dumps({"speakerName": "you", "body": "hi"})]
        assert sniff(lines)["recognised"] == 0


class TestCodexSource:
    def test_is_unavailable_without_a_directory(self, tmp_path):
        source = CodexSource(Settings(), directory=str(tmp_path / "nope"))
        assert source.available() is False
        assert "not found" in source.describe()

    def test_reads_a_directory_tree(self, tmp_path):
        nested = tmp_path / "2026" / "05" / "01"
        nested.mkdir(parents=True)
        write(nested / "rollout-a.jsonl", [
            {"type": "message", "role": "user", "content": "first task"},
        ])
        source = CodexSource(Settings(), directory=str(tmp_path))

        assert source.available() is True
        sessions, messages = source.read()
        assert len(sessions) == 1 and len(messages) == 1
        assert source.files_read == 1


class TestWindsurf:
    def test_is_reported_as_unsupported_rather_than_hidden(self):
        source = WindsurfSource(Settings())
        assert source.supported is False
        assert source.available() is False
        assert "not transcript files" in source.reason

    def test_reading_explains_itself_instead_of_returning_nothing(self):
        from src.domain.errors import ValidationError

        with pytest.raises(ValidationError, match="schema has not been confirmed"):
            WindsurfSource(Settings()).read()

    def test_probe_reports_where_it_looked(self, tmp_path):
        result = WindsurfSource(Settings(), directory=str(tmp_path)).probe()
        assert result["agent"] == "windsurf"
        assert str(tmp_path) in result["searched"]
