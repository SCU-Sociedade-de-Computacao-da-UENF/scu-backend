import pytest

from app.content.parser import MAX_IMAGE_BYTES, SourceFile, parse_content
from tests.factories import article, image_file, readmes, text_file


def parse(files: dict[str, SourceFile]):
    return parse_content(readmes() | files, "https://cdn.test/sha")


def test_alumni_profile():
    result = parse(
        {
            "alumni/ana-souza.md": text_file(
                "---\nname: Ana Souza\nphoto: images/ana-souza/photo.png\n"
                "linkedin: https://www.linkedin.com/in/ana\ngithub:\n"
                "thesis_title: Grafos\ncompany: ACME\nrole: Engineer\n---\n"
            ),
            "alumni/images/ana-souza/photo.png": image_file(),
        }
    )

    assert result.issues == []
    card = result.items[0].card
    photo_url = "https://cdn.test/sha/alumni/images/ana-souza/photo.png"
    assert (card.title, card.summary, card.image_url) == ("Ana Souza", "Engineer · ACME", photo_url)
    assert card.metadata.photo == photo_url
    assert card.metadata.github is None


def test_templates_and_files_outside_categories_are_ignored():
    result = parse({"tcc/_template.md": text_file("anything"), "README.md": text_file("hi")})

    assert result.items == []
    assert result.issues == []


def test_invalid_file_does_not_affect_others():
    result = parse(
        {"tcc/good.md": text_file(article()), "tcc/bad.md": text_file("no front matter")}
    )

    assert [item.card.slug for item in result.items] == ["good"]
    assert [issue.path for issue in result.issues] == ["tcc/bad.md"]


@pytest.mark.parametrize(
    ("path", "text", "message"),
    [
        ("tcc/Meu TCC.md", article(), "file name must use only"),
        ("tcc/a.md", article(titel="x"), "titel: Extra inputs"),
        ("tcc/a.md", article(date="soon"), "date:"),
        ("tcc/a.md", article(tags="[Not Valid]"), "tags.0:"),
        ("tcc/a.md", article(title="a: b: c"), "invalid fields block"),
        ("tcc/a.md", article(cover="images/a/missing.png"), "not found or invalid"),
        ("tcc/a.md", article(body="![x](https://evil.test/x.png)"), "external images"),
        ("tcc/a.md", article(body="![x](images/b/x.png)"), "must be a file in images/a/"),
        ("tcc/a.md", article(body="[x](../b.md)"), "links must start with"),
        ("tcc/notes.txt", "hi", "unexpected file"),
        ("alumni/a.md", "---\nname: A\ngithub: https://evil.test/a\n---\n", "github.com URL"),
        ("alumni/a.md", "---\nname: A\nemail: a@b.c\n---\n", "email: Extra inputs"),
        (
            "events/a.md",
            "---\ntitle: A\nsummary: B\nlocation: C\nstarts_at: 2026-02-02T10:00:00-03:00\n"
            "ends_at: 2026-02-01 10:00\n---\n",
            "ends_at must not be before",
        ),
    ],
)
def test_contributor_mistakes_are_explained(path, text, message):
    result = parse({path: text_file(text)})

    assert result.items == []
    assert message in result.issues[0].message


@pytest.mark.parametrize(
    ("image", "message"),
    [
        (image_file(size=MAX_IMAGE_BYTES + 1), "the limit is 2 MB"),
        (image_file(content=b"<svg></svg>"), "does not match its image extension"),
    ],
)
def test_invalid_images_are_rejected(image, message):
    result = parse({"tcc/a.md": text_file(article()), "tcc/images/a/x.png": image})

    assert message in result.issues[0].message


def test_image_limits_and_orphans():
    files = {f"tcc/images/a/{index}.png": image_file() for index in range(11)}
    files |= {"tcc/a.md": text_file(article()), "tcc/images/ghost/x.png": image_file()}

    messages = [issue.message for issue in parse(files).issues]

    assert "has 11 images, the limit is 10" in messages
    assert any("do not belong to any item" in message for message in messages)


def test_missing_category_description_is_reported():
    result = parse_content({}, "")

    assert len(result.issues) == len(result.categories) == 6
