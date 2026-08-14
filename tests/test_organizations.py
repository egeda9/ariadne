"""Tenancy: the gate, the CRUD, and the scope that makes it structural."""
from __future__ import annotations

import pytest

from src.domain.errors import ValidationError
from src.domain.organizations import ORG_PROP, OrgScope, slugify, validate_id, validate_name


class TestScope:
    def test_renders_a_parameterised_predicate(self):
        """The id must never be spliced into query text."""
        scope = OrgScope("acme")
        assert scope.predicate("n") == f"n.{ORG_PROP} = $org"
        assert scope.params == {"org": "acme"}
        assert "acme" not in scope.predicate("n")

    def test_pattern_form_for_merge_keys(self):
        assert OrgScope("acme").pattern() == "{orgId: $org}"

    def test_stamps_a_property_map(self):
        assert OrgScope("acme").stamp({"a": 1}) == {"a": 1, ORG_PROP: "acme"}

    def test_variable_name_is_honoured(self):
        assert OrgScope("x").predicate("sess").startswith("sess.")


class TestSlugs:
    @pytest.mark.parametrize(
        ("name", "expected"),
        [
            ("Acme", "acme"),
            ("Acme Motors, S.L.", "acme-motors-s-l"),
            ("  spaced   out  ", "spaced-out"),
            ("Ünïcode Çø", "unicode-c"),
            ("123", "123"),
        ],
    )
    def test_derives_a_url_safe_id(self, name, expected):
        assert slugify(name) == expected

    @pytest.mark.parametrize("name", ["", "   ", "!!!", "—"])
    def test_rejects_a_name_with_nothing_to_slug(self, name):
        with pytest.raises(ValidationError):
            slugify(name)

    @pytest.mark.parametrize("bad", ["", "Has Caps", "under_score", "trailing-", "a" * 41])
    def test_rejects_malformed_ids(self, bad):
        with pytest.raises(ValidationError):
            validate_id(bad)

    def test_name_is_collapsed_and_bounded(self):
        assert validate_name("  Acme   Motors ") == "Acme Motors"
        with pytest.raises(ValidationError):
            validate_name("x" * 61)


class TestTheGate:
    """Without an organization, nothing that touches tenant data may run."""

    SCOPED = [
        ("get", "/api/seed", None),
        ("get", "/api/knowledge", None),
        ("get", "/api/node?id=fix-1", None),
        ("get", "/api/expand?id=fix-1", None),
        ("get", "/api/search?q=x", None),
        ("get", "/api/categories", None),
        ("get", "/api/category?id=fix-1", None),
        ("post", "/api/category", {"id": "fix-1", "category": "Note"}),
        ("post", "/api/rename", {"id": "session-1", "title": "x"}),
        ("post", "/api/cypher", {"query": "MATCH (n) RETURN n"}),
        ("post", "/api/load-md", {"filename": "a.md", "content": "# a"}),
        ("post", "/api/reload-knowledge", None),
        ("get", "/api/customizations", None),
        ("post", "/api/reset", {"confirm": "RESET"}),
        ("get", "/api/session?id=session-1", None),
        ("post", "/api/import", {"sources": []}),
    ]

    @pytest.mark.parametrize(("method", "path", "body"), SCOPED)
    def test_every_scoped_endpoint_refuses_without_an_org(self, anonymous, method, path, body):
        response = getattr(anonymous, method)(path, **({"json": body} if body else {}))
        assert response.status_code == 400
        assert "no organization selected" in response.json()["detail"]

    @pytest.mark.parametrize(("method", "path", "body"), SCOPED)
    def test_an_unknown_org_is_a_404(self, container, method, path, body):
        from fastapi.testclient import TestClient

        from src.interfaces.http import create_app

        client = TestClient(create_app(container), headers={"X-Org-Id": "ghost"})
        response = getattr(client, method)(path, **({"json": body} if body else {}))
        assert response.status_code == 404
        assert response.json()["kind"] == "NotFoundError"

    def test_org_endpoints_stay_reachable_without_a_selection(self, anonymous):
        """Otherwise there would be no way to create your first organization."""
        assert anonymous.get("/api/orgs").status_code == 200
        assert anonymous.post("/api/orgs", json={"name": "First"}).status_code == 201

    def test_meta_and_health_are_not_tenant_data(self, anonymous):
        assert anonymous.get("/api/meta/node-types").status_code == 200
        assert anonymous.get("/api/health").status_code == 200


class TestCrud:
    def test_lists_with_counts(self, client):
        body = client.get("/api/orgs").json()
        acme = next(o for o in body if o["id"] == "acme")
        assert acme["name"] == "Acme"
        assert (acme["sessions"], acme["messages"], acme["knowledge"]) == (1, 2, 3)

    def test_creates_with_a_derived_id(self, client):
        body = client.post("/api/orgs", json={"name": "Initech Ltd."}).json()
        assert body == {
            "id": "initech-ltd", "name": "Initech Ltd.",
            "createdAt": "2026-01-01T00:00:00Z",
            "sessions": 0, "messages": 0, "knowledge": 0,
        }

    def test_accepts_an_explicit_id(self, client):
        body = client.post("/api/orgs", json={"name": "Initech", "id": "init"}).json()
        assert body["id"] == "init"

    def test_a_duplicate_id_is_a_conflict(self, client):
        response = client.post("/api/orgs", json={"name": "Acme"})
        assert response.status_code == 409
        assert response.json()["kind"] == "ConflictError"

    def test_rename_keeps_the_id(self, client):
        body = client.post("/api/orgs/acme/rename", json={"name": "Acme Global"}).json()
        assert (body["id"], body["name"]) == ("acme", "Acme Global")

    def test_deleting_an_empty_org_needs_no_confirmation(self, client, parts):
        assert client.delete("/api/orgs/globex").status_code == 200
        assert "globex" in parts["organizations"].deleted

    def test_deleting_a_populated_org_demands_its_name(self, client, parts):
        response = client.delete("/api/orgs/acme")
        assert response.status_code == 409
        assert "repeat the name" in response.json()["detail"]
        assert parts["organizations"].deleted == []  # nothing was removed

    def test_the_right_name_authorises_the_delete(self, client, parts):
        response = client.delete("/api/orgs/acme", params={"confirm": "Acme"})
        assert response.status_code == 200
        assert "acme" in parts["organizations"].deleted

    def test_a_wrong_name_does_not(self, client, parts):
        assert client.delete("/api/orgs/acme", params={"confirm": "acme"}).status_code == 409
        assert parts["organizations"].deleted == []
