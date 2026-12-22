"""Provider CLI adapters (claude, codex, agy), health checks, and Rex pane runner."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .policy import detect_rate_limit
from .profile import ProjectProfile


@dataclass
class CliHealth:
    name: str
    ok: bool
    binary: str | None
    detail: str
    fix_hint: str = ""


def _probe(cmd: list[str], timeout: int = 10) -> tuple[int, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        out = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode, out
    except FileNotFoundError as exc:
        return 127, str(exc)
    except subprocess.TimeoutExpired:
        return 124, "timed out"


def check_cli_health() -> dict[str, CliHealth]:
    """Probe claude, codex, agy, and rex binaries."""
    results: dict[str, CliHealth] = {}

    claude_bin = shutil.which("claude")
    if not claude_bin:
        results["claude"] = CliHealth("claude", False, None, "not found in PATH", "Install Claude Code CLI")
    else:
        rc, out = _probe([claude_bin, "--version"])
        results["claude"] = CliHealth("claude", rc == 0, claude_bin, out.splitlines()[0] if out else f"exit {rc}")

    codex_bin = shutil.which("codex")
    if not codex_bin:
        results["codex"] = CliHealth(
            "codex",
            False,
            None,
            "not found in PATH",
            "Install with: npm install -g @openai/codex@latest",
        )
    else:
        rc, out = _probe([codex_bin, "--version"])
        if rc == 0:
            results["codex"] = CliHealth("codex", True, codex_bin, out.splitlines()[0] if out else "ok")
        else:
            hint = "Reinstall native binary: npm install -g @openai/codex@latest (or brew reinstall --cask codex)"
            first_line = out.splitlines()[0] if out else f"exit {rc}"
            results["codex"] = CliHealth("codex", False, codex_bin, first_line, hint)

    agy_bin = shutil.which("agy")
    if not agy_bin:
        results["agy"] = CliHealth("agy", False, None, "not found in PATH", "Install Antigravity CLI (`agy`)")
    else:
        rc, out = _probe([agy_bin, "--version"])
        results["agy"] = CliHealth("agy", rc == 0, agy_bin, out.splitlines()[0] if out else f"exit {rc}")

    rex_bin = shutil.which("rex")
    if not rex_bin:
        results["rex"] = CliHealth("rex", False, None, "not found in PATH", "Install Rex by Superlogical")
    else:
        rc, out = _probe([rex_bin, "whoami", "--json"])
        if rc == 0:
            try:
                info = json.loads(out)
                detail = f"v{info.get('rex_version', '?')} (session={info.get('session_id', 'none')})"
            except json.JSONDecodeError:
                detail = "connected"
            results["rex"] = CliHealth("rex", True, rex_bin, detail)
        else:
            results["rex"] = CliHealth("rex", False, rex_bin, out.splitlines()[0] if out else f"exit {rc}")

    return results


def build_provider_command(
    *,
    provider: str,
    stage: str,
    model: str,
    prompt_file: Path,
    profile: ProjectProfile | None = None,
    output_file: Path | None = None,
    image_files: list[Path] | None = None,
) -> list[str]:
    """Build exact non-interactive CLI argv for a provider + stage + project profile."""
    read_only = stage in ("review_a", "review_b")
    needs_bash = stage in ("fix_commit", "execute")

    if provider == "claude":
        cmd = ["claude", "-p", "--output-format", "text"]
        if model:
            cmd.extend(["--model", model])
        if read_only:
            cmd.extend(["--allowedTools", "Read,Glob,Grep,Bash(git status*),Bash(git diff*)"])
        elif needs_bash:
            bash_tools = (
                profile.allowed_bash_patterns()
                if profile is not None
                else [
                    "Bash(make check)",
                    "Bash(git status*)",
                    "Bash(git diff*)",
                    "Bash(git add*)",
                    "Bash(git commit*)",
                    "Bash(git push*)",
                ]
            )
            tools = ",".join(["Read", "Edit", "Write", "Glob", "Grep", *bash_tools])
            cmd.extend(["--allowedTools", tools])
        else:
            cmd.extend(["--allowedTools", "Read,Edit,Write,Glob,Grep"])
        return cmd

    if provider == "codex":
        cmd = ["codex", "exec"]
        if model:
            cmd.extend(["-m", model])
        sandbox = "read-only" if read_only else "workspace-write"
        cmd.extend(["--sandbox", sandbox])
        if output_file is not None:
            cmd.extend(["-o", str(output_file)])
        if image_files:
            for img in image_files:
                cmd.extend(["-i", str(img)])
        cmd.append("-")
        return cmd

    if provider == "agy":
        cmd = ["agy", "--print", "--output-format", "text"]
        if model:
            cmd.extend(["--model", model])
        if read_only:
            cmd.extend(["--mode", "plan", "--sandbox"])
        else:
            cmd.extend(["--mode", "accept-edits"])
        return cmd

    raise ValueError(f"Unknown provider {provider!r}")


def write_runner_script(
    *,
    script_path: Path,
    repo_root: Path,
    cmd: list[str],
    prompt_file: Path,
    log_file: Path,
    exit_file: Path,
    capture_stdout_to: Path | None = None,
) -> Path:
    """Create an executable bash wrapper that feeds prompt_file via stdin, tees logs, and writes exit_file."""
    script_path.parent.mkdir(parents=True, exist_ok=True)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    exit_file.parent.mkdir(parents=True, exist_ok=True)
    if exit_file.exists():
        exit_file.unlink()

    quoted_cmd = " ".join(shlex.quote(c) for c in cmd)
    header = f"=== RUN {script_path.stem} ({cmd[0]} @ {repo_root.name}) ===\\n"

    if capture_stdout_to is not None:
        capture_stdout_to.parent.mkdir(parents=True, exist_ok=True)
        exec_line = (
            f"{quoted_cmd} < {shlex.quote(str(prompt_file))} "
            f"2> >(tee -a {shlex.quote(str(log_file))} >&2) "
            f"| tee {shlex.quote(str(capture_stdout_to))} {shlex.quote(str(log_file))}"
        )
        rc_expr = "${PIPESTATUS[0]}"
    else:
        exec_line = (
            f"{quoted_cmd} < {shlex.quote(str(prompt_file))} 2>&1 "
            f"| tee {shlex.quote(str(log_file))}"
        )
        rc_expr = "${PIPESTATUS[0]}"

    body = f"""#!/usr/bin/env bash
