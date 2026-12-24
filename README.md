# পাঠাগার (pathagar)

A personal library of Bangla translations from books across multiple languages — Arabic (including [Turath](https://app.turath.io/)), Urdu, Farsi, French, English, and more — covering Islamic classics, history, literature, essays, and non-fiction.

Readers can read continuously by chapter, toggle the original source text side by side (RTL for Arabic/Urdu/Farsi, LTR for English/French), adjust text size, switch between light and dark themes, search across all translated books, and resume where they left off.

> **Note:** Translations here are assisted by AI and reviewed in stages, not published by an academic press or formally certified by scholars. For critical rulings, citations, or academic quotations, always verify against the original source text (accessible side by side on every page).

## Documentation

- **[docs/TRANSLATING.md](docs/TRANSLATING.md)** — Translation principles, style guide for pleasant, faithful Bangla, formatting rules, and language/genre guidance (Islamic, literary, scholarly, poetry, citations).
- **[AGENTS.md](AGENTS.md)** — AI agent workflow for bulk translation (batched translation + independent Full Audit and Meaning Audit reviewers) and scanned-PDF OCR verification.
- **[docs/CONTRIBUTING.md](docs/CONTRIBUTING.md)** — How to add books from Turath, EPUBs, text PDFs, or scanned PDFs, run locally, and publish.

## Repository layout

```text
books/<book_id>/        # One folder per book (source of truth; Hugo never mutates this)
  meta.json             # Source metadata: id, lang, dir, source_type, title, author, headings, printed_pages
  book.json             # Hand-edited Bangla metadata: title_bn, author_bn, category, style, note_bn, added
  src/0001.txt          # Original source text, one file per page/section (read-only once ingested)
  bn/0001.md            # Bangla translation of that page/section
  scans/                # (gitignored) Local page images when OCR'ing a scanned PDF

scripts/
  fetch_turath.py       # Download a classical Arabic book from Turath
  import_ebook.py       # Import an EPUB, Markdown, or plain-text book into books/<id>/
  import_pdf.py         # Import a text PDF or render scanned PDF pages to PNGs
  ocr_mistral.py        # OCR a scanned PDF into src/ with Mistral
  check_quran.py        # Check Arabic passages against the Quran text
  build_site.py         # Validate books/ and generate Hugo content + data files
  lib/                  # Shared chapter-slicing, markdown rendering, and validation logic

site/                   # Hugo static site (layouts, CSS, reader JS, config)
tests/                  # Python unittest suite covering slicing, rendering, and validation
.github/workflows/      # CI validation on PRs + automatic GitHub Pages deployment on main
```

## Quick start (local)

Requires **Python 3.10+** and **[Hugo](https://gohugo.io/)** (`brew install hugo` on macOS).

```bash
make test     # run unit tests
make dev      # generate Hugo pages & open http://localhost:1313
make build    # full production build + Pagefind search index into site/public/
```

## Hosting & CI/CD

Pushes to `main` automatically run unit tests, validate every book and translation file, build the site with Hugo, index all Bangla translations with Pagefind, and deploy to **GitHub Pages** via [.github/workflows/deploy.yml](.github/workflows/deploy.yml). Pull requests run the full test + build check before merging.
