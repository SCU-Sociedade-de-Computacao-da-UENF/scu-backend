from app.content.parser import SourceFile

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 8


def text_file(text: str) -> SourceFile:
    content = text.encode()
    return SourceFile(size=len(content), content=content)


def image_file(content: bytes = PNG, size: int = 1000) -> SourceFile:
    return SourceFile(size=size, content=content)


def article(title: str = "Title", tags: str = "[]", date: str = "2026-01-10", **extra) -> str:
    fields = {
        "title": title,
        "summary": "A summary",
        "authors": "[Ana]",
        "date": date,
        "tags": tags,
    } | extra
    body = fields.pop("body", "## Start\n\nHello")
    lines = "\n".join(f"{key}: {value}" for key, value in fields.items())
    return f"---\n{lines}\n---\n{body}"


def readmes() -> dict[str, SourceFile]:
    categories = ["alumni", "tcc", "research", "scientific-initiation", "roadmaps", "events"]
    return {
        f"{name}/README.md": text_file(f"---\ntitle: {name}\ndescription: About {name}\n---\n")
        for name in categories
    }
