"""Auto-detecting pluggable project profiles for multi-repo orchestration.

Supports three archetypes out of the box (plus full JSON customization):
1. `pathagar`  — Scanned-PDF & Turath multilingual books (`books/<id>/{scans,src,bn}`, `make check`)
2. `deen`      — Turath classical Arabic books (`content/<id>/{ar,bn}`, `npm test && npm run build`)
3. `task-queue` — General-purpose repo (engineering, docs, research, Astro/Python/Rust tasks)
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .policy import atomic_write_json

SLUG_RE = re.compile(r"[^a-z0-9_-]+")


def project_slug(repo_root: Path) -> str:
    resolved = repo_root.resolve()
    base = SLUG_RE.sub("-", resolved.name.lower()).strip("-") or "project"
    digest = hashlib.sha1(str(resolved).encode("utf-8")).hexdigest()[:6]
    return f"{base}-{digest}"


@dataclass
class ProjectProfile:
    name: str
    preset: str  # "pathagar" | "deen" | "pages" | "task-queue"
    kind: str  # "pages" | "tasks"
    # Layout for kind == "pages"
    content_root: str = "books"
    src_dir: str = "src"
    src_ext: str = ".txt"
    target_dir: str = "bn"
    target_ext: str = ".md"
    scans_dir: str | None = "scans"
    scans_ext: str = ".png"
    auto_verify_src: bool = False  # False => src without target starts as OCR_DRAFT
    default_style: str = "general"
    default_lang: str = "ur"
    target_chars: int = 8000
    glossary_file: str | None = "glossary.md"
    # Validation, rules & git conventions (apply to both "pages" and "tasks")
    rules_files: list[str] = field(default_factory=list)
    validate_cmd: str = ""
    commit_paths_template: str = ""
    precheck_enabled: bool = True
    extra_instructions: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ProjectProfile":
        valid = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in data.items() if k in valid}
        return cls(**filtered)

    def allowed_bash_patterns(self) -> list[str]:
        """Derive narrow Bash tool permission prefixes from validate_cmd + git."""
        patterns: list[str] = []
        if self.validate_cmd:
            for segment in re.split(r"\s*(?:&&|;)\s*", self.validate_cmd):
                seg = segment.strip()
                if not seg:
                    continue
                tokens = seg.split()
                if len(tokens) >= 2:
                    patterns.append(f"Bash({tokens[0]} {tokens[1]}*)")
                elif tokens:
                    patterns.append(f"Bash({tokens[0]}*)")
        patterns.extend(
            [
                "Bash(git status*)",
                "Bash(git diff*)",
                "Bash(git add*)",
                "Bash(git commit*)",
                "Bash(git push*)",
            ]
        )
        # Preserve order, drop duplicates
        seen: set[str] = set()
        out: list[str] = []
        for p in patterns:
            if p not in seen:
                seen.add(p)
                out.append(p)
        return out


def _existing_rules(repo_root: Path, candidates: list[str]) -> list[str]:
    return [c for c in candidates if (repo_root / c).exists()]


def _detect_validate_cmd(repo_root: Path) -> str:
    makefile = repo_root / "Makefile"
    if makefile.exists():
        text = makefile.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"^check\s*:", text, re.M):
            return "make check"
        if re.search(r"^test\s*:", text, re.M):
            return "make test"
    pkg = repo_root / "package.json"
    if pkg.exists():
        try:
            scripts = json.loads(pkg.read_text(encoding="utf-8")).get("scripts", {})
        except json.JSONDecodeError:
            scripts = {}
        parts: list[str] = []
        if "test" in scripts:
            parts.append("npm test")
        if "build" in scripts:
            parts.append("npm run build")
        if parts:
            return " && ".join(parts)
    if (repo_root / "pyproject.toml").exists() or (repo_root / "pytest.ini").exists():
        return "pytest"
    if (repo_root / "Cargo.toml").exists():
        return "cargo test"
    if (repo_root / "go.mod").exists():
        return "go test ./..."
    return ""


def detect_profile(repo_root: Path) -> ProjectProfile:
    """Auto-detect the best profile for `repo_root` without manual configuration."""
    repo_root = repo_root.resolve()
    name = repo_root.name

    # 1. Explicit project manifest checked into repo (optional)
    manifest = repo_root / "rex-orch.json"
    if manifest.exists():
        data = json.loads(manifest.read_text(encoding="utf-8"))
        data.setdefault("name", name)
        return ProjectProfile.from_dict(data)

    # 2. Pathagar-style scanned/multilingual book repo (`books/<id>/{scans,src,bn}`)
    if (repo_root / "books").is_dir() and (
        (repo_root / "scripts" / "build_site.py").exists()
        or any((d / "meta.json").exists() for d in (repo_root / "books").iterdir() if d.is_dir())
    ):
        return ProjectProfile(
            name=name,
            preset="pathagar",
            kind="pages",
            content_root="books",
            src_dir="src",
            src_ext=".txt",
            target_dir="bn",
            target_ext=".md",
            scans_dir="scans",
            scans_ext=".png",
            auto_verify_src=False,
            default_style="general",
            default_lang="ur",
            target_chars=8000,
            glossary_file="glossary.md",
            rules_files=_existing_rules(repo_root, ["AGENTS.md", "docs/TRANSLATING.md"]),
            validate_cmd=_detect_validate_cmd(repo_root) or "make check",
            commit_paths_template="books/{item_id}/",
            precheck_enabled=True,
        )

    # 3. Deen-style Turath Arabic Astro repo (`content/<id>/{ar,bn}`)
    content_dir = repo_root / "content"
    if content_dir.is_dir() and any(
        (d / "ar").is_dir() and (d / "meta.json").exists()
        for d in content_dir.iterdir()
        if d.is_dir()
    ):
        return ProjectProfile(
            name=name,
            preset="deen",
            kind="pages",
            content_root="content",
            src_dir="ar",
            src_ext=".txt",
            target_dir="bn",
            target_ext=".md",
            scans_dir=None,
            auto_verify_src=True,  # Turath ar/ is read-only & pre-verified
            default_style="islamic",
            default_lang="ar",
            target_chars=7000,
            glossary_file=None,
            rules_files=_existing_rules(repo_root, ["AGENTS.md", "docs/TRANSLATING.md", "docs/CONTRIBUTING.md"]),
            validate_cmd=_detect_validate_cmd(repo_root) or "npm test && npm run build",
            commit_paths_template="content/{item_id}/bn/",
            precheck_enabled=True,
            extra_instructions=(
                "Treat content/<book_id>/ar/ as strictly read-only Turath source. "
                "Preserve hadith numbering in Bangla digits (rule 15) and commit ONLY content/<book_id>/bn/*.md."
            ),
        )

    # 4. General-purpose repository (`task-queue` mode: engineering, docs, audits, research)
    return ProjectProfile(
        name=name,
        preset="task-queue",
        kind="tasks",
        content_root="",
        src_dir="",
        target_dir="",
        scans_dir=None,
        auto_verify_src=True,
        default_style="general",
        default_lang="en",
        target_chars=0,
        glossary_file=None,
        rules_files=_existing_rules(
            repo_root,
            ["AGENTS.md", "CLAUDE.md", "README.md", "docs/CONTRIBUTING.md"],
        ),
        validate_cmd=_detect_validate_cmd(repo_root),
        commit_paths_template="",
        precheck_enabled=False,
    )


def load_or_detect_profile(repo_root: Path, project_state_dir: Path) -> tuple[ProjectProfile, bool]:
    """Load saved profile.json or auto-detect and persist it. Returns (profile, created)."""
    manifest = repo_root / "rex-orch.json"
    if manifest.exists():
        return detect_profile(repo_root), False

    profile_path = project_state_dir / "profile.json"
    if profile_path.exists():
        data = json.loads(profile_path.read_text(encoding="utf-8"))
        return ProjectProfile.from_dict(data), False

    profile = detect_profile(repo_root)
    atomic_write_json(profile_path, profile.to_dict())
    return profile, True
