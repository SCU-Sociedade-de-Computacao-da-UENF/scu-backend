"""Turns repository files into validated content.

Repository layout:

    <category>/README.md               category title and description
    <category>/_template.md            ignored, as is any file starting with "_"
    <category>/<slug>.md               one item
    <category>/images/<slug>/<file>    images that belong to that item
"""

import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date as Date
from pathlib import PurePosixPath
from urllib.parse import unquote

import yaml
from pydantic import ValidationError

from app.content.markdown import MarkdownDocument
from app.content.models import (
    METADATA_MODELS,
    AlumniMetadata,
    Category,
    CategoryMetadata,
    ContentCard,
    ContentIssue,
    EventMetadata,
    FrontMatter,
    Heading,
)

MAX_MARKDOWN_BYTES = 200 * 1024
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGES_PER_ITEM = 10
# Enough bytes to identify an image format.
SIGNATURE_BYTES = 12

SLUG_PATTERN = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
FRONT_MATTER_PATTERN = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)(.*)", re.DOTALL | re.M)


class ContentError(Exception):
    """A problem a contributor can fix."""


@dataclass(frozen=True)
class SourceFile:
    """A repository file. Images only keep their first bytes, enough to check the format."""

    size: int
    content: bytes


@dataclass(frozen=True)
class ContentItem:
    card: ContentCard
    html: str
    headings: list[Heading]
    search_text: str


@dataclass
class ParsedContent:
    categories: dict[Category, CategoryMetadata] = field(default_factory=dict)
    items: list[ContentItem] = field(default_factory=list)
    issues: list[ContentIssue] = field(default_factory=list)


def is_image(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}


def parse_content(files: Mapping[str, SourceFile], asset_base_url: str) -> ParsedContent:
    """Parse every category. Invalid files become issues and never affect the others."""
    result = ParsedContent()
    for category in Category:
        category_files = {
            path: file for path, file in files.items() if path.startswith(f"{category}/")
        }
        _parse_category(category, category_files, asset_base_url, result)
    return result


def _parse_category(
    category: Category,
    files: Mapping[str, SourceFile],
    asset_base_url: str,
    result: ParsedContent,
) -> None:
    def report(path: str, error: ContentError) -> None:
        result.issues.append(ContentIssue(path=path, message=str(error)))

    readme_path = f"{category}/README.md"
    documents: dict[str, SourceFile] = {}
    images: dict[str, set[str]] = defaultdict(set)

    for path, file in sorted(files.items()):
        parts = PurePosixPath(path).parts
        if path == readme_path or parts[-1].startswith(("_", ".")):
            continue
        try:
            if len(parts) == 2 and path.endswith(".md"):
                slug = parts[1].removesuffix(".md")
                _check_slug(slug)
                documents[slug] = file
            elif len(parts) == 4 and parts[1] == "images" and is_image(path):
                _check_image(path, file)
                images[parts[2]].add(path)
            else:
                raise ContentError(
                    f"unexpected file: use {category}/<name>.md for content and "
                    f"{category}/images/<name>/ for JPG, PNG or WebP images"
                )
        except ContentError as error:
            report(path, error)

    try:
        if readme_path not in files:
            raise ContentError("missing category description")
        metadata, _ = _read_document(files[readme_path], CategoryMetadata)
        result.categories[category] = metadata
    except ContentError as error:
        report(readme_path, error)
        result.categories[category] = CategoryMetadata(
            title=category.value.replace("-", " ").title(), description=category.value
        )

    for slug, item_images in sorted(images.items()):
        if slug not in documents:
            report(
                f"{category}/images/{slug}",
                ContentError(f"images do not belong to any item: {category}/{slug}.md not found"),
            )
        elif len(item_images) > MAX_IMAGES_PER_ITEM:
            report(
                f"{category}/images/{slug}",
                ContentError(f"has {len(item_images)} images, the limit is {MAX_IMAGES_PER_ITEM}"),
            )

    for slug, file in documents.items():
        try:
            item = _parse_item(category, slug, file, images.get(slug, set()), asset_base_url)
            result.items.append(item)
        except ContentError as error:
            report(f"{category}/{slug}.md", error)


def _check_slug(slug: str) -> None:
    if not SLUG_PATTERN.fullmatch(slug):
        raise ContentError(
            "file name must use only lowercase letters without accents, numbers and hyphens, "
            "like filipe-samuel.md"
        )


