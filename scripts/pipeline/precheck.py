"""Self-contained zero-LLM deterministic pre-check for translated Markdown pages."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .profile import ProjectProfile, detect_profile

# Core Markdown & format validation rules (self-contained so precheck works across any repo).
GLUED_HEADING_RE = re.compile(r"([^\n])\n#{1,6}[ \t]+")
DISALLOWED_HEADING_RE = re.compile(r"^(?:#|###+)\s+", re.M)
FRONTMATTER_RE = re.compile(r"^\s*---\s*$", re.M)
HTML_TAG_RE = re.compile(r"</?(?:div|span|p|br|table|tr|td|script|style|a|img|h[1-6])\b", re.I)
PREAMBLE_RE = re.compile(r"^(?:here is the translation|translation:|নিচে অনুবাদ|অনুবাদ:)", re.I)
H2_LINE_RE = re.compile(r"^##[ \t]+\S", re.M)
BULLET_LIST_RE = re.compile(r"^[ \t]*[-+][ \t]+\S", re.M)
MD_TABLE_RE = re.compile(r"^\|.*\|[ \t]*\n\|[ \t]*:?-{3,}:?[ \t]*\|", re.M)
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(https?://[^)]+\)")
TURATH_PAGE_RE = re.compile(r"⦗[^⦘]+⦘")
BANGLA_PAREN_HONORIFIC_RE = re.compile(r"\((?:সা\.|রা\.|রহ\.|আ\.|রাঃ|সাঃ|রহঃ|আঃ)\)")
NON_ISLAMIC_TERMS_RE = re.compile(r"\b(?:ঈশ্বর|স্বর্গ|নরক)\b")


@dataclass
class PrecheckResult:
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def format_summary(self) -> str:
        lines: list[str] = []
        if self.errors:
            lines.append("ERRORS (blocking):")
            lines.extend(f"  - {e}" for e in self.errors)
        if self.warnings:
            lines.append("WARNINGS (pass to reviewers):")
            lines.extend(f"  - {w}" for w in self.warnings)
        if not lines:
            lines.append("All deterministic pre-checks passed cleanly.")
        return "\n".join(lines)


def _validate_markdown_subset(text: str, path_label: str) -> list[str]:
    errors: list[str] = []
    stripped = text.strip()
    if not stripped:
        return errors
    if stripped.startswith("---\n") or FRONTMATTER_RE.match(stripped):
        errors.append(f"{path_label}: contains YAML front-matter ('---'), which is not allowed")
    if DISALLOWED_HEADING_RE.search(stripped):
        errors.append(f"{path_label}: only '##' headings are allowed (found '#' or '###+')")
    if HTML_TAG_RE.search(stripped):
        errors.append(f"{path_label}: raw HTML tags are not allowed")
    if PREAMBLE_RE.match(stripped):
        errors.append(f"{path_label}: starts with a translator preamble; remove introductory meta-text")
    return errors


def _real_h2_count(text: str) -> int:
    """Count real `## ` headings, ignoring Turath glued headings."""
    cleaned = GLUED_HEADING_RE.sub(r"\1\n", text)
    return len(H2_LINE_RE.findall(cleaned))


def check_batch(
    repo_root: Path,
    book_id: str,
    pages: list[int],
    profile: ProjectProfile | None = None,
) -> PrecheckResult:
    """Run deterministic mechanical validation on translated target files for any page-based profile."""
    profile = profile or detect_profile(repo_root)
    if profile.kind != "pages" or not profile.precheck_enabled:
        return PrecheckResult(passed=True)

    book_dir = repo_root / profile.content_root / book_id
    book_json_path = book_dir / "book.json"
    meta_json_path = book_dir / "meta.json"

    style = profile.default_style
    if book_json_path.exists():
        style = json.loads(book_json_path.read_text(encoding="utf-8")).get("style", style)

    toc_headings_by_page: dict[int, int] = {}
    if meta_json_path.exists():
        meta = json.loads(meta_json_path.read_text(encoding="utf-8"))
        for h in meta.get("headings", []):
            p = int(h.get("page", 0))
            if p:
                toc_headings_by_page[p] = toc_headings_by_page.get(p, 0) + 1

    errors: list[str] = []
    warnings: list[str] = []

    for n in pages:
        src_rel = f"{profile.content_root}/{book_id}/{profile.src_dir}/{n:04d}{profile.src_ext}"
        tgt_rel = f"{profile.content_root}/{book_id}/{profile.target_dir}/{n:04d}{profile.target_ext}"
        src_path = repo_root / src_rel
        bn_path = repo_root / tgt_rel

        if not src_path.exists():
            errors.append(f"{src_rel}: missing source file")
            continue
        if not bn_path.exists():
            errors.append(f"{tgt_rel}: missing target translation file")
            continue

        src_text = src_path.read_text(encoding="utf-8")
        bn_text = bn_path.read_text(encoding="utf-8")
        if not bn_text.strip():
            errors.append(f"{tgt_rel}: translation file is empty")
            continue

        # 1. Core Markdown subset rules
        errors.extend(_validate_markdown_subset(bn_text, tgt_rel))

        # 2. Disallowed Markdown constructs & Turath leftovers
        if MD_TABLE_RE.search(bn_text):
            errors.append(f"{tgt_rel}: Markdown table found (not supported by site renderer)")
        if BULLET_LIST_RE.search(bn_text):
            errors.append(f"{tgt_rel}: Markdown bullet list found (use numbered Bangla paragraphs or prose)")
        if MD_LINK_RE.search(bn_text):
            errors.append(f"{tgt_rel}: Markdown link found (not allowed)")
        if TURATH_PAGE_RE.search(bn_text):
            errors.append(f"{tgt_rel}: Turath page marker ⦗...⦘ left untranslated")

        # 3. Heading count alignment vs src/ (and unmarked TOC headings in meta.json)
        src_h2 = _real_h2_count(src_text)
        bn_h2 = _real_h2_count(bn_text)
        toc_h = toc_headings_by_page.get(n, 0)
        allowed_counts = {src_h2}
        if toc_h > src_h2:
            allowed_counts.add(toc_h)
        if bn_h2 not in allowed_counts:
            errors.append(
                f"{tgt_rel}: heading count mismatch (target has {bn_h2} '## ' headings, "
                f"source has {src_h2}, meta.json TOC has {toc_h})"
            )

        # 4. Islamic style checks
        if style == "islamic":
            if BANGLA_PAREN_HONORIFIC_RE.search(bn_text):
                errors.append(
                    f"{tgt_rel}: uses Bangla parenthetical honorific like (সা.)/(রা.)/(রহ.) "
                    "instead of Arabic glyphs (ﷺ ﵁ ﵀ ﵇)"
                )
            if NON_ISLAMIC_TERMS_RE.search(bn_text):
                warnings.append(
                    f"{tgt_rel}: contains ঈশ্বর/স্বর্গ/নরক — verify whether intentional comparative quote"
                )

        # 5. Length sanity ratio (catches skipped paragraphs or shifted pages)
        src_len = len(src_text.strip())
        bn_len = len(bn_text.strip())
        if src_len >= 250:
            ratio = bn_len / src_len
            if ratio < 0.45:
                errors.append(
                    f"{tgt_rel}: suspiciously short translation ({bn_len} vs {src_len} src chars, ratio={ratio:.2f}) — possible skipped content"
                )
            elif ratio < 0.65 or ratio > 2.3:
                warnings.append(
                    f"{tgt_rel}: unusual length ratio ({bn_len} vs {src_len} src chars, ratio={ratio:.2f})"
                )

    return PrecheckResult(passed=(len(errors) == 0), errors=errors, warnings=warnings)
