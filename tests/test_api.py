"""The HTTP contract, served by the real app over fake adapters.

Every request below goes through the production routers, services, policies and
presenter. Only the edges of the system — Neo4j, Ollama, the filesystem — are
substituted, which is exactly the boundary the ports draw.
"""
from __future__ import annotations

import pytest

from src.domain.errors import DependencyUnavailableError
from src.domain.graph import SearchHit


class TestMeta:
    def test_ships_the_catalog_to_the_client(self, client):
        body = client.get("/api/meta/node-types").json()

        labels = [t["label"] for t in body["nodeTypes"]]
        assert "Fix" in labels and "Entity" in labels
        assert body["categories"] == ["Fix", "Decision", "Procedure", "Note"]
        assert "IN_SESSION" in body["structuralEdges"]

        by_label = {t["label"]: t for t in body["nodeTypes"]}
        assert by_label["Fix"]["color"].startswith("#")
        assert by_label["Fix"]["recategorizable"] is True
        assert by_label["Finding"]["recategorizable"] is False

        # editableCategory is answered by the real resolver, so the client can
        # hide the control (and skip the request) where it can never apply.
        assert by_label["Fix"]["editableCategory"] is True
        assert by_label["Entity"]["editableCategory"] is True   # via `kind`
        assert by_label["Message"]["editableCategory"] is False
        assert by_label["Finding"]["editableCategory"] is False
        assert by_label["Session"]["editableCategory"] is False

        # what may be renamed — and which property holds the override — comes
        # from the catalog, so the client never checks a label
        assert by_label["Session"]["renamable"] is True
        assert by_label["Session"]["renameProp"] == "displayTitle"
        assert by_label["Project"]["renamable"] is True
        assert by_label["Project"]["renameProp"] == "displayName"
        assert by_label["Message"]["renamable"] is False
        assert by_label["Message"]["renameProp"] is None


class TestReads:
    def test_seed_returns_projects(self, client):
        body = client.get("/api/seed").json()
        assert {n["type"] for n in body["nodes"]} == {"Project"}
        assert {n["name"] for n in body["nodes"]} == {"repo", "billing"}

    def test_knowledge_excludes_file_entities(self, client):
        body = client.get("/api/knowledge").json()
        ids = {n["id"] for n in body["nodes"]}

        assert {"fix-1", "note-1", "entity-1", "finding-1"} <= ids
        assert "entity-file" not in ids  # provenance, not knowledge
        assert "project-1" not in ids

    def test_node_detail_includes_degree_and_display_name(self, client):
        body = client.get("/api/node", params={"id": "fix-1"}).json()
        assert body["degree"] == 1
        assert body["type"] == "Fix"
        assert body["name"].startswith("Fix: ")

    def test_missing_node_is_a_404_with_a_typed_error(self, client):
        response = client.get("/api/node", params={"id": "nope"})
        assert response.status_code == 404
        assert response.json()["kind"] == "NotFoundError"

    def test_expand_returns_neighbours(self, client):
        body = client.get("/api/expand", params={"id": "fix-1"}).json()
        assert [n["id"] for n in body["nodes"]] == ["entity-1"]
        assert body["edges"][0]["type"] == "TOUCHES"


class TestSessionOverview:
    """The stored title is a 70-character prefix; this is the rest."""

    def test_summarises_a_session(self, client):
        body = client.get("/api/session", params={"id": "session-1"}).json()

        assert body["name"] == "Investigate the SFTP blowup"
        assert body["openingAsk"].startswith("Please debug")
        assert (body["messages"], body["userMessages"], body["assistantMessages"]) == (3, 1, 2)
        assert body["durationMinutes"] == 95
        assert body["project"] == "repo"
        assert body["tools"] == [
            {"name": "Bash", "count": 12}, {"name": "Read", "count": 4}
        ]
        assert body["files"] == [{"name": "loader.py", "count": 3}]
        assert body["knowledge"] == [{"type": "Fix", "id": "fix-1"}]

    def test_a_non_session_is_a_404(self, client):
        response = client.get("/api/session", params={"id": "fix-1"})
        assert response.status_code == 404
        assert response.json()["kind"] == "NotFoundError"

    def test_it_is_org_scoped_like_everything_else(self, anonymous):
        response = anonymous.get("/api/session", params={"id": "session-1"})
        assert response.status_code == 400


