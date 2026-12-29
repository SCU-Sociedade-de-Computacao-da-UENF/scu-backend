from app.content.markdown import MarkdownDocument


def render(source: str, image_urls: dict[str, str] | None = None):
    return MarkdownDocument(source).render(image_urls or {})


def test_headings_have_matching_unique_anchors():
    result = render("## Introdução\n\ntext\n\n## Introdução\n\n### With `code`")

    assert [(h.text, h.level) for h in result.headings] == [
        ("Introdução", 2),
        ("Introdução", 2),
        ("With code", 3),
    ]
    assert len({h.id for h in result.headings}) == 3
    for heading in result.headings:
        assert f'id="{heading.id}"' in result.html


def test_raw_html_and_unsafe_links_are_neutralized():
    result = render("<script>alert(1)</script>\n\n[x](javascript:alert(1))")

    assert "<script" not in result.html
    assert "<a" not in result.html


def test_images_are_rewritten_and_lazy_loaded():
    document = MarkdownDocument("![A chart](images/a/chart.png)")

    assert document.images == ["images/a/chart.png"]
    html = document.render({"images/a/chart.png": "https://cdn.test/chart.png"}).html
    assert 'src="https://cdn.test/chart.png"' in html
    assert 'alt="A chart"' in html
    assert 'loading="lazy"' in html


def test_relative_links_are_reported():
    document = MarkdownDocument("[a](../other.md) [b](#top) [c](https://uenf.br)")

    assert document.invalid_links == ["../other.md"]


def test_code_language_and_tables_are_preserved():
    result = render("```python\nprint(1)\n```\n\n| a |\n|---|\n| b |")

    assert 'class="language-python"' in result.html
    assert "<table>" in result.html


def test_reading_time_rounds_up():
    assert render("").reading_time_minutes == 1
    assert render("word " * 201).reading_time_minutes == 2
