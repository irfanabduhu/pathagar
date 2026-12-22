"""Prompt templates for each pipeline stage, aligned with AGENTS.md & docs/TRANSLATING.md."""

from __future__ import annotations

import json
from pathlib import Path

from .state import BatchJob, scan_number_for_page


def _book_info(repo_root: Path, book_id: str) -> tuple[dict, dict, bool]:
    book_dir = repo_root / "books" / book_id
    meta = json.loads((book_dir / "meta.json").read_text(encoding="utf-8")) if (book_dir / "meta.json").exists() else {}
    book = json.loads((book_dir / "book.json").read_text(encoding="utf-8")) if (book_dir / "book.json").exists() else {}
    has_glossary = (book_dir / "glossary.md").exists()
    return meta, book, has_glossary


def scan_paths_for_job(repo_root: Path, job: BatchJob) -> list[Path]:
    meta, _, _ = _book_info(repo_root, job.book_id)
    pdf_start = int(meta.get("pdf_start_page", 1) or 1)
    book_dir = repo_root / "books" / job.book_id
    paths: list[Path] = []
    for n in job.pages:
        scan_n = scan_number_for_page(n, pdf_start)
        p = book_dir / "scans" / f"{scan_n:04d}.png"
        if p.exists():
            paths.append(p)
    return paths


