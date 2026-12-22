# Instructions for AI Agents (`AGENTS.md`)

This repository (`pathagar`) publishes high-quality Bangla translations of books from multiple languages (Arabic/Turath, Urdu, Farsi, French, English, and more) and formats (Turath, EPUB, text PDF, scanned PDF).

Before translating or editing anything under `books/<book_id>/bn/`, **read [docs/TRANSLATING.md](docs/TRANSLATING.md)** in full, along with:
- `books/<book_id>/meta.json` (language, text direction, source type, TOC headings)
- `books/<book_id>/book.json` (genre `style`, Bangla title, author)
- `books/<book_id>/glossary.md` (if present — follow it strictly for names and recurring terms; create/update it for multi-chapter books)

`docs/TRANSLATING.md` overrides anything here if the two ever conflict.

---

## 1. Bulk Translation Workflow (Batched + Two Independent Reviewers)

When translating more than a few pages (e.g., "translate `ghalib-letters` pages 1–40"), **never translate all pages in one shot**. Work in controlled batches:

### Step 1 — Size the batch
- Default batch size is **5 pages**, sized by source text volume rather than raw page count: aim for roughly **7,000–9,000 source characters** per batch (`wc -m books/<id>/src/NNNN.txt`).
- Use 3–4 pages when pages are dense, or 6–8 pages when pages are short. Never split a single page across batches.

### Step 2 — Translate with a dedicated subagent
- Give one subagent **only that batch**:
  - The exact page range (`books/<id>/src/NNNN.txt`)
  - Paths to `docs/TRANSLATING.md`, `books/<id>/book.json`, `books/<id>/meta.json`, and `books/<id>/glossary.md` (if any)
  - The last translated page of the previous batch (`books/<id>/bn/<prev>.md`) for continuity across page breaks
- The subagent writes `books/<id>/bn/NNNN.md` for each page in the batch (and proposes glossary entries if new key names/terms appear).

### Step 3 — Review with TWO independent subagents in parallel
Neither reviewer wrote the batch, and **neither reviewer edits files directly**. Each returns a structured list of findings (page number, source excerpt, current Bangla, concrete fix) plus a list of pages verified clean.

#### Reviewer A — Full Audit (Structure, Format & Rules)
Checks every page in the batch against `src/NNNN.txt`, `meta.json`, `book.json`, and `docs/TRANSLATING.md`:
- **Completeness:** Every page in the batch has a corresponding `bn/NNNN.md` file.
- **Headings:** Exactly one `## ` per real `## ` heading in `src/` (plus unmarked TOC headings listed in `meta.json`), in the exact same order. No `#`, `###`, or stray headings.
- **Format:** Only allowed Markdown (`## `, `> `, `**bold**`, `*italic*`). No front-matter, HTML, tables, or bullet lists. No translator preambles or closing lines.
- **Style-specific compliance:**
  - If `style == "islamic"`: every `﴿ … ﴾` ayah is in a blockquote with exact mushaf Arabic + full tashkeel; every recited dua has `« … »` with tashkeel; honorifics use Arabic glyphs (`ﷺ ﵁ ﵀ …`); conventional Islamic Bangla terms are used (no ঈশ্বর/স্বর্গ); hadith sources match the source text 1-for-1 (zero invented or dropped references).
  - If `style == "literary"` / `"academic"` / `"general"`: footnotes match source numbering in Bangla digits; poetry/quotes are cleanly formatted; glossary terms match `glossary.md`.
- **Leftovers & breaks:** No accidental untranslated source fragments (except intentional Quran/dua/poetry lines), no Turath `⦗n⦘` page markers, and `…` marks mid-sentence page breaks.
- **Length sanity check:** Flag any page whose Bangla length is unusually short or long compared to the source — this often catches skipped paragraphs or text accidentally shifted from an adjacent page.

