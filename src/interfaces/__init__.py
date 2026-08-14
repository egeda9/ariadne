"""Delivery mechanisms — the ways a human or machine reaches the use cases.

Two exist: `http` (the API behind the React client) and `cli` (the operator
commands). Both are thin: they translate a request into a service call and a
result into a response. Adding a third — a queue consumer, an MCP server —
should not require touching anything below this package.
"""
