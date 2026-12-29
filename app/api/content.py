from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.api.dependencies import SnapshotDependency
from app.content.models import (
    Category,
    CategoryInfo,
    ContentDetail,
    ContentPage,
    ContentStatus,
    TagInfo,
)

router = APIRouter(tags=["content"])

CACHE_CONTROL = "public, max-age=60"


@router.get("/categories")
async def list_categories(snapshot: SnapshotDependency, response: Response) -> list[CategoryInfo]:
    """List the content categories with their descriptions."""
    response.headers["Cache-Control"] = CACHE_CONTROL
    return snapshot.categories


@router.get("/tags")
async def list_tags(snapshot: SnapshotDependency, response: Response) -> list[TagInfo]:
    """List every tag in use, most popular first."""
    response.headers["Cache-Control"] = CACHE_CONTROL
    return snapshot.tags


@router.get("/content")
async def list_content(
    snapshot: SnapshotDependency,
    response: Response,
    category: Category | None = None,
    tag: Annotated[str | None, Query(max_length=40)] = None,
    q: Annotated[
        str | None, Query(max_length=100, description="Search text, accents are ignored")
    ] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 12,
) -> ContentPage:
    """List content, newest first, optionally filtered by category, tag and search text."""
    response.headers["Cache-Control"] = CACHE_CONTROL
    return snapshot.search(category=category, tag=tag, query=q, page=page, page_size=page_size)


@router.get("/content/{category}/{slug}")
async def get_content(
    category: Category, slug: str, snapshot: SnapshotDependency, response: Response
) -> ContentDetail:
    """Return one item with its rendered HTML, table of contents and related content."""
    detail = snapshot.get(category, slug)
    if detail is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Content not found")
    response.headers["Cache-Control"] = CACHE_CONTROL
    return detail


@router.get("/status")
async def get_status(snapshot: SnapshotDependency) -> ContentStatus:
    """Show which content version is live and which files were skipped, and why."""
    return snapshot.status
