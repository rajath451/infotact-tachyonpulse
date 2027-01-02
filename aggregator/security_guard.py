"""Security guard for ptrace_scope checks, safe hook detachment, and secret stripping (NFR-05)."""

from __future__ import annotations

from collections.abc import Iterable
import inspect
import os
from pathlib import Path
import re
import sys
from typing import Any

DEFAULT_PTRACE_SCOPE_PATH = Path("/proc/sys/kernel/yama/ptrace_scope")

SAFE_METRIC_KEYS: frozenset[str] = frozenset(
    {
        "tokens",
        "max_tokens",
        "total_tokens",
        "prompt_tokens",
        "completion_tokens",
        "input_tokens",
        "output_tokens",
        "token_count",
    }
)

SENSITIVE_KEYS: frozenset[str] = frozenset(
    {
        "locals",
        "f_locals",
        "local_vars",
        "variables",
        "env",
        "environ",
        "password",
        "passwd",
        "secret",
        "secrets",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "apikey",
        "authorization",
        "pwd",
        "private_key",
        "session_id",
        "sessionid",
        "cookie",
        "cookies",
        "credentials",
        "payload",
        "request_body",
        "body",
        "headers",
        "query_params",
        "form_data",
    }
)

_JSON_SECRET_RE = re.compile(
    r'(?i)("[\w-]*(?:password|passwd|pwd|secret|token|api[_-]?key|private[_-]?key|session[_-]?id|authorization|request_body|payload)s?"\s*:\s*)"((?:[^"\\]|\\.)*)"'
)
# Matches prefixed names too (access_token, db_password) and the scheme in "Bearer <token>".
_SECRET_INLINE_RE = re.compile(
    r"(?i)([\w-]*(?:password|passwd|pwd|secret|token|api[_-]?key|private[_-]?key|session[_-]?id|authorization)s?)"
    r"[\"']?\s*([=:])\s*(?:(?:bearer|basic)\s+)?"
    r"(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*'|[^\s,;&\"'\}]+)"
)
_COOKIE_RE = re.compile(r"(?i)(?<![\w:.])((?:set-)?cookie\s*:\s*)(?=[^;\s]*=)[^\r\n]+")
_URL_PASSWORD_RE = re.compile(r"(?i)(\b[a-z][a-z0-9+.\-]*://[^\s:/@]*:)[^\s/@]+(?=@)")
_BEARER_RE = re.compile(r"(?i)\b(Bearer|Basic)\s+(?!\[REDACTED\])([A-Za-z0-9\-._~+/]+=*)")


class SecurityGuardError(RuntimeError):
    """Raised when OS privilege checks disallow safe profiler attachment."""


def _is_sensitive_key(key: str) -> bool:
    # accessToken -> access_token, x-api-key -> x_api_key
    normalized = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", key.strip()).lower().replace("-", "_")
    if normalized in SAFE_METRIC_KEYS:
        return False
    if normalized in SENSITIVE_KEYS:
        return True
    return any(
        marker in normalized
        for marker in ("password", "secret", "api_key", "private_key", "credential", "f_locals", "request_body")
    ) or normalized.endswith("_token") or normalized.startswith("token_")


def sanitize_text(value: str) -> str:
    """Redact JSON secrets, inline key=value secrets, and standalone Bearer tokens safely."""
    cleaned = _JSON_SECRET_RE.sub(r'\1"[REDACTED]"', value)
    cleaned = _COOKIE_RE.sub(r"\1[REDACTED]", cleaned)
    cleaned = _URL_PASSWORD_RE.sub(r"\1[REDACTED]", cleaned)

    def _redact(match: re.Match[str]) -> str:
        # Keep "auth.py:refresh_token:88" intact: that is a file:function:line frame label.
        is_frame_label = (
            match.start() > 0
            and cleaned[match.start() - 1] == ":"
            and match.group(2) == ":"
            and match.group(3).isdigit()
        )
        is_metric = match.group(1).lower() in SAFE_METRIC_KEYS
        if is_frame_label or is_metric or match.group(3).strip("\"'") == "[REDACTED]":
            return match.group(0)
        return f"{match.group(1)}{match.group(2)}[REDACTED]"

    cleaned = _SECRET_INLINE_RE.sub(_redact, cleaned)
    return _BEARER_RE.sub(r"\1 [REDACTED]", cleaned)


def strip_local_variables(payload: Any) -> Any:
    """Return a deep copy of payload with local variables and secret keys stripped (NFR-05)."""
    if isinstance(payload, dict):
        cleaned: dict[Any, Any] = {}
        for key, val in payload.items():
            if isinstance(key, str) and _is_sensitive_key(key):
                continue
            cleaned[key] = strip_local_variables(val)
        return cleaned
    if isinstance(payload, list):
        return [strip_local_variables(item) for item in payload]
    if isinstance(payload, tuple):
        return [strip_local_variables(item) for item in payload]
    if isinstance(payload, str):
        return sanitize_text(payload)
    return payload


def extract_safe_frame_labels(frames: Iterable[Any]) -> list[str]:
    """Extract only `filename:func:lineno` strings from live frames (never f_locals)."""
    safe: list[str] = []
    for frame in frames:
        if isinstance(frame, str):
            safe.append(sanitize_text(frame))
            continue
        code = getattr(frame, "f_code", None)
        if code is not None:
            short_file = os.path.basename(code.co_filename) if code.co_filename else "<unknown>"
            lineno = getattr(frame, "f_lineno", 0)
            safe.append(f"{short_file}:{code.co_name}:{lineno}")
    return safe


