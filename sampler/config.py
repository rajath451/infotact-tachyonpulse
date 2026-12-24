"""Central sampler configuration: defaults, validation and env overrides."""
import os
from dataclasses import asdict, dataclass, fields

from sampler.modes import ASYNC_MODES, SamplingMode

ENV_PREFIX = "TACHYON_"


class ConfigError(ValueError):
    """Raised when a configuration value is invalid."""


@dataclass
class SamplerConfig:
    # Sampling
    freq: int = 1000              # Hz (FR-02 default)
    duration: float = 10.0        # seconds, for one-shot runs
    mode: str = "wall"
    all_threads: bool = True
    async_aware: bool = False
    async_mode: str = "running"
    # Streaming
    window: int = 2               # seconds per streamed window (FR-06)
    batch_size: int = 1000        # stacks per NDJSON batch
    # Buffering
    buffer_max_items: int = 10000
    buffer_interval: float = 1.0  # seconds between flushes
    # Fault tolerance
    retries: int = 2
    retry_delay: float = 1.0

    def validate(self):
        """Raise ConfigError on bad values. Returns self for chaining."""
        positive = ("freq", "duration", "window", "batch_size",
                    "buffer_max_items", "buffer_interval")
        for name in positive:
            if getattr(self, name) <= 0:
                raise ConfigError(f"{name} must be greater than 0")
        if self.retries < 0 or self.retry_delay < 0:
            raise ConfigError("retries and retry_delay cannot be negative")
        if self.mode not in {m.value for m in SamplingMode}:
            raise ConfigError(f"Invalid mode '{self.mode}'")
        if self.async_mode not in ASYNC_MODES:
            raise ConfigError(f"Invalid async_mode '{self.async_mode}'")
        return self

    def to_dict(self):
        return asdict(self)

    def sample_kwargs(self):
        """Keyword args for safe_attach_and_sample (pid and freq passed separately)."""
        return {
            "mode": self.mode,
            "all_threads": self.all_threads,
            "async_aware": self.async_aware,
            "async_mode": self.async_mode,
            "retries": self.retries,
            "retry_delay": self.retry_delay,
        }


def _convert(raw, default):
    """Convert an env string to the type of `default`."""
    if isinstance(default, bool):
        return raw.strip().lower() in ("1", "true", "yes", "on")
    if isinstance(default, int):
        return int(raw)
    if isinstance(default, float):
        return float(raw)
    return raw.strip()


def from_dict(values):
    """Build a validated config. Unknown keys are rejected, not ignored."""
    known = {f.name for f in fields(SamplerConfig)}
    unknown = set(values) - known
    if unknown:
        raise ConfigError(f"Unknown config keys: {', '.join(sorted(unknown))}")
    return SamplerConfig(**values).validate()


def from_env(environ=None):
    """Read overrides like TACHYON_FREQ=500 from the environment."""
    environ = os.environ if environ is None else environ
    defaults = SamplerConfig()
    values = {}
    for f in fields(SamplerConfig):
        raw = environ.get(ENV_PREFIX + f.name.upper())
        if raw is None:
            continue
        try:
            values[f.name] = _convert(raw, getattr(defaults, f.name))
        except ValueError as exc:
            raise ConfigError(f"Bad value for {ENV_PREFIX}{f.name.upper()}: {raw!r}") from exc
    return from_dict(values)


def make_buffer(config, flush_fn):
    """Create a BatchBuffer from config values."""
    from sampler.batch_buffer import BatchBuffer
    return BatchBuffer(flush_fn, max_items=config.buffer_max_items,
                       interval=config.buffer_interval)