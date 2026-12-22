#!/usr/bin/env python3
"""Quota-aware multi-agent Rex orchestrator for pathagar translations.

Usage:
    python3 scripts/orchestrate.py doctor
    python3 scripts/orchestrate.py init
    python3 scripts/orchestrate.py status
    python3 scripts/orchestrate.py mark-verified tarjumanus-sunnah-v1 457-469
    python3 scripts/orchestrate.py mark-state tarjumanus-sunnah-v1 452-456 BN_DRAFT
    python3 scripts/orchestrate.py precheck tarjumanus-sunnah-v1 452-456
    python3 scripts/orchestrate.py plan --book tarjumanus-sunnah-v1
    python3 scripts/orchestrate.py mode STEADY_STATE
    python3 scripts/orchestrate.py run --book tarjumanus-sunnah-v1 --rex --max-jobs 6
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.pipeline.policy import DEFAULT_TZ, PolicyManager, now_utc, parse_iso
from scripts.pipeline.precheck import check_batch
from scripts.pipeline.prompts import render_prompt, scan_paths_for_job
from scripts.pipeline.runners import ActiveProcess, RexWorkspace, check_cli_health, launch_job
from scripts.pipeline.state import PAGE_STATES, StateStore, format_ranges, parse_page_range

PIPELINE_DIR = REPO_ROOT / ".pipeline"


def cmd_doctor(_args: argparse.Namespace) -> int:
    health = check_cli_health()
    print("=== CLI & Environment Health ===")
    any_missing = False
    for name in ("claude", "codex", "agy", "rex"):
        h = health[name]
        badge = "OK  " if h.ok else "FAIL"
        print(f"  [{badge}] {name:<7} {h.detail}")
        if not h.ok:
            any_missing = True
            if h.fix_hint:
                print(f"           fix: {h.fix_hint}")

    print("\n=== Repo Validation (`make check` dry probe) ===")
    proc = subprocess.run(["make", "check"], cwd=str(REPO_ROOT), capture_output=True, text=True)
    if proc.returncode == 0:
        print("  [OK  ] make check passed")
    else:
        print("  [FAIL] make check failed:")
        for line in (proc.stdout + "\n" + proc.stderr).strip().splitlines()[-10:]:
            print(f"         {line}")
        return 1

    return 0 if not any_missing else 2


def cmd_init(_args: argparse.Namespace) -> int:
    pm = PolicyManager(PIPELINE_DIR)
    created_policy = pm.ensure_initialized()
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    summary = store.sync_all()

    print(f"Policy: {pm.policy_path} ({'created' if created_policy else 'existing'})")
    print(f"State:  {store.state_path} (synced {len(summary)} books)")
    print(f"Active mode: {pm.active_mode()}")
    print("\nNote (conservative seeding): pages with src/ but no bn/ default to OCR_DRAFT.")
    print("Promote verified ranges explicitly, e.g.:")
    print("  python3 scripts/orchestrate.py mark-verified tarjumanus-sunnah-v1 457-469")
    print("  python3 scripts/orchestrate.py mark-state tarjumanus-sunnah-v1 452-456 BN_DRAFT")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    if args.book:
        counts = store.sync_book(args.book)
        store.save()
        print(f"Synced {args.book}: {counts}")
    else:
        summary = store.sync_all()
        print(f"Synced {len(summary)} books into {store.state_path}")
    return 0


def cmd_mode(args: argparse.Namespace) -> int:
    pm = PolicyManager(PIPELINE_DIR)
    pm.ensure_initialized()
    if not args.name:
        print(f"Configured mode: {pm.policy.get('mode')}")
        print(f"Effective mode:  {pm.active_mode()}")
        if pm.policy.get("mode_expires_at"):
            print(f"Auto-switch to:  {pm.policy.get('auto_switch_to')} at {pm.policy.get('mode_expires_at')}")
        return 0
    pm.set_mode(args.name, expires_at=args.expires_at)
    print(f"Mode updated to {args.name}" + (f" (expires {args.expires_at})" if args.expires_at else ""))
    return 0


def cmd_cooldown(args: argparse.Namespace) -> int:
    pm = PolicyManager(PIPELINE_DIR)
    pm.ensure_initialized()
    if args.clear:
        pm.clear_cooldown(args.provider)
        print(f"Cleared cooldown for {args.provider}")
    else:
        until = pm.trip_cooldown(args.provider, minutes=args.minutes)
        print(f"Put {args.provider} in cooldown until {until}")
    return 0


def cmd_mark_verified(args: argparse.Namespace) -> int:
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    pages = parse_page_range(args.pages)
    count = store.set_pages_state(args.book, pages, "SRC_VERIFIED")
    print(f"Marked {count} pages of {args.book} ({format_ranges(pages)}) as SRC_VERIFIED")
    return 0


def cmd_mark_state(args: argparse.Namespace) -> int:
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    pages = parse_page_range(args.pages)
    state = args.state.upper()
    if state not in PAGE_STATES:
        print(f"Error: state must be one of {', '.join(PAGE_STATES)}", file=sys.stderr)
        return 1
    count = store.set_pages_state(args.book, pages, state, reset_reviews=(state == "BN_DRAFT"))
    print(f"Marked {count} pages of {args.book} ({format_ranges(pages)}) as {state}")
    return 0


def cmd_precheck(args: argparse.Namespace) -> int:
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    if args.pages:
        pages = parse_page_range(args.pages)
    else:
        pages = store.pages_in_state(args.book, "BN_DRAFT") + store.pages_in_state(args.book, "PRECHECK_FAILED")
        pages = sorted(set(pages))
    if not pages:
        print(f"No BN_DRAFT / PRECHECK_FAILED pages found for {args.book} (pass an explicit range like 452-456).")
        return 0
    res = check_batch(REPO_ROOT, args.book, pages)
    print(f"Pre-check {args.book} ({format_ranges(pages)}): {'PASS' if res.passed else 'FAIL'}")
    print(res.format_summary())
    return 0 if res.passed else 1


def cmd_status(args: argparse.Namespace) -> int:
    pm = PolicyManager(PIPELINE_DIR)
    pm.ensure_initialized()
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    if not store.state_path.exists():
        store.sync_all()

    now = now_utc()
    eff_mode = pm.active_mode(now)
    mode_desc = pm.policy["modes"][eff_mode].get("description", "")
    print(f"=== Mode: {eff_mode} ===")
    print(f"  {mode_desc}")
    exp = parse_iso(pm.policy.get("mode_expires_at"))
    if exp and pm.policy.get("mode") == eff_mode:
        rem = exp - now
        hrs = max(0.0, rem.total_seconds() / 3600)
        print(f"  Auto-switch -> {pm.policy.get('auto_switch_to')} at {exp.astimezone(DEFAULT_TZ).strftime('%Y-%m-%d %H:%M %Z')} ({hrs:.1f}h remaining)")

    print("\n=== Providers (5h / 7d rolling caps) ===")
    health = check_cli_health()
    for p in ("claude", "agy", "codex"):
        u = pm.provider_usage(p, now)
        cli_ok = health[p].ok
        status_str = "READY" if (u.available and cli_ok) else (f"CLI BROKEN" if not cli_ok else u.reason.upper())
        print(f"  {p:<7} 5h={u.jobs_5h:>2}/{u.max_5h:<3}  7d={u.jobs_7d:>3}/{u.max_7d:<3}  [{status_str}]")

    print("\n=== Books ===")
    header = f"  {'Book':<25} {'PUB':>4} {'REV':>4} {'BN_D':>4} {'FAIL':>4} {'SRC_V':>5} {'OCR_D':>5} {'SCAN':>4}"
    print(header)
    print("  " + "-" * (len(header) - 2))
    book_ids = [args.book] if args.book else sorted(store.data.get("books", {}).keys())
    for b in book_ids:
        c = store.book_counts(b)
        print(
            f"  {b:<25} {c['PUBLISHED']:>4} {c['REVIEWED']:>4} {c['BN_DRAFT']:>4} "
            f"{c['PRECHECK_FAILED']:>4} {c['SRC_VERIFIED']:>5} {c['OCR_DRAFT']:>5} {c['SCAN_PENDING']:>4}"
        )
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    pm = PolicyManager(PIPELINE_DIR)
    pm.ensure_initialized()
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    if not store.state_path.exists():
        store.sync_all()

    health = check_cli_health()
    unavailable = {k for k, v in health.items() if not v.ok}
    books = [args.book] if args.book else None
    jobs = store.next_jobs(
        book_ids=books,
        batching=pm.policy.get("batching"),
        include_ocr=not args.no_ocr,
    )

    print(f"=== Planned Next Jobs (mode={pm.active_mode()}) ===")
    if not jobs:
        print("  No ready jobs.")
        return 0
    for j in jobs[: args.limit]:
        prov, reason = pm.select_provider(
            j.stage,
            unavailable_clis=unavailable,
            prefer_not=j.translator_provider if j.stage == "review_b" else None,
        )
        model = pm.model_for(prov, j.stage) if prov else "—"
        route = f"{prov} ({model})" if prov else f"BLOCKED ({reason})"
        chars_note = f" ~{j.char_count}c" if j.char_count else ""
        print(f"  {j.stage:<11} {j.book_id:<24} pp.{j.page_range_str} ({len(j.pages)}p{chars_note}) -> {route}")
    return 0


def _collect_review_report(store: StateStore, book_id: str, pages: list[int], key: str) -> Path | None:
    pages_map = store.data.get("books", {}).get(book_id, {}).get("pages", {})
    for n in pages:
        rp = pages_map.get(f"{n:04d}", {}).get(f"{key}_report")
        if rp and Path(rp).exists():
            return Path(rp)
    return None


def cmd_run(args: argparse.Namespace) -> int:
    pm = PolicyManager(PIPELINE_DIR)
    pm.ensure_initialized()
    store = StateStore(REPO_ROOT, PIPELINE_DIR)
    if not store.state_path.exists():
        store.sync_all()

    health = check_cli_health()
    unavailable = {k for k, v in health.items() if not v.ok}
    if unavailable:
        print(f"Warning: unavailable CLIs will be skipped: {', '.join(sorted(unavailable))}")

    rex_ws = RexWorkspace(REPO_ROOT) if args.rex else None
    if args.rex and (not rex_ws or not rex_ws.available):
        print("Warning: Rex not reachable; falling back to headless subprocess execution.")

    books = [args.book] if args.book else None
    active: list[ActiveProcess] = []
    dispatched_total = 0
    completed_total = 0
    seq = 0

    print(
        f"Starting orchestrator (mode={pm.active_mode()}, max_jobs={args.max_jobs}, "
        f"rex={'on' if (rex_ws and rex_ws.available) else 'off'}, dry_run={args.dry_run})"
    )

    try:
        while True:
            # 1. Reap completed jobs
            still_running: list[ActiveProcess] = []
            for ap in active:
                rc = ap.poll_exit_code()
                if rc is None:
                    still_running.append(ap)
                    continue

                completed_total += 1
                if rex_ws:
                    rex_ws.release_pane(ap.rex_block_id)
                rate_limited = ap.is_rate_limited()
                pm.record_job(
                    provider=ap.provider,
                    stage=ap.stage,
                    book_id=ap.book_id,
                    pages=ap.pages,
                    exit_code=rc,
                    rate_limited=rate_limited,
                )
                elapsed = int(time.time() - ap.started_at)
                print(
                    f"[DONE] {ap.job_id} ({ap.provider}/{ap.stage}) exit={rc} "
                    f"rate_limited={rate_limited} ({elapsed}s)"
                )

                if rate_limited:
                    print(f"  -> Circuit breaker tripped for {ap.provider}; batch state kept clean for retry.")
                    continue
                if rc != 0:
                    print(f"  -> Non-zero exit; inspect {ap.log_file}. Batch state left unchanged.")
                    continue

                # Advance state machine on clean completion
                if ap.stage == "ocr":
                    store.sync_book(ap.book_id)
                    store.set_pages_state(ap.book_id, ap.pages, "OCR_DRAFT")
                elif ap.stage == "ocr_verify":
                    store.set_pages_state(ap.book_id, ap.pages, "SRC_VERIFIED")
                elif ap.stage == "translate":
                    pre = check_batch(REPO_ROOT, ap.book_id, ap.pages)
                    if pre.passed:
                        store.set_pages_state(
                            ap.book_id,
                            ap.pages,
                            "BN_DRAFT",
                            reset_reviews=True,
                            translator=ap.provider,
                        )
                        print(f"  -> Deterministic pre-check PASSED; queued for Reviewer A & B.")
                    else:
                        store.set_pages_state(ap.book_id, ap.pages, "PRECHECK_FAILED")
                        print(f"  -> Deterministic pre-check FAILED (saved reviewer tokens):\n{pre.format_summary()}")
                elif ap.stage == "review_a":
                    store.mark_review_done(
                        ap.book_id, ap.pages, "rev_a", str(ap.report_file or ap.log_file)
                    )
                elif ap.stage == "review_b":
                    store.mark_review_done(
                        ap.book_id, ap.pages, "rev_b", str(ap.report_file or ap.log_file)
                    )
                elif ap.stage == "fix_commit":
                    mc = subprocess.run(["make", "check"], cwd=str(REPO_ROOT), capture_output=True, text=True)
                    if mc.returncode == 0:
                        store.set_pages_state(ap.book_id, ap.pages, "PUBLISHED")
                        print(f"  -> make check PASSED; {ap.book_id} {format_ranges(ap.pages)} PUBLISHED.")
                    else:
                        print(f"  -> make check FAILED after fix_commit; keeping pages in REVIEWED.")

            active = still_running

            # 2. Schedule new ready jobs within concurrency & budget limits
            if dispatched_total < args.max_jobs:
                running_counts: dict[str, int] = {}
                active_writers: set[str] = set()
                active_write_pages: set[tuple[str, int]] = set()
                active_stage_pages: set[tuple[str, str, int]] = set()
                for ap in active:
                    running_counts[ap.provider] = running_counts.get(ap.provider, 0) + 1
                    if ap.stage in ("translate", "fix_commit"):
                        active_writers.add(ap.book_id)
                    if ap.stage not in ("review_a", "review_b"):
                        for p in ap.pages:
                            active_write_pages.add((ap.book_id, p))
                    for p in ap.pages:
                        active_stage_pages.add((ap.stage, ap.book_id, p))

                candidates = store.next_jobs(
                    book_ids=books,
                    batching=pm.policy.get("batching"),
                    active_writer_books=active_writers,
                    active_page_keys=active_write_pages,
                    include_ocr=not args.no_ocr,
                )

                for job in candidates:
                    if dispatched_total >= args.max_jobs:
                        break
                    is_reader = job.stage in ("review_a", "review_b")
                    if job.stage in ("translate", "fix_commit") and job.book_id in active_writers:
                        continue
                    # Never duplicate the same (stage, book, page), and never overlap with a writer on the same page.
                    if any((job.stage, job.book_id, p) in active_stage_pages for p in job.pages):
                        continue
                    if any((job.book_id, p) in active_write_pages for p in job.pages):
                        continue
                    if not is_reader and any(
                        (st, job.book_id, p) in active_stage_pages
                        for st in ("review_a", "review_b")
                        for p in job.pages
                    ):
                        continue

                    # Run deterministic precheck before spending Reviewer A/B tokens on externally created BN_DRAFT
                    precheck_notes = ""
                    if job.stage in ("review_a", "review_b"):
                        pre = check_batch(REPO_ROOT, job.book_id, job.pages)
                        if not pre.passed:
                            store.set_pages_state(job.book_id, job.pages, "PRECHECK_FAILED")
                            print(
                                f"[PRECHECK FAIL] {job.book_id} {job.page_range_str} -> moved to PRECHECK_FAILED:\n"
                                f"{pre.format_summary()}"
                            )
                            continue
                        if pre.warnings:
                            precheck_notes = pre.format_summary()
                    elif job.stage == "translate":
                        # If retrying after PRECHECK_FAILED, include exact errors in prompt
                        failed_set = set(store.pages_in_state(job.book_id, "PRECHECK_FAILED"))
                        if any(p in failed_set for p in job.pages):
                            pre = check_batch(REPO_ROOT, job.book_id, job.pages)
                            precheck_notes = pre.format_summary()

                    prov, reason = pm.select_provider(
                        job.stage,
                        running_counts=running_counts,
                        unavailable_clis=unavailable,
                        prefer_not=job.translator_provider if job.stage == "review_b" else None,
                    )
                    if not prov:
                        continue

                    model = pm.model_for(prov, job.stage)
                    seq += 1
                    job_id = f"{int(time.time())}_{seq:02d}_{job.stage}_{job.batch_key}"

                    rev_a_rep = (
                        _collect_review_report(store, job.book_id, job.pages, "rev_a")
                        if job.stage == "fix_commit"
                        else None
                    )
                    rev_b_rep = (
                        _collect_review_report(store, job.book_id, job.pages, "rev_b")
                        if job.stage == "fix_commit"
                        else None
                    )
                    prompt = render_prompt(
                        REPO_ROOT,
                        job,
                        precheck_notes=precheck_notes,
                        rev_a_report=rev_a_rep,
                        rev_b_report=rev_b_rep,
                        auto_commit=not args.no_commit,
                        auto_push=args.auto_push,
                    )
                    images = (
                        scan_paths_for_job(REPO_ROOT, job)
                        if job.stage in ("ocr", "ocr_verify")
                        else None
                    )

                    if args.dry_run:
                        print(
                            f"[DRY-RUN] {job_id} -> {prov} ({model}) "
                            f"[pages={job.page_range_str}, images={len(images or [])}]"
                        )
                        dispatched_total += 1
                        running_counts[prov] = running_counts.get(prov, 0) + 1
                        if job.stage in ("translate", "fix_commit"):
                            active_writers.add(job.book_id)
                        if not is_reader:
                            for p in job.pages:
                                active_write_pages.add((job.book_id, p))
                        for p in job.pages:
                            active_stage_pages.add((job.stage, job.book_id, p))
                        continue

                    ap = launch_job(
                        job_id=job_id,
                        provider=prov,
                        stage=job.stage,
                        model=model,
                        book_id=job.book_id,
                        pages=job.pages,
                        repo_root=REPO_ROOT,
                        pipeline_dir=PIPELINE_DIR,
                        prompt_text=prompt,
                        image_files=images,
                        rex_workspace=rex_ws,
                    )
                    active.append(ap)
                    dispatched_total += 1
                    running_counts[prov] = running_counts.get(prov, 0) + 1
                    if job.stage in ("translate", "fix_commit"):
                        active_writers.add(job.book_id)
                    if not is_reader:
                        for p in job.pages:
                            active_write_pages.add((job.book_id, p))
                    for p in job.pages:
                        active_stage_pages.add((job.stage, job.book_id, p))
                    pane_info = f" rex={ap.rex_block_id}" if ap.rex_block_id else " headless"
                    print(f"[LAUNCH] {job_id} -> {prov} ({model}){pane_info}")

            if args.dry_run:
                break

            if not active:
                if dispatched_total >= args.max_jobs:
                    print(f"Reached --max-jobs={args.max_jobs}. Completed {completed_total} jobs.")
                    break
                print(f"No dispatchable jobs remain (or all eligible providers are capped/in cooldown). Completed {completed_total}.")
                break

            time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        print("\nInterrupted by user. State on disk is clean; in-flight workers continue in their panes.")
        return 130

    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Quota-aware multi-agent Rex orchestrator for pathagar")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check claude, codex, agy, rex, and `make check`").set_defaults(func=cmd_doctor)
    sub.add_parser("init", help="Initialize .pipeline/policy.json and sync book state").set_defaults(func=cmd_init)

    p_sync = sub.add_parser("sync", help="Re-sync disk files into .pipeline/state.json")
    p_sync.add_argument("--book", help="Sync only a single book ID")
    p_sync.set_defaults(func=cmd_sync)

    p_status = sub.add_parser("status", help="Show active mode, provider 5h/weekly usage, and book queues")
    p_status.add_argument("--book", help="Filter to a single book ID")
    p_status.set_defaults(func=cmd_status)

    p_mode = sub.add_parser("mode", help="Inspect or switch quota routing mode")
    p_mode.add_argument("name", nargs="?", choices=["CLAUDE_SURPLUS", "STEADY_STATE", "WEEKEND_BURN"])
    p_mode.add_argument("--expires-at", help="Optional ISO-8601 expiry timestamp (e.g. 2026-12-24T10:00:00+06:00)")
    p_mode.set_defaults(func=cmd_mode)

    p_cd = sub.add_parser("cooldown", help="Manually set or clear a provider cooldown")
    p_cd.add_argument("provider", choices=["claude", "agy", "codex"])
    p_cd.add_argument("--minutes", type=int, default=60, help="Cooldown duration in minutes")
    p_cd.add_argument("--clear", action="store_true", help="Clear existing cooldown")
    p_cd.set_defaults(func=cmd_cooldown)

    p_mv = sub.add_parser("mark-verified", help="Mark OCR_DRAFT pages as SRC_VERIFIED")
    p_mv.add_argument("book", help="Book ID (e.g. tarjumanus-sunnah-v1)")
    p_mv.add_argument("pages", help="Page range (e.g. 457-469 or 1,2,5-10)")
    p_mv.set_defaults(func=cmd_mark_verified)

    p_ms = sub.add_parser("mark-state", help="Explicitly set page range state")
    p_ms.add_argument("book", help="Book ID")
    p_ms.add_argument("pages", help="Page range (e.g. 452-456)")
    p_ms.add_argument("state", help=f"One of: {', '.join(PAGE_STATES)}")
    p_ms.set_defaults(func=cmd_mark_state)

    p_pre = sub.add_parser("precheck", help="Run zero-LLM deterministic pre-check on bn/ files")
    p_pre.add_argument("book", help="Book ID")
    p_pre.add_argument("pages", nargs="?", help="Optional page range (defaults to BN_DRAFT/PRECHECK_FAILED)")
    p_pre.set_defaults(func=cmd_precheck)

    p_plan = sub.add_parser("plan", help="Show next scheduled batches and provider routing without running")
    p_plan.add_argument("--book", help="Filter to a single book ID")
    p_plan.add_argument("--no-ocr", action="store_true", help="Exclude OCR & OCR_VERIFY stages")
    p_plan.add_argument("--limit", type=int, default=15, help="Max jobs to print")
    p_plan.set_defaults(func=cmd_plan)

    p_run = sub.add_parser("run", help="Run the multi-agent orchestrator loop")
    p_run.add_argument("--book", help="Filter to a single book ID")
    p_run.add_argument("--max-jobs", type=int, default=6, help="Maximum jobs to dispatch in this run")
    p_run.add_argument("--rex", action="store_true", help="Dispatch workers into live Rex panes")
    p_run.add_argument("--no-ocr", action="store_true", help="Skip OCR & OCR_VERIFY stages")
    p_run.add_argument("--no-commit", action="store_true", help="Do not git commit in fix_commit stage")
    p_run.add_argument("--auto-push", action="store_true", help="Allow fix_commit stage to run `git push`")
    p_run.add_argument("--dry-run", action="store_true", help="Print dispatches without launching CLIs")
    p_run.add_argument("--poll-seconds", type=float, default=3.0, help="Polling interval in seconds")
    p_run.set_defaults(func=cmd_run)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
