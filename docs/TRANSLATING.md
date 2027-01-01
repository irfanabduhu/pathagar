# Translation Guide (`docs/TRANSLATING.md`)

Our goal is **high-quality Bangla translations that are completely faithful to the source and genuinely pleasant to read**. Every translation should read as though a thoughtful, skilled Bangla writer wrote it — while never adding, omitting, softening, or distorting a single idea from the original text.

Before translating any book, check its `books/<book_id>/meta.json` (for `lang`, `dir`, `headings`) and `books/<book_id>/book.json` (for `style`, `title_bn`, `author_bn`). If `books/<book_id>/glossary.md` exists, read it first so names and recurring terms stay consistent across the whole book.

---

## 1. Files & Page Mapping

- **Input (source):** `books/<book_id>/src/NNNN.txt` — one file per page or section (`0001.txt`, `0002.txt`, …). Treat `src/` as **read-only** during translation.
- **Output (Bangla):** `books/<book_id>/bn/NNNN.md` — **exact same 4-digit number**, one output file per input file.
- Translate only the pages requested. Skip pages whose `bn/NNNN.md` already exists unless asked to redo or revise them.
- **Continuity:** Before translating page `N`, always read the end of `bn/<N-1>.md` (if it exists) so sentences spanning a page break connect smoothly and terminology, names, and tone remain consistent.

---

## 2. Core Translation Principles (All Languages & Genres)

1. **Complete fidelity — nothing added, nothing skipped.** Translate every sentence, parenthetical remark, example, and footnote present on the page. Do not summarize, abridge, bowdlerize, or soften difficult passages.
2. **Pleasant, natural modern Bangla (`চলিত ভাষা`).**
   - Write fluid, idiomatic modern standard Bangla (`চলিত রীতি`). Never mix `সাধু` (`করিতেছে`, `হইয়াছে`, `তাহারা`) and `চলিত` (`করছে`, `হয়েছে`, `তারা`) in the same work.
   - Restructure sentences into natural Bangla word order (SOV) with natural Bangla verbs and connectors. Break overly long Arabic/Urdu/Farsi/French chained sentences into crisp, well-paced Bangla sentences without losing logical links (`তবে`, `ফলে`, `অথচ`, `তাই`, `বস্তুত`, `অন্যদিকে`).
   - Avoid wooden calques ("অনুবাদ-গন্ধী বাংলা"): e.g., translate English/French passives naturally into active Bangla when idiomatic, and avoid mechanical word-for-word renderings of idioms — convey the exact meaning and tone through a natural Bangla equivalent.
   - Use Bangla punctuation properly: দাঁড়ি (`।`) at sentence ends, Bangla digits (`০১২৩৪৫৬৭৮৯`) for numbers in prose and lists.
3. **Preserve the author's voice and register.**
   - Match the original's register: solemn and scholarly for classical treatises, crisp and analytical for history/philosophy, evocative and rhythmic for literature, warm and conversational for personal essays or letters.
   - Never flatten a witty, poetic, or forceful author into dry textbook prose — and never make a serious scholarly text casual.
4. **Page breaks mid-sentence.** If `src/NNNN.txt` begins or ends mid-sentence, translate the fragment faithfully as it appears and mark the cut with an ellipsis (`…`). Never pull sentences from the next page into the current file. The mark goes on both sides of the cut: the site uses the pair to join the two halves and hides it from the reader.
5. **Unclear text or scan artifacts.** If a word or phrase in `src/` is genuinely unreadable, corrupted, or ambiguous, give your best contextual reading and mark it immediately with `[?]`. Never fabricate missing sentences.
6. **Clean output only.** Never add translator intros, summaries, "Here is the translation" preambles, or closing page/source notes — the site renders titles, page numbers, and source links automatically.
7. **Glossary for long books.** For multi-chapter books, maintain `books/<book_id>/glossary.md` mapping key people, places, book titles, and recurring technical terms to their chosen Bangla spelling so every batch stays 100% consistent.

---

## 3. Allowed Markdown Format

The site renderer supports a deliberate, clean subset of Markdown so books look uniform and build reliably:

- **Paragraphs:** Short, readable paragraphs separated by a blank line. Classical sources and PDFs often run on in huge walls of text — split them cleanly whenever the topic, speaker, argument, or quotation shifts.
- **Headings (`## ` only):**
  - Every `## ` line in `src/NNNN.txt` that is a real chapter/section heading must have **one matching `## ` line** in `bn/NNNN.md`, in the exact same order.
  - Also translate unmarked TOC headings listed in `meta.json` (`headings`) as `## ` so the Bangla table of contents links properly.
  - **Do not use `#`, `###`, or extra `## ` headings** anywhere else — the site uses `## ` counts to align chapters between source and Bangla. For inline sub-sections or numbered sub-points not in the TOC, use a short `**bold**` line on its own paragraph.
  - *Turath quirk:* In some hadith collections, Turath marks the opening of a hadith or a line of verse as a title (glued to the chain above it with no blank line). Do not make that a `## ` heading; keep it inside the quote block.
