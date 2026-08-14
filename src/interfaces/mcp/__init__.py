"""MCP — the graph as tools a coding agent can call.

Kept behind `build()` so the server object is constructed on demand, not at
import time: the container opens a Neo4j driver, and importing a module should
never do that.
"""
from .server import build, main

__all__ = ["build", "main"]
