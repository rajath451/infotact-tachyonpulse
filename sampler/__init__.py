"""Sampler package for TachyonPulse PID profiling, async profiling, and blocker detection."""

from sampler.attacher import AttachError, attach_and_sample, build_command
from sampler.modes import DEFAULT_MODE, SamplingMode, mode_flags, parse_mode
from sampler.permissions import PermissionCheckError, check_permissions

__all__ = [
    "AttachError",
    "DEFAULT_MODE",
    "PermissionCheckError",
    "SamplingMode",
    "attach_and_sample",
    "build_command",
    "check_permissions",
    "mode_flags",
    "parse_mode",
]

# Optional exports from Track A (sanskruti) when merged with async profiler modules.
try:
    from sampler.async_profiler import AsyncStackProfiler, utc_now_iso
    from sampler.blocker_detector import EventLoopBlockerDetector
    from sampler.blocker_hook import CoroBlockerHook
    from sampler.hang_snapshot import HangSnapshotDumper

    __all__.extend([
        "AsyncStackProfiler",
        "CoroBlockerHook",
        "EventLoopBlockerDetector",
        "HangSnapshotDumper",
        "utc_now_iso",
    ])
except ImportError:
    pass
