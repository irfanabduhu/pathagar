"""Disk-backed page state machine and size-aware batch planner for pathagar."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .policy import atomic_write_json, now_utc

PAGE_STATES = (
    "SCAN_PENDING",
    "OCR_DRAFT",
    "SRC_VERIFIED",
    "BN_DRAFT",
    "PRECHECK_FAILED",
    "REVIEWED",
    "PUBLISHED",
)


def parse_page_range(spec: str) -> list[int]:
    """Parse specs like '452-456', '1,3,5-8', or '457' into sorted unique page ints."""
    pages: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, b_str = part.split("-", 1)
            a, b = int(a_str.strip()), int(b_str.strip())
            if a > b:
                a, b = b, a
            pages.update(range(a, b + 1))
        else:
            pages.add(int(part))
    return sorted(pages)


def format_ranges(pages: list[int]) -> str:
    if not pages:
        return "—"
    sorted_p = sorted(set(pages))
    ranges: list[str] = []
    start = prev = sorted_p[0]
    for p in sorted_p[1:]:
        if p == prev + 1:
            prev = p
        else:
            ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
            start = prev = p
    ranges.append(f"{start}" if start == prev else f"{start}-{prev}")
    return ", ".join(ranges)


def scan_number_for_page(page: int, pdf_start_page: int = 1) -> int:
    """Map src/NNNN.txt page number to scans/MMMM.png using meta.json pdf_start_page."""
    return page + max(1, int(pdf_start_page)) - 1


@dataclass
class BatchJob:
    stage: str
    book_id: str
    pages: list[int]
    char_count: int = 0
    translator_provider: str | None = None

    @property
    def batch_key(self) -> str:
        return f"{self.book_id}_{self.pages[0]:04d}-{self.pages[-1]:04d}"

    @property
    def page_range_str(self) -> str:
        return f"{self.pages[0]:04d}-{self.pages[-1]:04d}"


class StateStore:
    def __init__(self, repo_root: Path, pipeline_dir: Path) -> None:
        self.repo_root = repo_root
        self.books_root = repo_root / "books"
        self.pipeline_dir = pipeline_dir
        self.state_path = pipeline_dir / "state.json"
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        return {"version": 1, "books": {}}

    def save(self) -> None:
        self.data["updated_at"] = now_utc().isoformat()
        atomic_write_json(self.state_path, self.data)

    def _book_meta(self, book_id: str) -> dict[str, Any]:
        meta_path = self.books_root / book_id / "meta.json"
        if not meta_path.exists():
            return {}
        return json.loads(meta_path.read_text(encoding="utf-8"))

    def list_book_ids(self) -> list[str]:
        if not self.books_root.exists():
            return []
        ids: list[str] = []
        for d in sorted(self.books_root.iterdir()):
            if d.is_dir() and not d.name.startswith(".") and (d / "meta.json").exists():
                ids.append(d.name)
        return ids

    def sync_all(self) -> dict[str, dict[str, int]]:
        summary: dict[str, dict[str, int]] = {}
        for book_id in self.list_book_ids():
            summary[book_id] = self.sync_book(book_id)
        self.save()
        return summary

    def sync_book(self, book_id: str) -> dict[str, int]:
        """Conservatively synchronize disk files into state.json without overwriting verified states.

        Conservative seeding rule:
        - Both `src/NNNN.txt` and `bn/NNNN.md` exist -> PUBLISHED (if unseen)
        - Only `src/NNNN.txt` exists (no `bn/`) -> OCR_DRAFT (never assumes verified!)
        - Only `scans/MMMM.png` exists -> SCAN_PENDING
        Existing explicit states (e.g., SRC_VERIFIED, BN_DRAFT, REVIEWED) are preserved.
        """
        book_dir = self.books_root / book_id
        meta = self._book_meta(book_id)
        pdf_start_page = int(meta.get("pdf_start_page", 1) or 1)

        scan_nums = sorted(
            int(p.stem)
            for p in (book_dir / "scans").glob("*.png")
            if p.stem.isdigit()
        ) if (book_dir / "scans").exists() else []
        src_nums = {
            int(p.stem)
            for p in (book_dir / "src").glob("*.txt")
            if p.stem.isdigit() and p.stat().st_size > 0
        } if (book_dir / "src").exists() else set()
        bn_nums = {
            int(p.stem)
            for p in (book_dir / "bn").glob("*.md")
            if p.stem.isdigit() and p.read_text(encoding="utf-8").strip()
        } if (book_dir / "bn").exists() else set()

        # Derive valid page numbers from scans (accounting for pdf_start_page) + existing src/bn
        page_nums: set[int] = set(src_nums) | set(bn_nums)
        for scan_n in scan_nums:
            page_n = scan_n - pdf_start_page + 1
            if page_n >= 1:
                page_nums.add(page_n)

        book_entry = self.data.setdefault("books", {}).setdefault(
            book_id,
            {
                "pdf_start_page": pdf_start_page,
                "pages": {},
            },
        )
        book_entry["pdf_start_page"] = pdf_start_page
        pages_map: dict[str, dict[str, Any]] = book_entry.setdefault("pages", {})

        counts: dict[str, int] = {s: 0 for s in PAGE_STATES}
        for n in sorted(page_nums):
            key = f"{n:04d}"
            rec = pages_map.get(key)
            has_src = n in src_nums
            has_bn = n in bn_nums

            if rec is None:
                if has_src and has_bn:
                    state = "PUBLISHED"
                elif has_src:
                    # Conservative default: require explicit OCR_VERIFY or mark-verified!
                    state = "OCR_DRAFT"
                else:
                    state = "SCAN_PENDING"
                rec = {
                    "state": state,
                    "rev_a": False,
                    "rev_b": False,
                    "translator": None,
                }
                pages_map[key] = rec
            else:
                # Reconcile if files appeared/disappeared manually on disk.
                st = rec["state"]
                if st == "SCAN_PENDING" and has_src:
                    rec["state"] = "OCR_DRAFT"
                elif st in ("OCR_DRAFT", "SRC_VERIFIED") and has_bn:
                    rec["state"] = "BN_DRAFT"
                elif st in ("BN_DRAFT", "PRECHECK_FAILED", "REVIEWED") and not has_bn:
                    rec["state"] = "SRC_VERIFIED" if has_src else "SCAN_PENDING"
                    rec["rev_a"] = False
                    rec["rev_b"] = False

            counts[rec["state"]] = counts.get(rec["state"], 0) + 1

        return counts

    def set_pages_state(
        self,
        book_id: str,
        pages: list[int],
        state: str,
        *,
        reset_reviews: bool = False,
        translator: str | None = None,
    ) -> int:
        if state not in PAGE_STATES:
            raise ValueError(f"Invalid page state {state!r}")
        if book_id not in self.data.get("books", {}):
            self.sync_book(book_id)
        pages_map = self.data["books"][book_id]["pages"]
        updated = 0
        for n in pages:
            key = f"{n:04d}"
            rec = pages_map.setdefault(
                key, {"state": state, "rev_a": False, "rev_b": False, "translator": None}
            )
            rec["state"] = state
            if reset_reviews:
                rec["rev_a"] = False
                rec["rev_b"] = False
            if translator is not None:
                rec["translator"] = translator
            updated += 1
        self.save()
        return updated

    def mark_review_done(self, book_id: str, pages: list[int], reviewer: str, report_path: str) -> None:
        assert reviewer in ("rev_a", "rev_b")
        pages_map = self.data["books"][book_id]["pages"]
        for n in pages:
            key = f"{n:04d}"
            rec = pages_map[key]
            rec[reviewer] = True
            rec[f"{reviewer}_report"] = report_path
            if rec.get("rev_a") and rec.get("rev_b") and rec["state"] == "BN_DRAFT":
                rec["state"] = "REVIEWED"
        self.save()

    def book_counts(self, book_id: str) -> dict[str, int]:
        counts = {s: 0 for s in PAGE_STATES}
        pages_map = self.data.get("books", {}).get(book_id, {}).get("pages", {})
        for rec in pages_map.values():
            st = rec.get("state", "SCAN_PENDING")
            counts[st] = counts.get(st, 0) + 1
        return counts

    def pages_in_state(
        self,
        book_id: str,
        state: str,
        *,
        require_rev_a: bool | None = None,
        require_rev_b: bool | None = None,
    ) -> list[int]:
        pages_map = self.data.get("books", {}).get(book_id, {}).get("pages", {})
        out: list[int] = []
        for k in sorted(pages_map):
            rec = pages_map[k]
            if rec.get("state") != state:
                continue
            if require_rev_a is not None and bool(rec.get("rev_a")) != require_rev_a:
                continue
            if require_rev_b is not None and bool(rec.get("rev_b")) != require_rev_b:
                continue
            out.append(int(k))
        return out

    def _src_chars(self, book_id: str, page: int) -> int:
        p = self.books_root / book_id / "src" / f"{page:04d}.txt"
        if not p.exists():
            return 0
        return len(p.read_text(encoding="utf-8"))

    def _chunk_contiguous(self, pages: list[int], max_pages: int) -> list[list[int]]:
        if not pages:
            return []
        chunks: list[list[int]] = []
        cur: list[int] = [pages[0]]
        for p in pages[1:]:
            if p == cur[-1] + 1 and len(cur) < max_pages:
                cur.append(p)
            else:
                chunks.append(cur)
                cur = [p]
        chunks.append(cur)
        return chunks

    def _chunk_by_volume(
        self,
        book_id: str,
        pages: list[int],
        *,
        target_chars: int = 8000,
        min_pages: int = 3,
        max_pages: int = 7,
    ) -> list[tuple[list[int], int]]:
        if not pages:
            return []
        result: list[tuple[list[int], int]] = []
        cur: list[int] = []
        cur_chars = 0
        for p in pages:
            c = self._src_chars(book_id, p)
            if cur and (p != cur[-1] + 1):
                result.append((cur, cur_chars))
                cur = [p]
                cur_chars = c
                continue
            if cur and len(cur) >= max_pages:
                result.append((cur, cur_chars))
                cur = [p]
                cur_chars = c
                continue
            if cur and len(cur) >= min_pages and (cur_chars + c) > int(target_chars * 1.15):
                result.append((cur, cur_chars))
                cur = [p]
                cur_chars = c
                continue
            cur.append(p)
            cur_chars += c
        if cur:
            result.append((cur, cur_chars))
        return result

    def next_jobs(
        self,
        *,
        book_ids: list[str] | None = None,
        batching: dict[str, Any] | None = None,
        active_writer_books: set[str] | None = None,
        active_page_keys: set[tuple[str, int]] | None = None,
        include_ocr: bool = True,
    ) -> list[BatchJob]:
        """Return prioritized ready BatchJobs respecting per-book continuity & active locks.

        Priority order (finish WIP before starting new pages!):
        1. fix_commit (REVIEWED pages -> publish & unblock continuity)
        2. review_a / review_b (BN_DRAFT pages awaiting independent reviews)
        3. translate (PRECHECK_FAILED retries first, then SRC_VERIFIED — ONLY if previous page is >= BN_DRAFT)
        4. ocr_verify (OCR_DRAFT -> unlock SRC_VERIFIED buffer)
        5. ocr (SCAN_PENDING -> refill OCR_DRAFT)
        """
        batching = batching or {}
        ocr_pages = int(batching.get("ocr_pages", 4))
        target_chars = int(batching.get("translate_target_chars", 8000))
        min_pages = int(batching.get("translate_min_pages", 3))
        max_pages = int(batching.get("translate_max_pages", 7))
        rev_b_chunk = int(batching.get("codex_review_chunk_pages", 10))

        active_writer_books = active_writer_books or set()
        active_page_keys = active_page_keys or set()
        books = book_ids or list(self.data.get("books", {}).keys())

        jobs: list[BatchJob] = []

        def free_pages(book_id: str, pages: list[int]) -> list[int]:
            return [p for p in pages if (book_id, p) not in active_page_keys]

        for book_id in books:
            if book_id not in self.data.get("books", {}):
                continue
            pages_map = self.data["books"][book_id]["pages"]

            # 1. FIX_COMMIT (writer lock per book)
            if book_id not in active_writer_books:
                reviewed = free_pages(book_id, self.pages_in_state(book_id, "REVIEWED"))
                for chunk, chars in self._chunk_by_volume(
                    book_id, reviewed, target_chars=target_chars, min_pages=min_pages, max_pages=max_pages
                )[:1]:
                    jobs.append(BatchJob("fix_commit", book_id, chunk, chars))

            # 2a. REVIEW_A (read-only, parallel safe)
            need_rev_a = free_pages(
                book_id, self.pages_in_state(book_id, "BN_DRAFT", require_rev_a=False)
            )
            for chunk, chars in self._chunk_by_volume(
                book_id, need_rev_a, target_chars=target_chars, min_pages=min_pages, max_pages=max_pages
            )[:1]:
                jobs.append(BatchJob("review_a", book_id, chunk, chars))

            # 2b. REVIEW_B (read-only, batched larger for Codex mileage!)
            need_rev_b = free_pages(
                book_id, self.pages_in_state(book_id, "BN_DRAFT", require_rev_b=False)
            )
            for chunk in self._chunk_contiguous(need_rev_b, rev_b_chunk)[:1]:
                chars = sum(self._src_chars(book_id, p) for p in chunk)
                translators = {
                    pages_map[f"{p:04d}"].get("translator")
                    for p in chunk
                    if pages_map[f"{p:04d}"].get("translator")
                }
                tr = next(iter(translators)) if len(translators) == 1 else None
                jobs.append(BatchJob("review_b", book_id, chunk, chars, translator_provider=tr))

            # 3. TRANSLATE (writer lock per book; fix PRECHECK_FAILED before new SRC_VERIFIED)
            if book_id not in active_writer_books:
                failed = free_pages(book_id, self.pages_in_state(book_id, "PRECHECK_FAILED"))
                if failed:
                    for chunk, chars in self._chunk_by_volume(
                        book_id, failed, target_chars=target_chars, min_pages=1, max_pages=max_pages
                    )[:1]:
                        jobs.append(BatchJob("translate", book_id, chunk, chars))
                else:
                    # Only translate when no earlier BN_DRAFT/REVIEWED batch is blocking clean continuity,
                    # unless the previous page already has bn/ on disk.
                    verified = free_pages(book_id, self.pages_in_state(book_id, "SRC_VERIFIED"))
                    if verified:
                        for chunk, chars in self._chunk_by_volume(
                            book_id, verified, target_chars=target_chars, min_pages=min_pages, max_pages=max_pages
                        )[:1]:
                            jobs.append(BatchJob("translate", book_id, chunk, chars))

            if include_ocr:
                # 4. OCR_VERIFY
                drafts = free_pages(book_id, self.pages_in_state(book_id, "OCR_DRAFT"))
                for chunk in self._chunk_contiguous(drafts, ocr_pages)[:1]:
                    jobs.append(BatchJob("ocr_verify", book_id, chunk, 0))

                # 5. OCR
                pending = free_pages(book_id, self.pages_in_state(book_id, "SCAN_PENDING"))
                for chunk in self._chunk_contiguous(pending, ocr_pages)[:1]:
                    jobs.append(BatchJob("ocr", book_id, chunk, 0))

        # Global priority across books: finish reviews/fixes -> translate -> verify OCR -> new OCR
        order = {
            "fix_commit": 0,
            "review_a": 1,
            "review_b": 1,
            "translate": 2,
            "ocr_verify": 3,
            "ocr": 4,
        }
        jobs.sort(key=lambda j: (order[j.stage], j.book_id, j.pages[0]))
        return jobs
