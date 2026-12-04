"""Compact process-wide activity, independent of retained execution history."""
from datetime import datetime, timezone
from threading import RLock


class JobActivity:
    def __init__(self):
        self.lock = RLock()
        self.active = set()
        self.files_waiting = None
        self.idle_since = None
        self.revision = 0

    def _changed(self):
        self.revision += 1
        busy = self.files_waiting is None or self.files_waiting or bool(self.active)
        if busy:
            self.idle_since = None
        elif self.idle_since is None:
            self.idle_since = datetime.now(timezone.utc).isoformat()

    def job(self, identity, running):
        with self.lock:
            if running:
                self.active.add(identity)
            else:
                self.active.discard(identity)
            self._changed()

    def files(self, waiting):
        with self.lock:
            if self.files_waiting != waiting:
                self.files_waiting = waiting
                self._changed()

    def snapshot(self, blocked=False):
        with self.lock:
            if blocked:
                self.idle_since = None
            elif self.files_waiting is not None and not self.files_waiting and not self.active:
                if self.idle_since is None:
                    self._changed()
            busy = None if blocked or self.files_waiting is None else bool(self.files_waiting or self.active)
            return {"jobs_busy": busy, "idle_since": self.idle_since if busy is False else None}
