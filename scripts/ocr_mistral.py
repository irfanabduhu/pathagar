#!/usr/bin/env python3
"""OCR a scanned PDF into books/<id>/src/NNNN.txt with Mistral OCR.

    uv run scripts/import_pdf.py book.pdf --id my-book --lang bn --scanned --init-only
    uv run scripts/ocr_mistral.py book.pdf --id my-book

The key comes from MISTRAL_API_KEY or ~/.config/mistral/key. The raw response is kept in
books/<id>/scans/ocr.json (gitignored). Existing src/ pages are never overwritten.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL = "mistral-ocr-4-1"


def ocr(pdf: Path) -> dict:
    key = os.environ.get("MISTRAL_API_KEY") or (Path.home() / ".config/mistral/key").read_text().strip()
    body = {
        "model": MODEL,
        "document": {
            "type": "document_url",
            "document_url": "data:application/pdf;base64," + base64.b64encode(pdf.read_bytes()).decode(),
        },
        "extract_header": True,
        "extract_footer": True,
    }
    request = urllib.request.Request(
        "https://api.mistral.ai/v1/ocr",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        return json.load(response)


def page_text(markdown: str) -> str:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", markdown)
    text = re.sub(r"^#{1,6} ", "## ", text, flags=re.M)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return (text or "[খালি পৃষ্ঠা]") + "\n"


def write_pages(response: dict, src: Path, start: int = 1) -> int:
    """Write src/NNNN.txt, where src page 1 is PDF page `start`."""
    pages = {p["index"] + 2 - start: p["markdown"] for p in response["pages"]}
    pages = {n: md for n, md in pages.items() if n >= 1}
    existing = [n for n in pages if (src / f"{n:04d}.txt").exists()]
    if existing:
        sys.exit(f"Error: {len(existing)} pages already exist in {src}; remove them to OCR again")
    src.mkdir(parents=True, exist_ok=True)
    for n, markdown in pages.items():
        (src / f"{n:04d}.txt").write_text(page_text(markdown), encoding="utf-8")
    return len(pages)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--id", dest="book_id", required=True)
    args = parser.parse_args()

    book = ROOT / "books" / args.book_id
    meta = json.loads((book / "meta.json").read_text(encoding="utf-8"))
    raw = book / "scans" / "ocr.json"
    if raw.exists():  # reuse the paid response
        response = json.loads(raw.read_text(encoding="utf-8"))
    else:
        response = ocr(args.pdf)
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
    count = write_pages(response, book / "src", meta.get("pdf_start_page", 1))
    print(f"Wrote {count} pages -> {book / 'src'}")


if __name__ == "__main__":
    main()
