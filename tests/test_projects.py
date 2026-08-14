"""A project is a name with a list of directories, not a directory."""
from __future__ import annotations

import pytest

from src.domain.errors import ValidationError
from src.domain.graph import GraphNode
from src.domain.projects import (
    GroupingPolicy,
    project_key,
    project_name,
    qualified_identity,
    resolve_key,
)
from src.infrastructure.neo4j_store.migrations import _plan


class TestNaming:
    @pytest.mark.parametrize(
        ("path", "expected"),
        [
            ("/home/me/work/graphrag", "graphrag"),
            ("/home/me/work/graphrag/", "graphrag"),  # a trailing slash is not a name
            ("/mnt/backup/checkouts/graphrag", "graphrag"),
            ("graphrag", "graphrag"),
            ("", "unknown"),
            (None, "unknown"),
        ],
    )
    def test_the_name_is_the_last_segment(self, path, expected):
        assert project_name(path) == expected


class TestGrouping:
    def test_the_same_name_from_two_paths_shares_a_key(self):
        left = project_key(project_name("/home/me/work/graphrag"))
        right = project_key(project_name("/mnt/backup/checkouts/graphrag"))
        assert left == right == "graphrag"

    @pytest.mark.parametrize("name", ["graphrag", "GraphRAG", "  GraphRag "])
    def test_case_and_whitespace_do_not_split_a_project(self, name):
        assert project_key(name) == "graphrag"

    @pytest.mark.parametrize("name", ["graph-rag", "graph rag", "Graph_RAG"])
    def test_separators_are_normalised_to_one(self, name):
        assert project_key(name) == "graph-rag"

    def test_different_names_stay_apart(self):
        """Including ones that differ only by a separator — those are two folders."""
        assert project_key("graphrag") != project_key("graphrag-web")
        assert project_key("graphrag") != project_key("graph-rag")

    def test_a_name_that_normalises_to_nothing_keeps_its_own_text(self):
        """Better than a shared fallback, which would group unrelated projects."""
        assert project_key("日本語") == "日本語"
        assert project_key("") == "unknown"


class TestFoldingOldProjects:
    """The migration from one-node-per-path to one-node-per-name."""

    def project(self, eid, path, name, sessions=0, org="acme"):
        return {"eid": eid, "path": path, "name": name, "sessions": sessions, "org": org}

    def test_two_paths_with_one_name_become_one_project(self):
        groups = _plan([
            self.project("p1", "/home/me/graphrag", "graphrag", sessions=3),
            self.project("p2", "/mnt/backup/graphrag", "graphrag", sessions=1),
        ])

        assert len(groups) == 1
        assert groups[0]["survivor"] == "p1"        # the busier one survives
        assert groups[0]["absorbed"] == ["p2"]
        assert groups[0]["key"] == "graphrag"
        assert groups[0]["paths"] == ["/home/me/graphrag", "/mnt/backup/graphrag"]

    def test_organizations_are_never_folded_together(self):
        groups = _plan([
            self.project("p1", "/home/me/graphrag", "graphrag", org="acme"),
            self.project("p2", "/home/me/graphrag", "graphrag", org="other"),
        ])

        assert len(groups) == 2
        assert all(g["absorbed"] == [] for g in groups)

    def test_a_lone_project_is_keyed_and_left_alone(self):
        groups = _plan([self.project("p1", "/home/me/graphrag", "graphrag")])

        assert groups == [{
            "survivor": "p1", "key": "graphrag", "name": "graphrag",
            "paths": ["/home/me/graphrag"], "absorbed": [],
        }]

    def test_a_missing_name_is_recovered_from_the_path(self):
        groups = _plan([self.project("p1", "/home/me/graphrag", None)])
        assert groups[0]["key"] == "graphrag" and groups[0]["name"] == "graphrag"


