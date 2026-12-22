"""Unit tests for the quota-aware multi-agent translation pipeline."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.pipeline.policy import PolicyManager, detect_rate_limit
from scripts.pipeline.precheck import check_batch
from scripts.pipeline.prompts import render_prompt
from scripts.pipeline.runners import build_provider_command, write_runner_script
from scripts.pipeline.state import (
    BatchJob,
    StateStore,
    format_ranges,
    parse_page_range,
    scan_number_for_page,
)


def _make_fake_book(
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


class TestPolicyAndQuota(unittest.TestCase):
    def test_auto_switch_after_expiry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pm = PolicyManager(Path(tmp))
            pm.ensure_initialized()
            before = datetime.fromisoformat("2026-12-23T12:00:00+06:00")
            after = datetime.fromisoformat("2026-12-24T10:05:00+06:00")
            self.assertEqual(pm.active_mode(before), "CLAUDE_SURPLUS")
            self.assertEqual(pm.active_mode(after), "STEADY_STATE")

    def test_steady_state_protects_claude(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pm = PolicyManager(Path(tmp))
            pm.set_mode("STEADY_STATE")
            u_claude = pm.provider_usage("claude")
            self.assertFalse(u_claude.available)
            prov, _ = pm.select_provider("translate")
            self.assertEqual(prov, "agy")
            prov_rev_b, _ = pm.select_provider("review_b", prefer_not="agy")
            self.assertEqual(prov_rev_b, "codex")

    def test_rolling_5h_cap_and_cooldown_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pm = PolicyManager(Path(tmp))
            pm.set_mode("CLAUDE_SURPLUS")
            now = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)

            # Codex is preferred for review_b when translator is claude.
            prov, _ = pm.select_provider("review_b", prefer_not="claude", now=now)
            self.assertEqual(prov, "codex")

            # Hit rate limit on codex -> circuit breaker falls back to claude.
            pm.record_job(
                provider="codex",
                stage="review_b",
                book_id="demo",
                pages=[1, 2],
                exit_code=1,
                rate_limited=True,
                now=now,
            )
            prov_after, _ = pm.select_provider("review_b", prefer_not="claude", now=now + timedelta(minutes=5))
            self.assertEqual(prov_after, "claude")

            # Saturate claude 5h cap (8 jobs) -> blocked until window slides.
            for i in range(8):
                pm.record_job(
                    provider="claude",
                    stage="translate",
                    book_id="demo",
                    pages=[i + 1],
                    exit_code=0,
                    now=now + timedelta(minutes=i),
                )
            prov_capped, reason = pm.select_provider("translate", now=now + timedelta(minutes=20))
            self.assertIsNone(prov_capped)
            self.assertIn("5h cap", reason)

            # After 5h+1m, claude unlocks again.
            prov_later, _ = pm.select_provider("translate", now=now + timedelta(hours=5, minutes=15))
            self.assertEqual(prov_later, "claude")

    def test_rate_limit_signature_detection(self) -> None:
        self.assertTrue(detect_rate_limit("Error: HTTP 429 Too Many Requests"))
        self.assertTrue(detect_rate_limit("RESOURCE_EXHAUSTED: quota exceeded"))
        self.assertTrue(detect_rate_limit("You have hit your 5-hour limit"))
        self.assertFalse(detect_rate_limit("All pages translated cleanly."))


class TestStateAndBatching(unittest.TestCase):
    def test_conservative_seeding_and_offset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            # pdf_start_page=10 => scan 0010.png = page 1, scan 0013.png = page 4
            _make_fake_book(
                repo,
                pdf_start_page=10,
                scan_nums=[10, 11, 12, 13],
                src_pages={1: "src1", 2: "src2", 3: "src3"},
                bn_pages={1: "bn1"},
            )
            store = StateStore(repo, repo / ".pipeline")
            counts = store.sync_book("demo-book")
            store.save()

            self.assertEqual(counts["PUBLISHED"], 1)   # page 1 (src + bn)
            self.assertEqual(counts["OCR_DRAFT"], 2)   # pages 2,3 (conservative!)
            self.assertEqual(counts["SCAN_PENDING"], 1)  # page 4
            self.assertEqual(counts["SRC_VERIFIED"], 0)
            self.assertEqual(scan_number_for_page(1, 10), 10)
            self.assertEqual(scan_number_for_page(4, 10), 13)

            # Promoting pages 2-3 unlocks translate
            store.set_pages_state("demo-book", [2, 3], "SRC_VERIFIED")
            jobs = store.next_jobs(book_ids=["demo-book"])
            stages = [(j.stage, j.pages) for j in jobs]
            self.assertIn(("translate", [2, 3]), stages)
            self.assertIn(("ocr", [4]), stages)

    def test_review_progression_to_reviewed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_fake_book(
                repo,
                pdf_start_page=1,
                src_pages={1: "a" * 500, 2: "b" * 500},
                bn_pages={1: "ক" * 500, 2: "খ" * 500},
            )
            store = StateStore(repo, repo / ".pipeline")
            store.sync_book("demo-book")
            store.set_pages_state("demo-book", [1, 2], "BN_DRAFT", reset_reviews=True, translator="claude")

            store.mark_review_done("demo-book", [1, 2], "rev_a", "/tmp/a.md")
            self.assertEqual(store.pages_in_state("demo-book", "BN_DRAFT"), [1, 2])
            store.mark_review_done("demo-book", [1, 2], "rev_b", "/tmp/b.md")
            self.assertEqual(store.pages_in_state("demo-book", "REVIEWED"), [1, 2])

    def test_range_helpers(self) -> None:
        self.assertEqual(parse_page_range("457-460, 462, 464-465"), [457, 458, 459, 460, 462, 464, 465])
        self.assertEqual(format_ranges([457, 458, 459, 462]), "457-459, 462")


class TestPrecheck(unittest.TestCase):
    def test_precheck_catches_mechanical_violations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_fake_book(
                repo,
                style="islamic",
                src_pages={
                    1: "## باب أول\n\n" + ("نص عربي طويل جدا " * 30),
                    2: "نص بسيط " * 50,
                },
                bn_pages={
                    1: "## প্রথম অধ্যায়\n\n" + ("এটি একটি সুন্দর বাংলা অনুবাদ। " * 20),
                    2: "### অবৈধ শিরোনাম\n\nনবী (সা.) বলেছেন ⦗১২⦘\n\n- বুলেট তালিকা",
                },
            )
            res_ok = check_batch(repo, "demo-book", [1])
            self.assertTrue(res_ok.passed, res_ok.format_summary())

            res_bad = check_batch(repo, "demo-book", [2])
            self.assertFalse(res_bad.passed)
            joined = "\n".join(res_bad.errors)
            self.assertIn("only '##' headings", joined)
            self.assertIn("(সা.)", joined)
            self.assertIn("⦗", joined)
            self.assertIn("bullet list", joined)


class TestPromptsAndRunners(unittest.TestCase):
    def test_prompt_and_cli_commands(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _make_fake_book(
                repo,
                pdf_start_page=10,
                scan_nums=[10, 11],
                src_pages={1: "src1", 2: "src2"},
                bn_pages={1: "bn1"},
            )
            job = BatchJob("translate", "demo-book", [2])
            prompt = render_prompt(repo, job)
            self.assertIn("books/demo-book/bn/0001.md", prompt)
            self.assertIn("books/demo-book/src/0002.txt", prompt)

            codex_cmd = build_provider_command(
                provider="codex",
                stage="review_b",
                model="gpt-6.3-astra",
                prompt_file=repo / "p.md",
                output_file=repo / "out.md",
            )
            self.assertEqual(codex_cmd[:4], ["codex", "exec", "-m", "gpt-6.3-astra"])
            self.assertIn("read-only", codex_cmd)
            self.assertIn("-o", codex_cmd)

            claude_cmd = build_provider_command(
                provider="claude",
                stage="review_a",
                model="sonnet",
                prompt_file=repo / "p.md",
            )
            self.assertEqual(claude_cmd[:4], ["claude", "-p", "--output-format", "text"])
            self.assertIn("Read,Glob,Grep", claude_cmd)

            script = write_runner_script(
                script_path=repo / "run.sh",
                repo_root=repo,
                cmd=["echo", "ok"],
                prompt_file=repo / "p.md",
                log_file=repo / "job.log",
                exit_file=repo / "job.exit",
            )
            self.assertTrue(script.exists())


if __name__ == "__main__":
    unittest.main()
