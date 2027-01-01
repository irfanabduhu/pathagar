#!/usr/bin/env python3
"""Validate books/ and generate Hugo content & data files in site/.

Usage:
    python3 scripts/build_site.py --validate
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.lib.books import Book, load_books  # noqa: E402
from scripts.lib.languages import SOURCE_TYPE_BN, bn_num  # noqa: E402
from scripts.lib.render import join_cut_pages, render_blocks  # noqa: E402

BOOKS_DIR = ROOT / "books"
SITE_DIR = ROOT / "site"
CONTENT_DIR = SITE_DIR / "content"
DATA_DIR = SITE_DIR / "data"
IMG_DIR = SITE_DIR / "static" / "img"


def write_hugo_page(path: Path, front_matter: dict, body: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    header = json.dumps(front_matter, ensure_ascii=False, indent=2)
    content = header + "\n\n" + body
    path.write_text(content, encoding="utf-8")


# A src page that holds this line has only chapter titles, no transcription of the original.
NO_ORIGINAL = "(النص العربي غير منسوخ: انظر صورة الصفحة)"


def original(src: str) -> str:
    return "" if NO_ORIGINAL in src else src


def book_summary(b: Book) -> dict:
    done = len(b.translated)
    return {
        "has_original": b.lang != "bn" and any(original(b.read_src(n)) for n in range(1, b.total + 1)),
        "id": b.id,
        "url": f"books/{b.id}/",
        "title_bn": b.title_bn,
        "name": b.name,
        "author_bn": b.author_bn,
        "author": b.author,
        "lang": b.lang,
        "lang_name_bn": b.lang_name_bn,
        "lang_dir": b.lang_dir,
        "lang_script": b.lang_script,
        "source_type": b.source_type,
        # source_type "web" is a talk or an article, not a book: its own shelf, no page numbers.
        "kind_bn": ("বক্তৃতা" if "youtu" in b.source_url else "প্রবন্ধ") if b.source_type == "web" else "",
        "source_url": b.source_url,
        "source_type_bn": SOURCE_TYPE_BN.get(b.source_type, b.source_type),
        "category": b.category or "অন্যান্য",
        "style": b.style,
        "note_bn": b.note_bn,
        "added": b.added,
        "total": b.total,
        "total_bn": bn_num(b.total),
        "translated_count": done,
        "translated_count_bn": bn_num(done),
        "complete": done >= b.total,
        "progress_label": (
            f"অনুবাদ চলছে · {bn_num(done)}/{bn_num(b.total)} পৃষ্ঠা" if done < b.total else ""
        ),
    }


def generate_site(books: list[Book]) -> None:
    if CONTENT_DIR.exists():
        shutil.rmtree(CONTENT_DIR)
    if DATA_DIR.exists():
        shutil.rmtree(DATA_DIR)
    CONTENT_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    shutil.rmtree(IMG_DIR, ignore_errors=True)
    for b in books:
        if (b.dir_path / "img").is_dir():
            shutil.copytree(b.dir_path / "img", IMG_DIR / b.id)

    # Home page data
    summaries = [book_summary(b) for b in books]
    shelved = [(b, s) for b, s in zip(books, summaries) if not s["kind_bn"]]
    # Talks and articles get their own tab each, grouped by author.
    def tab(kind: str) -> dict:
        authors: dict[str, list[dict]] = defaultdict(list)
        for s in summaries:
            if s["kind_bn"] == kind:
                authors[s["author_bn"] or s["author"] or "অজানা"].append({**s, "url": s["url"] + "ch/1/"})
        return {
            "count_bn": bn_num(sum(map(len, authors.values()))),
            "authors": [
                {"author": a, "count_bn": bn_num(len(i)), "books": sorted(i, key=lambda x: x["title_bn"])}
                for a, i in sorted(authors.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            ],
        }

    recent = sorted(
        [s for _, s in shelved if s["added"]],
        key=lambda s: (s["added"], s["id"]),
        reverse=True,
    )[:8]

    by_author_map: dict[str, list[dict]] = defaultdict(list)
    for b, s in shelved:
        # A book by several authors lists under each name in book.json "authors_bn".
        for name in b.authors_bn or [s["author_bn"] or s["author"] or "অজানা লেখক"]:
            by_author_map[name].append(s)

    by_author = [
        {
            "author": author,
            "count_bn": bn_num(len(items)),
            "books": sorted(items, key=lambda x: x["title_bn"]),
        }
        for author, items in sorted(by_author_map.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]

    languages = sorted(
        {(s["lang"], s["lang_name_bn"]) for s in summaries},
        key=lambda x: x[1],
    )
    categories = sorted({s["category"] for s in summaries})

    library_data = {
        "total_books": len(shelved),
        "total_books_bn": bn_num(len(shelved)),
        "recent": recent,
        "by_author": by_author,
        "articles": tab("প্রবন্ধ"),
        "videos": tab("বক্তৃতা"),
        "languages": [{"code": code, "name_bn": name} for code, name in languages],
        "categories": categories,
    }
    (DATA_DIR / "library.json").write_text(
        json.dumps(library_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    # Root index page
    write_hugo_page(
        CONTENT_DIR / "_index.md",
        {
            "title": "পাঠাগার",
            "description": "আরবি, উর্দু, ফারসি, ফরাসি, ইংরেজিসহ নানা ভাষার নির্বাচিত বইয়ের প্রাঞ্জল বাংলা অনুবাদ।",
        },
    )

    # Generate pages for each book
    for b in books:
        src_href, src_label = b.source_link()

        def printed_bn(n: int) -> str:
            p = b.printed_pages[n - 1] if n - 1 < len(b.printed_pages) else None
            return bn_num(p if p is not None else n)

        toc_data = []
        for ch in b.chapters:
            done_segs = sum(1 for seg in ch.segments if seg.bn is not None)
            total_segs = len(ch.segments)
            if done_segs == total_segs:
                status = "✓"
            elif done_segs > 0:
                status = f"{bn_num(done_segs)}/{bn_num(total_segs)}"
            else:
                status = ""
            toc_data.append(
                {
                    "no": ch.no,
                    "no_bn": bn_num(ch.no),
                    "url": f"books/{b.id}/ch/{ch.no}/",
                    "part": ch.part or "",
                    "title_bn": ch.title_bn or "",
                    "title_src": ch.title_src,
                    "status": status,
                    "printed_bn": printed_bn(ch.segments[0].page),
                    "subs_count_bn": bn_num(len(ch.subs)),
                    "subs": [
                        {
                            "title_bn": sub.title_bn or "",
                            "title_src": sub.title_src,
                            "url": f"books/{b.id}/ch/{ch.no}/#p-{sub.page}",
                            "page": sub.page,
                            "printed_bn": printed_bn(sub.page),
                        }
                        for sub in ch.subs
                    ],
                }
            )

        # Book landing page: /books/<id>/
        write_hugo_page(
            CONTENT_DIR / "books" / b.id / "_index.md",
            {
                "title": b.title_bn,
                "description": b.title_bn if b.lang == "bn" else f"{b.title_bn} — বাংলা অনুবাদ",
                "layout": "book",
                "book": book_summary(b),
                "source_href": src_href,
                "source_label": src_label,
                "first_chapter_url": f"books/{b.id}/ch/1/" if b.chapters else "",
                "toc": toc_data,
                "chapter_count_bn": bn_num(len(b.chapters)) if len(b.chapters) > 1 else "",
                # A one-chapter book lists its topics instead of its single chapter.
                "topic_count_bn": bn_num(len(b.chapters[0].subs)) if len(b.chapters) == 1 and b.chapters[0].subs else "",
            },
        )

        # Chapter pages: /books/<id>/ch/<no>/
        total_chapters = len(b.chapters)
        for ch in b.chapters:
            ch_title = ch.title_bn or ch.title_src
            pages = [seg.page for seg in ch.segments]
            printed_first = b.printed_pages[pages[0] - 1] if pages[0] - 1 < len(b.printed_pages) else pages[0]
            printed_last = b.printed_pages[pages[-1] - 1] if pages[-1] - 1 < len(b.printed_pages) else pages[-1]
            first_str = bn_num(printed_first if printed_first is not None else pages[0])
            last_str = bn_num(printed_last if printed_last is not None else pages[-1])
            page_range = first_str if first_str == last_str else f"{first_str}–{last_str}"

            segments_data = []
            bn_pages = join_cut_pages(
                [render_blocks(seg.bn, f"../../../../img/{b.id}/") if seg.bn else "" for seg in ch.segments]
            )
            for seg, bn_html in zip(ch.segments, bn_pages):
                printed = b.printed_pages[seg.page - 1] if seg.page - 1 < len(b.printed_pages) else seg.page
                segments_data.append(
                    {
                        "page": seg.page,
                        "page_url": f"books/{b.id}/{seg.page}/",
                        "mark_label": f"পৃ. {bn_num(printed if printed is not None else seg.page)}",
                        "bn_html": bn_html,
                        "src_html": render_blocks(original(seg.src), f"../../../../img/{b.id}/"),
                    }
                )

            write_hugo_page(
                CONTENT_DIR / "books" / b.id / "ch" / str(ch.no) / "index.md",
                {
                    "title": f"{ch_title} — {b.title_bn}",
                    "description": f"{b.title_bn}: {ch_title}",
                    "layout": "chapter",
                    "resume": b.id,
                    "noindex": all(seg.bn is None for seg in ch.segments),
                    "book": book_summary(b),
                    "chapter_no": ch.no,
                    "chapter_no_bn": bn_num(ch.no),
                    "chapter_total_bn": bn_num(total_chapters),
                    "chapter_title": ch_title,
                    "chapter_title_src": ch.title_src if b.lang != "bn" and ch.title_bn and ch.title_src != b.name else "",
                    "show_ch_title": ch.no == 1 and bool(segments_data) and not (segments_data[0]["bn_html"] or "").startswith("<h2>"),
                    "page_range": page_range,
                    "first_page_url": f"books/{b.id}/{pages[0]}/",
                    "progress_pct": round((ch.no / total_chapters) * 100, 2) if total_chapters else 100,
                    "pager": {
                        "prev": f"books/{b.id}/ch/{ch.no - 1}/" if ch.no > 1 else "",
                        "next": f"books/{b.id}/ch/{ch.no + 1}/" if ch.no < total_chapters else "",
                        "next_title": (b.chapters[ch.no].title_bn or b.chapters[ch.no].title_src) if ch.no < total_chapters else "",
                        "up": f"books/{b.id}/",
                        "unit": "অধ্যায়",
                    },
                    "segments": segments_data,
                },
            )

        # Single-page views: /books/<id>/<page>/ (also the Pagefind search index target)
        for n in range(1, b.total + 1):
            bn_text = b.read_bn(n)
            src_text = b.read_src(n)
            printed = b.printed_pages[n - 1] if n - 1 < len(b.printed_pages) else None
            ch_no = b.chapter_of_page.get(n)
            page_src_href, page_src_label = b.source_link(n)

            write_hugo_page(
                CONTENT_DIR / "books" / b.id / str(n) / "index.md",
                {
                    "title": f"{b.title_bn} — পৃষ্ঠা {bn_num(n)}",
                    "description": f"{b.title_bn}, পৃষ্ঠা {bn_num(n)}",
                    "layout": "page",
                    "resume": b.id,
                    "noindex": bn_text is None,
                    "book": book_summary(b),
                    "page_no": n,
                    "page_no_bn": bn_num(n),
                    "printed_bn": bn_num(printed) if printed is not None and printed != n else "",
                    "chapter_url": f"books/{b.id}/ch/{ch_no}/#p-{n}" if ch_no else "",
                    "chapter_no": ch_no or 0,
                    "source_href": page_src_href,
                    "source_label": page_src_label,
                    "progress_pct": round((n / b.total) * 100, 2),
                    "pager": {
                        "prev": f"books/{b.id}/{n - 1}/" if n > 1 else "",
                        "next": f"books/{b.id}/{n + 1}/" if n < b.total else "",
                        "up": f"books/{b.id}/",
                        "unit": "পৃষ্ঠা",
                    },
                    "has_bn": bn_text is not None,
                    "bn_html": render_blocks(bn_text, f"../../../img/{b.id}/") if bn_text else "",
                    "src_html": render_blocks(original(src_text), f"../../../img/{b.id}/"),
                },
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate books/ and generate Hugo site files")
    parser.add_argument("--validate", action="store_true", help="Strict validation of all books and translations")
    args = parser.parse_args()

    books, errors = load_books(BOOKS_DIR, validate=args.validate)
    if errors:
        print("Validation errors found:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        sys.exit(1)

    generate_site(books)
    total_pages = sum(b.total for b in books)
    total_done = sum(len(b.translated) for b in books)
    print(f"Prepared Hugo site: {len(books)} book(s), {total_done}/{total_pages} translated pages -> {CONTENT_DIR}")


if __name__ == "__main__":
    main()
