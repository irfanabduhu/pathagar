#!/usr/bin/env python3
"""Check the Arabic in a book's Bangla pages against the Quran text.

    uv run scripts/check_quran.py <book_id>         # list passages that are not in the Quran
    uv run scripts/check_quran.py <book_id> --fix   # also set ayah-end markers to ﴿n﴾
    uv run scripts/check_quran.py <book_id> --mushaf  # also set text inside ﴿ … ﴾ to the Quran text
    uv run scripts/check_quran.py <book_id> --strict  # list quotations that are not the exact Quran text
    add --src to work on src/ instead of bn/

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
BREAK = re.compile(rf"(\s*(?:{MARK.pattern}|\.{{2,}}|…)\s*)")  # ayah mark or omission inside a quotation
BRACKET = re.compile(rf"({MARK.pattern})|([﴿﴾])|(\n[ \t>]*\n)")
BANGLA = re.compile(r"[\u0980-\u09ff]")
LETTER = re.compile(r"[\u0621-\u064a\u0671]")


def quotations(page: str) -> list[tuple[int, int]]:
    """Spans inside ﴿ … ﴾. Ayah markers may sit inside, and a quotation may cross a page break."""
    spans, opened, start, seen = [], None, 0, False
    for match in BRACKET.finditer(page):
        if match[2] == "﴿":
            opened, seen = match.end(), True
        elif match[2] == "﴾":
            if opened is not None:
                spans.append((opened, match.start()))
            elif not seen:  # opened on the page before
                spans.append((start, match.start()))
            opened, seen = None, True
        elif match[3]:
            if opened is not None:
                spans.append((opened, match.start()))
            opened, start, seen = None, match.end(), False
    if opened is not None:
        spans.append((opened, len(page)))
    cut = []
    for a, b in spans:
        bangla = BANGLA.search(page, a, b)
        b = bangla.start() if bangla else b
        a += len(page[a:b]) - len(page[a:b].lstrip("> \n"))
        if LETTER.search(page, a, b):
            cut.append((a, b))
    return cut


def exact(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def norm(text: str) -> str:
    """Consonant skeleton, so that spelling conventions do not count as differences."""
    text = "".join(c for c in text if unicodedata.category(c) != "Mn" and c != "ـ")  # tatweel is not a letter
    text = re.sub("(صل|زك|حي)و(?=[ةت])", r"\1ا", text)  # Indo-Pak الصلوة for الصلاة
    text = re.sub("[أإآٱءؤئاىيی]", "", text).replace("ة", "ه").replace("ک", "ك")
    return "".join(c for c in text if "\u0621" <= c <= "\u064a")


def bare(text: str) -> str:
    """Letters only, keeping alif and ya, with their variants joined."""
    text = "".join(c for c in text if "\u0621" <= c <= "\u064a" and c != "ـ" or c == "ٱ")
    return text.translate(str.maketrans("أإآٱىة", "اااايه"))


def hamza(text: str) -> str:
    """Like `bare`, but أ and إ stay apart."""
    text = "".join(c for c in text if "\u0621" <= c <= "\u064a" and c != "ـ" or c == "ٱ")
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
                    # the print may join it to the next word: يَٰبَنِىٓ
                    if bare(passage).startswith(bare(self.words[first - 1])) or passage.lstrip().startswith("يَٰ"):
                        first -= 1
                text = " ".join(self.words[first : last + 1])
                found.setdefault(exact(text), (text, set()))[1].add(self.word_ayah[last])
            at = self.joined.find(key, at + 1)
        texts = [t for t, numbers in found.values() if ayah in numbers] or [t for t, _ in found.values()]
        if len(texts) > 1:  # أَنَّ and إِنَّ occurrences: trust the hamza on the page
            texts = [t for t in texts if hamza(t) == hamza(passage)]
        return texts[0] if len(texts) == 1 else None

    def mushaf(self, page: str) -> str:
        """Replace the Arabic inside ﴿ … ﴾ with the Quran text, where that is certain."""
        for start, end in reversed(quotations(page)):
            parts = BREAK.split(page[start:end])
            for i in range(0, len(parts), 2):
                if not LETTER.search(parts[i]) or self.is_exact(parts[i]):
                    continue
                marker = re.sub(r"\D", "", parts[i + 1]) if i + 1 < len(parts) else ""
                text = self.wording(parts[i], int(marker) if marker else None)
                if text:
                    lead = parts[i][: len(parts[i]) - len(parts[i].lstrip())]
                    parts[i] = lead + text + parts[i][len(parts[i].rstrip()) :]
            page = page[:start] + "".join(parts) + page[end:]
        return page

    def is_exact(self, passage: str) -> bool:
        """Whole words of the Quran text, tashkeel included."""
        if not hasattr(self, "whole"):
            self.whole = f" {exact(' '.join(self.words))} "
        return f" {exact(passage)} " in self.whole

    def inexact(self, page: str) -> list[str]:
        parts = (p for a, b in quotations(page) for p in BREAK.split(page[a:b])[::2])
        return [p.strip() for p in parts if LETTER.search(p) and not self.is_exact(p)]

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
    parser.add_argument("--strict", action="store_true", help="List quotations that are not the exact Quran text")
    parser.add_argument("--src", action="store_true", help="Work on src/ instead of bn/")
    args = parser.parse_args()

    book = ROOT / "books" / args.book_id
    lang = json.loads((book / "meta.json").read_text(encoding="utf-8")).get("lang", "ar")
    quran = load_quran()
    for n in sorted(int(p.stem) for p in (book / "src").glob("*.txt")):
        path = book / "src" / f"{n:04d}.txt" if args.src else bn_path(book, lang, n)
        if not path.exists():
            continue
        page = path.read_text(encoding="utf-8")
        new = quran.renumber(page) if args.fix else page
        new = quran.mushaf(new) if args.mushaf else new
        if new != page:
            path.write_text(new, encoding="utf-8")
            page = new
        for passage in quran.inexact(page) if args.strict else quran.missing(page):
            print(f"{path.relative_to(ROOT)}: {' '.join(passage.split())}")


if __name__ == "__main__":
    main()
