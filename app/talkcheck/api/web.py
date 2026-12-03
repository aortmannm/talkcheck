"""The web app: the Svelte build (web/build) as a single-page app, plus gzip.

- /_app/immutable/* have content hashes in their names: cached for a year.
- Everything else (200.html, favicon, version.json) is revalidated on every load, so a
  new version shows up at once.
- Any other path that is not /api or /ws gets 200.html; the app's router takes over.
"""

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from starlette.middleware.gzip import GZipMiddleware

from ..config import settings

IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "no-cache"


class Compress:
    """gzip for text responses; never for the audio endpoint (the player seeks with Range)."""

    def __init__(self, app):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1000)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and not scope["path"].endswith("/audio"):
            return await self.gzip(scope, receive, send)
        await self.app(scope, receive, send)


def mount(app: FastAPI):
    app.add_middleware(Compress)

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def web_app(path: str):
        if path == "api" or path.startswith("api/"):  # an unknown API path is not a page
            raise HTTPException(404)
        root = settings.web_dir.resolve()
        if path:
            f = (root / path).resolve()
            if f.is_file() and f.is_relative_to(root):
                cache = IMMUTABLE if path.startswith("_app/immutable/") else REVALIDATE
                return FileResponse(f, headers={"Cache-Control": cache})
            if path.startswith("_app/"):  # a missing asset, not a page
                raise HTTPException(404)
        index = root / "200.html"
        if not index.is_file():
            return PlainTextResponse("The web app is not built: run `npm run build` in web/.", status_code=503)
        return FileResponse(index, headers={"Cache-Control": REVALIDATE})