- **Blockquotes (`> `):** Used for Quranic verses, hadiths, duas, poetry/verse, block quotations, epigraphs, and letters quoted inside the text.
- **Inline emphasis:** `**bold**` and `*italic*`.
- **No other Markdown:** No YAML/TOML front-matter, no raw HTML, no tables, no bullet lists using `-` (use numbered Bangla paragraphs `১.`, `২.` or prose instead), and no Markdown links.
- **Figures:** Maps, photos and drawn diagrams go in `books/<id>/img/` (WebP, about 1200 px wide). In `bn/`, put `![বাংলা ক্যাপশন](name.webp)` in its own block, where the figure stands in the book. For a Bangla book, put it in `src/`.

---

## 4. Style-Specific Rules (`book.json` → `"style"`)

### A. `"style": "islamic"` (Classical & Modern Islamic Works — Arabic, Urdu, Farsi, English, French)

Follow these rules whenever translating Islamic scholarship, tafsir, hadith, fiqh, tazkiyah, seerah, or Islamic history:

1. **Conventional Bangla Islamic vocabulary.** Use the established words Bangla-speaking Muslims already use rather than literal or Sanskritized substitutes:
   - নামাজ/সালাত, রোজা/সাওম, যাকাত, হজ, ওযু, জান্নাত (never স্বর্গ/বাগান), জাহান্নাম (never নরক), কিয়ামত, ঈমান, তাকওয়া, শিরক, কুফর, গুনাহ, সওয়াব (never পুরস্কার), তাওবা, হালাল, হারাম, সুন্নাত, বিদআত, ইবাদত, দোয়া, আখিরাত, দুনিয়া, আল্লাহ (never ঈশ্বর), নবী/রাসূল (never অবতার).
   - Prefer clean modern Bangla spellings (`হাদিস`, `সহিহ`, `শরিয়ত`, `কবিরা`, `সগিরা`, `এতিম`, `লানত`, `সালাফে সালেহিন`, `উলামায়ে কেরাম`).
   - If a specialized Arabic/Urdu/Farsi term may be unfamiliar to a general reader, add a brief parenthetical gloss on first occurrence on a page, e.g., `রিয়া (লোকদেখানো আমল)`, `হদ (শরিয়ত নির্ধারিত শাস্তি)`.
2. **Quran verses (`﴿ … ﴾`).** Place each quoted ayah in its own blockquote: first the exact mushaf Arabic text with full tashkeel inside `﴿ … ﴾` on its own line (quoting only the words the author quotes), followed by the Bangla meaning in quotes, followed by the reference in italics *only if you are 100% certain of surah and ayah number*:

   ```markdown
   আল্লাহ তাআলা বলেন:

   > ﴿إِن تَجْتَنِبُوا۟ كَبَآئِرَ مَا تُنْهَوْنَ عَنْهُ نُكَفِّرْ عَنكُمْ سَيِّـَٔاتِكُمْ وَنُدْخِلْكُم مُّدْخَلًا كَرِيمًا﴾
   > "তোমাদেরকে যেসব বড় গুনাহ থেকে নিষেধ করা হয়েছে, তোমরা যদি সেগুলো থেকে বেঁচে থাকো, তবে আমি তোমাদের ছোট পাপগুলো মোচন করে দেব এবং তোমাদেরকে সম্মানজনক স্থানে প্রবেশ করাব।" *(সূরা আন-নিসা: ৩১)*
   ```

   **Woven phrases.** When the author or a speaker weaves Quranic words into a sentence, mark exactly those words with `﴿ … ﴾` in `src/` and in `bn/`, even if the print has no brackets. In `bn/`, keep the sentence whole and put the Arabic and the reference after the Bangla rendering: `… তারা তাদের কৃতকর্মের শাস্তি ভোগ করল (﴿فَذَاقَتْ وَبَالَ أَمْرِهَا﴾, সূরা আত-তালাক: ৯)`. Do not mark everyday formulas (`إن شاء الله`, `في سبيل الله`, `رضي الله عنهم`) or an ordinary phrase that only happens to match.
