#!/usr/bin/env python3
"""General, quota-aware multi-agent Rex orchestrator across multiple repositories.

Shares a single global quota pool (`~/.rex-orchestrator` or `$REX_ORCH_HOME`) across
all workspaces (`pathagar`, `../deen`, or any engineering/docs/translation repo), while
storing per-project state cleanly under `<global-dir>/projects/<slug>/` with zero
untracked clutter in target repos.

Examples:
    python3 scripts/orchestrate.py doctor
    python3 scripts/orchestrate.py init --repo .
    python3 scripts/orchestrate.py init --repo ../deen
    python3 scripts/orchestrate.py status --all
    python3 scripts/orchestrate.py plan --all
    python3 scripts/orchestrate.py run --repo ../deen --book 6848 --rex --max-jobs 6
    python3 scripts/orchestrate.py run --all --rex --max-jobs 8
    python3 scripts/orchestrate.py --repo /path/to/app add-task "Fix auth bug" -i "Audit & fix token refresh"
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

SCRIPT_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(SCRIPT_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(SCRIPT_REPO_ROOT))

from scripts.pipeline.policy import (
    DEFAULT_TZ,
    PolicyManager,
    WorkspaceRegistry,
    default_global_dir,
    now_utc,
    parse_iso,
)
from scripts.pipeline.precheck import check_batch
from scripts.pipeline.profile import ProjectProfile, detect_profile, load_or_detect_profile, project_slug
from scripts.pipeline.prompts import render_prompt, scan_paths_for_job
from scripts.pipeline.runners import ActiveProcess, RexWorkspace, check_cli_health, launch_job
from scripts.pipeline.state import (
    PAGE_STATES,
    TASK_STATES,
    BatchJob,
    StateStore,
    TaskStore,
    format_ranges,
    parse_page_range,
)


@dataclass
class ProjectContext:
    repo_root: Path
    state_dir: Path
    profile: ProjectProfile
    pages: StateStore
    tasks: TaskStore


def resolve_global_dir(args: argparse.Namespace) -> Path:
    if getattr(args, "global_dir", None):
        return Path(args.global_dir).expanduser().resolve()
    return default_global_dir()


def resolve_repo_root(args: argparse.Namespace) -> Path:
    if getattr(args, "repo", None):
        return Path(args.repo).expanduser().resolve()
    return Path.cwd().resolve()


def load_project(repo_root: Path, global_dir: Path, *, auto_sync: bool = False) -> ProjectContext:
    repo_root = repo_root.resolve()
    state_dir = global_dir / "projects" / project_slug(repo_root)
    profile, _ = load_or_detect_profile(repo_root, state_dir)
    pages = StateStore(repo_root, state_dir, profile)
    tasks = TaskStore(repo_root, state_dir, profile)
    if auto_sync and profile.kind == "pages" and not pages.state_path.exists():
        pages.sync_all()
    return ProjectContext(repo_root=repo_root, state_dir=state_dir, profile=profile, pages=pages, tasks=tasks)


def target_projects(args: argparse.Namespace, global_dir: Path, *, auto_sync: bool = False) -> list[ProjectContext]:
    if getattr(args, "all", False):
        reg = WorkspaceRegistry(global_dir)
        paths = list(reg.all().values())
        if not paths:
            paths = [resolve_repo_root(args)]
        return [load_project(p, global_dir, auto_sync=auto_sync) for p in paths if p.exists()]
    return [load_project(resolve_repo_root(args), global_dir, auto_sync=auto_sync)]


def _run_validate(repo_root: Path, validate_cmd: str) -> tuple[bool, str]:
    if not validate_cmd:
        return True, "(no validate_cmd configured)"
    proc = subprocess.run(validate_cmd, shell=True, cwd=str(repo_root), capture_output=True, text=True)
    out = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, out


def cmd_doctor(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    repo_root = resolve_repo_root(args)
    profile = detect_profile(repo_root)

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

    print(f"\n=== Project Check ({repo_root.name}, preset={profile.preset}, kind={profile.kind}) ===")
    print(f"  Global quota dir: {global_dir}")
    if profile.validate_cmd:
        ok, out = _run_validate(repo_root, profile.validate_cmd)
        if ok:
            print(f"  [OK  ] `{profile.validate_cmd}` passed")
        else:
            print(f"  [FAIL] `{profile.validate_cmd}` failed:")
            for line in out.splitlines()[-10:]:
                print(f"         {line}")
            return 1
    else:
        print("  [INFO] No validate_cmd detected for this repository.")

    return 0 if not any_missing else 2


def cmd_init(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    repo_root = resolve_repo_root(args)

    pm = PolicyManager(global_dir)
    created_policy = pm.ensure_initialized()

    reg = WorkspaceRegistry(global_dir)
    alias = reg.register(repo_root, alias=args.name)

    state_dir = global_dir / "projects" / project_slug(repo_root)
    profile, created_profile = load_or_detect_profile(repo_root, state_dir)

    print(f"Global policy: {pm.policy_path} ({'created' if created_policy else 'shared existing'})")
    print(f"Workspace:     {alias} -> {repo_root}")
    print(f"Profile:       preset={profile.preset} kind={profile.kind} ({'created' if created_profile else 'existing'})")
    print(f"Validate cmd:  {profile.validate_cmd or '(none)'}")

    if profile.kind == "pages":
        store = StateStore(repo_root, state_dir, profile)
        summary = store.sync_all()
        print(
            f"State:         {store.state_path} (synced {len(summary)} items; "
            f"auto_verify_src={profile.auto_verify_src})"
        )
        if not profile.auto_verify_src:
            print("\nConservative OCR mode: items with src/ but no target default to OCR_DRAFT.")
            print("Promote verified ranges explicitly with `mark-verified <book> <start>-<end>`.")
    else:
        tstore = TaskStore(repo_root, state_dir, profile)
        tstore.save()
        print(f"Tasks queue:   {tstore.path} ({len(tstore.data.get('tasks', {}))} tasks)")
        print("Add tasks with: orchestrate.py --repo <path> add-task \"Title\" -i \"Instructions\"")
    return 0


def cmd_workspaces(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    reg = WorkspaceRegistry(global_dir)

    if args.action == "list":
        ws = reg.all()
        if not ws:
            print(f"No workspaces registered in {reg.path}. Run `init --repo <path>`.")
            return 0
        print(f"=== Registered Workspaces ({global_dir}) ===")
        for name, path in ws.items():
            exists = path.exists()
            preset = detect_profile(path).preset if exists else "MISSING"
            print(f"  {name:<18} [{preset:<10}] {path}")
        return 0

    if args.action == "add":
        if not args.path:
            print("Error: pass a directory path to add.", file=sys.stderr)
            return 1
        p = Path(args.path).expanduser().resolve()
        if not p.is_dir():
            print(f"Error: {p} is not a directory.", file=sys.stderr)
            return 1
        alias = reg.register(p, alias=args.name)
        print(f"Registered workspace `{alias}` -> {p}")
        return 0

    if args.action == "remove":
        if not args.path:
            print("Error: pass workspace name to remove.", file=sys.stderr)
            return 1
        if reg.remove(args.path):
            print(f"Removed workspace `{args.path}`")
            return 0
        print(f"Workspace `{args.path}` not found.", file=sys.stderr)
        return 1

    return 1


def cmd_profile(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    repo_root = resolve_repo_root(args)
    state_dir = global_dir / "projects" / project_slug(repo_root)
    profile_path = state_dir / "profile.json"
    if args.redetect and profile_path.exists():
        profile_path.unlink()
    profile, _ = load_or_detect_profile(repo_root, state_dir)
    print(f"# Profile for {repo_root} ({profile_path})")
    print(json.dumps(profile.to_dict(), indent=2, ensure_ascii=False))
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    for ctx in target_projects(args, global_dir):
        if ctx.profile.kind != "pages":
            print(f"Skipping {ctx.profile.name} (kind={ctx.profile.kind})")
            continue
        if args.book:
            counts = ctx.pages.sync_book(args.book)
            ctx.pages.save()
            print(f"Synced {ctx.profile.name}/{args.book}: {counts}")
        else:
            summary = ctx.pages.sync_all()
            print(f"Synced {ctx.profile.name}: {len(summary)} items")
    return 0


def cmd_mode(args: argparse.Namespace) -> int:
    pm = PolicyManager(resolve_global_dir(args))
    pm.ensure_initialized()
    if not args.name:
        print(f"Configured mode: {pm.policy.get('mode')}")
        print(f"Effective mode:  {pm.active_mode()}")
        if pm.policy.get("mode_expires_at"):
            print(f"Auto-switch to:  {pm.policy.get('auto_switch_to')} at {pm.policy.get('mode_expires_at')}")
        return 0
    pm.set_mode(args.name, expires_at=args.expires_at)
    print(f"Global mode updated to {args.name}" + (f" (expires {args.expires_at})" if args.expires_at else ""))
    return 0


def cmd_cooldown(args: argparse.Namespace) -> int:
    pm = PolicyManager(resolve_global_dir(args))
    pm.ensure_initialized()
    if args.clear:
        pm.clear_cooldown(args.provider)
        print(f"Cleared global cooldown for {args.provider}")
    else:
        until = pm.trip_cooldown(args.provider, minutes=args.minutes)
        print(f"Put {args.provider} in global cooldown until {until}")
    return 0


def cmd_add_task(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    ctx = load_project(resolve_repo_root(args), global_dir)
    tid = ctx.tasks.add_task(args.title, args.instructions, files=args.files or [])
    print(f"Added task {tid} to {ctx.profile.name}: {args.title}")
    return 0


def cmd_mark_verified(args: argparse.Namespace) -> int:
    ctx = load_project(resolve_repo_root(args), resolve_global_dir(args), auto_sync=True)
    pages = parse_page_range(args.pages)
    count = ctx.pages.set_pages_state(args.book, pages, "SRC_VERIFIED")
    print(f"Marked {count} pages of {ctx.profile.name}/{args.book} ({format_ranges(pages)}) as SRC_VERIFIED")
    return 0


def cmd_mark_state(args: argparse.Namespace) -> int:
    ctx = load_project(resolve_repo_root(args), resolve_global_dir(args), auto_sync=True)
    state = args.state.upper()
    if args.task:
        if state not in TASK_STATES:
            print(f"Error: task state must be one of {', '.join(TASK_STATES)}", file=sys.stderr)
            return 1
        ctx.tasks.set_task_state(args.book, state, reset_reviews=(state == "DRAFT"))
        print(f"Marked task {ctx.profile.name}/{args.book} as {state}")
        return 0
    if state not in PAGE_STATES:
        print(f"Error: state must be one of {', '.join(PAGE_STATES)}", file=sys.stderr)
        return 1
    pages = parse_page_range(args.pages)
    count = ctx.pages.set_pages_state(args.book, pages, state, reset_reviews=(state == "BN_DRAFT"))
    print(f"Marked {count} pages of {ctx.profile.name}/{args.book} ({format_ranges(pages)}) as {state}")
    return 0


def cmd_precheck(args: argparse.Namespace) -> int:
    ctx = load_project(resolve_repo_root(args), resolve_global_dir(args), auto_sync=True)
    if args.pages:
        pages = parse_page_range(args.pages)
    else:
        pages = sorted(
            set(
                ctx.pages.pages_in_state(args.book, "BN_DRAFT")
                + ctx.pages.pages_in_state(args.book, "PRECHECK_FAILED")
            )
        )
    if not pages:
        print(f"No BN_DRAFT / PRECHECK_FAILED pages found for {ctx.profile.name}/{args.book}.")
        return 0
    res = check_batch(ctx.repo_root, args.book, pages, profile=ctx.profile)
    print(f"Pre-check {ctx.profile.name}/{args.book} ({format_ranges(pages)}): {'PASS' if res.passed else 'FAIL'}")
    print(res.format_summary())
    return 0 if res.passed else 1


def cmd_status(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    pm = PolicyManager(global_dir)
    pm.ensure_initialized()

    now = now_utc()
    eff_mode = pm.active_mode(now)
    mode_desc = pm.policy["modes"][eff_mode].get("description", "")
    print(f"=== Global Mode: {eff_mode} ({global_dir}) ===")
    print(f"  {mode_desc}")
    exp = parse_iso(pm.policy.get("mode_expires_at"))
    if exp and pm.policy.get("mode") == eff_mode:
        hrs = max(0.0, (exp - now).total_seconds() / 3600)
        print(
            f"  Auto-switch -> {pm.policy.get('auto_switch_to')} at "
            f"{exp.astimezone(DEFAULT_TZ).strftime('%Y-%m-%d %H:%M %Z')} ({hrs:.1f}h remaining)"
        )

    print("\n=== Shared Providers (5h / 7d rolling caps across ALL repos) ===")
    health = check_cli_health()
    for p in ("claude", "agy", "codex"):
        u = pm.provider_usage(p, now)
        cli_ok = health[p].ok
        status_str = "READY" if (u.available and cli_ok) else ("CLI BROKEN" if not cli_ok else u.reason.upper())
        print(f"  {p:<7} 5h={u.jobs_5h:>2}/{u.max_5h:<3}  7d={u.jobs_7d:>3}/{u.max_7d:<3}  [{status_str}]")

    for ctx in target_projects(args, global_dir, auto_sync=True):
        print(f"\n=== Project: {ctx.profile.name} [preset={ctx.profile.preset}, kind={ctx.profile.kind}] ===")
        if ctx.profile.kind == "pages":
            header = f"  {'Item':<25} {'PUB':>4} {'REV':>4} {'BN_D':>4} {'FAIL':>4} {'SRC_V':>5} {'OCR_D':>5} {'SCAN':>4}"
            print(header)
            print("  " + "-" * (len(header) - 2))
            book_ids = [args.book] if args.book else sorted(ctx.pages.data.get("books", {}).keys())
            shown = 0
            for b in book_ids:
                c = ctx.pages.book_counts(b)
                # In large Turath repos like `deen` (100+ books), show active/unfinished books first unless --show-all
                if not args.book and not args.show_all and len(book_ids) > 20:
                    pending = c["REVIEWED"] + c["BN_DRAFT"] + c["PRECHECK_FAILED"] + c["SRC_VERIFIED"] + c["OCR_DRAFT"] + c["SCAN_PENDING"]
                    if pending == 0:
                        continue
                print(
                    f"  {b:<25} {c['PUBLISHED']:>4} {c['REVIEWED']:>4} {c['BN_DRAFT']:>4} "
                    f"{c['PRECHECK_FAILED']:>4} {c['SRC_VERIFIED']:>5} {c['OCR_DRAFT']:>5} {c['SCAN_PENDING']:>4}"
                )
                shown += 1
                if not args.show_all and shown >= 20 and len(book_ids) > 20:
                    print(f"  ... ({len(book_ids) - shown} more items; pass --show-all or --book <id>)")
                    break

        t_counts = ctx.tasks.counts()
        if sum(t_counts.values()) > 0 or ctx.profile.kind == "tasks":
            print(
                f"  Tasks: PENDING={t_counts['PENDING']} DRAFT={t_counts['DRAFT']} "
                f"REVIEWED={t_counts['REVIEWED']} DONE={t_counts['DONE']}"
            )
            for tid, rec in sorted(ctx.tasks.data.get("tasks", {}).items()):
                if rec["state"] != "DONE" or args.show_all:
                    print(f"    [{tid}] ({rec['state']}) {rec['title']}")
    return 0


def _collect_jobs(
    contexts: list[ProjectContext],
    *,
    book_filter: str | None,
    batching: dict,
    active_writers: set[tuple[str, str]],
    active_write_pages: set[tuple[str, str, int]],
    active_task_ids: set[tuple[str, str]],
    include_ocr: bool,
    tasks_only: bool = False,
) -> list[tuple[ProjectContext, BatchJob]]:
    collected: list[tuple[ProjectContext, BatchJob]] = []
    for ctx in contexts:
        pname = ctx.profile.name
        if not tasks_only and ctx.profile.kind == "pages":
            books = [book_filter] if book_filter else None
            w_books = {b for (p, b) in active_writers if p == pname}
            p_keys = {(b, pg) for (p, b, pg) in active_write_pages if p == pname}
            for job in ctx.pages.next_jobs(
                book_ids=books,
                batching=batching,
                active_writer_books=w_books,
                active_page_keys=p_keys,
                include_ocr=include_ocr,
            ):
                collected.append((ctx, job))
        t_active = {tid for (p, tid) in active_task_ids if p == pname}
        writer_busy = any(p == pname for (p, _) in active_writers)
        for job in ctx.tasks.next_jobs(active_task_ids=t_active, active_writer=writer_busy):
            if book_filter and job.book_id != book_filter:
                continue
            collected.append((ctx, job))

    order = {
        "fix_commit": 0,
        "review_a": 1,
        "review_b": 1,
        "execute": 2,
        "translate": 2,
        "ocr_verify": 3,
        "ocr": 4,
    }
    collected.sort(key=lambda pair: (order.get(pair[1].stage, 9), pair[0].profile.name, pair[1].book_id, pair[1].pages[0]))
    return collected


def cmd_plan(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    pm = PolicyManager(global_dir)
    pm.ensure_initialized()
    contexts = target_projects(args, global_dir, auto_sync=True)

    health = check_cli_health()
    unavailable = {k for k, v in health.items() if not v.ok}
    pairs = _collect_jobs(
        contexts,
        book_filter=args.book,
        batching=pm.policy.get("batching", {}),
        active_writers=set(),
        active_write_pages=set(),
        active_task_ids=set(),
        include_ocr=not args.no_ocr,
        tasks_only=args.tasks_only,
    )

    print(f"=== Planned Next Jobs (global mode={pm.active_mode()}) ===")
    if not pairs:
        print("  No ready jobs.")
        return 0
    for ctx, j in pairs[: args.limit]:
        prov, reason = pm.select_provider(
            j.stage,
            unavailable_clis=unavailable,
            prefer_not=j.translator_provider if j.stage == "review_b" else None,
        )
        model = pm.model_for(prov, j.stage) if prov else "—"
        route = f"{prov} ({model})" if prov else f"BLOCKED ({reason})"
        scope = f"{j.book_id} ({j.task_title})" if j.is_task else f"{j.book_id} pp.{j.page_range_str} ({len(j.pages)}p)"
        print(f"  {j.stage:<11} {ctx.profile.name:<12} {scope:<36} -> {route}")
    return 0


def _collect_review_report(ctx: ProjectContext, job: BatchJob, key: str) -> Path | None:
    if job.is_task:
        rp = ctx.tasks.data.get("tasks", {}).get(job.book_id, {}).get(f"{key}_report")
        return Path(rp) if rp and Path(rp).exists() else None
    pages_map = ctx.pages.data.get("books", {}).get(job.book_id, {}).get("pages", {})
    for n in job.pages:
        rp = pages_map.get(f"{n:04d}", {}).get(f"{key}_report")
        if rp and Path(rp).exists():
            return Path(rp)
    return None


def cmd_run(args: argparse.Namespace) -> int:
    global_dir = resolve_global_dir(args)
    pm = PolicyManager(global_dir)
    pm.ensure_initialized()
    contexts = target_projects(args, global_dir, auto_sync=True)
    ctx_by_name = {c.profile.name: c for c in contexts}

    health = check_cli_health()
    unavailable = {k for k, v in health.items() if not v.ok}
    if unavailable:
        print(f"Warning: unavailable CLIs will be skipped: {', '.join(sorted(unavailable))}")

    rex_workspaces: dict[str, RexWorkspace] = {}
    if args.rex:
        for ctx in contexts:
            ws = RexWorkspace(ctx.repo_root, tab_name=f"Agents:{ctx.profile.name}")
            if ws.available:
                rex_workspaces[ctx.profile.name] = ws
        if not rex_workspaces:
            print("Warning: Rex not reachable; falling back to headless subprocess execution.")

    active: list[ActiveProcess] = []
    dispatched_total = 0
    completed_total = 0
    seq = 0

    proj_names = ", ".join(c.profile.name for c in contexts)
    print(
        f"Starting orchestrator (projects=[{proj_names}], mode={pm.active_mode()}, "
        f"max_jobs={args.max_jobs}, rex={'on' if rex_workspaces else 'off'}, dry_run={args.dry_run})"
    )

    try:
        while True:
            # 1. Reap completed workers
            still_running: list[ActiveProcess] = []
            for ap in active:
                rc = ap.poll_exit_code()
                if rc is None:
                    still_running.append(ap)
                    continue

                completed_total += 1
                ws = rex_workspaces.get(ap.project_name)
                if ws:
                    ws.release_pane(ap.rex_block_id)

                rate_limited = ap.is_rate_limited()
                pm.record_job(
                    provider=ap.provider,
                    stage=ap.stage,
                    project=ap.project_name,
                    book_id=ap.book_id,
                    pages=ap.pages,
                    exit_code=rc,
                    rate_limited=rate_limited,
                )
                elapsed = int(time.time() - ap.started_at)
                print(
                    f"[DONE] {ap.job_id} ({ap.provider}/{ap.stage} @ {ap.project_name}) "
                    f"exit={rc} rate_limited={rate_limited} ({elapsed}s)"
                )

                if rate_limited:
                    print(f"  -> Global circuit breaker tripped for {ap.provider}; state kept clean for retry.")
                    continue
                if rc != 0:
                    print(f"  -> Non-zero exit; inspect {ap.log_file}. State unchanged.")
                    continue

                ctx = ctx_by_name[ap.project_name]
                if ap.is_task:
                    if ap.stage == "execute":
                        ctx.tasks.set_task_state(ap.book_id, "DRAFT", reset_reviews=True, executor=ap.provider)
                    elif ap.stage == "review_a":
                        ctx.tasks.mark_review_done(ap.book_id, "rev_a", str(ap.report_file or ap.log_file))
                    elif ap.stage == "review_b":
                        ctx.tasks.mark_review_done(ap.book_id, "rev_b", str(ap.report_file or ap.log_file))
                    elif ap.stage == "fix_commit":
                        ok, _ = _run_validate(ctx.repo_root, ctx.profile.validate_cmd)
                        if ok:
                            ctx.tasks.set_task_state(ap.book_id, "DONE")
                            print(f"  -> Validation PASSED; task {ap.book_id} DONE.")
                        else:
                            print(f"  -> Validation FAILED (`{ctx.profile.validate_cmd}`); keeping task in REVIEWED.")
                else:
                    if ap.stage == "ocr":
                        ctx.pages.sync_book(ap.book_id)
                        ctx.pages.set_pages_state(ap.book_id, ap.pages, "OCR_DRAFT")
                    elif ap.stage == "ocr_verify":
                        ctx.pages.set_pages_state(ap.book_id, ap.pages, "SRC_VERIFIED")
                    elif ap.stage == "translate":
                        pre = check_batch(ctx.repo_root, ap.book_id, ap.pages, profile=ctx.profile)
                        if pre.passed:
                            ctx.pages.set_pages_state(
                                ap.book_id, ap.pages, "BN_DRAFT", reset_reviews=True, translator=ap.provider
                            )
                            print("  -> Deterministic pre-check PASSED; queued for Reviewer A & B.")
                        else:
                            ctx.pages.set_pages_state(ap.book_id, ap.pages, "PRECHECK_FAILED")
                            print(f"  -> Deterministic pre-check FAILED:\n{pre.format_summary()}")
                    elif ap.stage == "review_a":
                        ctx.pages.mark_review_done(
                            ap.book_id, ap.pages, "rev_a", str(ap.report_file or ap.log_file)
                        )
                    elif ap.stage == "review_b":
                        ctx.pages.mark_review_done(
                            ap.book_id, ap.pages, "rev_b", str(ap.report_file or ap.log_file)
                        )
                    elif ap.stage == "fix_commit":
                        ok, _ = _run_validate(ctx.repo_root, ctx.profile.validate_cmd)
                        if ok:
                            ctx.pages.set_pages_state(ap.book_id, ap.pages, "PUBLISHED")
                            print(
                                f"  -> Validation PASSED (`{ctx.profile.validate_cmd}`); "
                                f"{ctx.profile.name}/{ap.book_id} {format_ranges(ap.pages)} PUBLISHED."
                            )
                        else:
                            print(f"  -> Validation FAILED (`{ctx.profile.validate_cmd}`); keeping pages REVIEWED.")

            active = still_running

            # 2. Schedule ready jobs across all target projects respecting ONE global quota pool
            if dispatched_total < args.max_jobs:
                running_counts: dict[str, int] = {}
                active_writers: set[tuple[str, str]] = set()
                active_write_pages: set[tuple[str, str, int]] = set()
                active_stage_pages: set[tuple[str, str, str, int]] = set()
                active_task_ids: set[tuple[str, str]] = set()

                for ap in active:
                    running_counts[ap.provider] = running_counts.get(ap.provider, 0) + 1
                    if ap.stage in ("translate", "execute", "fix_commit"):
                        active_writers.add((ap.project_name, ap.book_id))
                    if ap.is_task:
                        active_task_ids.add((ap.project_name, ap.book_id))
                    if ap.stage not in ("review_a", "review_b"):
                        for p in ap.pages:
                            active_write_pages.add((ap.project_name, ap.book_id, p))
                    for p in ap.pages:
                        active_stage_pages.add((ap.project_name, ap.stage, ap.book_id, p))

                candidates = _collect_jobs(
                    contexts,
                    book_filter=args.book,
                    batching=pm.policy.get("batching", {}),
                    active_writers=active_writers,
                    active_write_pages=active_write_pages,
                    active_task_ids=active_task_ids,
                    include_ocr=not args.no_ocr,
                    tasks_only=args.tasks_only,
                )

                for ctx, job in candidates:
                    if dispatched_total >= args.max_jobs:
                        break
                    pname = ctx.profile.name
                    is_reader = job.stage in ("review_a", "review_b")

                    if job.stage in ("translate", "execute", "fix_commit") and (pname, job.book_id) in active_writers:
                        continue
                    if any((pname, job.stage, job.book_id, p) in active_stage_pages for p in job.pages):
                        continue
                    if any((pname, job.book_id, p) in active_write_pages for p in job.pages):
                        continue
                    if not is_reader and any(
                        (pname, st, job.book_id, p) in active_stage_pages
                        for st in ("review_a", "review_b")
                        for p in job.pages
                    ):
                        continue

                    precheck_notes = ""
                    if not job.is_task and job.stage in ("review_a", "review_b"):
                        pre = check_batch(ctx.repo_root, job.book_id, job.pages, profile=ctx.profile)
                        if not pre.passed:
                            ctx.pages.set_pages_state(job.book_id, job.pages, "PRECHECK_FAILED")
                            print(
                                f"[PRECHECK FAIL] {pname}/{job.book_id} {job.page_range_str} -> PRECHECK_FAILED:\n"
                                f"{pre.format_summary()}"
                            )
                            continue
                        if pre.warnings:
                            precheck_notes = pre.format_summary()
                    elif not job.is_task and job.stage == "translate":
                        failed_set = set(ctx.pages.pages_in_state(job.book_id, "PRECHECK_FAILED"))
                        if any(p in failed_set for p in job.pages):
                            precheck_notes = check_batch(
                                ctx.repo_root, job.book_id, job.pages, profile=ctx.profile
                            ).format_summary()

                    prov, _reason = pm.select_provider(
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

                    rev_a_rep = _collect_review_report(ctx, job, "rev_a") if job.stage == "fix_commit" else None
                    rev_b_rep = _collect_review_report(ctx, job, "rev_b") if job.stage == "fix_commit" else None
                    prompt = render_prompt(
                        ctx.repo_root,
                        job,
                        profile=ctx.profile,
                        precheck_notes=precheck_notes,
                        rev_a_report=rev_a_rep,
                        rev_b_report=rev_b_rep,
                        auto_commit=not args.no_commit,
                        auto_push=args.auto_push,
                    )
                    images = (
                        scan_paths_for_job(ctx.repo_root, job, profile=ctx.profile)
                        if job.stage in ("ocr", "ocr_verify")
                        else None
                    )

                    if args.dry_run:
                        print(
                            f"[DRY-RUN] {pname:<10} {job_id} -> {prov} ({model}) "
                            f"[scope={job.page_range_str}, images={len(images or [])}]"
                        )
                    else:
                        ap = launch_job(
                            job_id=job_id,
                            provider=prov,
                            stage=job.stage,
                            model=model,
                            project_name=pname,
                            book_id=job.book_id,
                            pages=job.pages,
                            repo_root=ctx.repo_root,
                            project_state_dir=ctx.state_dir,
                            prompt_text=prompt,
                            profile=ctx.profile,
                            is_task=job.is_task,
                            image_files=images,
                            rex_workspace=rex_workspaces.get(pname),
                        )
                        active.append(ap)
                        pane_info = f" rex={ap.rex_block_id}" if ap.rex_block_id else " headless"
                        print(f"[LAUNCH] {pname:<10} {job_id} -> {prov} ({model}){pane_info}")

                    dispatched_total += 1
                    running_counts[prov] = running_counts.get(prov, 0) + 1
                    if job.stage in ("translate", "execute", "fix_commit"):
                        active_writers.add((pname, job.book_id))
                    if job.is_task:
                        active_task_ids.add((pname, job.book_id))
                    if not is_reader:
                        for p in job.pages:
                            active_write_pages.add((pname, job.book_id, p))
                    for p in job.pages:
                        active_stage_pages.add((pname, job.stage, job.book_id, p))

            if args.dry_run:
                break

            if not active:
                if dispatched_total >= args.max_jobs:
                    print(f"Reached --max-jobs={args.max_jobs}. Completed {completed_total} jobs.")
                    break
                print(
                    f"No dispatchable jobs remain (or providers are capped/in cooldown). Completed {completed_total}."
                )
                break

            time.sleep(args.poll_seconds)
    except KeyboardInterrupt:
        print("\nInterrupted by user. State on disk is clean; in-flight workers continue in their panes.")
        return 130

    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=argparse.SUPPRESS, help="Target repository directory (defaults to cwd)")
    common.add_argument(
        "--global-dir",
        default=argparse.SUPPRESS,
        help="Shared global quota & state directory (defaults to $REX_ORCH_HOME or ~/.rex-orchestrator)",
    )

    p = argparse.ArgumentParser(
        description="General, quota-aware multi-agent Rex orchestrator across multiple repositories"
    )
    p.add_argument("--repo", default=None, help="Target repository directory (defaults to current working directory)")
    p.add_argument(
        "--global-dir",
        default=None,
        help="Shared global quota & state directory (defaults to $REX_ORCH_HOME or ~/.rex-orchestrator)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser(
        "doctor", parents=[common], help="Check claude, codex, agy, rex, and target repo validation"
    ).set_defaults(func=cmd_doctor)

    p_init = sub.add_parser(
        "init", parents=[common], help="Auto-detect project profile, register workspace, and sync state"
    )
    p_init.add_argument("--name", help="Optional short workspace alias")
    p_init.set_defaults(func=cmd_init)

    p_ws = sub.add_parser(
        "workspaces", parents=[common], help="Manage registered repositories sharing the global quota pool"
    )
    p_ws.add_argument("action", choices=["list", "add", "remove"])
    p_ws.add_argument("path", nargs="?", help="Directory path (for add) or workspace name (for remove)")
    p_ws.add_argument("--name", help="Optional alias when adding a workspace")
    p_ws.set_defaults(func=cmd_workspaces)

    p_prof = sub.add_parser("profile", parents=[common], help="Inspect or re-detect the target repository profile")
    p_prof.add_argument("--redetect", action="store_true", help="Re-run auto-detection and overwrite saved profile.json")
    p_prof.set_defaults(func=cmd_profile)

    p_sync = sub.add_parser("sync", parents=[common], help="Re-sync disk files into project state")
    p_sync.add_argument("--all", action="store_true", help="Sync all registered workspaces")
    p_sync.add_argument("--book", help="Sync only a single book/item ID")
    p_sync.set_defaults(func=cmd_sync)

    p_status = sub.add_parser("status", parents=[common], help="Show global quota usage and project queues")
    p_status.add_argument("--all", action="store_true", help="Show all registered workspaces")
    p_status.add_argument("--book", help="Filter to a single book/item ID")
    p_status.add_argument("--show-all", action="store_true", help="Show all items even in large repos")
    p_status.set_defaults(func=cmd_status)

    p_mode = sub.add_parser("mode", parents=[common], help="Inspect or switch global quota routing mode")
    p_mode.add_argument("name", nargs="?", choices=["CLAUDE_SURPLUS", "STEADY_STATE", "WEEKEND_BURN", "ENGINEERING"])
    p_mode.add_argument("--expires-at", help="Optional ISO-8601 expiry timestamp (e.g. 2026-12-24T10:00:00+06:00)")
    p_mode.set_defaults(func=cmd_mode)

    p_cd = sub.add_parser("cooldown", parents=[common], help="Manually set or clear a global provider cooldown")
    p_cd.add_argument("provider", choices=["claude", "agy", "codex"])
    p_cd.add_argument("--minutes", type=int, default=60, help="Cooldown duration in minutes")
    p_cd.add_argument("--clear", action="store_true", help="Clear existing cooldown")
    p_cd.set_defaults(func=cmd_cooldown)

    p_at = sub.add_parser(
        "add-task", parents=[common], help="Add a general-purpose task (engineering/docs/research) to target repo"
    )
    p_at.add_argument("title", help="Short task title")
    p_at.add_argument("-i", "--instructions", required=True, help="Detailed task instructions")
    p_at.add_argument("--files", nargs="*", help="Optional target file paths")
    p_at.set_defaults(func=cmd_add_task)

    p_mv = sub.add_parser("mark-verified", parents=[common], help="Mark OCR_DRAFT pages as SRC_VERIFIED")
    p_mv.add_argument("book", help="Book/item ID")
    p_mv.add_argument("pages", help="Page range (e.g. 457-469 or 1,2,5-10)")
    p_mv.set_defaults(func=cmd_mark_verified)

    p_ms = sub.add_parser("mark-state", parents=[common], help="Explicitly set page range or task state")
    p_ms.add_argument("book", help="Book/item ID (or task ID with --task)")
    p_ms.add_argument("pages", nargs="?", default="", help="Page range (omit when --task is set)")
    p_ms.add_argument("state", help="Target state")
    p_ms.add_argument("--task", action="store_true", help="Operate on a task ID instead of pages")
    p_ms.set_defaults(func=cmd_mark_state)

    p_pre = sub.add_parser("precheck", parents=[common], help="Run zero-LLM deterministic pre-check on translated files")
    p_pre.add_argument("book", help="Book/item ID")
    p_pre.add_argument("pages", nargs="?", help="Optional page range")
    p_pre.set_defaults(func=cmd_precheck)

    p_plan = sub.add_parser("plan", parents=[common], help="Show next scheduled jobs and provider routing")
    p_plan.add_argument("--all", action="store_true", help="Plan across all registered workspaces")
    p_plan.add_argument("--book", help="Filter to a single book/task ID")
    p_plan.add_argument("--no-ocr", action="store_true", help="Exclude OCR & OCR_VERIFY stages")
    p_plan.add_argument("--tasks-only", action="store_true", help="Plan only task-queue items")
    p_plan.add_argument("--limit", type=int, default=15, help="Max jobs to print")
    p_plan.set_defaults(func=cmd_plan)

    p_run = sub.add_parser("run", parents=[common], help="Run the multi-agent orchestrator loop")
    p_run.add_argument("--all", action="store_true", help="Run across all registered workspaces sharing one quota pool")
    p_run.add_argument("--book", help="Filter to a single book/task ID")
    p_run.add_argument("--max-jobs", type=int, default=6, help="Maximum jobs to dispatch in this run")
    p_run.add_argument("--rex", action="store_true", help="Dispatch workers into live Rex panes")
    p_run.add_argument("--no-ocr", action="store_true", help="Skip OCR & OCR_VERIFY stages")
    p_run.add_argument("--tasks-only", action="store_true", help="Execute only task-queue items")
    p_run.add_argument("--no-commit", action="store_true", help="Do not git commit in fix_commit stage")
    p_run.add_argument("--auto-push", action="store_true", help="Allow fix_commit stage to run `git push`")
    p_run.add_argument("--dry-run", action="store_true", help="Print dispatches without launching CLIs")
    p_run.add_argument("--poll-seconds", type=float, default=3.0, help="Polling interval in seconds")
    p_run.set_defaults(func=cmd_run)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    # Handle `mark-state <task_id> <STATE> --task` ergonomics where pages is omitted
    if args.command == "mark-state" and args.task and args.pages and not getattr(args, "state", None):
        args.state = args.pages
        args.pages = ""
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