class TestImport:
    def test_loads_without_wiping(self, client, parts, graph):
        body = client.post("/api/import", json={"sources": []}).json()

        assert parts["provenance"].loaded is True
        assert graph.wiped is False           # the whole point of Import vs Reset
        assert "sessions" in body["provenance"]

    def test_requires_an_organization(self, anonymous):
        assert anonymous.post("/api/import", json={"sources": []}).status_code == 400


class TestSearch:
    def test_ranks_literal_matches_above_semantic_ones(self, container, client, parts):
        parts["vector_index"]._hits = [
            SearchHit(id="m2", text="something else entirely", role="user", score=0.9),
            SearchHit(id="m1", text="the sftp connector", role="user", score=0.4,
                      session_id="s1", session_node_id="sess-1", session_title="A session"),
        ]
        body = client.get("/api/search", params={"q": "sftp"}).json()

        messages = [n for n in body["nodes"] if n["type"] == "Message"]
        assert messages[0]["id"] == "m1"  # literal match wins despite the lower score
        assert messages[0]["direct"] is True
        assert messages[1]["direct"] is False
        # the hit is attached to its session so results read as a tree
        assert any(n["type"] == "Session" for n in body["nodes"])
        assert body["edges"][0]["type"] == "IN_SESSION"

    def test_an_unavailable_index_is_a_503(self, client, parts):
        def explode(*_args, **_kwargs):
            raise RuntimeError("no such index")

        parts["vector_index"].search = explode
        response = client.get("/api/search", params={"q": "anything"})
        assert response.status_code == 503
        assert response.json()["kind"] == "DependencyUnavailableError"


class TestCategory:
    def test_reports_the_label_dimension_for_knowledge(self, client):
        body = client.get("/api/category", params={"id": "fix-1"}).json()
        assert body == {
            "editable": True,
            "dimension": "label",
            "current": "Fix",
            "options": [
                {"value": "Fix", "display": "Fix", "color": "#fc8181"},
                {"value": "Decision", "display": "Decision", "color": "#ed8936"},
                {"value": "Procedure", "display": "How-to", "color": "#38b2ac"},
                {"value": "Note", "display": "Note", "color": "#ed64a6"},
            ],
            "allowsNew": False,  # the knowledge categories are a closed set
            "reason": None,
        }

    def test_reports_the_kind_dimension_for_entities(self, client):
        body = client.get("/api/category", params={"id": "entity-1"}).json()
        assert body["dimension"] == "kind"
        assert body["current"] == "system"
        assert body["allowsNew"] is True

    def test_relabels_a_knowledge_item_and_remaps_its_content(self, client, graph):
        body = client.post(
            "/api/category", json={"id": "fix-1", "category": "Procedure"}
        ).json()

        assert body["previous"] == "Fix"
        assert body["current"] == "Procedure"
        assert body["node"]["type"] == "Procedure"

        stored = graph.nodes["fix-1"].props
        assert stored["task"] == "SFTP connect could blow up the whole load"
        assert stored["steps"] == ["wrap connect and return a graceful error"]
        assert "problem" not in stored

    def test_sets_an_entity_kind(self, client, graph):
        body = client.post(
            "/api/category", json={"id": "entity-1", "category": "Data Store"}
        ).json()
        assert body["current"] == "data store"
        assert graph.nodes["entity-1"].props["kind"] == "data store"

    def test_a_no_op_is_reported_rather_than_written(self, client):
        body = client.post("/api/category", json={"id": "fix-1", "category": "Fix"}).json()
        assert body["unchanged"] is True

    @pytest.mark.parametrize(
        ("payload", "status", "kind"),
        [
            ({"id": "finding-1", "category": "Note"}, 400, "ValidationError"),
            ({"id": "fix-1", "category": "Bogus"}, 400, "ValidationError"),
            ({"id": "entity-1", "category": "nope!!"}, 400, "ValidationError"),
            ({"id": "ghost", "category": "Note"}, 404, "NotFoundError"),
        ],
    )
    def test_rejections(self, client, payload, status, kind):
        response = client.post("/api/category", json=payload)
        assert response.status_code == status
        assert response.json()["kind"] == kind

    def test_vocabulary_lists_kinds_in_use(self, client):
        body = client.get("/api/categories").json()
        assert body["knowledge"] == ["Fix", "Decision", "Procedure", "Note"]
        assert "system" in body["entityKinds"]