class TestManualGroupingPolicy:
    """What may be regrouped, and what the plan says — no database involved."""

    def project(self, node_id, key, paths, pinned=None, name=None):
        props = {"key": key, "name": name or key, "paths": list(paths)}
        if pinned is not None:
            props["pinned"] = list(pinned)
        return GraphNode(id=node_id, labels=("Project",), props=props, name=name or key)

    def test_grouping_moves_every_path_and_pins_it(self):
        """Pinning is the whole point: without it the next ingest re-splits."""
        plan = GroupingPolicy().plan_merge(
            self.project("p1", "web", ["/a/web"]),
            self.project("p2", "site", ["/b/site"]),
        )

        assert plan.source == "p1" and plan.target == "p2"
        assert plan.paths == ("/a/web", "/b/site")
        assert plan.pinned == ("/a/web",)  # only what moved had to be claimed

    def test_grouping_keeps_pins_the_target_already_had(self):
        plan = GroupingPolicy().plan_merge(
            self.project("p1", "web", ["/a/web"]),
            self.project("p2", "site", ["/b/site", "/c/old"], pinned=["/c/old"]),
        )
        assert plan.pinned == ("/a/web", "/c/old")

    def test_a_project_cannot_be_grouped_into_itself(self):
        p = self.project("p1", "web", ["/a/web"])
        with pytest.raises(ValidationError, match="into itself"):
            GroupingPolicy().plan_merge(p, p)

    def test_only_projects_can_be_grouped(self):
        node = GraphNode(id="s", labels=("Session",), props={})
        with pytest.raises(ValidationError, match="not a project"):
            GroupingPolicy().plan_merge(node, self.project("p", "web", ["/a"]))

    def test_ungrouping_leaves_the_other_paths_behind(self):
        plan = GroupingPolicy().plan_split(
            self.project("p1", "api", ["/svc/api", "/site/api"]),
            "/site/api",
            taken_keys=["api"],
        )

        assert plan.remaining_paths == ("/svc/api",)
        assert plan.key == "site-api"      # qualified, because `api` is taken
        assert plan.name == "site/api"

    def test_ungrouping_drops_a_pin_that_leaves_with_the_path(self):
        plan = GroupingPolicy().plan_split(
            self.project("p1", "api", ["/svc/api", "/site/api"], pinned=["/site/api"]),
            "/site/api",
            taken_keys=["api"],
        )
        assert plan.remaining_pinned == ()

    def test_a_path_that_is_not_in_the_project_is_refused(self):
        with pytest.raises(ValidationError, match="does not belong"):
            GroupingPolicy().plan_split(
                self.project("p1", "api", ["/svc/api"]), "/elsewhere/api", []
            )

    def test_a_single_directory_project_is_already_ungrouped(self):
        with pytest.raises(ValidationError, match="only one directory"):
            GroupingPolicy().plan_split(
                self.project("p1", "api", ["/svc/api"]), "/svc/api", []
            )


class TestQualifiedIdentity:
    def test_uses_the_plain_name_when_it_is_free(self):
        assert qualified_identity("/home/me/graphrag", []) == ("graphrag", "graphrag")

    def test_walks_up_one_directory_at_a_time_until_free(self):
        taken = ["graphrag", "agentic-graphrag"]
        assert qualified_identity("/mnt/backup/agentic/graphrag", taken) == (
            "backup-agentic-graphrag", "backup/agentic/graphrag"
        )

    def test_falls_back_to_a_counter_when_the_whole_path_collides(self):
        taken = ["api", "svc-api", "a-svc-api"]
        key, name = qualified_identity("/a/svc/api", taken)
        assert key == "api-2" and name == "api (2)"


class TestPinsBeatTheNameRule:
    def test_a_pinned_path_ignores_what_its_name_derives_to(self):
        """This is what makes a manual grouping survive `backfill.py`."""
        pinned = {"/site/api": "web-frontend"}

        assert resolve_key("/site/api", "api", pinned) == "web-frontend"
        assert resolve_key("/svc/api", "api", pinned) == "api"  # untouched
