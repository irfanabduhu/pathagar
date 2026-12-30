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
  uv run scripts/check_quran.py <id>   # books that quote the Quran
  ```
- Only start the next batch after the current batch is clean and verified, so continuity flows smoothly from the revised final page.

---

## 2. Scanned PDF OCR Workflow (Before Translating)

**Never translate straight from scan images.** First create and verify `src/NNNN.txt`. This keeps the original text readable side by side on the website.

**Do not use Mistral OCR on Urdu text** (especially Nastaliq print or lithographs). For Urdu scanned PDFs, render `scans/` with `import_pdf.py … --scanned`, transcribe `scans/` → `src/NNNN.txt` using Gemini vision subagents (`flash`), and proofread every page with independent Gemini `flash` subagents against high-resolution scans.

For non-Urdu scanned PDFs (e.g., Bangla, English, modern Arabic/Latin print), Mistral OCR does the transcription and agents check it.

1. **Import and OCR:**
   ```bash
   uv run scripts/import_pdf.py <book.pdf> --id <id> --lang <lang> --title "…" --author "…" --scanned --init-only
   # Non-Urdu books only (NEVER run on Urdu text):
   uv run scripts/ocr_mistral.py <book.pdf> --id <id>
   ```
   - For Urdu books, skip `ocr_mistral.py`: run `import_pdf.py … --scanned` to render `scans/NNNN.png` and use Gemini vision subagents (`flash`) to transcribe `scans/` → `src/NNNN.txt` in parallel batches before independent proofreading.
   - For non-Urdu books, `ocr_mistral.py` uses `mistral-ocr-4-1` through the batch API (half price, can wait in a queue) and reads the key from `MISTRAL_API_KEY` or `~/.config/mistral/key`. Never print or commit the key.
   - If front matter is skipped, set `pdf_start_page` in `meta.json` before the OCR step. `src/0001.txt` is then that PDF page.
2. **Clean up the OCR output:** strip site watermarks and printed page numbers. Replace Markdown tables with one plain paragraph per row.
   - Leave out pages that mean nothing online: cover, title and imprint pages, the printed contents (the site builds its own), publisher adverts, blank pages and the back cover. Keep prefaces and the author's closing notes. Then number `src/` from `0001.txt` with no gaps, and put the book's printed page numbers in `printed_pages`.
3. **Check Quran quotations by script** (books with Arabic in Bangla text; for other books, run it on `bn/` after translating):
   ```bash
   uv run scripts/check_quran.py <id> --fix
   ```
   - It sets ayah-end markers to `﴿n﴾` and lists every Arabic passage that is not in the Quran text. Compare each listed passage with the scan.
   - It ignores tashkeel, hamza, alif and ya. A clean result does not prove those.
   - It sends no book text out. It downloads the Quran text once from api.alquran.cloud.
   - For Bangla books, format `src/` per `docs/TRANSLATING.md` sections 3 and 4A after proofreading: ayat (`﴿ … ﴾`), hadith, duas and verse in blockquotes, honorific glyphs. Then run `uv run scripts/check_quran.py <id> --mushaf` to set each ayah to the mushaf text. Arabic in a plain paragraph renders in a small fallback font.
4. **Proofread against the scans** (render them with `import_pdf.py … --scanned`):
   - Proofread every page when the book quotes Arabic or is in Urdu, Farsi or Arabic lithograph type. For plain modern print, proofread a sample of about 10 pages spread over the book, and do all pages if the sample has errors.
   - Use independent agents, about 14 pages each, and let them edit `src/` directly.
   - Tell every agent about an error pattern as soon as one agent finds it. Example: Mistral read `বিদ্রূপ` as `বিদ্বেষ` many times in one Bangla book.
   - Keep the printed spelling. Do not translate or modernize. Mark illegible words with `[?]`.
   - Invented or wrong ayah numbers, dropped words and wrong dots are the usual Arabic errors.
   - **Lithograph caution:** a plain overline over a name or title is not an honorific. Expand only real honorific ligatures (`صلعم`/`ص`, `رض`, `رح`, `ع`). Use `## ` only for large chapter or section headings, and `**bold:**` for margin subheadings.