class TestRename:
    def test_renames_a_session(self, client, graph):
        body = client.post(
            "/api/rename", json={"id": "session-1", "title": "  Sprint 12  retro "}
        ).json()

        assert body["previous"] is None
        assert body["current"] == "Sprint 12 retro"
        assert body["cleared"] is False
        assert body["node"]["name"] == "Sprint 12 retro"  # presented name follows

        stored = graph.nodes["session-1"].props
        assert stored["displayTitle"] == "Sprint 12 retro"
        assert stored["title"] == "Investigate the SFTP blowup"  # derived title kept

    def test_an_empty_title_restores_the_derived_name(self, client, graph):
        client.post("/api/rename", json={"id": "session-1", "title": "Temporary"})
        body = client.post("/api/rename", json={"id": "session-1", "title": ""}).json()

        assert body["cleared"] is True
        assert body["previous"] == "Temporary"
        assert body["current"] is None
        assert body["node"]["name"] == "Investigate the SFTP blowup"
        assert "displayTitle" not in graph.nodes["session-1"].props

    def test_the_renamed_session_reads_back_with_its_new_name(self, client):
        client.post("/api/rename", json={"id": "session-1", "title": "Sprint 12 retro"})
        assert client.get("/api/node", params={"id": "session-1"}).json()["name"] == (
            "Sprint 12 retro"
        )

    def test_a_project_is_renamed_without_touching_its_key(self, client, graph):
        """The key is what sessions are grouped by — a rename must not move it."""
        body = client.post(
            "/api/rename", json={"id": "project-1", "title": "GraphRAG"}
        ).json()

        assert body["current"] == "GraphRAG"
        assert body["node"]["name"] == "GraphRAG"

        stored = graph.nodes["project-1"].props
        assert stored["displayName"] == "GraphRAG"
        assert stored["key"] == "repo"   # grouping is untouched
        assert stored["name"] == "repo"  # and so is the folder-derived name

    @pytest.mark.parametrize(
        ("payload", "status", "kind"),
        [
            ({"id": "fix-1", "title": "nope"}, 400, "ValidationError"),
            ({"id": "entity-1", "title": "nope"}, 400, "ValidationError"),
            ({"id": "session-1", "title": "x" * 121}, 400, "ValidationError"),
            ({"id": "ghost", "title": "nope"}, 404, "NotFoundError"),
        ],
    )
    def test_rejections(self, client, payload, status, kind):
        response = client.post("/api/rename", json=payload)
        assert response.status_code == status
        assert response.json()["kind"] == kind


