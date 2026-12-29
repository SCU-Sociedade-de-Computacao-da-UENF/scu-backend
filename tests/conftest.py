import pytest
from fastapi.testclient import TestClient

from app.content.parser import SourceFile
from app.content.sources import SourceError
from app.core.config import Settings
from app.main import create_app
from tests.factories import article, readmes, text_file

WEBHOOK_SECRET = "test-secret"


class FakeSource:
    def __init__(self, files: dict[str, SourceFile]) -> None:
        self.files = files
        self.version = "v1"
        self.available = True

    async def get_version(self) -> str:
        if not self.available:
            raise SourceError("offline")
        return self.version

    async def fetch(self, version: str) -> dict[str, SourceFile]:
        return self.files


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def source() -> FakeSource:
    alumni = "---\nname: Ana Souza\ncompany: ACME\nrole: Engineer\n---\n"
    return FakeSource(
        readmes()
        | {
            "alumni/ana-souza.md": text_file(alumni),
            "tcc/graphs.md": text_file(
                article("Computação em Grafos", "[graphs, python]", "2025-05-01")
            ),
            "research/networks.md": text_file(article("Networks", "[graphs]", "2026-05-01")),
        }
    )


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        content_repository="owner/repo",
        content_refresh_seconds=3600,
        github_webhook_secret=WEBHOOK_SECRET,
        cors_origins=["https://front.test"],
    )


@pytest.fixture
def client(settings, source):
    with TestClient(create_app(settings, source)) as test_client:
        yield test_client
