"""Chapter grouping and page slicing logic.

Groups page files (src/NNNN.txt + bn/NNNN.md) into continuous chapters using
level-1 TOC headings from meta.json. Pure functions for easy unit testing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from .languages import bn_num

HEADING_PREFIX_RE = re.compile(r"^#{1,6}\s")
STRIP_HEADING_RE = re.compile(r"^#+\s+")
BOLD_WRAP_RE = re.compile(r"^\*\*(.*)\*\*$")
HARAKAT_RE = re.compile(r"[\u064B-\u065F\u0670]")
FOOTNOTE_DIGIT_RE = re.compile(r"[¹²³⁰⁴-⁹]")  # footnote marks left in headings
NARRATION_NUM_RE = re.compile(r"^([٠-٩0-9]+)\s*-", re.M)


@dataclass
class TocHeading:
    title: str
    level: int
    page: int
    title_bn: str | None = None
    part: str | None = None  # set on the first chapter of a part; shown in contents only


@dataclass
class Segment:
    page: int
    src: str
    bn: str | None


@dataclass
class SubHeading:
    title_src: str
    title_bn: str | None
    page: int


@dataclass
class Chapter:
    no: int
    title_src: str
    title_bn: str | None
    segments: list[Segment] = field(default_factory=list)
    subs: list[SubHeading] = field(default_factory=list)
    part: str | None = None


def _blocks(text: str) -> list[str]:
    return [b.strip() for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]


def _is_head(block: str) -> bool:
    return bool(HEADING_PREFIX_RE.match(block))


def heading_texts(text: str) -> list[str]:
    result: list[str] = []
    for block in _blocks(text):
        if _is_head(block):
            cleaned = STRIP_HEADING_RE.sub("", block).strip()
            cleaned = BOLD_WRAP_RE.sub(r"\1", cleaned).strip()
            result.append(FOOTNOTE_DIGIT_RE.sub("", cleaned))
    return result


def slice_blocks(text: str, start_idx: int | None, end_idx: int | None) -> str:
    """Slice blocks from the `start_idx`-th heading (None = start) to `end_idx`-th heading (None = end)."""
    bs = _blocks(text)
    head_positions = [i for i, b in enumerate(bs) if _is_head(b)]
    lo = 0 if start_idx is None else head_positions[start_idx]
    hi = len(bs) if end_idx is None else head_positions[end_idx]
    return "\n\n".join(bs[lo:hi])


def flat_toc(total: int, read_src: Callable[[int], str], size: int = 10) -> list[TocHeading]:
    """Group a flat numbered collection into chunks of `size` pages."""
    toc: list[TocHeading] = []
    for p in range(1, total + 1, size):
        nums: list[str] = []
        for n in range(p, min(p + size, total + 1)):
            nums.extend(NARRATION_NUM_RE.findall(read_src(n)))
        if nums:
            a, b = nums[0], nums[-1]
            toc.append(
                TocHeading(
                    title=f"{a} – {b}",
                    title_bn=f"অংশ {bn_num(a)}–{bn_num(b)}",
                    level=1,
                    page=p,
                )
            )
        else:
            end_p = min(p + size - 1, total)
            label = bn_num(p) if p == end_p else f"{bn_num(p)}–{bn_num(end_p)}"
            toc.append(
                TocHeading(
                    title=f"{p}–{end_p}" if p != end_p else str(p),
                    title_bn=f"পৃষ্ঠা {label}",
                    level=1,
                    page=p,
                )
            )
    return toc


def _is_stub(ch: Chapter) -> bool:
    """True if the chapter has no text of its own: only headings, the basmalah or a bold label."""
    for seg in ch.segments:
        for b in _blocks(seg.bn or seg.src):
            bare = HARAKAT_RE.sub("", b)
            basmalah = len(b) < 250 and ("بسم الله" in bare or "বিসমিল্লাহ" in b)
            label = len(b) < 120 and BOLD_WRAP_RE.match(b)
            if not (_is_head(b) or basmalah or label):
                return False
    return True


def _merge(stub: Chapter, ch: Chapter, intro_src: str) -> None:
    """Put a stub chapter's content at the start of the chapter after it."""

    def join(a: str | None, b: str | None) -> str | None:
        return "\n\n".join(x for x in (a, b) if x) or None

    segs = list(stub.segments)
    for seg in ch.segments:
        if segs and segs[-1].page == seg.page:
            last = segs.pop()
            seg = Segment(seg.page, join(last.src, seg.src) or "", join(last.bn, seg.bn))
        segs.append(seg)
    ch.segments = segs
    ch.subs = stub.subs + ch.subs
    ch.part = ch.part or stub.part
    if stub.title_src not in (intro_src, ch.title_src):
        ch.title_src = f"{stub.title_src} - {ch.title_src}"
        if stub.title_bn and ch.title_bn and stub.title_bn != ch.title_bn:
            ch.title_bn = f"{stub.title_bn} - {ch.title_bn}"