class TestProjectGrouping:
    """Automatic grouping is a guess; these are the two ways to overrule it."""

    def test_grouping_moves_the_paths_and_the_sessions(self, client, graph):
        body = client.post(
            "/api/projects/group", json={"source": "project-2", "target": "project-1"}
        ).json()

        assert body["absorbed"] == "billing"
        assert body["project"]["props"]["paths"] == [
            "/home/me/billing", "/mnt/other/repo", "/repo"
        ]
        # Pinned, or the next ingest would put `/home/me/billing` back on its own.
        assert body["project"]["props"]["pinned"] == ["/home/me/billing"]
        assert "project-2" not in graph.nodes

    def test_ungrouping_gives_one_directory_its_own_project(self, client, graph):
        body = client.post(
            "/api/projects/ungroup", json={"id": "project-1", "path": "/mnt/other/repo"}
        ).json()

        assert body["project"]["props"]["key"] == "other-repo"  # `repo` was taken
        assert body["project"]["props"]["paths"] == ["/mnt/other/repo"]
        assert body["project"]["props"]["pinned"] == ["/mnt/other/repo"]
        assert body["remaining"]["props"]["paths"] == ["/repo"]
        assert body["sessionsMoved"] == 1  # session-1 sits in that directory

    def test_the_moved_session_follows_its_directory(self, client, graph):
        client.post(
            "/api/projects/ungroup", json={"id": "project-1", "path": "/mnt/other/repo"}
        )
        moved = [e for e in graph.edges if e.source == "session-1"][0]
        stayed = [e for e in graph.edges if e.source == "session-2"][0]

        assert moved.target == "project-other-repo"
        assert stayed.target == "project-1"

    @pytest.mark.parametrize(
        ("url", "payload", "status", "kind"),
        [
            ("/api/projects/group", {"source": "project-1", "target": "project-1"},
             400, "ValidationError"),
            ("/api/projects/group", {"source": "session-1", "target": "project-1"},
             400, "ValidationError"),
            ("/api/projects/group", {"source": "ghost", "target": "project-1"},
             404, "NotFoundError"),
            ("/api/projects/ungroup", {"id": "project-1", "path": "/nowhere"},
             400, "ValidationError"),
            ("/api/projects/ungroup", {"id": "project-2", "path": "/home/me/billing"},
             400, "ValidationError"),  # its only directory
        ],
    )
    def test_rejections(self, client, url, payload, status, kind):
        response = client.post(url, json=payload)
        assert response.status_code == status
        assert response.json()["kind"] == kind


class TestCypher:
    def test_runs_a_read_query(self, client):
        body = client.post("/api/cypher", json={"query": "MATCH (n) RETURN n"}).json()
        assert body["nodes"]
        assert body["rows"]

    @pytest.mark.parametrize(
        "query",
        ["MATCH (n) DELETE n", "CREATE (n:X)", "MATCH (n) SET n.x = 1", "CALL db.labels()"],
    )
    def test_refuses_writes(self, client, query):
        response = client.post("/api/cypher", json={"query": query})
        assert response.status_code == 400
        assert "read-only" in response.json()["detail"]

    def test_refuses_an_empty_query(self, client):
        assert client.post("/api/cypher", json={"query": "   "}).status_code == 400


class TestIngestion:
    def test_loads_markdown_as_a_note(self, client, parts):
        response = client.post(
            "/api/load-md",
            json={"filename": "Runbook Notes.md", "content": "# Deploying\n\nsteps"},
        )
        body = response.json()
        assert body["title"] == "Deploying"
        assert body["id"] == "note-runbook-notes"

        document = parts["knowledge_repository"].documents[-1]
        assert document["notes"][0]["content"].startswith("# Deploying")

    @pytest.mark.parametrize(
        "payload",
        [
            {"filename": "notes.txt", "content": "hello"},
            {"filename": "empty.md", "content": "   "},
        ],
    )
    def test_rejects_anything_that_is_not_a_markdown_document(self, client, payload):
        assert client.post("/api/load-md", json=payload).status_code == 400

    def test_reload_applies_every_curated_document(self, client, parts):
        client.post("/api/reload-knowledge")
        assert len(parts["knowledge_repository"].documents) == 1


class TestAdmin:
    def test_customizations_start_at_zero(self, client):
        body = client.get("/api/customizations").json()
        assert body == {"renamedNodes": 0, "recategorizedItems": 0, "total": 0}

    def test_customizations_count_what_a_reset_would_discard(self, client):
        """The reset warning is only trustworthy if these numbers are real."""
        client.post("/api/rename", json={"id": "session-1", "title": "Sprint 12"})
        client.post("/api/category", json={"id": "fix-1", "category": "Note"})

        body = client.get("/api/customizations").json()
        assert body == {"renamedNodes": 1, "recategorizedItems": 1, "total": 2}

    def test_a_cleared_rename_stops_counting(self, client):
        client.post("/api/rename", json={"id": "session-1", "title": "Sprint 12"})
        client.post("/api/rename", json={"id": "session-1", "title": ""})
        assert client.get("/api/customizations").json()["renamedNodes"] == 0

    def test_reset_requires_the_confirmation_token(self, client, graph):
        response = client.post("/api/reset", json={"confirm": "please"})
        assert response.status_code == 400
        assert graph.wiped is False

    def test_reset_wipes_then_rebuilds_and_schedules_embeddings(self, client, parts, graph):
        body = client.post("/api/reset", json={"confirm": "RESET"}).json()

        assert graph.wiped is True
        assert parts["provenance"].setup_called and parts["provenance"].loaded
        assert parts["knowledge_repository"].documents  # knowledge reloaded
        # Named organization: launched without it, the job exits immediately
        # with "no organization given" while this endpoint still reports that
        # embeddings are rebuilding in the background.
        assert parts["tasks"].launched == [("embeddings", "acme", ())]
        assert body["embedding"] == "launched (fake)"

    def test_health_reports_each_dependency(self, client):
        body = client.get("/api/health").json()
        assert set(body) == {"status", "neo4j", "ui"}


