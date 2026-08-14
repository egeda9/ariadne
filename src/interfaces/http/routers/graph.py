"""Structural reads: entry points, expansion, node detail, knowledge subgraph."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..dependencies import Exploration
from ..mappers import fragment_to_schema, node_to_schema
from ..schemas import (
    CountedSchema,
    FragmentSchema,
    KnowledgeRefSchema,
    NodeSchema,
    SessionOverviewSchema,
)

router = APIRouter(prefix="/api", tags=["graph"])


@router.get("/seed", response_model=FragmentSchema, summary="Entry points into the graph")
def seed(exploration: Exploration) -> FragmentSchema:
    return fragment_to_schema(exploration.entry_points())


@router.get("/expand", response_model=FragmentSchema, summary="Neighbours of a node")
def expand(
    exploration: Exploration,
    id: str = Query(..., description="element id of the node to expand"),
    limit: int = Query(40, ge=1, le=500),
) -> FragmentSchema:
    return fragment_to_schema(exploration.expand(id, limit))


@router.get("/node", response_model=NodeSchema, summary="Full detail for one node")
def node(exploration: Exploration, id: str = Query(...)) -> NodeSchema:
    return node_to_schema(exploration.detail(id))


@router.get("/session", response_model=SessionOverviewSchema,
            summary="What a session was actually about")
def session(exploration: Exploration, id: str = Query(...)) -> SessionOverviewSchema:
    """A session's stored title is the first 70 characters of whatever was typed
    first. This is the rest: the opening ask, how long it ran, the tools and
    files it worked through, and the knowledge distilled from it."""
    o = exploration.session_overview(id)
    return SessionOverviewSchema(
        id=o.id, name=o.name, openingAsk=o.opening_ask,
        startedAt=o.started_at, endedAt=o.ended_at, durationMinutes=o.duration_minutes,
        messages=o.messages, userMessages=o.user_messages,
        assistantMessages=o.assistant_messages, project=o.project, agent=o.agent,
        tools=[CountedSchema(name=n, count=c) for n, c in o.tools],
        files=[CountedSchema(name=n, count=c) for n, c in o.files],
        knowledge=[KnowledgeRefSchema(type=t, id=i) for t, i in o.knowledge],
    )


@router.get("/knowledge", response_model=FragmentSchema, summary="The knowledge subgraph")
def knowledge(exploration: Exploration) -> FragmentSchema:
    return fragment_to_schema(exploration.knowledge())
