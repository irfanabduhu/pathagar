#!/usr/bin/env python3
"""Import a text PDF or prepare a scanned PDF for AI Vision OCR.

Text PDF mode (uses Poppler's `pdftotext`):
    python3 scripts/import_pdf.py book.pdf --id my-book --lang en --title "Title" --author "Author"

Scanned PDF mode (uses Poppler's `pdftoppm` to render PNGs into books/<id>/scans/):
    python3 scripts/import_pdf.py scanned.pdf --id urdu-book --lang ur --title "عنوان" --author "مصنف" --scanned --dpi 200

Refresh TOC headings in meta.json after OCR / editing src/:
    python3 scripts/import_pdf.py --refresh-toc urdu-book
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.lib.languages import STYLE_CHOICES, lang_info, today_iso  # noqa: E402


def refresh_toc(book_id: str) -> None:
    book_dir = ROOT / "books" / book_id
    meta_path = book_dir / "meta.json"
    if not meta_path.exists():
        sys.exit(f"Error: {meta_path} not found")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    src_files = sorted((book_dir / "src").glob("*.txt"))
    headings: list[dict] = []
    for path in src_files:
        if not path.stem.isdigit():
            continue
        page_no = int(path.stem)
        text = path.read_text(encoding="utf-8")
        for block in re.split(r"\n\s*\n", text.strip()):
            b = block.strip()
            if b.startswith("## "):
                headings.append({"title": b[3:].strip(), "level": 1, "page": page_no})
    # Keep the hand-set chapter/section roles of headings that are still there.
    old: dict[tuple, list[dict]] = {}
    for h in meta.get("headings", []):
        old.setdefault((h["page"], h["title"]), []).append(h)
    for h in headings:
        if prev := old.get((h["page"], h["title"])):
            h.update(prev.pop(0))
    meta["headings"] = headings
    if src_files:
        total = max(int(p.stem) for p in src_files if p.stem.isdigit())
        if len(meta.get("printed_pages", [])) < total:
            meta["printed_pages"] = list(range(1, total + 1))
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated TOC for {book_id}: {len(headings)} headings across {len(src_files)} source pages")


def clean_pdf_page(raw: str) -> str:
    text = re.sub(r"\r\n?", "\n", raw)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n" if text.strip() else ""


def import_text_pdf(pdf_path: Path, out: Path) -> int:
    if not shutil.which("pdftotext"):
        sys.exit("Error: `pdftotext` not found. Install poppler (`brew install poppler`).")
    proc = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", str(pdf_path), "-"],
        capture_output=True,
        text=True,
        check=True,
    )
    raw_pages = proc.stdout.split("\f")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages.pop()
    if not raw_pages:
        sys.exit("Error: no text pages found. If this is a scanned PDF, re-run with --scanned.")

    non_empty = 0
    for i, page in enumerate(raw_pages, 1):
        cleaned = clean_pdf_page(page)
        if cleaned:
            non_empty += 1
        (out / "src" / f"{i:04d}.txt").write_text(cleaned or "[খালি পৃষ্ঠা]\n", encoding="utf-8")

    if non_empty == 0:
        sys.exit(
            "Error: pdftotext extracted 0 non-empty pages — this looks like a scanned PDF. "
            "Re-run with --scanned to render page images for Vision OCR."
        )
    return len(raw_pages)


def pdf_page_count(pdf_path: Path) -> int:
    if not shutil.which("pdfinfo"):
        sys.exit("Error: `pdfinfo` not found. Install poppler (`brew install poppler`).")
    proc = subprocess.run(
        ["pdfinfo", str(pdf_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    m = re.search(r"^Pages:\s+(\d+)", proc.stdout, re.M)
    if not m:
        sys.exit(f"Error: could not read page count from pdfinfo for {pdf_path}")
    return int(m.group(1))


def import_scanned_pdf(
    pdf_path: Path,
    out: Path,
    dpi: int,
    first: int | None = None,
    last: int | None = None,
    init_only: bool = False,
) -> tuple[int, int]:
    """Render scanned PDF pages to PNGs in out/scans/. Returns (total_pdf_pages, rendered_count)."""
    total = pdf_page_count(pdf_path)
    if init_only:
        return total, 0
    if not shutil.which("pdftoppm"):
        sys.exit("Error: `pdftoppm` not found. Install poppler (`brew install poppler`).")
    scans_dir = out / "scans"
    scans_dir.mkdir(parents=True, exist_ok=True)
    prefix = scans_dir / "page"
    cmd = ["pdftoppm", "-png", "-r", str(dpi)]
    if first is not None:
        cmd.extend(["-f", str(first)])
    if last is not None:
        cmd.extend(["-l", str(last)])
    cmd.extend([str(pdf_path), str(prefix)])
    subprocess.run(cmd, check=True)
    rendered = sorted(scans_dir.glob("page-*.png"))
    if not rendered:
        sys.exit("Error: pdftoppm produced no images.")
    for img in rendered:
        m = re.search(r"page-(\d+)\.png$", img.name)
        if not m:
            continue
        page_no = int(m.group(1))
        target = scans_dir / f"{page_no:04d}.png"
        if img != target:
            img.rename(target)
    return total, len(rendered)


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a text or scanned PDF into books/<id>/")
    parser.add_argument("pdf_file", nargs="?", type=Path, help="Path to PDF file")
    parser.add_argument("--id", dest="book_id", help="URL-safe book folder ID")
    parser.add_argument("--lang", default="en", help="Source language code (ar, ur, fa, fr, en, ...)")
    parser.add_argument("--title", help="Original-language title")
    parser.add_argument("--author", default="", help="Original-language author")
    parser.add_argument("--source-url", default="", help="Original source URL (e.g. Archive.org link)")
    parser.add_argument("--style", choices=STYLE_CHOICES, default="general", help="Translation style preset")
    parser.add_argument("--category", default="", help="Bangla category label")
    parser.add_argument("--scanned", action="store_true", help="Render PDF pages to PNGs in scans/ for Vision OCR")
    parser.add_argument("--dpi", type=int, default=200, help="DPI for --scanned rendering (default: 200)")
    parser.add_argument("--first", type=int, help="First page to render (1-based, with --scanned)")
    parser.add_argument("--last", type=int, help="Last page to render (1-based, with --scanned)")
    parser.add_argument("--init-only", action="store_true", help="Initialize meta.json/book.json without rendering PNGs yet (with --scanned)")
    parser.add_argument("--refresh-toc", metavar="BOOK_ID", help="Rebuild meta.json headings from src/NNNN.txt")
    args = parser.parse_args()

    if args.refresh_toc:
        refresh_toc(args.refresh_toc)
        return

    if not args.pdf_file or not args.book_id:
        parser.error("Provide <pdf_file> and --id <book_id> (or use --refresh-toc <book_id>).")
    if not args.pdf_file.exists():
        sys.exit(f"Error: PDF not found: {args.pdf_file}")

    info = lang_info(args.lang)
    out = ROOT / "books" / args.book_id
    (out / "src").mkdir(parents=True, exist_ok=True)
    (out / "bn").mkdir(exist_ok=True)

    rendered_count = 0
    if args.scanned:
        total, rendered_count = import_scanned_pdf(
            args.pdf_file,
            out,
            dpi=args.dpi,
            first=args.first,
            last=args.last,
            init_only=args.init_only,
        )
        source_type = "scan"
    else:
        total = import_text_pdf(args.pdf_file, out)
        source_type = "pdf"

    title = args.title or args.pdf_file.stem
    meta_path = out / "meta.json"
    if not meta_path.exists():
        meta_doc = {
            "id": args.book_id,
            "source_type": source_type,
            "lang": info["code"],
            "dir": info["dir"],
            "name": title,
            "author": args.author,
            "source_url": args.source_url,
            "printed_pages": list(range(1, total + 1)),
            "headings": [],
        }
        meta_path.write_text(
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

    if args.scanned:
        if args.init_only:
            print(
                f"Initialized scanned book {args.book_id} ({total} pages) -> {out}\n"
                f"Render a batch when ready: python3 scripts/import_pdf.py {args.pdf_file} --id {args.book_id} --scanned --first 1 --last 20"
            )
        else:
            print(
                f"Rendered {rendered_count} of {total} scanned pages -> {out / 'scans'}\n"
                f"Next: run Vision OCR per AGENTS.md into {out / 'src/NNNN.txt'}, "
                f"then run: python3 scripts/import_pdf.py --refresh-toc {args.book_id}"
            )
    else:
        print(f"Extracted {total} text pages -> {out / 'src'}")


if __name__ == "__main__":
    main()
