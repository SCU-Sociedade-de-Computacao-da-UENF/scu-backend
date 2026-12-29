"""Validate a content directory: python -m app.content.validate <path>

Used by the pull request check of the content repository, so contributors are held to
exactly the same rules the API applies.
"""

import argparse
import sys
from pathlib import Path

from app.content.parser import parse_content
from app.content.sources import LocalSource, SourceError


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate SCU content files.")
    parser.add_argument("path", type=Path, help="root of the content repository")
    arguments = parser.parse_args()

    try:
        content = parse_content(LocalSource(arguments.path).read(), asset_base_url="")
    except SourceError as error:
        print(error, file=sys.stderr)
        return 2

    for issue in content.issues:
        print(f"❌ {issue.path}\n   {issue.message}")
    print(f"{len(content.items)} valid item(s), {len(content.issues)} problem(s)")
    return 1 if content.issues else 0


if __name__ == "__main__":
    sys.exit(main())