5. **Rebuild headings:** `uv run scripts/import_pdf.py --refresh-toc <id>` for flat books. For books with `level: 2` headings, edit `meta.json` by hand.
6. **Lock `src/` as read-only** once verified.

### Talks and articles are not books

A transcribed talk or a web article uses `source_type: "web"`. The site shelves a YouTube talk under the বক্তৃতা tab and an article under the প্রবন্ধ tab, without page numbers. Never give a book that source type.

### Books already in Bangla

Set `--lang bn`. The site reads `src/NNNN.txt` as the Bangla text, so do not create `bn/` files and skip translation. The `bn/` Markdown rules apply to `src/`.

The site groups books by the exact `author_bn` string. If the author already has a book, copy that string. Write honorifics as glyphs (`﵀`), not `রহ.`. For a book with several authors, also set `authors_bn` to the list of their names, so the book appears under each one.

In Bangla books, fix clear typos, including typos in the print (`ঘোষনা` → `ঘোষণা`). This overrides "keep the printed spelling" above. Keep accepted variants (`রাসুল`/`রাসূল`), names, and Arabic transliterations. Mistral and agents often read `য` as `য়` (`বুযুর্গ`, `ওযীফা`), so check for it.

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
| **OCR** (`scans/` → `src/`) | Multilingual script recognition | **Urdu:** Gemini vision (`flash`) — NEVER Mistral OCR. **Non-Urdu:** Mistral OCR (`scripts/ocr_mistral.py`) | Same |
| **OCR Proofreading** | Stroke-by-stroke scan vs. text diffing (dots, numerals, glyphs vs. overlines) | `flash` | Gemini (different session from OCR worker) |
| **Bangla Translation** (`src/` → `bn/`) | Idiomatic literary Bangla (`চলিত ভাষা`), scholarly/theological precision, zero calques | `inherit` (top-tier) | Top-tier Claude (Opus/Sonnet) or Gemini Pro |
| **Reviewer A (Mechanical & Rules Audit)** | Exact checklist verification (honorifics 1-for-1, Uthmani rasm, `সাধু`/style, footnotes, page breaks) | `flash` | Gemini Flash or Claude Sonnet |
| **Reviewer B (Meaning, Theology & Prose Audit)** | Deep semantic nuance, false friends, fiqh/kalam accuracy, natural Bangla rhythm | `inherit` (or `pro`) | **Cross-family top-tier reviewer** (e.g., Gemini Pro reviewing Claude translation, or Claude Opus/Sonnet reviewing Gemini translation) |

### Operating Guidelines

1. **Cross-family second opinion in `/swarm`:** When running a multi-provider `/swarm`, pairing a Translator from one model family (e.g., Claude) with Reviewer B from another (e.g., Gemini Pro) catches stylistic calques and blind spots that a single model family can share.
2. **Protect heavy-model quota with concurrency caps:** Run **at most 2–3 concurrent** heavy (`inherit`/`pro`/Opus) workers (Translators + Reviewer B). Feed the pipeline concurrently with `flash` workers for OCR Proofreading and Reviewer A so throughput stays high without hitting rate limits (`429` errors).
3. **Never downgrade core craft:** Never use `flash_lite` for translation, theological review, or dense Nastaliq proofreading, and never use `flash` as the sole Reviewer B for complex scholarly prose.

---

## 5. Git Workflow (Commit & Push on Completion)

- After finishing a milestone or chunk of work (e.g., completing a surah, para, or requested batch range) and verifying that `make check` passes cleanly, **always stage the relevant files, commit with a concise descriptive message matching repo history, and push to the remote branch** (`git push`) automatically — do not wait to be asked.
- A push to `main` deploys the public site.
- Never commit unverified/failing changes or leave generated/temporary files untracked; confirm `git status` is clean after pushing.
