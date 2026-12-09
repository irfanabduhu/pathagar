#!/usr/bin/env python3
"""Import an EPUB, Markdown, or plain-text book into books/<id>/.

Splits text cleanly into translation-friendly sections (src/0001.txt, ...)
while keeping paragraph boundaries intact and building meta.json TOC headings.

Usage:
    python3 scripts/import_ebook.py book.epub --id camus-stranger --lang fr --title "L'Étranger" --author "Albert Camus" --style literary
    python3 scripts/import_ebook.py essay.md --id my-essay --lang en --title "My Essay" --author "Jane Doe"
"""

from __future__ import annotations

import argparse
import html
import json
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.lib.languages import STYLE_CHOICES, lang_info, today_iso  # noqa: E402


class _XHTMLToBlocks(HTMLParser):
    """Lightweight XHTML -> simple markdown blocks (## headings, > quotes, paragraphs)."""

    BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}
    HEADING_TAGS = {"h1", "h2", "h3"}
    SKIP_TAGS = {"script", "style", "head", "nav"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[str] = []
        self._buf: list[str] = []
        self._skip_depth = 0
        self._in_heading: str | None = None
        self._in_quote = 0

    def _flush(self) -> None:
        text = re.sub(r"[ \t\r\n]+", " ", "".join(self._buf)).strip()
        self._buf.clear()
        if not text:
            return
        if self._in_heading:
            self.blocks.append(f"## {text}")
        elif self._in_quote > 0:
            self.blocks.append(f"> {text}")
        else:
            self.blocks.append(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if t == "br":
            self._buf.append("\n")
            return
        if t in self.BLOCK_TAGS:
            self._flush()
        if t in self.HEADING_TAGS:
            self._in_heading = t
        elif t == "blockquote":
            self._in_quote += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth:
            return
        if t in self.BLOCK_TAGS:
            self._flush()
        if t == self._in_heading:
            self._in_heading = None
        elif t == "blockquote":
            self._in_quote = max(0, self._in_quote - 1)

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self._buf.append(data)

    def finish(self) -> list[str]:
        self._flush()
        return self.blocks


def extract_epub_blocks(epub_path: Path) -> tuple[list[str], dict[str, str]]:
    """Return (markdown blocks, extracted metadata dict) from an EPUB file."""
    blocks: list[str] = []
    meta_out: dict[str, str] = {}

    with zipfile.ZipFile(epub_path, "r") as zf:
        container_xml = zf.read("META-INF/container.xml")
        container = ET.fromstring(container_xml)
        rootfile = container.find(".//{*}rootfile")
        if rootfile is None or "full-path" not in rootfile.attrib:
            raise ValueError("Invalid EPUB: missing rootfile in META-INF/container.xml")
        opf_path = rootfile.attrib["full-path"]
        opf_dir = posixpath.dirname(opf_path)

        opf = ET.fromstring(zf.read(opf_path))
        title_el = opf.find(".//{*}metadata/{*}title")
        creator_el = opf.find(".//{*}metadata/{*}creator")
        lang_el = opf.find(".//{*}metadata/{*}language")
        if title_el is not None and title_el.text:
            meta_out["title"] = title_el.text.strip()
        if creator_el is not None and creator_el.text:
            meta_out["author"] = creator_el.text.strip()
        if lang_el is not None and lang_el.text:
            meta_out["lang"] = lang_el.text.strip().split("-")[0].lower()

        manifest: dict[str, tuple[str, str]] = {}
        for item in opf.findall(".//{*}manifest/{*}item"):
            item_id = item.attrib.get("id", "")
            href = item.attrib.get("href", "")
            media = item.attrib.get("media-type", "")
            manifest[item_id] = (href, media)

        for itemref in opf.findall(".//{*}spine/{*}itemref"):
            idref = itemref.attrib.get("idref", "")
            if idref not in manifest:
                continue
            href, media = manifest[idref]
            if "html" not in media and not href.lower().endswith((".xhtml", ".html", ".htm")):
                continue
            member = posixpath.normpath(posixpath.join(opf_dir, href)) if opf_dir else href
            try:
                raw = zf.read(member).decode("utf-8", errors="replace")
            except KeyError:
                continue
            parser = _XHTMLToBlocks()
            parser.feed(raw)
            blocks.extend(parser.finish())

    return blocks, meta_out


def extract_text_blocks(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"\r\n?", "\n", text)
    # Normalize markdown headings (#..###) into ## for consistent TOC extraction
    lines: list[str] = []
    for line in text.split("\n"):
        m = re.match(r"^#{1,3}\s+(.+)$", line.strip())
        if m:
            lines.append("")
            lines.append(f"## {m.group(1).strip()}")
            lines.append("")
        else:
            lines.append(line)
    joined = "\n".join(lines).strip()
    return [b.strip() for b in re.split(r"\n\s*\n", joined) if b.strip()]


def chunk_blocks(blocks: list[str], target_chars: int = 1800) -> list[str]:
    """Group blocks into pages of ~target_chars, starting a new page before ## headings when sensible."""
    pages: list[str] = []
    cur: list[str] = []
    cur_len = 0

    for block in blocks:
        is_heading = block.startswith("## ")
        if cur and is_heading and cur_len >= target_chars // 3:
            pages.append("\n\n".join(cur) + "\n")
            cur = [block]
            cur_len = len(block)
            continue
        if cur and not is_heading and cur_len + len(block) > target_chars and cur_len >= target_chars // 2:
            pages.append("\n\n".join(cur) + "\n")
            cur = [block]
            cur_len = len(block)
            continue
        cur.append(block)
        cur_len += len(block) + 2

    if cur:
        pages.append("\n\n".join(cur) + "\n")
    return pages


def extract_headings_from_pages(pages: list[str]) -> list[dict]:
    headings: list[dict] = []
    for idx, text in enumerate(pages, 1):
        for block in re.split(r"\n\s*\n", text.strip()):
            b = block.strip()
            if b.startswith("## "):
                title = html.unescape(b[3:].strip())
                headings.append({"title": title, "level": 1, "page": idx})
    return headings


def main() -> None:
    parser = argparse.ArgumentParser(description="Import an EPUB, Markdown, or TXT book into books/<id>/")
    parser.add_argument("input_file", type=Path, help="Path to .epub, .md, or .txt file")
    parser.add_argument("--id", required=True, dest="book_id", help="URL-safe book folder ID (e.g. camus-stranger)")
    parser.add_argument("--lang", help="ISO language code (ar, ur, fa, fr, en, ...)")
    parser.add_argument("--title", help="Original-language title (defaults to EPUB metadata or filename)")
    parser.add_argument("--author", default="", help="Original-language author name")
    parser.add_argument("--style", choices=STYLE_CHOICES, default="general", help="Translation style preset")
    parser.add_argument("--category", default="", help="Bangla category label for home page grouping")
    parser.add_argument("--chunk-size", type=int, default=1800, help="Approx characters per page file (default: 1800)")
    args = parser.parse_args()

    src_path: Path = args.input_file
    if not src_path.exists():
        sys.exit(f"Error: file not found: {src_path}")

    ext = src_path.suffix.lower()
    extracted_meta: dict[str, str] = {}
    if ext == ".epub":
        blocks, extracted_meta = extract_epub_blocks(src_path)
        source_type = "epub"
    elif ext in {".md", ".markdown", ".txt"}:
        blocks = extract_text_blocks(src_path)
        source_type = "text"
    else:
        sys.exit(f"Unsupported format {ext!r}. Use .epub, .md, or .txt (or scripts/import_pdf.py for PDFs).")

    if not blocks:
        sys.exit("Error: no readable text extracted from input file.")

    lang = args.lang or extracted_meta.get("lang") or "en"
    info = lang_info(lang)
    title = args.title or extracted_meta.get("title") or src_path.stem
    author = args.author or extracted_meta.get("author") or ""

    pages = chunk_blocks(blocks, target_chars=args.chunk_size)
    headings = extract_headings_from_pages(pages)

    out = ROOT / "books" / args.book_id
    (out / "src").mkdir(parents=True, exist_ok=True)
    (out / "bn").mkdir(exist_ok=True)

    for i, page_text in enumerate(pages, 1):
        (out / "src" / f"{i:04d}.txt").write_text(page_text, encoding="utf-8")

    meta_doc = {
        "id": args.book_id,
        "source_type": source_type,
        "lang": info["code"],
        "dir": info["dir"],
        "name": title,
        "author": author,
        "source_url": "",
        "printed_pages": list(range(1, len(pages) + 1)),
        "headings": headings,
    }
    (out / "meta.json").write_text(
        json.dumps(meta_doc, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    book_json = out / "book.json"
    if not book_json.exists():
        starter = {
            "title_bn": "",
            "author_bn": "",
            "category": args.category,
            "style": args.style,
            "note_bn": "",
            "added": today_iso(),
        }
        book_json.write_text(
            json.dumps(starter, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(f"Imported {title!r} ({len(pages)} sections, {len(headings)} headings, lang={info['code']}) -> {out}")


if __name__ == "__main__":
    main()
