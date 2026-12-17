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