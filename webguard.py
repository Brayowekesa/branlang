# webguard.py - protection for a web IDE that other people can reach (roadmap M3).
# Used by app.py in safe mode only; `python app.py` on your own machine is not limited.
# Standard library only.
#
#   RunSlots      at most N programs run at the same time; the rest wait a little, then get "busy"
#   RateLimiter   at most N requests per minute from one visitor (token bucket per IP address)
#   OpenRequests  at most N requests open at the same time per visitor
#   Once          wraps a function so that only its first call runs (giving back a run slot exactly once)
import threading
import time


class RunSlots:
    """A fixed number of slots for running programs at the same time."""

    def __init__(self, count, wait_seconds=3.0):
        self.count = max(1, int(count))
        self.wait_seconds = wait_seconds
        self._slots = threading.BoundedSemaphore(self.count)

    def acquire(self):
        """True when a slot was free within wait_seconds. Call release() afterwards."""
        return self._slots.acquire(timeout=self.wait_seconds)

    def release(self):
        self._slots.release()


class RateLimiter:
    """Allows `per_minute` requests a minute per key (an IP address), with short bursts of up to `burst`."""

    def __init__(self, per_minute, burst=None, clock=time.monotonic):
        self.rate = max(0.001, float(per_minute)) / 60.0        # tokens added per second
        self.burst = float(burst if burst is not None else max(1, per_minute))
        self.clock = clock
        self._buckets = {}                                      # key -> (tokens, last time)
        self._lock = threading.Lock()

    def check(self, key):
        """(allowed, seconds_to_wait). Each allowed call uses one token."""
        now = self.clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (self.burst, now))
            tokens = min(self.burst, tokens + (now - last) * self.rate)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                allowed, wait = True, 0
            else:
                self._buckets[key] = (tokens, now)
                allowed, wait = False, int((1 - tokens) / self.rate) + 1
            if len(self._buckets) > 10_000:
                self._forget_full_buckets(now)
        return allowed, wait

    def _forget_full_buckets(self, now):
        """Drop visitors whose bucket has refilled: they are the same as new visitors."""
        full = [k for k, (t, last) in self._buckets.items()
                if t + (now - last) * self.rate >= self.burst]
        for key in full:
            del self._buckets[key]


class OpenRequests:
    """At most `per_key` requests open at the same time per key (a visitor's address)."""

    def __init__(self, per_key):
        self.per_key = max(1, int(per_key))
        self._open = {}
        self._lock = threading.Lock()

    def acquire(self, key):
        """True when this visitor may open one more request. Call release(key) when it ends."""
        with self._lock:
            count = self._open.get(key, 0)
            if count >= self.per_key:
                return False
            self._open[key] = count + 1
            return True

    def release(self, key):
        with self._lock:
            count = self._open.get(key, 0) - 1
            if count > 0:
                self._open[key] = count
            else:
                self._open.pop(key, None)


class Once:
    """Wraps fn so that only the first call runs it; later calls do nothing. Thread-safe."""

    def __init__(self, fn):
        self._fn = fn
        self._lock = threading.Lock()

    def __call__(self):
        with self._lock:
            fn, self._fn = self._fn, None
        if fn is not None:
            fn()
