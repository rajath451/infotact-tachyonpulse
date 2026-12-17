"""Fault-tolerant wrapper around attach_and_sample (NFR-03). Never raises."""
import os
import sys
import time

from sampler.attacher import AttachError, attach_and_sample

STATUS_OK = "ok"
STATUS_EXITED = "target_exited"
STATUS_DENIED = "permission_denied"
STATUS_FAILED = "failed"

PERMISSION_HINTS = ("permission", "ptrace", "sudo", "another user")


def process_alive(pid):
    """True if the process exists. Unknown platforms assume alive."""
    if sys.platform == "win32":
        return True  # os.kill(pid, 0) is NOT safe on Windows
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, but owned by someone else
    except OSError:
        return False
    return True


def is_permission_error(message):
    text = message.lower()
    return any(hint in text for hint in PERMISSION_HINTS)


def _result(status, lines, error, attempts):
    return {"status": status, "lines": lines, "error": error, "attempts": attempts}


def safe_attach_and_sample(pid, retries=2, retry_delay=1.0, **kwargs):
    """Attach and sample with retries. Always returns a result dict:

    {"status": ok | target_exited | permission_denied | failed,
     "lines": [...], "error": str or None, "attempts": int}
    """
    last_error = None
    total_attempts = retries + 1

    for attempt in range(1, total_attempts + 1):
        if not process_alive(pid):
            return _result(STATUS_EXITED, [], "Target process is not running.", attempt)

        try:
            lines = attach_and_sample(pid, **kwargs)
            return _result(STATUS_OK, lines, None, attempt)
        except AttachError as exc:
            last_error = str(exc)
            if is_permission_error(last_error):
                return _result(STATUS_DENIED, [], last_error, attempt)
        except Exception as exc:  # unexpected: report, do not crash the collector
            last_error = f"Unexpected error: {exc}"

        if not process_alive(pid):
            return _result(STATUS_EXITED, [], "Target process exited during sampling.", attempt)
        if attempt < total_attempts:
            time.sleep(retry_delay)

    return _result(STATUS_FAILED, [], last_error, total_attempts)