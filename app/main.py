import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.api import content, webhooks
from app.content.sources import ContentSource, GitHubSource, LocalSource
from app.content.store import ContentStore
from app.core.config import Settings, get_settings

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)


def create_http_client(settings: Settings) -> httpx.AsyncClient:
    headers = {"User-Agent": "scu-backend", "X-GitHub-Api-Version": "2022-11-28"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token.get_secret_value()}"
    return httpx.AsyncClient(headers=headers, timeout=30, follow_redirects=True)


def create_app(settings: Settings | None = None, source: ContentSource | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with create_http_client(settings) as client:
            content_source = source
            if content_source is None and settings.content_local_path:
                content_source = LocalSource(settings.content_local_path)
            elif content_source is None:
                content_source = GitHubSource(
                    client, settings.content_repository, settings.content_branch
                )
            app.state.settings = settings
            app.state.store = ContentStore(
                content_source,
                settings.asset_url_template.replace("{repository}", settings.content_repository),
                settings.content_refresh_seconds,
            )
            # Failures are logged, not raised: the first requests will try again.
            await app.state.store.get_snapshot()
            yield

    app = FastAPI(title="SCU API", version="1.0.0", lifespan=lifespan)
    app.add_middleware(GZipMiddleware, minimum_size=1000)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    app.include_router(content.router, prefix="/api/v1")
    app.include_router(webhooks.router, prefix="/api/v1")

    @app.get("/health", tags=["health"])
    async def health_check() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