class TestSearchOnAnUnembeddedOrg:
    """Zero hits has two causes with different fixes; the message must say which."""

    def test_reports_the_missing_backfill_rather_than_no_results(self, parts, client):
        parts["vector_index"].embedded = 0
        parts["vector_index"].queue([("m1", "text"), ("m2", "more")])

        response = client.get("/api/search", params={"q": "anything"})

        assert response.status_code == 503
        body = response.json()
        assert "no embedded messages" in body["detail"]
        # A distinct kind, so the client can offer the backfill rather than only
        # printing the message.
        assert body["kind"] == "NotEmbeddedError"
        assert body["context"]["pending"] == 2

    def test_a_real_miss_on_an_embedded_org_is_still_an_empty_result(self, parts, client):
        parts["vector_index"].embedded = 500  # embedded, this query just matched nothing

        response = client.get("/api/search", params={"q": "anything"})

        assert response.status_code == 200
        assert response.json()["nodes"] == []


class TestEmbeddingFromTheUI:
    """Starting the backfill on demand, without the browser waiting hours."""

    def test_status_reports_coverage(self, parts, client):
        parts["vector_index"].embedded = 300
        parts["vector_index"].queue([("m1", "a"), ("m2", "b")])

        body = client.get("/api/embed").json()

        assert body == {
            "embedded": 300, "pending": 2, "running": False, "searchable": True,
            "knowledgeEmbedded": 0, "knowledgePending": 0,
        }

    def test_start_passes_the_org_and_returns_at_once(self, parts, client):
        body = client.post("/api/embed", json={}).json()

        assert body["status"] == "launched (fake)"
        assert parts["tasks"].launched == [("embeddings", "acme", ())]

    def test_a_session_bound_is_forwarded(self, parts, client):
        client.post("/api/embed", json={"sessions": 10})

        assert parts["tasks"].launched == [("embeddings", "acme", ("--sessions", "10"))]

    def test_starting_twice_does_not_stack_jobs(self, parts, client):
        """These saturate every core; three at once is slower than one."""
        parts["tasks"].is_running = True

        body = client.post("/api/embed", json={}).json()

        assert body["status"] == "already running"
        assert body["running"] is True
        assert parts["tasks"].launched == []


class TestEmbeddingResilience:
    """An 8-hour unattended job must not die on one transient 500."""

    @staticmethod
    def _service(index, embedder):
        from src.application.embedding import EmbeddingBackfillService

        return EmbeddingBackfillService(embedder, index, batch=2, tolerate=3, pause=0)

    @staticmethod
    def _embedder(fails_after: int, forever: bool = False):
        """Succeeds, then fails from the given call onwards."""

        class Flaky:
            model = "fake"
            calls = 0

            def embed(self, _text):
                Flaky.calls += 1
                failing = Flaky.calls > fails_after
                if failing and (forever or Flaky.calls <= fails_after + 2):
                    raise DependencyUnavailableError("ollama hiccup")
                return [0.1, 0.2]

        return Flaky()

    def test_survives_a_transient_outage_and_finishes(self, parts):
        index = parts["vector_index"]
        index.queue([("m1", "one"), ("m2", "two")])

        report = self._service(index, self._embedder(fails_after=1)).run()

        assert report.embedded == 2
        assert index.count_pending() == 0

    def test_gives_up_once_it_is_clearly_not_coming_back(self, parts):
        index = parts["vector_index"]
        index.queue([("m1", "one"), ("m2", "two")])

        with pytest.raises(DependencyUnavailableError):
            self._service(index, self._embedder(fails_after=1, forever=True)).run()

    def test_work_already_done_is_kept_when_the_batch_is_cut_short(self, parts):
        """The point of resumability: an interrupted run keeps what it finished."""
        index = parts["vector_index"]
        index.queue([("m1", "one"), ("m2", "two")])

        # probe + m1 succeed; everything after that fails.
        with pytest.raises(DependencyUnavailableError):
            self._service(index, self._embedder(fails_after=2, forever=True)).run()

        assert [row["id"] for row in index.stored] == ["m1"]


