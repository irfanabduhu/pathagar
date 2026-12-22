"""Profile-aware prompt templates for page pipelines (pathagar, deen, custom) and general task queues."""

from __future__ import annotations

import json
from pathlib import Path

from .profile import ProjectProfile, detect_profile
from .state import BatchJob, scan_number_for_page


def _book_info(repo_root: Path, profile: ProjectProfile, book_id: str) -> tuple[dict, dict, bool]:
    book_dir = repo_root / profile.content_root / book_id
    meta = json.loads((book_dir / "meta.json").read_text(encoding="utf-8")) if (book_dir / "meta.json").exists() else {}
    book = json.loads((book_dir / "book.json").read_text(encoding="utf-8")) if (book_dir / "book.json").exists() else {}
    has_glossary = bool(profile.glossary_file) and (book_dir / profile.glossary_file).exists()
    return meta, book, has_glossary


def scan_paths_for_job(repo_root: Path, job: BatchJob, profile: ProjectProfile | None = None) -> list[Path]:
    profile = profile or detect_profile(repo_root)
    if profile.kind != "pages" or not profile.scans_dir:
        return []
    meta, _, _ = _book_info(repo_root, profile, job.book_id)
    pdf_start = int(meta.get("pdf_start_page", 1) or 1)
    book_dir = repo_root / profile.content_root / job.book_id
    paths: list[Path] = []
    for n in job.pages:
        scan_n = scan_number_for_page(n, pdf_start)
        p = book_dir / profile.scans_dir / f"{scan_n:04d}{profile.scans_ext}"
        if p.exists():
            paths.append(p)
    return paths


def _render_task_prompt(
    profile: ProjectProfile,
    job: BatchJob,
    *,
    rev_a_report: Path | None = None,
    rev_b_report: Path | None = None,
    auto_commit: bool = True,
    auto_push: bool = False,
) -> str:
    rules_block = (
        "\n".join(f"- `{r}`" for r in profile.rules_files)
        if profile.rules_files
        else "- (Inspect repository conventions and existing code/docs)"
    )
    files_block = (
        "\n".join(f"- `{f}`" for f in job.task_files)
        if job.task_files
        else "- Determine relevant files from the repository."
    )
    val_line = f"`{profile.validate_cmd}`" if profile.validate_cmd else "appropriate project tests/checks"
    extra = f"\n## Project Notes\n{profile.extra_instructions}\n" if profile.extra_instructions else ""

    if job.stage == "execute":
        return f"""# Task Execution: [{job.book_id}] {job.task_title}

Read the repository documentation and rules first:
{rules_block}
{extra}
## Objective
{job.task_instructions}

## Target Scope / Files
{files_block}

## Requirements
1. Implement the requested work cleanly, adhering strictly to repository conventions.
2. Run {val_line} to verify your changes before finishing.
3. Do NOT commit or push yet — independent Reviewers A & B will inspect your diff first.

Finish with a concise summary of files changed and verification results.
"""

    if job.stage == "review_a":
        return f"""# Reviewer A — Standards, Tests & Mechanical Audit: [{job.book_id}] {job.task_title}

**IMPORTANT: READ-ONLY AUDIT. Do NOT edit, create, or delete any files.**

Read the project rules:
{rules_block}

## Original Task
{job.task_instructions}

## Scope
{files_block}

## Audit Focus
1. Inspect `git status` and `git diff` (or the target files) against repository standards and conventions.
2. Check for broken edge cases, missing tests, formatting/lint issues, unintended file modifications, or unverified claims.
3. Verify whether changes satisfy {val_line}.

## Output Format (Markdown)
### Findings
- **File / Line** | **Severity** | **Issue** | **Concrete Fix**

### Verdict
`CLEAN` or `NEEDS_FIXES`
"""

    if job.stage == "review_b":
        return f"""# Reviewer B — Architecture, Semantics & Spec Fidelity Audit: [{job.book_id}] {job.task_title}

**IMPORTANT: READ-ONLY AUDIT. Do NOT edit, create, or delete any files.**

Read the project rules:
{rules_block}

## Original Task
{job.task_instructions}

## Scope
{files_block}

## Audit Focus
1. Verify the implementation faithfully solves the real intent of the task with no hidden regressions, logic flaws, or subtle semantic bugs.
2. Flag overengineering, brittle assumptions, missing error handling, or unclear abstractions.
3. Report only substantive findings with concrete fixes.

## Output Format (Markdown)
### Findings
- **File / Line** | **Category** | **Issue** | **Concrete Fix**

### Verdict
`CLEAN` or `NEEDS_FIXES`
"""

    if job.stage == "fix_commit":
        rev_a_line = f"- Reviewer A report: `{rev_a_report}`" if rev_a_report else "- Reviewer A report: (none)"
        rev_b_line = f"- Reviewer B report: `{rev_b_report}`" if rev_b_report else "- Reviewer B report: (none)"
        git_step = (
            f"4. Stage only task-related files, commit with a concise message referencing `{job.book_id}: {job.task_title}`, "
            + ("and push (`git push`)." if auto_push else "and DO NOT push yet.")
            if auto_commit
            else "4. Leave changes uncommitted after verification passes."
        )
        return f"""# Apply Verified Review Fixes & Verify: [{job.book_id}] {job.task_title}

## Review Reports
{rev_a_line}
{rev_b_line}

## Steps
1. Read both review reports and verify each finding against the actual codebase.
2. Apply all valid fixes and reject false positives (note why).
3. Run {val_line} and confirm exit code 0.
{git_step}
"""

    raise ValueError(f"Unsupported task stage: {job.stage!r}")