set -uo pipefail
cd {shlex.quote(str(repo_root))}
printf {shlex.quote(header)}
{exec_line}
rc={rc_expr}
printf '%s\\n' "$rc" > {shlex.quote(str(exit_file))}.tmp
mv {shlex.quote(str(exit_file))}.tmp {shlex.quote(str(exit_file))}
printf '\\n=== DONE (exit=%s) ===\\n' "$rc"
exit "$rc"
"""
    script_path.write_text(body, encoding="utf-8")
    script_path.chmod(0o755)
    return script_path


@dataclass
class ActiveProcess:
    job_id: str
    provider: str
    stage: str
    project_name: str
    repo_root: Path
    book_id: str
    pages: list[int]
    log_file: Path
    exit_file: Path
    report_file: Path | None
    started_at: float
    is_task: bool = False
    proc: subprocess.Popen | None = None
    rex_block_id: str | None = None

    def poll_exit_code(self) -> int | None:
        if self.exit_file.exists():
            try:
                return int(self.exit_file.read_text(encoding="utf-8").strip())
            except ValueError:
                return 1
        if self.proc is not None:
            rc = self.proc.poll()
            if rc is not None:
                return rc
        return None

    def is_rate_limited(self) -> bool:
        if not self.log_file.exists():
            return False
        text = self.log_file.read_text(encoding="utf-8", errors="replace")
        return detect_rate_limit(text)


class RexWorkspace:
    """Manages reusable labeled panes in Rex for live multi-agent observability."""

    ROLE_LABELS = {
        "translate": "Worker",
        "execute": "Worker",
        "fix_commit": "Worker",
        "review_a": "Reviewer-A",
        "review_b": "Reviewer-B",
        "ocr": "OCR",
        "ocr_verify": "OCR-Verify",
    }

    def __init__(self, repo_root: Path, tab_name: str | None = None) -> None:
        self.repo_root = repo_root
        self.tab_name = tab_name or f"Agents:{repo_root.name}"
        self.panes: dict[str, str] = {}
        self.busy_blocks: set[str] = set()
        self.window_id: str | None = None
        self.available = self._check_rex()

    def _check_rex(self) -> bool:
        if not shutil.which("rex"):
            return False
        rc, _ = _probe(["rex", "whoami", "--json"])
        return rc == 0

    def _rex_json(self, args: list[str]) -> dict[str, Any] | None:
        proc = subprocess.run(["rex", *args, "--json"], capture_output=True, text=True)
        if proc.returncode != 0:
            return None
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            return None

    def _ensure_pane(self, slot_key: str) -> str | None:
        if not self.available:
            return None
        existing = self.panes.get(slot_key)
        if existing:
            inspect = self._rex_json(["block", "inspect", existing])
            if inspect:
                return existing
            self.panes.pop(slot_key, None)
            self.busy_blocks.discard(existing)

        if not self.panes:
            created = self._rex_json(
                [
                    "window",
                    "new",
                    self.tab_name,
                    "-c",
                    str(self.repo_root),
                    "--focus=false",
                ]
            )
            if not created:
                return None
            block_id = created["block_ids"][0]
            self.window_id = created.get("window_id")
            self.panes[slot_key] = block_id
            return block_id

        anchor = next(iter(self.panes.values()))
        direction = "right" if len(self.panes) == 1 else "below"
        created = self._rex_json(
            [
                "split",
                "-b",
                anchor,
                f"--split={direction}",
                "--label",
                slot_key,
                "--focus=false",
                "-c",
                str(self.repo_root),
            ]
        )
        if not created:
            return None
        ids = created.get("block_ids", [])
        new_id = next((i for i in ids if i != anchor), ids[-1] if ids else None)
        if new_id:
            self.panes[slot_key] = new_id
        return new_id

    def release_pane(self, block_id: str | None) -> None:
        if block_id:
            self.busy_blocks.discard(block_id)

    def launch_in_pane(self, stage: str, script_path: Path) -> str | None:
        base_role = self.ROLE_LABELS.get(stage, "Worker")
        slot_num = 1
        while True:
            slot_key = base_role if slot_num == 1 else f"{base_role}-{slot_num}"
            existing = self.panes.get(slot_key)
            if existing is None or existing not in self.busy_blocks:
                break
            slot_num += 1
        block_id = self._ensure_pane(slot_key)
        if not block_id:
            return None
        time.sleep(0.25)
        cmd_str = f"bash {shlex.quote(str(script_path))}"
        r1 = subprocess.run(["rex", "send", "-b", block_id, cmd_str], capture_output=True)
        r2 = subprocess.run(["rex", "send-key", "-b", block_id, "enter"], capture_output=True)
        if r1.returncode != 0 or r2.returncode != 0:
            return None
        self.busy_blocks.add(block_id)
        return block_id


def launch_job(
    *,
    job_id: str,
    provider: str,
    stage: str,
    model: str,
    project_name: str,
    book_id: str,
    pages: list[int],
    repo_root: Path,
    project_state_dir: Path,
    prompt_text: str,
    profile: ProjectProfile | None = None,
    is_task: bool = False,
    image_files: list[Path] | None = None,
    rex_workspace: RexWorkspace | None = None,
) -> ActiveProcess:
    prompt_file = project_state_dir / "prompts" / f"{job_id}.md"
    prompt_file.parent.mkdir(parents=True, exist_ok=True)
    prompt_file.write_text(prompt_text, encoding="utf-8")

    log_file = project_state_dir / "logs" / f"{job_id}.log"
    exit_file = project_state_dir / "logs" / f"{job_id}.exit"
    script_file = project_state_dir / "runs" / f"{job_id}.sh"

    report_file: Path | None = None
    codex_out: Path | None = None
    capture_stdout_to: Path | None = None
    if stage in ("review_a", "review_b"):
        report_file = project_state_dir / "reviews" / f"{job_id}.md"
        if provider == "codex":
            codex_out = report_file
        else:
            capture_stdout_to = report_file

    cmd = build_provider_command(
        provider=provider,
        stage=stage,
        model=model,
        prompt_file=prompt_file,
        profile=profile,
        output_file=codex_out,
        image_files=image_files if provider == "codex" else None,
    )
    write_runner_script(
        script_path=script_file,
        repo_root=repo_root,
        cmd=cmd,
        prompt_file=prompt_file,
        log_file=log_file,
        exit_file=exit_file,
        capture_stdout_to=capture_stdout_to,
    )

    if rex_workspace and rex_workspace.available:
        block_id = rex_workspace.launch_in_pane(stage, script_file)
        if block_id:
            return ActiveProcess(
                job_id=job_id,
                provider=provider,
                stage=stage,
                project_name=project_name,
                repo_root=repo_root,
                book_id=book_id,
                pages=pages,
                log_file=log_file,
                exit_file=exit_file,
                report_file=report_file,
                started_at=time.time(),
                is_task=is_task,
                rex_block_id=block_id,
            )

    proc = subprocess.Popen(
        ["bash", str(script_file)],
        cwd=str(repo_root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=os.environ.copy(),
    )
    return ActiveProcess(
        job_id=job_id,
        provider=provider,
        stage=stage,
        project_name=project_name,
        repo_root=repo_root,
        book_id=book_id,
        pages=pages,
        log_file=log_file,
        exit_file=exit_file,
        report_file=report_file,
        started_at=time.time(),
        is_task=is_task,
        proc=proc,
    )