class TestOversizedInput:
    """One message too long for the model must not end the run.

    `input (N tokens) is too large to process` is a permanent property of that
    text, not an outage — retrying it forever, or treating it as the embedder
    being down, is how a single tool dump killed an eight-hour backfill.
    """

    @staticmethod
    def _ollama(monkeypatch, always_too_large: bool):
        import requests
        from src.infrastructure import ollama as module

        seen = {"payloads": []}

        class Response:
            def __init__(self, big):
                self.status_code = 500 if big else 200
                self.text = "input is too large to process" if big else ""

            def raise_for_status(self):
                pass

            def json(self):
                return {"embedding": [0.1, 0.2]}

        class Session:
            def post(self, _url, json, timeout):
                seen["payloads"].append(len(json["prompt"]))
                big = always_too_large or len(json["prompt"]) > 1000
                return Response(big)

        monkeypatch.setattr(requests, "Session", Session)
        settings = module.OllamaSettings(url="http://x", model="m", retries=3, timeout=5)
        return module.OllamaEmbedder(settings, session=Session()), seen

    def test_halves_the_input_until_it_fits(self, monkeypatch):
        embedder, seen = self._ollama(monkeypatch, always_too_large=False)

        assert embedder.embed("x" * 9000) == [0.1, 0.2]
        # capped first, then halved until the server accepts it
        assert seen["payloads"][0] == 2400
        assert seen["payloads"][-1] <= 1000

    def test_a_hopeless_input_is_skippable_not_fatal(self, monkeypatch):
        from src.domain.errors import DependencyUnavailableError
        from src.infrastructure.ollama import TextTooLargeError

        embedder, _seen = self._ollama(monkeypatch, always_too_large=True)

        with pytest.raises(TextTooLargeError) as raised:
            embedder.embed("x" * 9000)
        # the distinction the backfill depends on
        assert not isinstance(raised.value, DependencyUnavailableError)


class TestSearchCoversBothLayers:
    """The transcript says what was discussed; the knowledge layer says what was
    concluded. Searching only the first was the gap: a note you loaded could
    never come back as a result, however well it matched."""

    def test_a_knowledge_hit_keeps_its_own_type(self, parts, client):
        parts["vector_index"].embedded = 1
        parts["knowledge_index"]._hits = [
            SearchHit(id="fix-9", text="the sftp connector blew up", role="", score=0.9,
                      labels=("Fix", "Knowledge"),
                      props={"id": "fix-9", "problem": "sftp blew up"}),
        ]

        body = client.get("/api/search", params={"q": "sftp"}).json()

        hit = next(n for n in body["nodes"] if n["id"] == "fix-9")
        assert hit["type"] == "Fix"          # not "Message"
        assert hit["props"]["problem"] == "sftp blew up"

    def test_both_layers_are_ranked_together(self, parts, client):
        parts["vector_index"]._hits = [
            SearchHit(id="m1", text="we talked about sftp", role="user", score=0.5),
        ]
        parts["knowledge_index"]._hits = [
            SearchHit(id="fix-9", text="sftp fix", role="", score=0.9,
                      labels=("Fix", "Knowledge"), props={"id": "fix-9"}),
        ]

        body = client.get("/api/search", params={"q": "unrelated"}).json()

        ranked = [n["id"] for n in body["nodes"] if n["id"] in {"m1", "fix-9"}]
        assert ranked == ["fix-9", "m1"]  # the conclusion outranks the chatter

    def test_a_missing_knowledge_index_does_not_break_search(self, parts, client):
        """Nothing distilled has been embedded yet — messages must still answer."""
        def explode(*_args, **_kwargs):
            raise RuntimeError("no such index")

        parts["knowledge_index"].search = explode
        parts["vector_index"]._hits = [
            SearchHit(id="m1", text="sftp", role="user", score=0.5),
        ]

        body = client.get("/api/search", params={"q": "sftp"}).json()

        assert [n["id"] for n in body["nodes"]] == ["m1"]


