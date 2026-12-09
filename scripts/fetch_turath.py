#!/usr/bin/env python3
"""Download a classical Arabic book from Turath into books/<id>/.

Usage:
    python3 scripts/fetch_turath.py 6848
    python3 scripts/fetch_turath.py 6848 --id dhahabi-kabair
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.lib.languages import today_iso  # noqa: E402

TITLE_SPAN = re.compile(r'<span data-type="title"[^>]*>(.*?)</span>', re.S)

# Rare Arabic honorific ligatures that many web fonts render as boxes; ﷺ is kept.
HONORIFICS = {
    "﵀": "رحمه الله",
    "﵁": "رضي الله عنه",
    "﵂": "رضي الله عنها",
    "﵃": "رضي الله عنهم",
    "﵄": "رضي الله عنهما",
    "﵇": "عليه السلام",
    "﵈": "عليهم السلام",
    "﵊": "عليه الصلاة والسلام",
    "﵍": "عليها السلام",
    "﵎": "تبارك وتعالى",
    "﵏": "رحمهم الله",
    "﷾": "سبحانه وتعالى",
    "﷿": "عز وجل",
}


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "pathagar-reader (personal translation library)"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def clean_turath_text(text: str) -> str:
    text = TITLE_SPAN.sub(lambda m: "\n## " + m.group(1).strip() + "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    for ch, words in HONORIFICS.items():
        text = text.replace(ch, f" {words} ")
    text = re.sub(r" {2,}", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch a Turath book into books/<id>/")
    parser.add_argument("turath_id", help="Numeric Turath book ID (e.g. 6848)")
    parser.add_argument("--id", dest="book_id", help="Custom folder/URL ID (default: turath-<turath_id>)")
    args = parser.parse_args()

    turath_id = str(args.turath_id).strip()
    if not turath_id.isdigit():
        sys.exit(f"Error: turath_id must be numeric, got {turath_id!r}")
    book_id = args.book_id or f"turath-{turath_id}"

    book = fetch_json(f"https://files.turath.io/books-v3/{turath_id}.json")
    meta = fetch_json(f"https://api.turath.io/book?id={turath_id}&include=indexes&ver=3")
    pages = book["pages"]

    out = ROOT / "books" / book_id
    (out / "src").mkdir(parents=True, exist_ok=True)
    (out / "bn").mkdir(exist_ok=True)

    for i, page in enumerate(pages, 1):
        (out / "src" / f"{i:04d}.txt").write_text(clean_turath_text(page["text"]), encoding="utf-8")

    info = meta["meta"].get("info") or ""
    author_match = re.search(r"المؤلف:\s*(.+)", info)
    meta_doc = {
        "id": book_id,
        "source_type": "turath",
        "turath_id": int(turath_id),
        "source_url": f"https://app.turath.io/book/{turath_id}",
        "lang": "ar",
        "dir": "rtl",
        "name": meta["meta"]["name"],
        "author": author_match.group(1).strip() if author_match else "",
        "info": info,
        "printed_pages": [p.get("page") for p in pages],
        "headings": meta["indexes"]["headings"],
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
            "category": "ইসলামি কিতাব",
            "style": "islamic",
            "note_bn": "",
            "added": today_iso(),
        }
        book_json.write_text(
            json.dumps(starter, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(f"Fetched {meta['meta']['name']} ({len(pages)} pages) -> {out}")


if __name__ == "__main__":
    main()
