import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import WEBHOOK_SECRET
from tests.factories import article, text_file


def send_webhook(
    client, *, event="push", ref="refs/heads/main", repository="owner/repo", secret=WEBHOOK_SECRET
):
    body = json.dumps({"ref": ref, "repository": {"full_name": repository}}).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    headers = {"X-GitHub-Event": event, "X-Hub-Signature-256": f"sha256={signature}"}
    return client.post("/api/v1/webhooks/github", content=body, headers=headers)


def slugs(client, **params) -> list[str]:
    response = client.get("/api/v1/content", params=params)
    assert response.status_code == 200
    return [item["slug"] for item in response.json()["items"]]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_listing_filters_and_order(client):
    assert slugs(client) == ["networks", "graphs", "ana-souza"]
    assert slugs(client, category="tcc") == ["graphs"]
    assert slugs(client, tag="graphs") == ["networks", "graphs"]
    assert slugs(client, q="COMPUTACAO grafos") == ["graphs"]
    assert slugs(client, q="acme") == ["ana-souza"]
    assert slugs(client, q="nothing") == []


def test_pagination(client):
    page = client.get("/api/v1/content", params={"page": 2, "page_size": 2}).json()

    assert (page["total"], len(page["items"])) == (3, 1)
    assert client.get("/api/v1/content", params={"page_size": 101}).status_code == 422


def test_detail(client):
    detail = client.get("/api/v1/content/tcc/graphs").json()

    assert '<h2 id="start">' in detail["html"]
    assert detail["table_of_contents"] == [{"id": "start", "text": "Start", "level": 2}]
    assert [item["slug"] for item in detail["related"]] == ["networks"]
    assert detail["metadata"]["authors"] == ["Ana"]


def test_alumni_metadata(client):
    detail = client.get("/api/v1/content/alumni/ana-souza").json()

    assert detail["metadata"]["company"] == "ACME"
    assert detail["date"] is None


def test_unknown_content(client):
    assert client.get("/api/v1/content/tcc/missing").status_code == 404
    assert client.get("/api/v1/content/unknown/graphs").status_code == 422


def test_categories_and_tags(client):
    categories = client.get("/api/v1/categories").json()

    assert len(categories) == 6
    assert categories[0] == {
        "category": "alumni",
        "title": "alumni",
        "description": "About alumni",
        "total": 1,
    }
    assert client.get("/api/v1/tags").json()[0] == {"tag": "graphs", "total": 2}


def test_cors(client):
    response = client.get("/health", headers={"Origin": "https://front.test"})

    assert response.headers["access-control-allow-origin"] == "https://front.test"


def test_webhook_publishes_new_content(client, source):
    source.files = source.files | {"tcc/new.md": text_file(article(date="2026-12-01"))}
    source.version = "v2"
    assert "new" not in slugs(client)

    response = send_webhook(client)

    assert response.json() == {"status": "refreshed", "version": "v2"}
    assert slugs(client)[0] == "new"


def test_webhook_rejects_bad_signature(client):
    assert send_webhook(client, secret="wrong").status_code == 401


def test_webhook_ignores_unrelated_events(client):
    assert send_webhook(client, event="ping").json() == {"status": "ignored"}
    assert send_webhook(client, ref="refs/heads/draft").json() == {"status": "ignored"}
    assert send_webhook(client, repository="other/repo").json() == {"status": "ignored"}


def test_webhook_without_secret_is_disabled(settings, source):
    unconfigured = settings.model_copy(update={"github_webhook_secret": None})
    with TestClient(create_app(unconfigured, source)) as client:
        assert send_webhook(client).status_code == 503


def test_failed_refresh_keeps_current_content(client, source):
    source.available = False

    assert send_webhook(client).status_code == 502
    assert len(slugs(client)) == 3


def test_expired_content_is_refreshed_without_webhook(settings, source):
    settings = settings.model_copy(update={"content_refresh_seconds": 0})
    with TestClient(create_app(settings, source)) as client:
        source.version, source.files = "v2", {}
        assert slugs(client) == []


def test_starts_without_content(settings, source):
    source.available = False
    with TestClient(create_app(settings, source)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/content").status_code == 503


def test_status_lists_skipped_files(client, source):
    source.files = source.files | {"tcc/bad.md": text_file("oops")}
    source.version = "v2"
    send_webhook(client)

    status = client.get("/api/v1/status").json()
    assert (status["version"], status["total"]) == ("v2", 3)
    assert status["issues"][0]["path"] == "tcc/bad.md"