class TestSearchRespectsK:
    """Two indexes are each asked for `k`, so ranking has to happen before the
    trim — otherwise a caller asking for 5 results gets 10."""

    def test_never_returns_more_than_asked(self, parts, client):
        parts["vector_index"]._hits = [
            SearchHit(id=f"m{i}", text="msg", role="user", score=0.5 - i / 100)
            for i in range(6)
        ]
        parts["knowledge_index"]._hits = [
            SearchHit(id=f"k{i}", text="know", role="", score=0.9 - i / 100,
                      labels=("Fix", "Knowledge"), props={"id": f"k{i}"})
            for i in range(6)
        ]

        body = client.get("/api/search", params={"q": "anything", "k": 5}).json()

        matches = [n for n in body["nodes"] if n["type"] in {"Fix", "Message"}]
        assert len(matches) == 5
        # the highest-scoring five, regardless of which layer they came from
        assert [n["id"] for n in matches] == ["k0", "k1", "k2", "k3", "k4"]


class TestRecall:
    """The agent-facing projection: same ranking, a fraction of the tokens."""

    def _hits(self, parts):
        parts["vector_index"].embedded = 1
        parts["vector_index"]._hits = [
            SearchHit(id="m1", text="x" * 400 + " the sftp connect exploded", role="assistant",
                      score=0.6, session_title="Debugging the loader"),
        ]
        parts["knowledge_index"]._hits = [
            SearchHit(id="fix-1", text="SFTP connect had no try/catch", role="", score=0.9,
                      labels=("Fix", "Knowledge"),
                      props={"id": "fix-1", "problem": "SFTP connect had no try/catch"}),
        ]

    def test_flattens_hits_for_a_reader(self, parts, client):
        self._hits(parts)

        body = client.get("/api/recall", params={"q": "sftp", "k": 5}).json()

        assert body["query"] == "sftp"
        fix = body["hits"][0]
        assert fix["kind"] == "Fix"                       # not "Knowledge"
        assert fix["title"] == "SFTP connect had no try/catch"
        assert fix["score"] == 0.9

    def test_quotes_around_the_match_not_just_the_opening(self, parts, client):
        """A snippet that always started at character zero showed padding rather
        than the reason the hit was returned."""
        self._hits(parts)

        body = client.get("/api/recall", params={"q": "sftp connect exploded"}).json()
        message = next(h for h in body["hits"] if h["kind"] == "Message")

        assert "exploded" in message["snippet"]
        assert message["snippet"].startswith("…")

    def test_carries_the_session_so_a_hit_can_be_placed(self, parts, client):
        self._hits(parts)

        body = client.get("/api/recall", params={"q": "sftp"}).json()
        message = next(h for h in body["hits"] if h["kind"] == "Message")

        assert message["session"] == "Debugging the loader"

    def test_is_far_smaller_than_the_canvas_shape(self, parts, client):
        """The whole reason this endpoint exists — it must stay cheap."""
        self._hits(parts)

        recall = len(client.get("/api/recall", params={"q": "sftp"}).content)
        search = len(client.get("/api/search", params={"q": "sftp"}).content)

        assert recall < search / 2

    def test_an_unembedded_org_still_says_so(self, parts, client):
        """Recall must not paper over the one failure with a fix."""
        parts["vector_index"].embedded = 0
        parts["vector_index"].queue([("m1", "text")])

        response = client.get("/api/recall", params={"q": "sftp"})

        assert response.status_code == 503
        assert response.json()["kind"] == "NotEmbeddedError"

