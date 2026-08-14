"""Serving the React build.

The API and the client ship together, so there is no CORS story and no second
process in production. If the client hasn't been built, say so on the page
rather than returning a 404 that looks like a broken server.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

# Never cache the shell, so a rebuilt client loads without a hard refresh.
_NO_STORE = {"Cache-Control": "no-store"}

_NOT_BUILT = """<!doctype html>
<html><head><meta charset="utf-8"><title>GraphRAG — client not built</title>
<style>body{font:15px/1.6 system-ui,sans-serif;background:#14171c;color:#e6e9ef;
margin:0;display:grid;place-items:center;height:100vh}
main{max-width:34rem;padding:2rem}code{background:#1c2027;padding:.15rem .4rem;
border-radius:4px}a{color:#6ea8fe}</style></head>
<body><main>
<h1>The client hasn't been built yet</h1>
<p>The API is running. To build the React client:</p>
<p><code>cd web &amp;&amp; npm install &amp;&amp; npm run build</code></p>
<p>Or run it in dev mode with hot reload — <code>npm run dev</code> — which
proxies <code>/api</code> here.</p>
<p><a href="/docs">Browse the API instead →</a></p>
</main></body></html>"""


def mount(app: FastAPI, dist: Path) -> None:
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/", include_in_schema=False, response_model=None)
    def index() -> Response:
        entry = dist / "index.html"
        if entry.is_file():
            return FileResponse(entry, headers=_NO_STORE)
        return HTMLResponse(_NOT_BUILT, status_code=200, headers=_NO_STORE)

    @app.get("/{path:path}", include_in_schema=False, response_model=None)
    def fallback(path: str) -> Response:
        """Static file if it exists, otherwise the shell (client-side routing)."""
        candidate = (dist / path).resolve()
        if dist.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        return index()
