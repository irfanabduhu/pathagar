# Translation Queue (`QUEUE.md`)

Tracks active and queued books for **পাঠাগার (pathagar)**.

## In Progress

1. **তরজুমানুস সুন্নাহ (ترجمان السنہ)** — মাওলানা বদরে আলম মিরাঠী ﵀ (4 volumes, Urdu/Arabic scanned PDFs)
   - Source: https://archive.org/details/Tarjuman-us-Sunnah-4Volumes-ByShaykhBadr-e-AalamMeerathir.a
   - Folders: `books/tarjumanus-sunnah-v1/` (609 pp), `v2` (513 pp), `v3` (625 pp), `v4` (553 pp)
   - Style: `islamic`
   - Status: Volume 1 **complete Muqaddimah** (pp. 9–272, all 13 introductory chapters) and **Main Book `کتاب التوحید` Parts 1–11** (pp. 273–454, Hadiths 1–191 + *Khatamun Nabiyyin* & *Ahmad wa Muhammad ﷺ* essays: Fitrah through Prophetic Messengership, Love & Adab, Tawassul, Khatm-e-Nubuwwat, Signs in the Tawrat, Prophetic Sight/Knowledge/Trials, and Blessed Names) complete and published; continuing `کتاب التوحید` (p. 455 onwards: *Islam mein Rasul ka Tasawwur*)
   - WIP (branch `wip/tarjumanus-sunnah-v1-p455`, not yet published — `meta.json` `printed_pages` still ends at p. 454):
     - `src/0447`–`0469` (pp. 455–477): Vision OCR done and independently verified (OCR fixes applied)
     - `bn/0447`–`0451` (pp. 455–459): translated, Reviewer A clean, Reviewer B fixes applied
     - `bn/0452`–`0456` (pp. 460–464): translated, **not yet reviewed** (needs Reviewer A + B)
     - Next: translate `0457`–`0469`; OCR from `scans/0479.png` (p. 478) onwards; then extend `meta.json` `printed_pages`/headings (`import_pdf.py --refresh-toc`) and merge

## Queued

1. **আশরাফুত তাফাসির (اشرف التفاسیر)** — হাকিমুল উম্মত মাওলানা আশরাফ আলী থানভি ﵀ (2 volumes, Urdu scanned PDFs)
   - Source: https://archive.org/details/AshrafUtTafaseerOfShaykhAshrafAliThanvir.a
   - Files on Archive.org:
     - Vol 1: `Ashraf ut Tafaseer - 1 Of Shaykh Ashraf Ali Thanvi (r.a).pdf` (29.7 MB)
     - Vol 2: `Ashraf ut Tafaseer - 2 Of Shaykh Ashraf Ali Thanvi (r.a).pdf` (32.1 MB)
   - Suggested IDs: `ashrafut-tafaseer-v1`, `ashrafut-tafaseer-v2`
   - Style: `islamic`
   - Notes: Check for any existing Unicode/digital Urdu edition first before Vision OCR.
