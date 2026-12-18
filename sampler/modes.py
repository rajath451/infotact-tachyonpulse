"""Sampling mode selection for the TachyonPulse sampler."""
from enum import Enum

# Verify with: python3.15 -m profiling.sampling attach --help
FLAG_MODE = "--mode"
FLAG_ALL_THREADS = "-a"


class SamplingMode(str, Enum):
    WALL = "wall"            # wall-clock time, includes waiting/idle
    CPU = "cpu"              # only while the thread is on CPU
    GIL = "gil"              # only threads holding the GIL
    EXCEPTION = "exception"  # only threads handling an exception


DEFAULT_MODE = SamplingMode.WALL


def parse_mode(value):
    """Convert a string like 'cpu' into a SamplingMode, with a clear error."""
    try:
        return SamplingMode(value.lower())
    except ValueError:
        valid = ", ".join(m.value for m in SamplingMode)
        raise ValueError(f"Invalid mode '{value}'. Choose one of: {valid}")


def mode_flags(mode=DEFAULT_MODE, all_threads=False):
    """Return the Tachyon CLI flags for the chosen mode and thread scope."""
    flags = [FLAG_MODE, SamplingMode(mode).value]
    if all_threads:
        flags.append(FLAG_ALL_THREADS)
    return flags
FLAG_ASYNC_AWARE = "--async-aware"
FLAG_ASYNC_MODE = "--async-mode"
ASYNC_MODES = ("running", "all")


def async_flags(async_aware=False, async_mode="running"):
    """Flags for asyncio task-aware sampling (empty list when disabled)."""
    if not async_aware:
        return []
    if async_mode not in ASYNC_MODES:
        raise ValueError(f"Invalid async mode '{async_mode}'. Choose: running, all")
    return [FLAG_ASYNC_AWARE, FLAG_ASYNC_MODE, async_mode]