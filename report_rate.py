"""Bounded rolling input-rate and inter-report gap diagnostics (MIT)."""
from collections import deque
from statistics import median
import threading
import time


class ReportRate:
    def __init__(self, window=5.0, clock=time.monotonic):
        self.window, self.clock = window, clock
        self._lock = threading.Lock()
        self._times = deque(maxlen=4096)

    def reset(self):
        with self._lock:
            self._times.clear()

    def observe(self):
        now = self.clock()
        with self._lock:
            self._times.append(now)
            self._prune(now)

    def _prune(self, now):
        while self._times and self._times[0] < now - self.window:
            self._times.popleft()

    def snapshot(self):
        with self._lock:
            now = self.clock()
            self._prune(now)
            samples = list(self._times)
        if len(samples) < 2:
            return 0.0, 0.0, 0.0
        span = samples[-1] - samples[0]
        if span <= 0:
            return 0.0, 0.0, 0.0
        gaps = sorted((b - a) * 1000 for a, b in zip(samples[:-1], samples[1:], strict=True))
        typical = median(gaps)
        age = max(0.0, now - samples[-1])
        rate = 0.0 if age > max(0.25, 4 * typical / 1000) else (len(samples) - 1) / max(span, now - samples[0])
        return rate, typical, max(gaps[-1], age * 1000)
