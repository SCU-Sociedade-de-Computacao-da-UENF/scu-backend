"""Content schemas: what contributors write (front matter) and what the API returns."""

from datetime import date as Date
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)


class Category(StrEnum):
    ALUMNI = "alumni"
    TCC = "tcc"
    RESEARCH = "research"
    SCIENTIFIC_INITIATION = "scientific-initiation"
    ROADMAPS = "roadmaps"
    EVENTS = "events"


def _require_host(host: str):
    def validate(url: HttpUrl) -> HttpUrl:
        if url.host != host and not (url.host or "").endswith(f".{host}"):
            raise ValueError(f"must be a {host} URL")
        return url

    return AfterValidator(validate)


Text = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Summary = Annotated[str, StringConstraints(min_length=1, max_length=400)]
Tag = Annotated[
    str, StringConstraints(max_length=40, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
]
Tags = Annotated[list[Tag], Field(max_length=10)]
LinkedInUrl = Annotated[HttpUrl, _require_host("linkedin.com")]
GitHubUrl = Annotated[HttpUrl, _require_host("github.com")]


class FrontMatter(BaseModel):
    """Base for front matter. Unknown fields are rejected so typos are caught in the PR."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CategoryMetadata(FrontMatter):
    title: Text
    description: Summary


class AlumniMetadata(FrontMatter):
    name: Text
    photo: str | None = None
    linkedin: LinkedInUrl | None = None
    github: GitHubUrl | None = None
    thesis_title: Text | None = None
    thesis_url: HttpUrl | None = None
    company: Text | None = None
    role: Text | None = None


class ArticleMetadata(FrontMatter):
    title: Text
    summary: Summary
    authors: Annotated[list[Text], Field(min_length=1, max_length=20)]
    date: Date
    cover: str | None = None
    tags: Tags = []


class AcademicMetadata(ArticleMetadata):
    """Shared by theses, research projects and scientific initiations."""

    advisor: Text | None = None
    document_url: HttpUrl | None = None
    repository_url: HttpUrl | None = None


class RoadmapMetadata(ArticleMetadata):
    subject: Text
    semester: Annotated[int, Field(ge=1, le=12)] | None = None


class EventMetadata(FrontMatter):
    title: Text
    summary: Summary
    starts_at: datetime
    ends_at: datetime | None = None
    location: Text
    registration_url: HttpUrl | None = None
    cover: str | None = None
    tags: Tags = []

    @model_validator(mode="after")
    def check_period(self):
        # Compare wall-clock times: contributors may add a timezone to only one of the fields.
        if self.ends_at and self.ends_at.replace(tzinfo=None) < self.starts_at.replace(
            tzinfo=None
        ):
            raise ValueError("ends_at must not be before starts_at")
        return self


Metadata = AlumniMetadata | AcademicMetadata | RoadmapMetadata | EventMetadata

METADATA_MODELS: dict[Category, type[FrontMatter]] = {
    Category.ALUMNI: AlumniMetadata,
    Category.TCC: AcademicMetadata,
    Category.RESEARCH: AcademicMetadata,
    Category.SCIENTIFIC_INITIATION: AcademicMetadata,
    Category.ROADMAPS: RoadmapMetadata,
    Category.EVENTS: EventMetadata,
}


class Heading(BaseModel):
    id: str
    text: str
    level: int


class ContentCard(BaseModel):
    """Compact representation, used in listings."""

    category: Category
    slug: str
    title: str
    summary: str | None
    image_url: str | None
    date: Date | None
    tags: list[str]
    reading_time_minutes: int
    metadata: Metadata


class ContentDetail(ContentCard):
    html: str
    table_of_contents: list[Heading]
    related: list[ContentCard]


class ContentPage(BaseModel):
    items: list[ContentCard]
    total: int
    page: int
    page_size: int


class CategoryInfo(BaseModel):
    category: Category
    title: str
    description: str
    total: int


class TagInfo(BaseModel):
    tag: str
    total: int


class ContentIssue(BaseModel):
    path: str
    message: str


class ContentStatus(BaseModel):
    version: str
    loaded_at: datetime
    total: int
    issues: list[ContentIssue]
