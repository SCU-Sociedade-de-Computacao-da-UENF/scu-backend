import io
import tarfile

import httpx
import pytest

from app.content.sources import GitHubSource, LocalSource, SourceError
from tests.factories import PNG


def build_archive(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for path, content in files.items():
            info = tarfile.TarInfo(f"owner-repo-sha/{path}")
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))
        link = tarfile.TarInfo("owner-repo-sha/tcc/link.md")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    return buffer.getvalue()


def github_source(handler) -> GitHubSource:
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=True)
    return GitHubSource(client, "owner/repo", "main")


@pytest.mark.anyio
async def test_github_source_reads_only_content_files():
    image = PNG + b"\0" * 5000
    archive = build_archive({"tcc/a.md": b"hello", "tcc/images/a/x.png": image, "README.md": b"x"})

    sha = "a" * 40

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/owner/repo.git/info/refs":
            refs = f"003f{'b' * 40} refs/heads/main-old\n003d{sha} refs/heads/main\n0000"
            return httpx.Response(200, text=refs)
        assert request.url.path == f"/owner/repo/tar.gz/{sha}"
        return httpx.Response(200, content=archive)

    source = github_source(handler)
    files = await source.fetch(await source.get_version())

    assert set(files) == {"tcc/a.md", "tcc/images/a/x.png"}
    assert files["tcc/a.md"].content == b"hello"
    assert files["tcc/images/a/x.png"].size == len(image)
    assert len(files["tcc/images/a/x.png"].content) < 100


@pytest.mark.anyio
async def test_github_failures_become_source_errors():
    source = github_source(lambda request: httpx.Response(403))

    with pytest.raises(SourceError):
        await source.get_version()
    with pytest.raises(SourceError):
        await source.fetch("sha")


@pytest.mark.anyio
async def test_missing_branch_becomes_source_error():
    source = github_source(lambda request: httpx.Response(200, text="0000"))

    with pytest.raises(SourceError):
        await source.get_version()


@pytest.mark.anyio
async def test_corrupted_archive_becomes_source_error():
    source = github_source(lambda request: httpx.Response(200, content=b"not a tarball"))

    with pytest.raises(SourceError):
        await source.fetch("sha")


@pytest.mark.anyio
async def test_local_source_version_changes_with_content(tmp_path):
    (tmp_path / "tcc").mkdir()
    source = LocalSource(tmp_path)
    before = await source.get_version()
    (tmp_path / "tcc/a.md").write_text("hello")

    assert await source.get_version() != before
    assert (await source.fetch("")).keys() == {"tcc/a.md"}