def render_prompt(
    repo_root: Path,
    job: BatchJob,
    *,
    precheck_notes: str = "",
    rev_a_report: Path | None = None,
    rev_b_report: Path | None = None,
    auto_commit: bool = True,
    auto_push: bool = False,
) -> str:
    meta, book, has_glossary = _book_info(repo_root, job.book_id)
    pdf_start = int(meta.get("pdf_start_page", 1) or 1)
    lang = meta.get("lang", "ur")
    style = book.get("style", "general")
    book_dir = f"books/{job.book_id}"

    page_list = ", ".join(f"{n:04d}" for n in job.pages)
    src_files = "\n".join(f"- `{book_dir}/src/{n:04d}.txt`" for n in job.pages)
    bn_files = "\n".join(f"- `{book_dir}/bn/{n:04d}.md`" for n in job.pages)
    scan_map = "\n".join(
        f"- Page `{n:04d}`: scan `{book_dir}/scans/{scan_number_for_page(n, pdf_start):04d}.png` -> `{book_dir}/src/{n:04d}.txt`"
        for n in job.pages
    )
    glossary_line = (
        f"- `{book_dir}/glossary.md` (follow strictly for names & recurring terms)"
        if has_glossary
        else f"- `{book_dir}/glossary.md` (not yet created — create if recurring names/terms appear)"
    )

    prev_page = job.pages[0] - 1
    prev_bn_path = repo_root / book_dir / "bn" / f"{prev_page:04d}.md"
    continuity_line = (
        f"- Read `{book_dir}/bn/{prev_page:04d}.md` first for seamless sentence & voice continuity across the page break."
        if prev_page >= 1 and prev_bn_path.exists()
        else "- First page of book/range (no preceding `bn/` page)."
    )

    if job.stage == "ocr":
        return f"""# Task: Vision OCR (`{job.book_id}`, pages {job.page_range_str})

Follow Section 2 ("Scanned PDF OCR Workflow") of `AGENTS.md` strictly.

## Context
- Book ID: `{job.book_id}` (`lang={lang}`, `style={style}`, `pdf_start_page={pdf_start}`)
- Metadata: `{book_dir}/meta.json` and `{book_dir}/book.json`

## Exact Scan-to-Source Mapping
{scan_map}

## Strict Rules
1. Read each scan PNG carefully using vision and transcribe the exact source text (`{lang}`) into its corresponding `src/NNNN.txt`.
2. Preserve major centered chapter/section headings as `## ` lines. Render margin-boxed side subheadings as inline `**bold:**` lead-ins.
3. Strip running headers/footers (repeated book title or page number at top/bottom margins), while preserving all footnotes at the bottom of the page.
4. **Nastaliq/lithograph caution:** NEVER expand a plain straight horizontal overline (`—`) over a name/title into an honorific (`رضی اللہ عنہ`, `رحمہ اللہ`, `صلی اللہ علیہ وسلم`). Expand ONLY genuine calligraphic honorific ligatures (`صلعم`/`ص`, `رض`, `رح`, `ع`) or written-out honorifics.
5. Do NOT translate, do NOT modernize spelling, and mark genuinely illegible words with `[?]`.
6. Do NOT modify any `bn/` files.

Finish by printing a concise summary of the pages transcribed and any `[?]` uncertain spots.
"""

    if job.stage == "ocr_verify":
        return f"""# Task: Independent OCR Verification (`{job.book_id}`, pages {job.page_range_str})

Follow Section 2 Step 2 ("Verify OCR with a second pass") of `AGENTS.md` strictly.

## Context
- Book ID: `{job.book_id}` (`lang={lang}`, `style={style}`, `pdf_start_page={pdf_start}`)

## Files to Compare Stroke-by-Stroke
{scan_map}

## Verification Checklist
1. Open each scan PNG and compare it line-by-line, word-by-word against its `src/NNNN.txt`.
2. Catch and fix:
   - Missed lines, skipped paragraphs, or accidentally duplicated lines
   - Garbled Urdu/Arabic/Farsi diacritics or dots (`نقطے`)
   - Footnote volume/page numerals and footnote markers
   - Spurious honorific expansions caused by plain lithograph overlines (`—`), or missed genuine calligraphic honorific glyphs
   - Split/merged paragraphs or misclassified `## ` headings vs margin boxes
3. Apply ONLY confirmed OCR fixes directly to `src/NNNN.txt`. Do NOT translate, modernize spelling, or touch `bn/`.
4. End with a clear structured report: list every fix made per page, or explicitly state `VERIFIED CLEAN` for pages with zero errors.
"""

    if job.stage == "translate":
        retry_block = (
            f"\n## Pre-check Errors From Previous Attempt (MUST FIX)\n{precheck_notes}\n"
            if precheck_notes
            else ""
        )
        return f"""# Task: Bangla Translation (`{job.book_id}`, pages {job.page_range_str})

Read `docs/TRANSLATING.md` and `AGENTS.md` in full before writing a single word.

## Required Reference Files
- `docs/TRANSLATING.md`
- `{book_dir}/book.json` (`style={style}`)
- `{book_dir}/meta.json` (`lang={lang}`)
{glossary_line}
{continuity_line}

## Pages to Translate (treat `src/` as READ-ONLY)
Source files:
{src_files}

Target output files (write every file in full):
{bn_files}
{retry_block}
## Core Quality Requirements
1. **100% fidelity:** Translate every sentence, clause, narrator, parenthetical remark, and footnote. Zero omissions, summarization, softening, or invented citations.
2. **Fluid, natural modern Bangla (`চলিত ভাষা`):** Zero `সাধু`/`চলিত` mixing, zero wooden calques ("অনুবাদ-গন্ধী বাংলা"), natural Bangla word order and punctuation (`।`, Bangla digits `০১২৩৪৫৬৭৮৯`).
3. **Format & headings:** Exactly one `## ` per real `## ` heading in `src/` (plus unmarked TOC headings in `meta.json`), in the same order. Allowed Markdown ONLY: `## `, `> `, `**bold**`, `*italic*`. No `#`, `###`, HTML, tables, bullet lists, links, preambles, or closing notes.
4. **Style rules (`style={style}`):** Follow Section 4 of `docs/TRANSLATING.md` strictly (for `islamic`: exact mushaf Arabic with tashkeel inside `﴿…﴾`, duas inside `«…»`, Arabic honorific glyphs `ﷺ ﵁ ﵀ ﵇`—never `(সা.)/(রা.)/(রহ.)`, conventional Bangla Islamic terms, 1-for-1 hadith sources).
5. **Mid-sentence page breaks:** Mark with `…`; never pull sentences from the next page.
6. If new key names/terms appear, propose glossary additions in your final summary (or update `{book_dir}/glossary.md` consistently).

Finish with a brief summary of translated pages and any proposed glossary entries.
"""

    if job.stage == "review_a":
        notes_block = f"\n## Deterministic Pre-check Notes\n{precheck_notes}\n" if precheck_notes else ""
        return f"""# Task: Reviewer A — Mechanical, Structure & Rules Audit (`{job.book_id}`, pages {job.page_range_str})

**IMPORTANT: READ-ONLY AUDIT. Do NOT edit, create, or delete any files.**

Read `docs/TRANSLATING.md`, `AGENTS.md` (Reviewer A checklist), `{book_dir}/meta.json`, `{book_dir}/book.json`, and `{book_dir}/glossary.md` (if present).

## Pages to Audit
Source (`src/`):
{src_files}

Bangla (`bn/`):
{bn_files}
{notes_block}
## Audit Checklist (Every Page)
1. **Completeness:** Every page has a corresponding `bn/NNNN.md`.
2. **Headings:** Exact 1-for-1 `## ` match with real `## ` headings in `src/` (+ unmarked TOC headings in `meta.json`), same order. No `#`, `###`, or stray headings.
3. **Allowed Markdown only:** `## `, `> `, `**bold**`, `*italic*`. Zero front-matter, HTML, tables, bullet lists, links, preambles, or closing lines.
4. **Style compliance (`style={style}`):**
   - If `islamic`: every Quranic ayah in blockquote with exact mushaf Arabic + full tashkeel inside `﴿…﴾`; recited duas inside `«…»` with tashkeel; Arabic honorific glyphs (`ﷺ ﵁ ﵀ ﵇`) matching source gender/number (no `(সা.)/(রা.)/(রহ.)`); conventional Islamic Bangla terms; 1-for-1 hadith references (zero invented or dropped).
   - Footnote numbering in Bangla digits; glossary spelling consistency.
5. **Leftovers & breaks:** No untranslated source fragments (except intentional Quran/dua/verse), no Turath `⦗n⦘` markers, `…` on mid-sentence breaks, no suspicious length gaps.

## Output Format (Markdown)
### Findings
For each real issue:
- **Page `NNNN`** | **Rule:** <rule> | **Source:** `<short excerpt>` | **Current Bangla:** `<short excerpt>` | **Concrete Fix:** `<exact replacement>`

### Verified Clean Pages
List every page number with zero issues (or `None`).
"""

    if job.stage == "review_b":
        notes_block = f"\n## Deterministic Pre-check Notes\n{precheck_notes}\n" if precheck_notes else ""
        return f"""# Task: Reviewer B — Meaning, Fidelity & Bangla Prose Audit (`{job.book_id}`, pages {job.page_range_str})

**IMPORTANT: READ-ONLY AUDIT. Do NOT edit, create, or delete any files.**

Read `docs/TRANSLATING.md`, `AGENTS.md` (Reviewer B checklist), `{book_dir}/book.json`, and `{book_dir}/glossary.md` (if present).

## Pages to Audit (Sentence-by-Sentence)
Source (`src/`):
{src_files}

Bangla (`bn/`):
{bn_files}
{notes_block}
## Audit Focus
1. **Zero omission or distortion:** Check every clause, qualifier, isnad/narrator, parenthetical remark, and footnote against `src/`.
2. **Semantic & theological accuracy:** Catch lost negations (`ما ... إلا`, `لا يكاد`), inverted cause/effect, wrong speaker/subject, Urdu↔Bangla false friends, weakened/strengthened fiqh/kalam claims, and mistranslated idioms.
3. **Citations, Quran & hadith:** Verify exact mushaf wording & tashkeel, flag any uncertain surah:ayah reference for removal, verify dua wording and scholarly citations.
4. **Naturalness & readability (`চলিত ভাষা`):** Flag stiff "অনুবাদ-গন্ধী বাংলা" (calques, awkward Urdu/Arabic clause order, mixed `সাধু`/`চলিত`, repetitive connectors) and suggest crisp, natural Bangla replacements preserving exact meaning and author's voice.
5. **Consistency:** Verify names of people, places, books, and technical terms against `glossary.md` and earlier pages.

Report **only substantive findings** (skip trivial personal preferences).

## Output Format (Markdown)
### Findings
For each issue:
- **Page `NNNN`** | **Category:** <omission|accuracy|citation|prose|consistency> | **Source:** `<excerpt>` | **Current Bangla:** `<excerpt>` | **Concrete Fix:** `<exact replacement>`

### Verified Clean Pages
List every page number with zero issues (or `None`).
"""

    if job.stage == "fix_commit":
        rev_a_line = f"- Reviewer A report: `{rev_a_report}`" if rev_a_report else "- Reviewer A report: (none)"
        rev_b_line = f"- Reviewer B report: `{rev_b_report}`" if rev_b_report else "- Reviewer B report: (none)"
        git_step = (
            f"5. Stage ONLY the modified/added files under `{book_dir}/` (never `.pipeline/`), "
            f"commit with a concise message like `Translate {job.book_id} pages {job.page_range_str}`, "
            + ("and push (`git push`)." if auto_push else "and DO NOT push yet (leave pushing to operator).")
            if auto_commit
            else "5. Leave changes unstaged/uncommitted after `make check` passes."
        )
        return f"""# Task: Apply Verified Review Fixes & Validate (`{job.book_id}`, pages {job.page_range_str})

## Review Reports to Process
{rev_a_line}
{rev_b_line}

## Source & Translation Files
Source (`src/`, READ-ONLY):
{src_files}

Bangla (`bn/`, edit as needed):
{bn_files}
{glossary_line}

## Steps
1. Read both review reports carefully.
2. **Verify every single finding against `src/NNNN.txt` and `docs/TRANSLATING.md`** — reject false positives, apply every valid fix cleanly to `bn/NNNN.md`.
3. Update `{book_dir}/glossary.md` if new recurring names/terms were standardized.
4. Run `make check` and confirm it exits 0 with zero validation errors.
{git_step}

Finish with a brief summary: fixes applied per page, any reviewer findings intentionally rejected (with reason), and `make check` result.
"""

    raise ValueError(f"Unsupported stage: {job.stage!r}")