3. **Duas and adhkar (`« … »`).** For a supplication or dhikr meant to be recited, put the Arabic text with full tashkeel inside `« … »` on its own line inside the blockquote (keeping the book's exact wording), followed by the Bangla meaning in quotes.
4. **Hadith & source fidelity.**
   - Translate the wording closely and preserve every narrator in an isnad (`أخبرنا` → "আমাদের কাছে বর্ণনা করেছেন", `حدثنا` → "আমাদের কাছে হাদিস বর্ণনা করেছেন", `عن` → "থেকে").
   - **Never add a hadith source, collection name, or grading that is not in the source text**, and never omit one that is there. Readers must be able to trust that every reference comes from the author.
   - Standard source phrases: `الصحيحين` / `متفق عليه` → সহিহ বুখারি ও সহিহ মুসলিম; `في السنن` → সুনান গ্রন্থসমূহে.
5. **Honorific glyphs.** Use the standard Arabic honorific glyphs directly after names (matching the source's gender/number), attaching Bangla case endings with a hyphen (`রাসূলুল্লাহ ﷺ-এর`):
   - صلى الله عليه وسلم / ﷺ → `ﷺ`
   - رضي الله عنه → `﵁` | رضي الله عنها → `﵂` | رضي الله عنهم → `﵃` | رضي الله عنهما → `﵄`
   - رحمه الله → `﵀` | رحمهم الله → `﵏`
   - عليه السلام → `﵇` | عليهم السلام → `﵈` | عليهما السلام → `﵉` | عليها السلام → `﵍`
   - عز وجل → `﷿` | سبحانه وتعالى → `﷾` | تبارك وتعالى → `﵎` | تعالى alone → `তাআলা`
   - Avoid Bangla parenthetical abbreviations like `(সা.)`, `(রা.)`, `(রহ.)`, `(আ.)` in Islamic texts.
6. **Turath artifacts.** Ignore empty `()` footnote markers and omit inline printed page numbers like `⦗٢٣⦘`.

### B. `"style": "literary"` (Literature, Fiction, Memoirs, Essays, Poetry)

1. **Rhythm, imagery, and voice.** Preserve the emotional temperature, cadence, humor, irony, and pacing of the original. Let dialogue sound like real spoken Bangla appropriate to the character's era and social register (e.g., `তুমি` vs `আপনি` vs `তুই` chosen deliberately and kept consistent).
2. **Poetry & verse (Urdu sher/ghazal, Farsi bayt, Arabic shi'r, French/English verse).**
   - Put quoted verses in a blockquote (`> `).
   - For short, famous Arabic, Urdu, or Farsi couplets where the original music matters, you may include the original couplet on the first line(s) of the blockquote followed by a graceful Bangla rendering below it (each line separated by a newline inside the blockquote).
   - Prioritize fidelity of imagery and feeling over forced rhyme. Never distort meaning just to force a rhyme.
3. **Cultural references.** Keep culturally specific terms (foods, garments, institutions, titles) intact with a brief parenthetical explanation only when genuinely needed for comprehension.

### C. `"style": "academic"` & `"general"` (History, Philosophy, Science, Non-Fiction)

1. **Terminological precision.** Use established Bangla academic/intellectual terminology where natural. When introducing a key technical or philosophical term with no single standard Bangla equivalent (e.g., French *ressentiment*, Arabic *'asabiyyah*, English *hegemony*), translate it naturally and include the original term in parentheses on first occurrence, e.g., `আসাবিয়্যাহ (গোষ্ঠীগত সংহতি)`.
2. **Footnotes & citations.** Translate every authorial footnote present on the page. Place footnotes at the bottom of the page separated by a blank line, prefixed with `**টীকা ১:** ...` (matching the source's numbering in Bangla digits). Never invent citations or alter page/edition references.
3. **Names of people, places, and books.** Use widely accepted Bangla spellings (e.g., ইবনে খালদুন, আলবের কামু, মীর্জা গালিব, জালালুদ্দিন রুমি) and record them in `glossary.md` so spelling never drifts between chapters.

---

## 5. Language-Specific Pitfalls to Watch For

- **Arabic (`ar`):** Long coordinated clauses linked by `و` / `ف` — break them cleanly in Bangla instead of repeating `এবং… এবং…`. Watch hidden negations (`ما ... إلا`, `لا يكاد`), shifted speakers, and classical meanings that differ from modern Arabic.
- **Urdu (`ur`):** Urdu shares many Perso-Arabic words with Bangla, **watch false friends and subtle shifts in meaning**! Keep Urdu's warmth and politeness (`آپ` / honorific verbs) without sounding archaic, and preserve poetic/proverbial idioms naturally.
- **Farsi (`fa`):** Watch ezafe constructions and compound verbs (`کردن`, `شدن`, `داشتن`) — render them into natural Bangla verb phrases rather than wooden noun-plus-verb calques. Classical Persian prose often interweaves Arabic quotes and verse; keep those distinctions clear.
- **French (`fr`):** Watch false cognates with English (*actuellement* = বর্তমানে, *sensible* = সংবেদনশীল, *assister à* = উপস্থিত থাকা, *éventuellement* = সম্ভবত/প্রয়োজনে), subtle tense/mood nuances (subjonctif, imparfait vs passé composé/passé simple), and long periodic sentences that need clean restructuring in Bangla.
- **English (`en`):** Avoid "English-in-Bangla-words" syntax (heavy passive voice, nominalizations like "সিদ্ধান্ত গ্রহণ করা হয়েছিল" instead of "সিদ্ধান্ত নেওয়া হয়েছিল", or mechanical rendering of "that"-clauses). Keep idioms natural and crisp.

---

## 6. Before Committing

Always run:

```bash
make check
```

This runs the unit tests and validates every `meta.json`, `book.json`, heading match, and Markdown file so broken files never reach `main`.
