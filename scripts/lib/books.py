"""Load and validate books from books/<book_id>/."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .chapters import Chapter, TocHeading, build_chapters, flat_toc
from .languages import SOURCE_TYPE_BN, STYLE_CHOICES, lang_info
from .render import IMAGE_RE, validate_bn_markdown

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
BOOK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


def bn_path(book_dir: Path, lang: str, n: int) -> Path:
    """Bangla text of page n. A Bangla-original book has no translation: its src is the text."""
    if lang == "bn":
        return book_dir / "src" / f"{n:04d}.txt"
    return book_dir / "bn" / f"{n:04d}.md"


@dataclass
class Book:
    id: str
    dir_path: Path
    source_type: str
    lang: str
    lang_name_bn: str
    lang_dir: str
    lang_script: str
    name: str
    author: str
    source_url: str
    turath_id: int | None
    printed_pages: list[int | str | None]
    title_bn: str
    author_bn: str
    authors_bn: list[str]
    category: str
    style: str
    note_bn: str
    added: str
    single: bool
    flat: bool
    total: int
    translated: set[int]
    chapters: list[Chapter] = field(default_factory=list)
    chapter_of_page: dict[int, int] = field(default_factory=dict)

    def read_src(self, n: int) -> str:
        path = self.dir_path / "src" / f"{n:04d}.txt"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def read_bn(self, n: int) -> str | None:
        path = bn_path(self.dir_path, self.lang, n)
        if not path.exists():
            return None
        text = path.read_text(encoding="utf-8").strip()
        return text or None

    def source_link(self, n: int | None = None) -> tuple[str, str]:
        if self.source_type == "turath" and self.turath_id:
            url = f"https://app.turath.io/book/{self.turath_id}" + (f"?page={n}" if n else "")
            return url, ("তুরাসে মূল পাঠ" if n else "তুরাসে মূল কিতাব")
        if self.source_url:
            return self.source_url, "মূল উৎস"
        return "", SOURCE_TYPE_BN.get(self.source_type, self.source_type)


def load_books(books_root: Path, validate: bool = True) -> tuple[list[Book], list[str]]:
    """Load all books under `books_root`. Returns (books, validation_errors)."""
    errors: list[str] = []
    books: list[Book] = []
    if not books_root.exists():
        return books, errors

    for book_dir in sorted(books_root.iterdir()):
        if not book_dir.is_dir() or book_dir.name.startswith("."):
            continue
        meta_path = book_dir / "meta.json"
        book_path = book_dir / "book.json"
        if not meta_path.exists():
            continue

        book_id = book_dir.name
        if not BOOK_ID_RE.match(book_id):
            errors.append(f"{book_dir}: folder ID must match [a-z0-9][a-z0-9_-]*")

        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if not book_path.exists():
            errors.append(f"{book_dir}: missing book.json")
            extra: dict = {}
        else:
            extra = json.loads(book_path.read_text(encoding="utf-8"))

        added = extra.get("added", "")
        if added and not DATE_RE.match(added):
            errors.append(f"{book_path}: 'added' must be YYYY-MM-DD, got {added!r}")

        style = extra.get("style", "general")
        if style not in STYLE_CHOICES:
            errors.append(f"{book_path}: 'style' must be one of {STYLE_CHOICES}, got {style!r}")

        info = lang_info(meta.get("lang", "ar"))
        printed_pages = meta.get("printed_pages", [])
        src_files = sorted((book_dir / "src").glob("*.txt")) if (book_dir / "src").exists() else []
        total = len(printed_pages) if printed_pages else len(src_files)

        # Skip books that are still waiting for scanned-PDF OCR (0 src files yet)
        if total == 0 or not src_files:
            continue

        translated: set[int] = set()
        for n in range(1, total + 1):
            path = bn_path(book_dir, info["code"], n)
            if path.exists():
                raw = path.read_text(encoding="utf-8")
                if validate:
                    label = f"books/{book_id}/{path.parent.name}/{path.name}"
                    errors.extend(validate_bn_markdown(raw, label))
                    for block in re.split(r"\n\s*\n", raw):
                        if block.strip().startswith("!["):
                            m = IMAGE_RE.match(block.strip())
                            if not m or not (book_dir / "img" / m.group(2)).is_file():
                                errors.append(f"{label}: bad image line or missing file in img/: {block.strip()!r}")
                if raw.strip():
                    translated.add(n)

        book = Book(
            id=book_id,
            dir_path=book_dir,
            source_type=meta.get("source_type", "text"),
            lang=info["code"],
            lang_name_bn=info["name_bn"],
            lang_dir=meta.get("dir", info["dir"]),
            lang_script=info["script"],
            name=meta.get("name", book_id),
            author=meta.get("author", ""),
            source_url=meta.get("source_url", ""),
            turath_id=meta.get("turath_id"),
            printed_pages=printed_pages or list(range(1, total + 1)),
            title_bn=extra.get("title_bn") or meta.get("name", book_id),
            author_bn=extra.get("author_bn", ""),
            authors_bn=extra.get("authors_bn", []),
            category=extra.get("category", ""),
            style=style,
            note_bn=extra.get("note_bn", ""),
            added=added,
            single=bool(extra.get("single", False)),
            flat=bool(extra.get("flat", False)),
            total=total,
            translated=translated,
        )

        raw_headings = meta.get("headings", [])
        if book.single:
            toc: list[TocHeading] = []
        elif book.flat:
            toc = flat_toc(total, book.read_src)
        else:
            toc = [
                TocHeading(
                    title=h["title"],
                    level=int(h.get("level", 1)),
                    page=int(h["page"]),
                    title_bn=h.get("title_bn"),
                    part=h.get("part"),
                )
                for h in raw_headings
            ]

        intro_src = "مقدمة" if book.lang == "ar" else "Introduction"
        book.chapters = build_chapters(
            total=total,
            toc=toc,
            read_src=book.read_src,
            read_bn=book.read_bn,
            intro_src=intro_src,
            intro_bn="শুরুর পাতা",
        )
        if book.single and book.chapters:
            book.chapters[0].title_src = book.name
            book.chapters[0].title_bn = book.title_bn

        for ch in book.chapters:
            for seg in ch.segments:
                book.chapter_of_page.setdefault(seg.page, ch.no)

        books.append(book)

    return books, errors