#### Reviewer B — Meaning, Fidelity & Bangla Prose Audit
Reads every `bn/NNNN.md` alongside `src/NNNN.txt`, sentence by sentence:
- **Zero omission or distortion:** Nothing skipped, summarized, softened, or invented. Every clause, qualifier, narrator (in Islamic texts), and footnote is faithfully preserved.
- **Accuracy & nuance:** Catches lost negations, wrong speaker/subject, inverted cause-and-effect, false friends (especially Urdu↔Bangla and French↔English), weakened/strengthened rulings or claims, and mistranslated idioms.
- **Quran / hadith / citations (when present):** Verifies exact mushaf text & tashkeel, surah/ayah reference (flagging uncertain references for removal), dua wording/tashkeel, and scholarly/historical citations.
- **Naturalness & readability:** Flags stiff "translationese" (calques, unnatural passive voice, mixed `সাধু`/`চলিত`, awkward word order, repetitive connectors) and suggests crisp, natural, pleasant-to-read Bangla replacements that preserve the exact meaning and author's voice.
- **Consistency:** Checks names of people, places, and recurring concepts against earlier pages and `glossary.md`.

### Step 4 — Apply Fixes & Verify
- Verify each reviewer finding against `src/NNNN.txt`, apply fixes (or send them to the translating subagent), update `glossary.md` if needed, and run:
  ```bash
  make check
  ```
- Only start the next batch after the current batch is clean and verified, so continuity flows smoothly from the revised final page.

---

## 2. Scanned PDF OCR Workflow (Before Translating)

When a book comes from a **scanned PDF** (`scripts/import_pdf.py --scanned`), its page images live in `books/<book_id>/scans/NNNN.png` (gitignored).

**Never translate straight from scan images without first creating and verifying `src/NNNN.txt`!** Separating OCR from translation keeps the original text verifiable side by side on the website and dramatically improves translation accuracy.

1. **Transcribe in batches (3–5 scan images per batch):**
   - **Check scan-to-page offset first:** If `meta.json` has `pdf_start_page > 1`, `src/NNNN.txt` corresponds to `scans/(NNNN + pdf_start_page - 1).png` (verify against the last existing `src/` file before starting OCR).
   - Read each `scans/NNNN.png` carefully using vision.
   - Transcribe the exact text in the source language (`ar`, `ur`, `fa`, `fr`, `en`, …) into `books/<book_id>/src/NNNN.txt`, preserving chapter/section headings as `## ` lines and separating paragraphs with blank lines.
   - Do **not** translate during OCR, do **not** silently modernize spelling, and mark genuinely illegible words with `[?]`.
   - Strip running headers/footers (repeated book title / page number at the top or bottom margin) so they don't interrupt sentences, while keeping footnotes at the bottom of the page.
   - **Nastaliq / lithograph typography caution:**
     - **Overlines vs. honorific glyphs:** Classical Urdu/Arabic lithographs frequently place a plain straight horizontal overline (`—`) over proper names, book titles, or emphasized words. **Never expand a plain overline into an honorific** (`رضی اللہ عنہ`, `رحمہ اللہ`, `صلی اللہ علیہ وسلم`). Expand *only* genuine calligraphic honorific ligatures (`صلعم`/`ص`, `رض`, `رح`, `ع`) or honorifics written out in full.
     - **Margin boxes vs. headings:** Reserve `## ` strictly for large centered chapter or major section headings. Render margin-boxed side subheadings as inline `**bold:**` lead-ins at the start of their paragraph.
2. **Verify OCR with a second pass:**
   - Have an independent reviewer subagent compare `src/NNNN.txt` against `scans/NNNN.png` stroke-by-stroke for missed lines, garbled Urdu/Farsi/Arabic diacritics or dots (`نقطے`), French accents, split/merged paragraphs, **footnote volume/page numerals**, and **spurious or missed honorific glyphs**.
