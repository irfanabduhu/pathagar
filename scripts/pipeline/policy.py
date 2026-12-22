"""Global quota policy, rolling 5h/weekly rate-limit tracking, workspace registry & circuit breaker."""

from __future__ import annotations

import copy
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Default Dhaka timezone (+06:00) for human-readable schedules, always stored ISO-8601 aware.
DEFAULT_TZ = timezone(timedelta(hours=6))

STAGES = (
    "ocr",
    "ocr_verify",
    "translate",
    "execute",  # General-purpose task execution for non-translation repos
    "review_a",
    "review_b",
    "fix_commit",
)

RATE_LIMIT_PATTERNS = [
    re.compile(r"\b429\b"),
    re.compile(r"RESOURCE_EXHAUSTED", re.I),
    re.compile(r"rate[ _-]?limit", re.I),
    re.compile(r"usage[ _-]?limit", re.I),
    re.compile(r"quota[ _-]?(?:exceeded|exhausted|limit|reached)", re.I),
    re.compile(r"too many requests", re.I),
    re.compile(r"hit your (?:5-hour|weekly|session|usage) limit", re.I),
    re.compile(r"overloaded_error", re.I),
]

DEFAULT_POLICY: dict[str, Any] = {
    "version": 2,
    # Active global routing mode shared across ALL registered repos.
    # Auto-switches to `auto_switch_to` once `mode_expires_at` passes.
    "mode": "CLAUDE_SURPLUS",
    "mode_expires_at": "2026-12-24T10:00:00+06:00",
    "auto_switch_to": "STEADY_STATE",
    "batching": {
        "ocr_pages": 4,
        "translate_target_chars": 8000,
        "translate_min_pages": 3,
        "translate_max_pages": 7,
        "translate_default_pages": 5,
        "codex_review_chunk_pages": 10,
    },
    "providers": {
        "claude": {
            "enabled": True,
            "cli": "claude",
            "max_concurrent": 2,
            "max_jobs_per_5h": 8,
            "max_jobs_per_week": 60,
            "models": {
                "ocr": "sonnet",
                "ocr_verify": "sonnet",
                "translate": "opus",
                "execute": "sonnet",
                "review_a": "sonnet",
                "review_b": "opus",
                "fix_commit": "sonnet",
            },
            "cooldown_until": None,
            "consecutive_limits": 0,
        },
        "agy": {
            "enabled": True,
            "cli": "agy",
            "max_concurrent": 3,
            "max_concurrent_heavy": 2,
            "max_jobs_per_5h": 18,
            "max_jobs_per_week": 160,
            "models": {
                "ocr": "gemini-4-hydrogen-medium",
                "ocr_verify": "gemini-4-hydrogen-medium",
                "translate": "gemini-4-neon-high",
                "execute": "gemini-4-neon-high",
                "review_a": "gemini-4-hydrogen-medium",
                "review_b": "gemini-4-neon-high",
                "fix_commit": "gemini-4-neon-medium",
            },
            "cooldown_until": None,
            "consecutive_limits": 0,
        },
        "codex": {
            "enabled": True,
            "cli": "codex",
            "max_concurrent": 1,
            "max_jobs_per_5h": 5,
            "max_jobs_per_week": 30,
            "models": {
                "ocr": "gpt-6.3-astra",
                "ocr_verify": "gpt-6.3-astra",
                "translate": "gpt-6.3-astra",
                "execute": "gpt-6.3-astra",
                "review_a": "gpt-6.3-astra",
                "review_b": "gpt-6.3-astra",
                "fix_commit": "gpt-6.3-astra",
            },
            "cooldown_until": None,
            "consecutive_limits": 0,
        },
    },
    "modes": {
        "CLAUDE_SURPLUS": {
            "description": (
                "Burn expiring Claude weekly quota across translation/tasks; "
                "pair with Codex as cross-family Reviewer B; avoid AGY until reset."
            ),
            "provider_overrides": {
                "claude": {"enabled": True, "max_concurrent": 2, "max_jobs_per_5h": 8, "max_jobs_per_week": 60},
                "agy": {"enabled": False},
                "codex": {"enabled": True, "max_concurrent": 1, "max_jobs_per_5h": 5, "max_jobs_per_week": 25},
            },
            "routing": {
                "ocr": ["claude", "codex"],
                "ocr_verify": ["claude", "codex"],
                "translate": ["claude"],
                "execute": ["claude", "codex"],
                "review_a": ["claude"],
                "review_b": ["codex", "claude"],
                "fix_commit": ["claude"],
            },
        },
        "STEADY_STATE": {
            "description": (
                "Normal weeks: 100% AGY Ultra + Codex Reviewer B carry bulk work; "
                "Claude stays reserved for engineering (0 auto jobs)."
            ),
            "provider_overrides": {
                "claude": {"enabled": False, "max_concurrent": 0, "max_jobs_per_5h": 0, "max_jobs_per_week": 4},
                "agy": {"enabled": True, "max_concurrent": 3, "max_jobs_per_5h": 18, "max_jobs_per_week": 160},
                "codex": {"enabled": True, "max_concurrent": 1, "max_jobs_per_5h": 5, "max_jobs_per_week": 30},
            },
            "routing": {
                "ocr": ["agy"],
                "ocr_verify": ["agy"],
                "translate": ["agy"],
                "execute": ["agy", "codex"],
                "review_a": ["agy"],
                "review_b": ["codex", "agy"],
                "fix_commit": ["agy"],
            },
        },
        "WEEKEND_BURN": {
            "description": (
                "Pre-reset surplus window (<36h before Claude reset with >30% left): "
                "AGY handles OCR & Rev A while Claude handles primary translation/execution."
            ),
            "provider_overrides": {
                "claude": {"enabled": True, "max_concurrent": 2, "max_jobs_per_5h": 6, "max_jobs_per_week": 30},
                "agy": {"enabled": True, "max_concurrent": 3, "max_jobs_per_5h": 18, "max_jobs_per_week": 160},
                "codex": {"enabled": True, "max_concurrent": 1, "max_jobs_per_5h": 5, "max_jobs_per_week": 30},
            },
            "routing": {
                "ocr": ["agy"],
                "ocr_verify": ["agy"],
                "translate": ["claude", "agy"],
                "execute": ["claude", "agy"],
                "review_a": ["agy", "claude"],
                "review_b": ["codex", "agy"],
                "fix_commit": ["claude", "agy"],
            },
        },
        "ENGINEERING": {
            "description": (
                "Dedicated engineering mode for non-translation tasks: "
                "Claude executes, Codex/AGY review independently."
            ),
            "provider_overrides": {
                "claude": {"enabled": True, "max_concurrent": 2, "max_jobs_per_5h": 8, "max_jobs_per_week": 50},
                "agy": {"enabled": True, "max_concurrent": 2, "max_jobs_per_5h": 12, "max_jobs_per_week": 100},
                "codex": {"enabled": True, "max_concurrent": 1, "max_jobs_per_5h": 5, "max_jobs_per_week": 30},
            },
            "routing": {
                "ocr": ["agy"],
                "ocr_verify": ["agy"],
                "translate": ["agy", "claude"],
                "execute": ["claude", "agy"],
                "review_a": ["agy", "claude"],
                "review_b": ["codex", "agy"],
                "fix_commit": ["claude", "agy"],
            },
        },
    },
}


