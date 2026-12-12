"""Tiny in-memory session tracker + concurrency gate for the free-tier server.

* online  - browsers that pinged recently (heartbeat); a tab that closes sends an explicit "end"
* active  - answers being generated right now (leases); capped so a 0.1-CPU instance is not swamped
Leases that are never released (client vanished mid-stream) expire on their own.
"""
from __future__ import annotations

import threading
import time
import uuid


class Sessions:
    def __init__(self, max_active: int = 3, online_ttl: float = 90.0, lease_ttl: float = 75.0):
        self.max_active, self.online_ttl, self.lease_ttl = max_active, online_ttl, lease_ttl
        self._seen: dict[str, float] = {}
        self._leases: dict[str, float] = {}
        self._waiting = 0
        self._cv = threading.Condition()

    # -- open browsers ---------------------------------------------------------
    def ping(self, sid: str) -> None:
        if sid:
            with self._cv:
                self._seen[sid[:64]] = time.time()

    def end(self, sid: str) -> None:
        with self._cv:
            self._seen.pop(sid[:64], None)

    # -- in-flight answers -----------------------------------------------------
    def _prune(self) -> None:
        now = time.time()
        for k in [k for k, t in self._seen.items() if now - t > self.online_ttl]:
            del self._seen[k]
        for k in [k for k, t in self._leases.items() if now - t > self.lease_ttl]:
            del self._leases[k]

    def acquire(self, wait: float = 6.0) -> str | None:
        """Wait up to `wait` seconds for a free slot; returns a lease id, or None when the server is full."""
        deadline = time.time() + wait
        with self._cv:
            self._waiting += 1
            try:
                while True:
                    self._prune()
                    if len(self._leases) < self.max_active:
                        lid = uuid.uuid4().hex
                        self._leases[lid] = time.time()
                        return lid
                    left = deadline - time.time()
                    if left <= 0:
                        return None
                    self._cv.wait(timeout=min(left, 1.0))
            finally:
                self._waiting -= 1

    def release(self, lid: str | None) -> None:
        if lid:
            with self._cv:
                self._leases.pop(lid, None)
                self._cv.notify()

    def snapshot(self) -> dict:
        with self._cv:
            self._prune()
            return {"online": len(self._seen), "active": len(self._leases),
                    "max_active": self.max_active, "waiting": self._waiting}