def build_chapters(
    total: int,
    toc: list[TocHeading],
    read_src: Callable[[int], str],
    read_bn: Callable[[int], str | None],
    intro_src: str = "Introduction",
    intro_bn: str = "ভূমিকা",
) -> list[Chapter]:
    on_page: dict[int, int] = {}
    pos: list[tuple[TocHeading, int]] = []
    for h in toc:
        idx = on_page.get(h.page, 0)
        on_page[h.page] = idx + 1
        pos.append((h, idx))

    def count(n: int) -> int:
        return on_page.get(n, 0)

    def splittable(n: int) -> bool:
        b = read_bn(n)
        return len(heading_texts(read_src(n))) == count(n) and (
            b is None or len(heading_texts(b)) == count(n)
        )

    def bn_title(n: int, idx: int) -> str | None:
        b = read_bn(n)
        hs = heading_texts(b) if b else []
        return hs[idx] if len(hs) == count(n) else None

    starts: list[tuple[int, int | None, str, str | None, str | None]] = [
        (1, None, intro_src, intro_bn, None),
    ]
    for h, idx in pos:
        if h.level == 1:
            starts.append((h.page, idx, h.title, h.title_bn or bn_title(h.page, idx), h.part))

    chapters: list[Chapter] = []
    for k, (start_page, start_idx, title_src, title_bn, part) in enumerate(starts):
        end_point = starts[k + 1] if k + 1 < len(starts) else None
        end_page = end_point[0] if end_point else total
        end_idx = end_point[1] if end_point else None

        segments: list[Segment] = []
        subs: list[SubHeading] = []
        for n in range(start_page, end_page + 1):
            from_i = start_idx if n == start_page else None
            to_i = end_idx if (end_point is not None and n == end_page) else None
            if splittable(n):
                src_seg = slice_blocks(read_src(n), from_i, to_i)
                raw_bn = read_bn(n)
                bn_seg = None if raw_bn is None else slice_blocks(raw_bn, from_i, to_i)
                lo = from_i if from_i is not None else 0
                hi = to_i if to_i is not None else count(n)
            elif to_i is not None:
                continue
            else:
                src_seg = read_src(n)
                bn_seg = read_bn(n)
                lo, hi = 0, count(n)

            if not src_seg.strip():
                continue
            segments.append(Segment(page=n, src=src_seg, bn=bn_seg))
            for h, idx in pos:
                if h.page == n and h.level > 1 and lo <= idx < hi:
                    subs.append(SubHeading(title_src=h.title, title_bn=bn_title(n, idx), page=n))

        if segments:
            chapters.append(
                Chapter(
                    no=0,
                    title_src=title_src,
                    title_bn=title_bn,
                    segments=segments,
                    subs=subs,
                    part=part,
                )
            )

    i = 0
    while i < len(chapters) - 1:
        if _is_stub(chapters[i]):
            _merge(chapters[i], chapters[i + 1], intro_src)
            del chapters[i]
        else:
            i += 1

    for i, ch in enumerate(chapters, 1):
        ch.no = i
        # A heading stacked twice on one page lists once. The same title on another page is a new section.
        seen = {(ch.title_bn or ch.title_src, ch.segments[0].page)}
        ch.subs = [s for s in ch.subs if not ((k := (s.title_bn or s.title_src, s.page)) in seen or seen.add(k))]
    return chapters
