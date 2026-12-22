# Multi-Agent Translation Pipeline (`docs/PIPELINE.md`)

`scripts/orchestrate.py` runs a **quota-aware, disk-backed, Rex-native multi-agent pipeline** across **Claude Code**, **AGY (Ultra)**, and **Codex (`gpt-6.3-astra`)** while strictly enforcing [AGENTS.md](../AGENTS.md) and [docs/TRANSLATING.md](TRANSLATING.md).

All runtime state lives under `.pipeline/` (gitignored):
- `.pipeline/policy.json` — active routing mode, per-provider 5-hour/weekly caps, models, and cooldowns
- `.pipeline/state.json` — per-page state machine (`SCAN_PENDING → OCR_DRAFT → SRC_VERIFIED → BN_DRAFT → REVIEWED → PUBLISHED`)
- `.pipeline/usage.json` — rolling 5-hour and 7-day job log
- `.pipeline/reviews/`, `.pipeline/prompts/`, `.pipeline/logs/`, `.pipeline/runs/`

---

## 1. Routing Modes

| Mode | When to Use | OCR & Verify | Translate & Fix | Reviewer A | Reviewer B (Cross-Family) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`CLAUDE_SURPLUS`** | When Claude has expiring weekly surplus (auto-switches to `STEADY_STATE` at `mode_expires_at`) | Claude → Codex | Claude (Opus / Sonnet) | Claude (Sonnet) | **Codex (`gpt-6.3-astra`)** → Claude |
| **`STEADY_STATE`** | Normal weeks (protects Claude for engineering: `0` auto jobs) | AGY (`gemini-4-hydrogen-medium`) | AGY (`gemini-4-neon-high`) | AGY (`gemini-4-hydrogen-medium`) | **Codex (`gpt-6.3-astra`)** → AGY Neon |
| **`WEEKEND_BURN`** | Last 24–36h before Claude reset when >30% Claude quota remains | AGY | Claude → AGY | AGY → Claude | **Codex (`gpt-6.3-astra`)** → AGY Neon |

Switch modes anytime:
```bash
python3 scripts/orchestrate.py mode STEADY_STATE
python3 scripts/orchestrate.py mode WEEKEND_BURN --expires-at 2026-12-31T10:00:00+06:00
```

---

## 2. Quick Start

```bash
# 1. Verify CLIs (claude, codex, agy, rex) and `make check`
python3 scripts/orchestrate.py doctor

# 2. Initialize .pipeline/policy.json and conservatively scan books/
#    (Any src/ without bn/ defaults to OCR_DRAFT — never assumes verified!)
python3 scripts/orchestrate.py init

# 3. Explicitly promote confirmed verified OCR ranges & mark WIP drafts
python3 scripts/orchestrate.py mark-verified tarjumanus-sunnah-v1 457-469
python3 scripts/orchestrate.py mark-state tarjumanus-sunnah-v1 452-456 BN_DRAFT

# 4. Inspect quota caps, book states, and next planned batches
python3 scripts/orchestrate.py status
python3 scripts/orchestrate.py plan

# 5. Dry-run dispatch to inspect exact provider/model routing
python3 scripts/orchestrate.py run --dry-run --max-jobs 6

# 6. Run live inside Rex (spawns reusable labeled panes in a "Pathagar-Agents" tab)
python3 scripts/orchestrate.py run --rex --max-jobs 6
```

---

## 3. Built-in Guardrails

- **Conservative OCR seeding:** `src/NNNN.txt` without `bn/NNNN.md` starts in `OCR_DRAFT` and cannot be translated until verified by Stage 2 (`ocr_verify`) or `mark-verified`.
- **Zero-LLM deterministic pre-check:** Before spending Reviewer A/B tokens, `scripts/pipeline/precheck.py` checks missing files, `## ` heading counts vs. `src/` & `meta.json`, disallowed Markdown (`#`, `###`, HTML, tables, bullets, links), Turath `⦗n⦘` artifacts, Islamic honorific glyphs vs. `(সা.)/(রা.)`, and suspicious length ratios.
- **Rolling 5-hour & weekly caps + circuit breaker:** Each provider has concurrency, 5h, and 7d caps in `.pipeline/policy.json`. Any `429` / `RESOURCE_EXHAUSTED` / rate-limit output puts only that provider into exponential cooldown (30m → 2h → 5h) and routes eligible stages to fallback providers without losing batch state.
- **Per-book continuity lock:** At most one writer (`translate` or `fix_commit`) touches a given book at a time, while `review_a` + `review_b` run in parallel (strictly read-only) and `ocr`/`ocr_verify` can run ahead on future scans.
- **Verified commits:** `fix_commit` runs `make check` locally before promoting pages to `PUBLISHED`. Pass `--auto-push` only when you want automated pushes.
