"""One router per resource. Each is thin: parse, call a service, map the result."""

from . import (admin, categories, cypher, graph, knowledge, meta, organizations,
               projects, rename, search)

ROUTERS = (organizations.router, meta.router, graph.router, search.router, knowledge.router,
           categories.router, rename.router, projects.router, cypher.router,
           admin.router)

__all__ = ["ROUTERS", "admin", "categories", "cypher", "graph", "knowledge", "meta",
           "organizations", "projects", "rename", "search"]