def read_ptrace_scope(ptrace_path: str | Path = DEFAULT_PTRACE_SCOPE_PATH) -> int | None:
    """Read Linux Yama ptrace_scope (0-3), or return None when unavailable."""
    try:
        raw = Path(ptrace_path).read_text(encoding="utf-8").strip()
        return int(raw)
    except (OSError, ValueError):
        return None


def check_ptrace_scope(
    pid: int | None = None,
    ptrace_path: str | Path = DEFAULT_PTRACE_SCOPE_PATH,
    is_privileged: bool | None = None,
    is_descendant: bool | None = None,
) -> dict[str, Any]:
    """Inspect OS ptrace privilege posture and return a structured safety verdict."""
    if pid is not None and pid < 1:
        raise ValueError("pid must be >= 1")

    scope = read_ptrace_scope(ptrace_path)
    warnings: list[str] = []

    if scope is None:
        if sys.platform.startswith("linux"):
            warnings.append("Yama ptrace_scope file unavailable; verify permissions before PID attach.")
        else:
            warnings.append(f"ptrace_scope is Linux-only; host OS is {sys.platform}.")
        return {
            "platform": sys.platform,
            "pid": pid,
            "ptrace_scope": None,
            "policy": "platform_default",
            "allowed": True,
            "warnings": warnings,
            "remediation": None,
        }

    privileged = (
        bool(is_privileged)
        if is_privileged is not None
        else (hasattr(os, "geteuid") and os.geteuid() == 0)
    )

    if scope == 0:
        return {
            "platform": sys.platform,
            "pid": pid,
            "ptrace_scope": 0,
            "policy": "classic_same_uid",
            "allowed": True,
            "warnings": warnings,
            "remediation": None,
        }

    if scope == 1:
        allowed = privileged or (pid is None) or (pid == os.getpid()) or bool(is_descendant)
        remediation = (
            None
            if allowed
            else "ptrace_scope=1 allows only child processes; attach from parent or grant CAP_SYS_PTRACE."
        )
        if not allowed:
            warnings.append(remediation)
        return {
            "platform": sys.platform,
            "pid": pid,
            "ptrace_scope": 1,
            "policy": "restricted_descendant",
            "allowed": allowed,
            "warnings": warnings,
            "remediation": remediation,
        }

    if scope == 2:
        remediation = (
            None if privileged else "ptrace_scope=2 requires root or CAP_SYS_PTRACE to attach."
        )
        if not privileged:
            warnings.append(remediation)
        return {
            "platform": sys.platform,
            "pid": pid,
            "ptrace_scope": 2,
            "policy": "admin_only",
            "allowed": privileged,
            "warnings": warnings,
            "remediation": remediation,
        }

    remediation = f"ptrace_scope={scope} disables ptrace attachment system-wide."
    warnings.append(remediation)
    return {
        "platform": sys.platform,
        "pid": pid,
        "ptrace_scope": scope,
        "policy": "disabled",
        "allowed": False,
        "warnings": warnings,
        "remediation": remediation,
    }


def ensure_attach_allowed(
    pid: int | None = None,
    ptrace_path: str | Path = DEFAULT_PTRACE_SCOPE_PATH,
    is_privileged: bool | None = None,
    is_descendant: bool | None = None,
) -> dict[str, Any]:
    """Check ptrace_scope and raise SecurityGuardError if attachment is blocked."""
    verdict = check_ptrace_scope(
        pid=pid,
        ptrace_path=ptrace_path,
        is_privileged=is_privileged,
        is_descendant=is_descendant,
    )
    if not verdict["allowed"]:
        raise SecurityGuardError(verdict["remediation"] or "Profiler attachment denied by ptrace_scope")
    return verdict


def release_tachyon_monitoring_tools() -> list[int]:
    """Safely clear and free any leftover TachyonPulse sys.monitoring tool IDs (1..5)."""
    released: list[int] = []
    no_events = sys.monitoring.events.NO_EVENTS
    for tool_id in (1, 2, 3, 4, 5):
        name = sys.monitoring.get_tool(tool_id)
        if isinstance(name, str) and name.startswith("tachyonpulse"):
            try:
                sys.monitoring.set_events(tool_id, no_events)
            finally:
                sys.monitoring.free_tool_id(tool_id)
                released.append(tool_id)
    return released


async def safe_detach_hook(
    target: Any,
    sweep_monitoring_tools: bool = True,
) -> dict[str, Any]:
    """Detach hooks/timers safely without propagating teardown errors (NFR-03/NFR-05)."""
    errors: list[str] = []
    if target is not None and hasattr(target, "stop"):
        try:
            res = target.stop()
            if inspect.isawaitable(res):
                await res
        except Exception as exc:  # noqa: BLE001 - shutdown detachment must not crash caller
            errors.append(f"{type(exc).__name__}:{exc}")

    freed_tool_ids: list[int] = []
    if sweep_monitoring_tools:
        try:
            freed_tool_ids = release_tachyon_monitoring_tools()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}:{exc}")

    return {
        "detached": len(errors) == 0,
        "freed_tool_ids": freed_tool_ids,
        "errors": errors,
    }
