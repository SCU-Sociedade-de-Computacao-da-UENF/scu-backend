import hashlib
import hmac
import json
import logging
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Request, status

from app.api.dependencies import SettingsDependency, StoreDependency
from app.content.sources import SourceError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["webhooks"])


def is_valid_signature(secret: str, body: bytes, signature: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), signature.encode())


@router.post("/github")
async def handle_github_event(
    request: Request,
    settings: SettingsDependency,
    store: StoreDependency,
    x_github_event: Annotated[str, Header()],
    x_hub_signature_256: Annotated[str, Header()] = "",
) -> dict[str, str]:
    """Reload the content when the content branch changes, such as when a PR is merged."""
    if settings.github_webhook_secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Webhook is not configured")

    body = await request.body()
    secret = settings.github_webhook_secret.get_secret_value()
    if not is_valid_signature(secret, body, x_hub_signature_256):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature")

    if x_github_event != "push":
        return {"status": "ignored"}
    try:
        payload = json.loads(body)
        repository, ref = payload["repository"]["full_name"], payload["ref"]
    except (ValueError, KeyError, TypeError) as error:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "Invalid payload, use the application/json content type"
        ) from error
    if (
        repository.lower() != settings.content_repository.lower()
        or ref != f"refs/heads/{settings.content_branch}"
    ):
        return {"status": "ignored"}

    try:
        snapshot = await store.refresh()
    except SourceError as error:
        logger.error("Content refresh failed: %s", error)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not refresh content") from error
    return {"status": "refreshed", "version": snapshot.version}
