"""
State machine and thread-safe controller for streaming extractions.
Provides Pause, Resume, and Cancel coordination across worker threads.
"""

import threading
from typing import Optional


class StreamController:
    """
    Coordinates pause, resume, and cancellation across parallel extraction threads.
    Thread-safe and lightweight.
    """

    def __init__(self):
        self._pause_event = threading.Event()
        self._pause_event.set()  # Initially unpaused (running)
        self._cancel_flag = threading.Event()
        self._lock = threading.Lock()
        self._status = "idle"  # idle | running | paused | cancelled | completed | failed

    @property
    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_flag.is_set()

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    def set_status(self, new_status: str) -> None:
        with self._lock:
            self._status = new_status

    def pause(self) -> None:
        """Pause worker threads on next chunk boundary."""
        with self._lock:
            self._pause_event.clear()
            self._status = "paused"

    def resume(self) -> None:
        """Resume paused worker threads."""
        with self._lock:
            self._pause_event.set()
            self._status = "running"

    def cancel(self) -> None:
        """Signal all workers to abort immediately."""
        with self._lock:
            self._cancel_flag.set()
            # Must unpause so any waiting threads wake up and see cancel flag
            self._pause_event.set()
            self._status = "cancelled"

    def start(self) -> None:
        """Reset state and mark extraction running."""
        with self._lock:
            self._pause_event.set()
            self._cancel_flag.clear()
            self._status = "running"

    def reset(self) -> None:
        """Reset controller to clean idle state."""
        with self._lock:
            self._pause_event.set()
            self._cancel_flag.clear()
            self._status = "idle"

    def check_and_wait(self) -> bool:
        """
        Called by worker threads before and after reading chunks.
        Blocks while paused.
        Returns True if worker should continue, False if extraction was cancelled.
        """
        if self._cancel_flag.is_set():
            return False

        # Blocks here until resumed or cancelled
        self._pause_event.wait()

        return not self._cancel_flag.is_set()
