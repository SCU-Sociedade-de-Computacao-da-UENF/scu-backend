"""Where content files come from: a local directory or a GitHub repository."""

import re
import tarfile
import tempfile
from pathlib import Path
from typing import IO, Protocol

import anyio.to_thread
import httpx

from app.content.models import Category
from app.content.parser import MAX_MARKDOWN_BYTES, SIGNATURE_BYTES, SourceFile, is_image

MAX_ARCHIVE_BYTES = 500 * 1024 * 1024


class SourceError(Exception):
    """The content source is unavailable or returned something unexpected."""


class ContentSource(Protocol):
    async def get_version(self) -> str:
        """Return an identifier that changes whenever the content changes."""
        ...

    async def fetch(self, version: str) -> dict[str, SourceFile]:
        """Return the files of that version, keyed by path relative to the repository root."""
        ...


def _is_content_path(path: str) -> bool:
    category, separator, _ = path.partition("/")
    return bool(separator) and category in set(Category)


def _read_limit(path: str) -> int:
    return SIGNATURE_BYTES if is_image(path) else MAX_MARKDOWN_BYTES


class LocalSource:
    def __init__(self, root: Path) -> None:
        self._root = root

    def read(self) -> dict[str, SourceFile]:
        if not self._root.is_dir():
            raise SourceError(f"content directory not found: {self._root}")
        files = {}
        for file in self._root.rglob("*"):
            path = file.relative_to(self._root).as_posix()
            if _is_content_path(path) and file.is_file() and not file.is_symlink():
                with file.open("rb") as stream:
                    content = stream.read(_read_limit(path))
                files[path] = SourceFile(size=file.stat().st_size, content=content)
        return files

    async def get_version(self) -> str:
        def latest_change() -> str:
            if not self._root.is_dir():
                raise SourceError(f"content directory not found: {self._root}")
            stats = [file.stat() for file in self._root.rglob("*") if file.is_file()]
            newest = max((stat.st_mtime_ns for stat in stats), default=0)
            return f"local-{len(stats)}-{newest}"

        return await anyio.to_thread.run_sync(latest_change)

    async def fetch(self, version: str) -> dict[str, SourceFile]:
        return await anyio.to_thread.run_sync(self.read)


class GitHubSource:
    """Reads a public repository.

    Uses the Git and archive endpoints rather than the REST API, whose anonymous limit of
    60 requests per hour per IP is easily exhausted on shared cloud addresses.
    """

    def __init__(self, client: httpx.AsyncClient, repository: str, branch: str) -> None:
        self._client = client
        self._refs_url = f"https://github.com/{repository}.git/info/refs"
        self._archive_url = f"https://codeload.github.com/{repository}/tar.gz"
        self._branch_pattern = re.compile(
            rf"([0-9a-f]{{40}}) refs/heads/{re.escape(branch)}$", re.MULTILINE
        )

    async def get_version(self) -> str:
        try:
            response = await self._client.get(self._refs_url, params={"service": "git-upload-pack"})
            response.raise_for_status()
        except httpx.HTTPError as error:
            raise SourceError(f"could not read the latest commit: {error}") from error
        match = self._branch_pattern.search(response.text)
        if match is None:
            raise SourceError("content branch not found")
        return match[1]

    async def fetch(self, version: str) -> dict[str, SourceFile]:
        with tempfile.TemporaryFile() as archive:
            try:
                async with self._client.stream("GET", f"{self._archive_url}/{version}") as response:
                    response.raise_for_status()
                    async for chunk in response.aiter_bytes():
                        archive.write(chunk)
                        if archive.tell() > MAX_ARCHIVE_BYTES:
                            raise SourceError("repository archive is too large")
            except httpx.HTTPError as error:
                raise SourceError(f"could not download the repository: {error}") from error
            archive.seek(0)
            return await anyio.to_thread.run_sync(_read_archive, archive)


def _read_archive(archive: IO[bytes]) -> dict[str, SourceFile]:
    """Read files straight from the archive; nothing is ever extracted to disk."""
    files = {}
    try:
        with tarfile.open(fileobj=archive, mode="r:gz") as tar:
            for member in tar:
                # GitHub wraps everything in a "<owner>-<repository>-<sha>/" directory.
                path = member.name.partition("/")[2]
                if member.isfile() and _is_content_path(path):
                    stream = tar.extractfile(member)
                    content = stream.read(_read_limit(path)) if stream else b""
                    files[path] = SourceFile(size=member.size, content=content)
    except (tarfile.TarError, EOFError, OSError) as error:
        raise SourceError(f"invalid repository archive: {error}") from error
    return files