def _check_image(path: str, file: SourceFile) -> None:
    if file.size > MAX_IMAGE_BYTES:
        raise ContentError(
            f"image has {file.size / 1024 / 1024:.1f} MB, "
            f"the limit is {MAX_IMAGE_BYTES // 1024 // 1024} MB"
        )
    head = file.content
    formats = {
        ".jpg": head.startswith(b"\xff\xd8\xff"),
        ".png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        ".webp": head[:4] == b"RIFF" and head[8:12] == b"WEBP",
    }
    formats[".jpeg"] = formats[".jpg"]
    if not formats[PurePosixPath(path).suffix.lower()]:
        raise ContentError("file content does not match its image extension")


def _read_document[T: FrontMatter](file: SourceFile, model: type[T]) -> tuple[T, str]:
    if file.size > MAX_MARKDOWN_BYTES:
        raise ContentError(f"file is larger than {MAX_MARKDOWN_BYTES // 1024} KB")
    try:
        text = file.content.decode("utf-8-sig").replace("\r\n", "\n")
    except UnicodeDecodeError as error:
        raise ContentError("file must be encoded as UTF-8") from error

    match = FRONT_MATTER_PATTERN.match(text)
    if not match:
        raise ContentError("file must start with a block of fields between two '---' lines")
    try:
        data = yaml.safe_load(match[1])
    except (yaml.YAMLError, ValueError, RecursionError) as error:
        detail = " ".join(str(error).split())
        raise ContentError(f"invalid fields block: {detail}") from error
    if not isinstance(data, dict):
        raise ContentError("fields block must contain 'field: value' lines")

    # Fields left blank in the template are the same as absent ones.
    filled = {str(key): value for key, value in data.items() if value not in (None, "")}
    try:
        return model.model_validate(filled), match[2]
    except ValidationError as error:
        raise ContentError(_describe(error)) from error


def _describe(error: ValidationError) -> str:
    messages = []
    for detail in error.errors():
        location = ".".join(str(part) for part in detail["loc"])
        message = detail["msg"].removeprefix("Value error, ")
        messages.append(f"{location}: {message}" if location else message)
    return "; ".join(messages)


def _parse_item(
    category: Category,
    slug: str,
    file: SourceFile,
    images: set[str],
    asset_base_url: str,
) -> ContentItem:
    metadata, body = _read_document(file, METADATA_MODELS[category])
    document = MarkdownDocument(body)

    if document.invalid_links:
        raise ContentError(
            f"links must start with https://, http://, mailto: or #: {document.invalid_links[0]}"
        )

    def image_url(reference: str) -> str:
        path = f"{category}/{unquote(reference).removeprefix('./')}"
        if path not in images:
            raise ContentError(
                f"image '{reference}' not found or invalid: "
                f"it must be a file in images/{slug}/ (external images are not allowed)"
            )
        return f"{asset_base_url}/{path}"

    rendered = document.render({reference: image_url(reference) for reference in document.images})

    summary: str | None
    published: Date | None
    if isinstance(metadata, AlumniMetadata):
        title, image, published, tags = metadata.name, metadata.photo, None, []
        summary = " · ".join(filter(None, [metadata.role, metadata.company])) or None
        extra = [metadata.thesis_title or ""]
    else:
        title, summary = metadata.title, metadata.summary
        image, tags = metadata.cover, list(dict.fromkeys(metadata.tags))
        if isinstance(metadata, EventMetadata):
            published = metadata.starts_at.date()
            extra = [metadata.location]
        else:
            published = metadata.date
            extra = [
                *metadata.authors,
                getattr(metadata, "advisor", None) or "",
                getattr(metadata, "subject", None) or "",
            ]

    resolved_image = image_url(image) if image else None
    if resolved_image:
        # Expose the same absolute URL in the metadata, never a repository path.
        image_field = "photo" if isinstance(metadata, AlumniMetadata) else "cover"
        metadata = metadata.model_copy(update={image_field: resolved_image})

    card = ContentCard(
        category=category,
        slug=slug,
        title=title,
        summary=summary,
        image_url=resolved_image,
        date=published,
        tags=tags,
        reading_time_minutes=rendered.reading_time_minutes,
        metadata=metadata,
    )
    search_text = "\n".join([title, summary or "", *tags, *extra, rendered.text])
    return ContentItem(
        card=card, html=rendered.html, headings=rendered.headings, search_text=search_text
    )