def default_global_dir() -> Path:
    env = os.environ.get("REX_ORCH_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return (Path.home() / ".rex-orchestrator").resolve()


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def detect_rate_limit(text: str) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in RATE_LIMIT_PATTERNS)


@dataclass
class ProviderWindowUsage:
    jobs_5h: int
    jobs_7d: int
    max_5h: int
    max_7d: int
    enabled: bool
    in_cooldown: bool
    cooldown_until: str | None

    @property
    def available(self) -> bool:
        if not self.enabled or self.in_cooldown:
            return False
        if self.max_5h >= 0 and self.jobs_5h >= self.max_5h:
            return False
        if self.max_7d >= 0 and self.jobs_7d >= self.max_7d:
            return False
        return True

    @property
    def reason(self) -> str:
        if not self.enabled:
            return "disabled in active mode"
        if self.in_cooldown:
            return f"cooldown until {self.cooldown_until}"
        if self.max_5h >= 0 and self.jobs_5h >= self.max_5h:
            return f"5h cap reached ({self.jobs_5h}/{self.max_5h})"
        if self.max_7d >= 0 and self.jobs_7d >= self.max_7d:
            return f"weekly cap reached ({self.jobs_7d}/{self.max_7d})"
        return "ready"


class WorkspaceRegistry:
    """Tracks registered project directories sharing the global quota pool."""

    def __init__(self, global_dir: Path) -> None:
        self.path = global_dir / "workspaces.json"
        self.data: dict[str, Any] = self._load()

    def _load(self) -> dict[str, Any]:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {"workspaces": {}}

    def save(self) -> None:
        atomic_write_json(self.path, self.data)

    def register(self, repo_root: Path, alias: str | None = None) -> str:
        resolved = repo_root.resolve()
        name = alias or resolved.name
        self.data.setdefault("workspaces", {})[name] = str(resolved)
        self.save()
        return name

    def remove(self, name: str) -> bool:
        ws = self.data.get("workspaces", {})
        if name in ws:
            del ws[name]
            self.save()
            return True
        return False

    def all(self) -> dict[str, Path]:
        return {k: Path(v) for k, v in sorted(self.data.get("workspaces", {}).items())}