3. **Update `meta.json` headings** if chapter headings were discovered during OCR: use `python3 scripts/import_pdf.py --refresh-toc <book_id>` only for flat (`level: 1`) books; for books with nested `level: 1` / `level: 2` headings, append the new headings directly to `meta.json` preserving their levels.
4. **Lock `src/` as read-only** once verified, then proceed with the standard Bulk Translation Workflow above.

---

## 3. Source Text Immutability

- For **Turath** books (`source_type: "turath"`), `books/<id>/src/` is downloaded verbatim by `scripts/fetch_turath.py`. **Never edit, reformat, or "fix" `src/` files.** Handle missing headings or source quirks in `bn/` per `docs/TRANSLATING.md`.
- For **EPUB / PDF / Scanned** books, only edit `src/` during initial ingestion or OCR verification (or when fixing a confirmed OCR typo). Once verified, keep `src/` faithful to the source edition.

---

## 4. Model Selection & Multi-Model Quality Strategy

The primary goal is **maximum translation, OCR, and scholarly quality** while using quota smartly. Assign each pipeline role to the model tier and family strongest at that task rather than running every worker on the heaviest model.

### Role-to-Model Allocation

| Pipeline Role | Primary Strength Needed | `invoke_subagent` Tier | `/swarm` Multi-Provider Pinning |
| --- | --- | --- | --- |
| **Vision OCR** (`scans/` → `src/`) | High-resolution multilingual script & Nastaliq/Arabic vision | `flash` (use `inherit`/`pro` only for heavily degraded scans) | Gemini (Flash for clean scans; Pro for degraded lithographs) |
| **Independent OCR Verification** | Stroke-by-stroke scan vs. text diffing (dots, numerals, glyphs vs. overlines) | `flash` | Gemini (different session from OCR worker) |
| **Bangla Translation** (`src/` → `bn/`) | Idiomatic literary Bangla (`চলিত ভাষা`), scholarly/theological precision, zero calques | `inherit` (top-tier) | Top-tier Claude (Opus/Sonnet) or Gemini Pro |
| **Reviewer A (Mechanical & Rules Audit)** | Exact checklist verification (honorifics 1-for-1, Uthmani rasm, `সাধু`/style, footnotes, page breaks) | `flash` | Gemini Flash or Claude Sonnet |
| **Reviewer B (Meaning, Theology & Prose Audit)** | Deep semantic nuance, false friends, fiqh/kalam accuracy, natural Bangla rhythm | `inherit` (or `pro`) | **Cross-family top-tier reviewer** (e.g., Gemini Pro reviewing Claude translation, or Claude Opus/Sonnet reviewing Gemini translation) |

### Operating Guidelines

1. **Cross-family second opinion in `/swarm`:** When running a multi-provider `/swarm`, pairing a Translator from one model family (e.g., Claude) with Reviewer B from another (e.g., Gemini Pro) catches stylistic calques and blind spots that a single model family can share.
2. **Protect heavy-model quota with concurrency caps:** Run **at most 2–3 concurrent** heavy (`inherit`/`pro`/Opus) workers (Translators + Reviewer B). Feed the pipeline concurrently with `flash` workers for Vision OCR, independent OCR Verification, and Reviewer A so throughput stays high without hitting rate limits (`429 RESOURCE_EXHAUSTED`).
3. **Never downgrade core craft:** Never use `flash_lite` for translation, theological review, or dense Nastaliq OCR, and never use `flash` as the sole Reviewer B for complex scholarly prose.

---

## 5. Git Workflow (Commit & Push on Completion)

- After finishing a milestone or chunk of work (e.g., completing a surah, para, or requested batch range) and verifying that `make check` passes cleanly, **always stage the relevant files, commit with a concise descriptive message matching repo history, and push to the remote branch** (`git push`) automatically — do not wait to be asked.
- Never commit unverified/failing changes or leave generated/temporary files untracked; confirm `git status` is clean after pushing.