def render_prompt(
    repo_root: Path,
    job: BatchJob,
    *,
    profile: ProjectProfile | None = None,
    precheck_notes: str = "",
    rev_a_report: Path | None = None,
    rev_b_report: Path | None = None,
    auto_commit: bool = True,
    auto_push: bool = False,
) -> str:
    profile = profile or detect_profile(repo_root)
    if job.is_task or profile.kind == "tasks":
        return _render_task_prompt(
            profile,
            job,
            rev_a_report=rev_a_report,
            rev_b_report=rev_b_report,
            auto_commit=auto_commit,
            auto_push=auto_push,
        )

    meta, book, has_glossary = _book_info(repo_root, profile, job.book_id)
    pdf_start = int(meta.get("pdf_start_page", 1) or 1)
    lang = meta.get("lang", profile.default_lang)
    style = book.get("style", profile.default_style)
    book_dir = f"{profile.content_root}/{job.book_id}"
    src_dir = profile.src_dir
    tgt_dir = profile.target_dir
    src_ext = profile.src_ext
    tgt_ext = profile.target_ext

    rules_block = (
        "\n".join(f"- `{r}`" for r in profile.rules_files)
        if profile.rules_files
        else "- `AGENTS.md`\n- `docs/TRANSLATING.md`"
    )
    src_files = "\n".join(f"- `{book_dir}/{src_dir}/{n:04d}{src_ext}`" for n in job.pages)
    bn_files = "\n".join(f"- `{book_dir}/{tgt_dir}/{n:04d}{tgt_ext}`" for n in job.pages)
    scan_map = "\n".join(
        f"- Page `{n:04d}`: scan `{book_dir}/{profile.scans_dir or 'scans'}/{scan_number_for_page(n, pdf_start):04d}{profile.scans_ext}` -> `{book_dir}/{src_dir}/{n:04d}{src_ext}`"
        for n in job.pages
    )
    if profile.glossary_file:
        glossary_line = (
            f"- `{book_dir}/{profile.glossary_file}` (follow strictly for names & recurring terms)"
            if has_glossary
            else f"- `{book_dir}/{profile.glossary_file}` (not yet created — create if recurring names/terms appear)"
        )
    else:
        glossary_line = "- Maintain consistent spelling of names and recurring terms with earlier pages."

    prev_page = job.pages[0] - 1
    prev_bn_path = repo_root / book_dir / tgt_dir / f"{prev_page:04d}{tgt_ext}"
    continuity_line = (
        f"- Read `{book_dir}/{tgt_dir}/{prev_page:04d}{tgt_ext}` first for seamless sentence & voice continuity across the page break."
        if prev_page >= 1 and prev_bn_path.exists()
        else "- First page of book/range (no preceding translated page)."
    )
    extra_block = f"\n## Project-Specific Rules ({profile.preset})\n{profile.extra_instructions}\n" if profile.extra_instructions else ""
    val_cmd = profile.validate_cmd or "make check"
    commit_scope = (
        profile.commit_paths_template.format(item_id=job.book_id)
        if profile.commit_paths_template
        else f"{book_dir}/{tgt_dir}/"
    )

    if job.stage == "ocr":
        return f"""# Task: Vision OCR (`{profile.name}` / `{job.book_id}`, pages {job.page_range_str})

Follow the Scanned PDF OCR rules in the repository guides:
{rules_block}
{extra_block}
## Context
- Book ID: `{job.book_id}` (`lang={lang}`, `style={style}`, `pdf_start_page={pdf_start}`)
- Metadata: `{book_dir}/meta.json` and `{book_dir}/book.json`

## Exact Scan-to-Source Mapping
{scan_map}

## Strict Rules
1. Read each scan PNG carefully using vision and transcribe the exact source text (`{lang}`) into its corresponding `{src_dir}/NNNN{src_ext}`.
2. Preserve major centered chapter/section headings as `## ` lines. Render margin-boxed side subheadings as inline `**bold:**` lead-ins.
3. Strip running headers/footers while keeping all footnotes at the bottom of the page.
4. **Nastaliq/lithograph caution:** NEVER expand a plain straight horizontal overline (`—`) over a name/title into an honorific. Expand ONLY genuine calligraphic honorific ligatures (`صلعم`/`ص`, `رض`, `رح`, `ع`) or written-out honorifics.
5. Do NOT translate, do NOT modernize spelling, and mark genuinely illegible words with `[?]`.
6. Do NOT modify any `{tgt_dir}/` files.

Finish by printing a concise summary of pages transcribed and any `[?]` uncertain spots.
"""

    if job.stage == "ocr_verify":
        return f"""# Task: Independent OCR Verification (`{profile.name}` / `{job.book_id}`, pages {job.page_range_str})

Follow the independent OCR verification rules in:
{rules_block}

## Context
- Book ID: `{job.book_id}` (`lang={lang}`, `style={style}`, `pdf_start_page={pdf_start}`)

## Files to Compare Stroke-by-Stroke
{scan_map}

## Verification Checklist
1. Open each scan PNG and compare it line-by-line, word-by-word against its `{src_dir}/NNNN{src_ext}`.
2. Catch and fix missed lines, garbled diacritics/dots (`نقطے`), footnote volume/page numerals, spurious honorific expansions from plain overlines (`—`), missed honorific glyphs, and misclassified `## ` headings vs margin boxes.
3. Apply ONLY confirmed OCR fixes directly to `{src_dir}/NNNN{src_ext}`. Do NOT translate, modernize spelling, or touch `{tgt_dir}/`.
4. End with a structured report: list every fix per page, or explicitly state `VERIFIED CLEAN` for clean pages.
"""

    if job.stage == "translate":
        retry_block = (
            f"\n## Pre-check Errors From Previous Attempt (MUST FIX)\n{precheck_notes}\n"
            if precheck_notes
            else ""
        )
        return f"""# Task: Bangla Translation (`{profile.name}` / `{job.book_id}`, pages {job.page_range_str})

Read the repository guides in full before writing a single word:
{rules_block}
{extra_block}
## Required Reference Files
- `{book_dir}/book.json` (`style={style}`)
- `{book_dir}/meta.json` (`lang={lang}`)
{glossary_line}
{continuity_line}

## Pages to Translate (treat `{src_dir}/` as STRICTLY READ-ONLY)
Source files:
{src_files}

Target output files (write every file in full):
{bn_files}
{retry_block}
## Core Quality Requirements
1. **100% fidelity:** Translate every sentence, clause, narrator, parenthetical remark, and footnote. Zero omissions, summarization, softening, or invented citations.
2. **Fluid, natural modern Bangla (`চলিত ভাষা`):** Zero `সাধু`/`চলিত` mixing, zero wooden calques, natural Bangla word order and punctuation (`।`, Bangla digits `০১২৩৪৫৬৭৮৯`).
3. **Format & headings:** Exactly one `## ` per real `## ` heading in `{src_dir}/` (plus unmarked TOC headings in `meta.json`), in order. Allowed Markdown ONLY: `## `, `> `, `**bold**`, `*italic*`. No `#`, `###`, HTML, tables, bullet lists, links, preambles, or closing notes.
4. **Style rules (`style={style}`):** Follow `docs/TRANSLATING.md` strictly (for `islamic`: exact mushaf Arabic with tashkeel inside `﴿…﴾`, duas inside `«…»`, Arabic honorific glyphs `ﷺ ﵁ ﵀ ﵇`—never `(সা.)/(রা.)/(রহ.)`, conventional Islamic Bangla terms, 1-for-1 hadith sources).
5. **Mid-sentence page breaks:** Mark with `…`; never pull sentences from the next page.

Finish with a brief summary of translated pages and any recurring names/terms standardized.
"""

    if job.stage == "review_a":
        notes_block = f"\n## Deterministic Pre-check Notes\n{precheck_notes}\n" if precheck_notes else ""
        return f"""# Task: Reviewer A — Mechanical, Structure & Rules Audit (`{profile.name}` / `{job.book_id}`, pages {job.page_range_str})

**IMPORTANT: READ-ONLY AUDIT. Do NOT edit, create, or delete any files.**

Read the project rules and metadata first:
{rules_block}
- `{book_dir}/meta.json` and `{book_dir}/book.json`
{glossary_line}
{extra_block}
## Pages to Audit
Source (`{src_dir}/`):
{src_files}

Target (`{tgt_dir}/`):
{bn_files}
{notes_block}
## Audit Checklist (Every Page)
1. **Completeness:** Every page has a corresponding `{tgt_dir}/NNNN{tgt_ext}`.
2. **Headings:** Exact 1-for-1 `## ` match with real `## ` headings in `{src_dir}/` (+ unmarked TOC headings in `meta.json`), same order. No `#`, `###`, or stray headings.
3. **Allowed Markdown only:** `## `, `> `, `**bold**`, `*italic*`. Zero front-matter, HTML, tables, bullet lists, links, preambles, or closing lines.
4. **Style compliance (`style={style}`):** Quran `﴿…﴾` exact mushaf Arabic + tashkeel, duas `«…»` with tashkeel, Arabic honorific glyphs (`ﷺ ﵁ ﵀ ﵇`, never `(সা.)/(রা.)/(রহ.)`), conventional Islamic Bangla terms, 1-for-1 hadith numbers (in Bangla digits) & hadith sources (zero invented or dropped).
5. **Leftovers & breaks:** No untranslated source fragments (except intentional Quran/dua/verse), no Turath `⦗n⦘` markers, `…` on mid-sentence breaks, no length anomalies.

## Output Format (Markdown)
### Findings
- **Page `NNNN`** | **Rule:** <rule> | **Source:** `<excerpt>` | **Current Bangla:** `<excerpt>` | **Concrete Fix:** `<exact replacement>`

### Verified Clean Pages
List every page number with zero issues (or `None`).
"""

    if job.stage == "review_b":
        notes_block = f"\n## Deterministic Pre-check Notes\n{precheck_notes}\n" if precheck_notes else ""
        return f"""# Task: Reviewer B — Meaning, Fidelity & Bangla Prose Audit (`{profile.name}` / `{job.book_id}`, pages {job.page_range_str})

**IMPORTANT: READ-ONLY AUDIT. Do NOT edit, create, or delete any files.**

Read the project rules first:
{rules_block}
- `{book_dir}/book.json`
{glossary_line}
{extra_block}
## Pages to Audit (Sentence-by-Sentence)
Source (`{src_dir}/`):
{src_files}

Target (`{tgt_dir}/`):
{bn_files}
{notes_block}
## Audit Focus
1. **Zero omission or distortion:** Check every clause, qualifier, isnad/narrator, parenthetical remark, and footnote against `{src_dir}/`.
2. **Semantic & theological accuracy:** Catch lost negations, inverted cause/effect, wrong speaker/subject, false friends, weakened/strengthened rulings or hadith gradings, and mistranslated idioms.
3. **Citations, Quran & hadith:** Verify exact mushaf wording & tashkeel, flag uncertain surah:ayah references for removal, verify dua wording and scholarly citations.
4. **Naturalness & readability (`চলিত ভাষা`):** Flag stiff "অনুবাদ-গন্ধী বাংলা", mixed `সাধু`/`চলিত`, awkward word order, and suggest crisp natural Bangla preserving exact meaning and voice.
5. **Consistency:** Verify names of scholars, Companions, places, books, and technical terms against earlier pages.

Report **only substantive findings**.

## Output Format (Markdown)
### Findings
- **Page `NNNN`** | **Category:** <omission|accuracy|citation|prose|consistency> | **Source:** `<excerpt>` | **Current Bangla:** `<excerpt>` | **Concrete Fix:** `<exact replacement>`

### Verified Clean Pages
List every page number with zero issues (or `None`).
"""

    if job.stage == "fix_commit":
        rev_a_line = f"- Reviewer A report: `{rev_a_report}`" if rev_a_report else "- Reviewer A report: (none)"
        rev_b_line = f"- Reviewer B report: `{rev_b_report}`" if rev_b_report else "- Reviewer B report: (none)"
        git_step = (
            f"5. Stage ONLY `{commit_scope}` (never `.pipeline/` or unrelated files), "
            f"commit with a concise message like `Translate {job.book_id} pages {job.page_range_str}`, "
            + ("and push (`git push`)." if auto_push else "and DO NOT push yet.")
            if auto_commit
            else f"5. Leave changes uncommitted after `{val_cmd}` passes."
        )
        return f"""# Task: Apply Verified Review Fixes & Validate (`{profile.name}` / `{job.book_id}`, pages {job.page_range_str})

## Review Reports to Process
{rev_a_line}
{rev_b_line}

## Source & Target Files
Source (`{src_dir}/`, STRICTLY READ-ONLY):
{src_files}

Target (`{tgt_dir}/`, edit as needed):
{bn_files}
{glossary_line}
{extra_block}
## Steps
1. Read both review reports carefully.
2. **Verify every finding against `{src_dir}/NNNN{src_ext}` and `docs/TRANSLATING.md`** — reject false positives, apply every valid fix cleanly to `{tgt_dir}/NNNN{tgt_ext}`.
3. Update glossary (if used by this repo) when new recurring names/terms are standardized.
4. Run `{val_cmd}` and confirm exit code 0.
{git_step}

Finish with a brief summary: fixes applied per page, rejected findings (with reason), and `{val_cmd}` result.
"""

    raise ValueError(f"Unsupported stage: {job.stage!r}")