class PolicyManager:
    def __init__(self, global_dir: Path) -> None:
        self.global_dir = global_dir
        self.policy_path = global_dir / "policy.json"
        self.usage_path = global_dir / "usage.json"
        self.policy: dict[str, Any] = self._load_policy()
        self.usage: dict[str, Any] = self._load_usage()

    def _load_policy(self) -> dict[str, Any]:
        if self.policy_path.exists():
            loaded = json.loads(self.policy_path.read_text(encoding="utf-8"))
            # Forward-fill newly added modes/stages (e.g. `execute`, `ENGINEERING`) without overwriting user edits.
            for m_name, m_cfg in DEFAULT_POLICY["modes"].items():
                loaded.setdefault("modes", {}).setdefault(m_name, copy.deepcopy(m_cfg))
                for st, route in m_cfg["routing"].items():
                    loaded["modes"][m_name]["routing"].setdefault(st, list(route))
            for p_name, p_cfg in DEFAULT_POLICY["providers"].items():
                loaded.setdefault("providers", {}).setdefault(p_name, copy.deepcopy(p_cfg))
                for st, model in p_cfg["models"].items():
                    loaded["providers"][p_name]["models"].setdefault(st, model)
            return loaded
        return copy.deepcopy(DEFAULT_POLICY)

    def _load_usage(self) -> dict[str, Any]:
        if self.usage_path.exists():
            return json.loads(self.usage_path.read_text(encoding="utf-8"))
        return {"events": []}

    def save_policy(self) -> None:
        atomic_write_json(self.policy_path, self.policy)

    def save_usage(self) -> None:
        atomic_write_json(self.usage_path, self.usage)

    def ensure_initialized(self) -> bool:
        created = False
        if not self.policy_path.exists():
            self.save_policy()
            created = True
        if not self.usage_path.exists():
            self.save_usage()
        return created

    def active_mode(self, now: datetime | None = None) -> str:
        now = now or now_utc()
        mode = self.policy.get("mode", "STEADY_STATE")
        expires = parse_iso(self.policy.get("mode_expires_at"))
        fallback = self.policy.get("auto_switch_to")
        if expires and fallback and now >= expires:
            return fallback
        return mode

    def set_mode(self, mode: str, expires_at: str | None = None) -> None:
        if mode not in self.policy["modes"]:
            raise ValueError(f"Unknown mode {mode!r}; expected one of {list(self.policy['modes'])}")
        self.policy["mode"] = mode
        self.policy["mode_expires_at"] = expires_at
        self.save_policy()

    def effective_provider_config(self, provider: str, now: datetime | None = None) -> dict[str, Any]:
        mode = self.active_mode(now)
        base = copy.deepcopy(self.policy["providers"][provider])
        overrides = self.policy["modes"][mode].get("provider_overrides", {}).get(provider, {})
        base.update(overrides)
        return base

    def provider_usage(self, provider: str, now: datetime | None = None) -> ProviderWindowUsage:
        now = now or now_utc()
        cfg = self.effective_provider_config(provider, now)
        cutoff_5h = now - timedelta(hours=5)
        cutoff_7d = now - timedelta(days=7)

        jobs_5h = 0
        jobs_7d = 0
        for ev in self.usage.get("events", []):
            if ev.get("provider") != provider:
                continue
            ts = parse_iso(ev.get("ts"))
            if not ts:
                continue
            if ts >= cutoff_7d:
                jobs_7d += 1
            if ts >= cutoff_5h:
                jobs_5h += 1

        cooldown_str = self.policy["providers"][provider].get("cooldown_until")
        cooldown_dt = parse_iso(cooldown_str)
        in_cooldown = bool(cooldown_dt and now < cooldown_dt)

        return ProviderWindowUsage(
            jobs_5h=jobs_5h,
            jobs_7d=jobs_7d,
            max_5h=int(cfg.get("max_jobs_per_5h", -1)),
            max_7d=int(cfg.get("max_jobs_per_week", -1)),
            enabled=bool(cfg.get("enabled", True)),
            in_cooldown=in_cooldown,
            cooldown_until=cooldown_str if in_cooldown else None,
        )

    def select_provider(
        self,
        stage: str,
        *,
        running_counts: dict[str, int] | None = None,
        unavailable_clis: set[str] | None = None,
        prefer_not: str | None = None,
        now: datetime | None = None,
    ) -> tuple[str | None, str]:
        """Choose the best available provider for `stage` under current global mode & caps."""
        now = now or now_utc()
        running_counts = running_counts or {}
        unavailable_clis = unavailable_clis or set()
        mode = self.active_mode(now)
        candidates = list(self.policy["modes"][mode]["routing"].get(stage, []))
        if not candidates:
            return None, f"no routing configured for stage {stage!r} in mode {mode}"

        # Prefer a different provider family for Reviewer B when possible.
        if prefer_not and prefer_not in candidates and len(candidates) > 1:
            candidates = [c for c in candidates if c != prefer_not] + [prefer_not]

        reasons: list[str] = []
        for provider in candidates:
            if provider in unavailable_clis:
                reasons.append(f"{provider}: CLI unavailable")
                continue
            usage = self.provider_usage(provider, now)
            if not usage.available:
                reasons.append(f"{provider}: {usage.reason}")
                continue
            cfg = self.effective_provider_config(provider, now)
            max_conc = int(cfg.get("max_concurrent", 1))
            if running_counts.get(provider, 0) >= max_conc:
                reasons.append(f"{provider}: busy ({running_counts[provider]}/{max_conc})")
                continue
            return provider, f"mode={mode}"

        return None, "; ".join(reasons) if reasons else "no eligible provider"

    def model_for(self, provider: str, stage: str) -> str:
        return self.policy["providers"][provider]["models"].get(stage, "")

    def record_job(
        self,
        *,
        provider: str,
        stage: str,
        project: str = "",
        book_id: str = "",
        pages: list[int] | None = None,
        exit_code: int = 0,
        rate_limited: bool = False,
        now: datetime | None = None,
    ) -> None:
        now = now or now_utc()
        self.usage.setdefault("events", []).append(
            {
                "ts": now.isoformat(),
                "provider": provider,
                "stage": stage,
                "project": project,
                "item_id": book_id,
                "pages": pages or [],
                "exit_code": exit_code,
                "rate_limited": rate_limited,
            }
        )
        cutoff = now - timedelta(days=14)
        self.usage["events"] = [
            ev
            for ev in self.usage["events"]
            if (parse_iso(ev.get("ts")) or now) >= cutoff
        ]
        self.save_usage()

        if rate_limited:
            self.trip_cooldown(provider, now=now)
        elif exit_code == 0:
            self.policy["providers"][provider]["consecutive_limits"] = 0
            self.policy["providers"][provider]["cooldown_until"] = None
            self.save_policy()

    def trip_cooldown(
        self,
        provider: str,
        *,
        minutes: int | None = None,
        now: datetime | None = None,
    ) -> str:
        now = now or now_utc()
        p = self.policy["providers"][provider]
        streak = int(p.get("consecutive_limits", 0)) + 1
        p["consecutive_limits"] = streak
        if minutes is None:
            schedule = [30, 120, 300]
            minutes = schedule[min(streak - 1, len(schedule) - 1)]
        until = (now + timedelta(minutes=minutes)).astimezone(DEFAULT_TZ).isoformat()
        p["cooldown_until"] = until
        self.save_policy()
        return until

    def clear_cooldown(self, provider: str) -> None:
        p = self.policy["providers"][provider]
        p["cooldown_until"] = None
        p["consecutive_limits"] = 0
        self.save_policy()
