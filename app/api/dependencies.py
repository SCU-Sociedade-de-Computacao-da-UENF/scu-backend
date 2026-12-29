from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.content.store import ContentStore, Snapshot
from app.core.config import Settings


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> ContentStore:
    return request.app.state.store


SettingsDependency = Annotated[Settings, Depends(get_app_settings)]
StoreDependency = Annotated[ContentStore, Depends(get_store)]


async def get_snapshot(store: StoreDependency) -> Snapshot:
    snapshot = await store.get_snapshot()
    if snapshot is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Content is not available yet, try again soon"
        )
    return snapshot


SnapshotDependency = Annotated[Snapshot, Depends(get_snapshot)]
