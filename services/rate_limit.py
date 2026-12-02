"""Small in-memory sliding-window rate limiter.

This complements (not replaces) the per-account OTP attempt counter in the
database. It resets on restart and is intended for a single-process prototype,
matching the existing login limiter in ``routes/auth.py``.
"""
import threading
import time

_LOCK = threading.Lock()
_BUCKETS = {}


def _prune(entries, now, window):
    cutoff = now - window
    return [stamp for stamp in entries if stamp > cutoff]


def allow(key, limit, window):
    """Record a hit. Return False when the caller is over the limit."""
    now = time.time()
    with _LOCK:
        entries = _prune(_BUCKETS.get(key, []), now, window)
        if len(entries) >= limit:
            _BUCKETS[key] = entries
            return False
        entries.append(now)
        _BUCKETS[key] = entries
        return True


def retry_after(key, window):
    """Approximate seconds until the oldest hit leaves the window."""
    now = time.time()
    with _LOCK:
        entries = _prune(_BUCKETS.get(key, []), now, window)
        _BUCKETS[key] = entries
        if not entries:
            return 0
        return max(1, int(window - (now - entries[0])) + 1)


def reset(key=None):
    """Clear one bucket (or every bucket). Used by tests."""
    with _LOCK:
        if key is None:
            _BUCKETS.clear()
        else:
            _BUCKETS.pop(key, None)
