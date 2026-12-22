"""Unit tests for the generalized multi-repo, quota-aware Rex orchestrator."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.pipeline.policy import PolicyManager, WorkspaceRegistry, detect_rate_limit
from scripts.pipeline.precheck import check_batch
from scripts.pipeline.profile import detect_profile, load_or_detect_profile
from scripts.pipeline.prompts import render_prompt
from scripts.pipeline.runners import build_provider_command, write_runner_script
from scripts.pipeline.state import (
    BatchJob,
    StateStore,
    TaskStore,
    format_ranges,
    parse_page_range,
    scan_number_for_page,
)


def _make_pathagar_repo(
    repo: Path,
    book_id: str = "demo-book",
    *,
    pdf_start_page: int = 10,
    style: str = "islamic",
    scan_nums: list[int] | None = None,
    src_pages: dict[int, str] | None = None,
    bn_pages: dict[int, str] | None = None,
) -> Path:
    book_dir = repo / "books" / book_id
    (book_dir / "scans").mkdir(parents=True, exist_ok=True)
    (book_dir / "src").mkdir(parents=True, exist_ok=True)
    (book_dir / "bn").mkdir(parents=True, exist_ok=True)
    (repo / "Makefile").write_text("check:\n\t@true\n", encoding="utf-8")

    (book_dir / "meta.json").write_text(
        json.dumps(
            {
                "name": "Demo Book",
                "lang": "ur",
                "source_type": "scanned",
                "pdf_start_page": pdf_start_page,
                "headings": [],
            }
        ),
        encoding="utf-8",
    )
    (book_dir / "book.json").write_text(
        json.dumps(
            {
                "title_bn": "ডেমো কিতাব",
                "author_bn": "লেখক",
                "category": "ইসলামি কিতাব",
                "style": style,
                "added": "2026-12-22",
            }
        ),
        encoding="utf-8",
    )
    for s in scan_nums or []:
        (book_dir / "scans" / f"{s:04d}.png").write_bytes(b"PNG")
    for p, txt in (src_pages or {}).items():
        (book_dir / "src" / f"{p:04d}.txt").write_text(txt, encoding="utf-8")
    for p, txt in (bn_pages or {}).items():
        (book_dir / "bn" / f"{p:04d}.md").write_text(txt, encoding="utf-8")
    return book_dir


def _make_deen_repo(
    repo: Path,
    book_id: str = "6848",
    *,
    ar_pages: dict[int, str] | None = None,
    bn_pages: dict[int, str] | None = None,
) -> Path:
    book_dir = repo / "content" / book_id
    (book_dir / "ar").mkdir(parents=True, exist_ok=True)
    (book_dir / "bn").mkdir(parents=True, exist_ok=True)
    (repo / "package.json").write_text(
        json.dumps({"name": "deen", "scripts": {"test": "node --test", "build": "astro build"}}),
        encoding="utf-8",
    )
    (book_dir / "meta.json").write_text(
        json.dumps({"name": "الكبائر", "headings": []}),
        encoding="utf-8",
    )
    (book_dir / "book.json").write_text(
        json.dumps({"title_bn": "কবিরা গুনাহ"}),
        encoding="utf-8",
    )
    for p, txt in (ar_pages or {}).items():
        (book_dir / "ar" / f"{p:04d}.txt").write_text(txt, encoding="utf-8")
    for p, txt in (bn_pages or {}).items():
        (book_dir / "bn" / f"{p:04d}.md").write_text(txt, encoding="utf-8")
    return book_dir


class TestProfiles(unittest.TestCase):
    def test_auto_detect_pathagar_deen_and_task_queue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_repo = root / "pathagar"
            _make_pathagar_repo(p_repo, src_pages={1: "hi"})
            prof_p = detect_profile(p_repo)
            self.assertEqual(prof_p.preset, "pathagar")
            self.assertEqual(prof_p.kind, "pages")
            self.assertFalse(prof_p.auto_verify_src)
            self.assertEqual(prof_p.validate_cmd, "make check")

            d_repo = root / "deen"
            _make_deen_repo(d_repo, ar_pages={1: "نص عربي"})
            prof_d = detect_profile(d_repo)
            self.assertEqual(prof_d.preset, "deen")
            self.assertEqual(prof_d.kind, "pages")
            self.assertEqual(prof_d.content_root, "content")
            self.assertEqual(prof_d.src_dir, "ar")
            self.assertTrue(prof_d.auto_verify_src)
            self.assertEqual(prof_d.validate_cmd, "npm test && npm run build")
            self.assertIn("Bash(npm test*)", prof_d.allowed_bash_patterns())
            self.assertIn("Bash(npm run*)", prof_d.allowed_bash_patterns())

            e_repo = root / "my-service"
            e_repo.mkdir()
            (e_repo / "pyproject.toml").write_text("[project]\nname='svc'\n", encoding="utf-8")
            prof_e = detect_profile(e_repo)
            self.assertEqual(prof_e.preset, "task-queue")
            self.assertEqual(prof_e.kind, "tasks")
            self.assertEqual(prof_e.validate_cmd, "pytest")

    def test_custom_manifest_overrides_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "custom"
            repo.mkdir()
            (repo / "rex-orch.json").write_text(
                json.dumps(
                    {
                        "preset": "custom-docs",
                        "kind": "pages",
                        "content_root": "chapters",
                        "src_dir": "fr",
                        "target_dir": "en",
                        "scans_dir": None,
                        "auto_verify_src": True,
                        "validate_cmd": "pytest",
                    }
                ),
                encoding="utf-8",
            )
            prof, _ = load_or_detect_profile(repo, repo / ".state")
            self.assertEqual(prof.preset, "custom-docs")
            self.assertEqual(prof.src_dir, "fr")
            self.assertEqual(prof.target_dir, "en")


class TestPolicyAndGlobalQuota(unittest.TestCase):
    def test_auto_switch_after_expiry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pm = PolicyManager(Path(tmp))
            pm.ensure_initialized()
            before = datetime.fromisoformat("2026-12-23T12:00:00+06:00")
            after = datetime.fromisoformat("2026-12-24T10:05:00+06:00")
            self.assertEqual(pm.active_mode(before), "CLAUDE_SURPLUS")
            self.assertEqual(pm.active_mode(after), "STEADY_STATE")

    def test_shared_quota_across_multiple_repos(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gdir = Path(tmp)
            pm = PolicyManager(gdir)
            pm.set_mode("CLAUDE_SURPLUS")
            reg = WorkspaceRegistry(gdir)
            reg.register(gdir / "pathagar")
            reg.register(gdir / "deen")
            self.assertEqual(sorted(reg.all().keys()), ["deen", "pathagar"])

            now = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)
            # 4 jobs on pathagar + 4 jobs on deen == 8/8 global 5h cap on Claude!
            for i in range(4):
                pm.record_job(provider="claude", stage="translate", project="pathagar", book_id="v1", pages=[i + 1], exit_code=0, now=now)
                pm.record_job(provider="claude", stage="translate", project="deen", book_id="6848", pages=[i + 1], exit_code=0, now=now)

            prov, reason = pm.select_provider("translate", now=now + timedelta(minutes=10))
            self.assertIsNone(prov)
            self.assertIn("5h cap", reason)

    def test_steady_state_protects_claude_and_engineering_enables_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pm = PolicyManager(Path(tmp))
            pm.set_mode("STEADY_STATE")
            self.assertFalse(pm.provider_usage("claude").available)
            prov, _ = pm.select_provider("translate")
            self.assertEqual(prov, "agy")

            pm.set_mode("ENGINEERING")
            prov_exec, _ = pm.select_provider("execute")
            self.assertEqual(prov_exec, "claude")

    def test_rate_limit_signature_detection(self) -> None:
        self.assertTrue(detect_rate_limit("Error: HTTP 429 Too Many Requests"))
        self.assertTrue(detect_rate_limit("RESOURCE_EXHAUSTED: quota exceeded"))
        self.assertTrue(detect_rate_limit("You have hit your 5-hour limit"))
        self.assertFalse(detect_rate_limit("All pages translated cleanly."))


class TestStateAcrossPresets(unittest.TestCase):
    def test_pathagar_conservative_seeding_vs_deen_auto_verified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gdir = root / "global"

            # Pathagar: scanned repo -> src without bn defaults to OCR_DRAFT
            p_repo = root / "pathagar"
            _make_pathagar_repo(
                p_repo,
                pdf_start_page=10,
                scan_nums=[10, 11, 12, 13],
                src_pages={1: "src1", 2: "src2", 3: "src3"},
                bn_pages={1: "bn1"},
            )
            p_store = StateStore(p_repo, gdir / "p")
            p_counts = p_store.sync_book("demo-book")
            self.assertEqual(p_counts["PUBLISHED"], 1)
            self.assertEqual(p_counts["OCR_DRAFT"], 2)
            self.assertEqual(p_counts["SRC_VERIFIED"], 0)
            self.assertEqual(p_counts["SCAN_PENDING"], 1)
            self.assertEqual(scan_number_for_page(4, 10), 13)

            # Deen: Turath repo -> ar without bn defaults directly to SRC_VERIFIED (no OCR!)
            d_repo = root / "deen"
            _make_deen_repo(
                d_repo,
                ar_pages={1: "نص ١", 2: "نص ٢", 3: "نص ٣"},
                bn_pages={1: "বাংলা ১"},
            )
            d_store = StateStore(d_repo, gdir / "d")
            d_counts = d_store.sync_book("6848")
            self.assertEqual(d_counts["PUBLISHED"], 1)
            self.assertEqual(d_counts["SRC_VERIFIED"], 2)
            self.assertEqual(d_counts["OCR_DRAFT"], 0)
            # Ensure target repo stayed 100% clean (no .pipeline inside d_repo)
            self.assertFalse((d_repo / ".pipeline").exists())

            jobs = d_store.next_jobs(book_ids=["6848"])
            self.assertEqual([(j.stage, j.pages) for j in jobs], [("translate", [2, 3])])

    def test_general_task_queue_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "app"
            repo.mkdir()
            prof = detect_profile(repo)
            ts = TaskStore(repo, root / "state", prof)

            tid = ts.add_task("Add dark mode", "Implement toggle in header", files=["src/Header.astro"])
            self.assertEqual(tid, "T001")
            self.assertEqual([j.stage for j in ts.next_jobs()], ["execute"])

            ts.set_task_state(tid, "DRAFT", reset_reviews=True, executor="claude")
            self.assertEqual(sorted(j.stage for j in ts.next_jobs()), ["review_a", "review_b"])

            ts.mark_review_done(tid, "rev_a", "/tmp/a.md")
            ts.mark_review_done(tid, "rev_b", "/tmp/b.md")
            self.assertEqual([j.stage for j in ts.next_jobs()], ["fix_commit"])

            ts.set_task_state(tid, "DONE")
            self.assertEqual(ts.next_jobs(), [])

    def test_range_helpers(self) -> None:
        self.assertEqual(parse_page_range("457-460, 462, 464-465"), [457, 458, 459, 460, 462, 464, 465])
        self.assertEqual(format_ranges([457, 458, 459, 462]), "457-459, 462")


class TestPrecheckAndPrompts(unittest.TestCase):
    def test_precheck_works_for_both_pathagar_and_deen(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d_repo = root / "deen"
            _make_deen_repo(
                d_repo,
                ar_pages={
                    1: "## باب\n\n" + ("نص عربي طويل جدا " * 30),
                    2: "نص بسيط " * 50,
                },
                bn_pages={
                    1: "## অধ্যায়\n\n" + ("এটি একটি সুন্দর বাংলা অনুবাদ। " * 20),
                    2: "### অবৈধ\n\nনবী (সা.) বলেছেন ⦗১২⦘",
                },
            )
            prof = detect_profile(d_repo)
            self.assertTrue(check_batch(d_repo, "6848", [1], profile=prof).passed)
            bad = check_batch(d_repo, "6848", [2], profile=prof)
            self.assertFalse(bad.passed)
            joined = "\n".join(bad.errors)
            self.assertIn("content/6848/bn/0002.md", joined)
            self.assertIn("(সা.)", joined)
            self.assertIn("⦗", joined)

    def test_prompts_and_commands_adapt_to_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d_repo = root / "deen"
            _make_deen_repo(d_repo, ar_pages={1: "ar1", 2: "ar2"}, bn_pages={1: "bn1"})
            prof_d = detect_profile(d_repo)

            job = BatchJob("translate", "6848", [2])
            prompt = render_prompt(d_repo, job, profile=prof_d)
            self.assertIn("content/6848/ar/0002.txt", prompt)
            self.assertIn("content/6848/bn/0001.md", prompt)
            self.assertIn("content/6848/bn/0002.md", prompt)

            fix_cmd = build_provider_command(
                provider="claude",
                stage="fix_commit",
                model="sonnet",
                prompt_file=root / "p.md",
                profile=prof_d,
            )
            tools_arg = fix_cmd[fix_cmd.index("--allowedTools") + 1]
            self.assertIn("Bash(npm test*)", tools_arg)
            self.assertIn("Bash(npm run*)", tools_arg)

            t_job = BatchJob(
                stage="execute",
                book_id="T001",
                pages=[1],
                is_task=True,
                task_title="Fix build",
                task_instructions="Fix astro config",
                task_files=["astro.config.mjs"],
            )
            t_prompt = render_prompt(d_repo, t_job, profile=prof_d)
            self.assertIn("Fix build", t_prompt)
            self.assertIn("npm test && npm run build", t_prompt)

            script = write_runner_script(
                script_path=root / "run.sh",
                repo_root=d_repo,
                cmd=["echo", "ok"],
                prompt_file=root / "p.md",
                log_file=root / "job.log",
                exit_file=root / "job.exit",
            )
            self.assertTrue(script.exists())


if __name__ == "__main__":
    unittest.main()
