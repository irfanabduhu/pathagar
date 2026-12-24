#!/usr/bin/env python3
"""Check the Arabic in a book's Bangla pages against the Quran text.

    uv run scripts/check_quran.py <book_id>         # list passages that are not in the Quran
    uv run scripts/check_quran.py <book_id> --fix   # also set ayah-end markers to ﴿n﴾

A listed passage is a hadith, a dua, or a damaged ayah: read each one. The comparison
ignores tashkeel, hamza, alif and ya, so it does not prove that those are right.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import urllib.request
from bisect import bisect_right
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.lib.books import bn_path  # noqa: E402

CACHE = ROOT / ".pipeline" / "quran-simple.json"
URL = "https://api.alquran.cloud/v1/quran/quran-simple"
MARK = re.compile(r"﴿[\s\d]*﴾|۝\d*")
ARABIC = re.compile(r"[\u0600-\u06ff﴿﴾\s]*[\u0621-\u064a][\u0600-\u06ff﴿﴾\s]*")
TAIL = re.compile(r"[\u0600-\u06ff\s]*$")


def norm(text: str) -> str:
    """Consonant skeleton, so that spelling conventions do not count as differences."""
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub("[أإآٱءؤئاىيی]", "", text).replace("ة", "ه").replace("ک", "ك")
    return "".join(c for c in text if "\u0621" <= c <= "\u064a")


class Quran:
    def __init__(self, ayahs: list[tuple[int, str]]):
        """`ayahs` is (number in surah, text), in mushaf order."""
        self.text, self.starts, self.numbers = "", [], []
        for number, ayah in ayahs:
            self.starts.append(len(self.text))
            self.numbers.append(number)
            self.text += norm(ayah)

    def ayah_ending(self, passage: str, current: int | None) -> int | None:
        """Number of the ayah that `passage` ends in, or None if that is not certain."""
        tail = norm(passage)[-40:]
        found, i = set(), self.text.find(tail) if tail else -1
        while i >= 0:
            found.add(self.numbers[bisect_right(self.starts, i + len(tail) - 1) - 1])
            i = self.text.find(tail, i + 1)
        if current in found:
            return current
        return found.pop() if len(found) == 1 else None

    def missing(self, page: str) -> list[str]:
        parts = (p for run in ARABIC.findall(page) for p in re.split(rf"{MARK.pattern}|\.\.\.|…", run))
        return [p.strip() for p in parts if len(norm(p)) >= 8 and norm(p) not in self.text]

    def renumber(self, page: str) -> str:
        out, last = [], 0
        for mark in MARK.finditer(page):
            digits = mark[0].strip("﴿﴾۝ ")
            number = self.ayah_ending(TAIL.search(page[last : mark.start()])[0], int(digits) if digits else None)
            new = f"﴿{str(number).translate(str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩'))}﴾" if number else mark[0]
            out += [page[last : mark.start()], new]
            last = mark.end()
        return "".join(out) + page[last:]


def load_quran() -> Quran:
    if not CACHE.exists():
        CACHE.parent.mkdir(exist_ok=True)
        urllib.request.urlretrieve(URL, CACHE)
    surahs = json.loads(CACHE.read_text(encoding="utf-8"))["data"]["surahs"]
    return Quran([(a["numberInSurah"], a["text"]) for s in surahs for a in s["ayahs"]])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("book_id")
    parser.add_argument("--fix", action="store_true", help="Rewrite ayah-end markers as ﴿n﴾")
    args = parser.parse_args()

    book = ROOT / "books" / args.book_id
    lang = json.loads((book / "meta.json").read_text(encoding="utf-8")).get("lang", "ar")
    quran = load_quran()
    for n in sorted(int(p.stem) for p in (book / "src").glob("*.txt")):
        path = bn_path(book, lang, n)
        if not path.exists():
            continue
        page = path.read_text(encoding="utf-8")
        if args.fix and (new := quran.renumber(page)) != page:
            path.write_text(new, encoding="utf-8")
            page = new
        for passage in quran.missing(page):
            print(f"{path.relative_to(ROOT)}: {' '.join(passage.split())}")


if __name__ == "__main__":
    main()
