# Multi-Repo Quota-Aware Rex Orchestrator (`docs/PIPELINE.md`)

`scripts/orchestrate.py` is a **general-purpose, quota-aware, Rex-native multi-agent orchestrator** that coordinates **Claude Code**, **AGY (Ultra)**, and **Codex (`gpt-6.3-astra`)** across multiple repositories while respecting **one shared 5-hour & weekly rate-limit pool**.

---

## 1. Architecture: Shared Global Quota + Zero Repo Pollution

All shared quota tracking and per-project runtime state live outside target repositories under `~/.rex-orchestrator/` (overridable via `$REX_ORCH_HOME` or `--global-dir`):

```text
~/.rex-orchestrator/
├── policy.json          # Shared modes, provider caps, models, and circuit-breaker cooldowns
├── usage.json           # Shared rolling 5-hour & 7-day usage ledger across ALL repos
├── workspaces.json      # Registered repos (e.g., pathagar, deen, engineering repos)
└── projects/<slug>/     # Isolated per-repo state (zero untracked files in target repos!)
    ├── profile.json     # Auto-detected or customized ProjectProfile
    ├── state.json       # Page state machine (for page-based repos)
    ├── tasks.json       # General task queue (for engineering/docs/research repos)
    ├── prompts/
    ├── reviews/
    ├── logs/
    └── runs/
```

---

## 2. Auto-Detecting Project Profiles

Point `init` at any directory—the orchestrator auto-detects its workflow and adapts paths, OCR policy, prompts, Claude `--allowedTools`, and validation commands automatically:

| Preset | Auto-Detected From | Source → Target | OCR Verification | Validation Command |
| :--- | :--- | :--- | :--- | :--- |
| **`pathagar`** | `books/` + `scripts/build_site.py` / `meta.json` | `books/<id>/scans/` → `src/` → `bn/` | Conservative (`src/` without `bn/` starts as `OCR_DRAFT`) | `make check` |
| **`deen`** | `content/<id>/ar/` + `meta.json` | `content/<id>/ar/` (read-only) → `bn/` | Auto-verified (`ar/` from Turath starts as `SRC_VERIFIED`, zero OCR) | `npm test && npm run build` |
| **`task-queue`** | Any other repository | Arbitrary tasks (`PENDING → DRAFT → REVIEWED → DONE`) | N/A (`execute → review_a + review_b → fix_commit`) | Auto-detected (`make check` / `npm test` / `pytest` / `cargo test` / `go test`) |
| **Custom** | Optional `rex-orch.json` checked into repo (or edit `profile.json`) | Any `content_root` / `src_dir` / `target_dir` or task queue | Configurable | Configurable |

---

## 3. Global Quota Routing Modes

| Mode | When to Use | OCR / Verify | Translate / Execute | Reviewer A | Reviewer B (Cross-Family) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`CLAUDE_SURPLUS`** | Expiring Claude surplus (auto-switches to `STEADY_STATE` at `mode_expires_at`) | Claude → Codex | Claude (`opus` / `sonnet`) | Claude (`sonnet`) | **Codex (`gpt-6.3-astra`)** → Claude |
| **`STEADY_STATE`** | Normal weeks — protects Claude for engineering (`0` auto jobs) | AGY (`gemini-4-hydrogen-medium`) | AGY (`gemini-4-neon-high`) | AGY (`gemini-4-hydrogen-medium`) | **Codex (`gpt-6.3-astra`)** → AGY Neon |
| **`WEEKEND_BURN`** | Last 24–36h before Claude reset with >30% Claude quota left | AGY | Claude → AGY | AGY → Claude | **Codex (`gpt-6.3-astra`)** → AGY Neon |
| **`ENGINEERING`** | Dedicated software engineering / task-queue work | AGY | Claude → AGY | AGY → Claude | **Codex (`gpt-6.3-astra`)** → AGY Neon |

---

## 4. Quick Start (Multi-Repo: `pathagar` + `../deen` + Any Repo)

Optional shell alias for running from anywhere:
```bash
alias rex-orch='python3 /Users/m4pro/muhannad/pathagar/scripts/orchestrate.py'
```

### Register & Inspect Repositories
```bash
# 1. Check CLIs (claude, codex, agy, rex) and validation commands
python3 scripts/orchestrate.py doctor --repo .
python3 scripts/orchestrate.py doctor --repo ../deen

# 2. Register both repos into the shared global quota pool
python3 scripts/orchestrate.py init --repo .
python3 scripts/orchestrate.py init --repo ../deen

# 3. Mark pathagar's confirmed verified OCR & WIP ranges (deen's Turath ar/ is auto-verified!)
python3 scripts/orchestrate.py mark-verified --repo . tarjumanus-sunnah-v1 457-469
python3 scripts/orchestrate.py mark-state --repo . tarjumanus-sunnah-v1 452-456 BN_DRAFT

# 4. Unified view across ALL repos & shared 5h/weekly quota
python3 scripts/orchestrate.py status --all
python3 scripts/orchestrate.py plan --all
```

### Run Workers Live Inside Rex
```bash
# Run on a specific book in ../deen (opens Agents:deen tab in Rex)
python3 scripts/orchestrate.py run --repo ../deen --book 12992 --rex --max-jobs 6

# Run on pathagar (opens Agents:pathagar tab in Rex)
python3 scripts/orchestrate.py run --repo . --book tarjumanus-sunnah-v1 --rex --max-jobs 6

# Or run across ALL registered workspaces sharing one global rate-limit budget
python3 scripts/orchestrate.py run --all --rex --max-jobs 8
```

### Use on Any Non-Translation Repo (Engineering / Docs / Research)
```bash
python3 scripts/orchestrate.py init --repo /path/to/any-project
python3 scripts/orchestrate.py add-task --repo /path/to/any-project \
  "Add dark mode toggle" \
  -i "Add accessible theme switcher in header with localStorage persistence and tests" \
  --files src/components/Header.astro
python3 scripts/orchestrate.py mode ENGINEERING
python3 scripts/orchestrate.py run --repo /path/to/any-project --rex --max-jobs 4
```

### Switch Modes / Manage Cooldowns
```bash
python3 scripts/orchestrate.py mode STEADY_STATE
python3 scripts/orchestrate.py mode WEEKEND_BURN --expires-at 2026-12-31T10:00:00+06:00
python3 scripts/orchestrate.py cooldown codex --clear
```
