#!/usr/bin/env python3
"""Check the Arabic in a book's Bangla pages against the Quran text.

    uv run scripts/check_quran.py <book_id>         # list passages that are not in the Quran
    uv run scripts/check_quran.py <book_id> --fix   # also set ayah-end markers to ﴿n﴾
    uv run scripts/check_quran.py <book_id> --mushaf  # also set text inside ﴿ … ﴾ to the Quran text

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
QUOTED = re.compile(r"﴿([^﴾]*[\u0621-\u064a][^﴾]*)﴾")
BREAK = re.compile(r"(\s*(?:۝\d*|\.{2,}|…)\s*)")  # ayah mark or omission inside a quotation


def norm(text: str) -> str:
    """Consonant skeleton, so that spelling conventions do not count as differences."""
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub("(صل|زك|حي)و(?=[ةت])", r"\1ا", text)  # Indo-Pak الصلوة for الصلاة
    text = re.sub("[أإآٱءؤئاىيی]", "", text).replace("ة", "ه").replace("ک", "ك")
    return "".join(c for c in text if "\u0621" <= c <= "\u064a")


def bare(text: str) -> str:
    """Letters only, keeping alif and ya, with their variants joined."""
    text = "".join(c for c in text if "\u0621" <= c <= "\u064a" or c == "ٱ")
    return text.translate(str.maketrans("أإآٱىة", "اااايه"))


def hamza(text: str) -> str:
    """Like `bare`, but أ and إ stay apart."""
    text = "".join(c for c in text if "\u0621" <= c <= "\u064a" or c == "ٱ")
    return text.translate(str.maketrans("ٱىة", "ايه"))


class Quran:
    def __init__(self, ayahs: list[tuple[int, str]]):
        """`ayahs` is (number in surah, text), in mushaf order."""
        self.text, self.starts, self.numbers = "", [], []
        self.words, self.word_ayah = [], []
        for number, ayah in ayahs:
            self.words += ayah.split()
            self.word_ayah += [number] * len(ayah.split())
            self.starts.append(len(self.text))
            self.numbers.append(number)
            self.text += norm(ayah)

    def wording(self, passage: str, ayah: int | None = None) -> str | None:
        """The Quran text of `passage`, or None if it is short, absent or ambiguous."""
        key = norm(passage)
        if len(key) < 8:
            return None
        if not hasattr(self, "index"):
            skeletons = [norm(w) for w in self.words]
            self.joined, self.index = "".join(skeletons), {}
            self.word_ends, at = {}, 0
            for i, skeleton in enumerate(skeletons):
                if skeleton:
                    self.index[at] = i
                    at += len(skeleton)
                    self.word_ends[at] = i
        found, at = {}, self.joined.find(key)
        while at >= 0:
            if at in self.index and at + len(key) in self.word_ends:
                first, last = self.index[at], self.word_ends[at + len(key)]
                # words such as يَا have no skeleton: take them if the passage starts with them
                if first and not norm(self.words[first - 1]) and bare(self.words[first - 1]):
                    if bare(passage).startswith(bare(self.words[first - 1])):
                        first -= 1
                text = " ".join(self.words[first : last + 1])
                found.setdefault(hamza(text), (text, set()))[1].add(self.word_ayah[last])
            at = self.joined.find(key, at + 1)
        texts = [t for t, numbers in found.values() if ayah in numbers] or [t for t, _ in found.values()]
        if len(texts) > 1:  # أَنَّ and إِنَّ occurrences: trust the hamza on the page
            texts = [t for t in texts if hamza(t) == hamza(passage)]
        return texts[0] if len(texts) == 1 else None

    def mushaf(self, page: str) -> str:
        """Replace the Arabic inside ﴿ … ﴾ with the Quran text, where that is certain."""

        def quoted(match: re.Match) -> str:
            parts = BREAK.split(match[1])
            for i in range(0, len(parts), 2):
                marker = re.sub(r"\D", "", parts[i + 1]) if i + 1 < len(parts) else ""
                text = self.wording(parts[i], int(marker) if marker else None)
                parts[i] = text or parts[i]
            return f"﴿{''.join(parts)}﴾"

        return QUOTED.sub(quoted, page)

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
            digits = str(number).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
            # ۝ marks sit inside an outer ﴿ … ﴾ and keep that form
            before = page[: mark.start()]
            nested = before.rfind("﴿") > before.rfind("﴾")
            new = mark[0] if not number else f"۝{digits}" if nested else f"﴿{digits}﴾"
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
    parser.add_argument("--mushaf", action="store_true", help="Set the text inside ﴿ … ﴾ to the Quran text")
    args = parser.parse_args()

    book = ROOT / "books" / args.book_id
    lang = json.loads((book / "meta.json").read_text(encoding="utf-8")).get("lang", "ar")
    quran = load_quran()
    for n in sorted(int(p.stem) for p in (book / "src").glob("*.txt")):
        path = bn_path(book, lang, n)
        if not path.exists():
            continue
        page = path.read_text(encoding="utf-8")
        new = quran.renumber(page) if args.fix else page
        new = quran.mushaf(new) if args.mushaf else new
        if new != page:
            path.write_text(new, encoding="utf-8")
            page = new
        for passage in quran.missing(page):
            print(f"{path.relative_to(ROOT)}: {' '.join(passage.split())}")


if __name__ == "__main__":
    main()
