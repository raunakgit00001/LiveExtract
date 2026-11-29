"""
Stream extraction runtime controller.
Supports thread-safe Pause, Resume, and Cancellation across parallel workers.
"""

import threading
import time
from enum import Enum
from typing import Optional


class StreamStatus(Enum):
    IDLE = "idle"
    STREAMING = "streaming"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class StreamController:
    """
    Thread-safe controller shared across StreamClient worker threads.
    Allows desktop UI and CLI signals to pause, resume, or abort streaming instantly.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Unpaused initially
        self._cancel_event = threading.Event()
        self._status = StreamStatus.IDLE
        self._error_message: Optional[str] = None

    @property
    def status(self) -> StreamStatus:
        with self._lock:
            return self._status

    @property
    def is_paused(self) -> bool:
        return not self._pause_event.is_set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    def start(self) -> None:
        with self._lock:
            self._status = StreamStatus.STREAMING
            self._pause_event.set()
            self._cancel_event.clear()
            self._error_message = None

    def pause(self) -> None:
        with self._lock:
            if self._status == StreamStatus.STREAMING:
                self._status = StreamStatus.PAUSED
                self._pause_event.clear()

    def resume(self) -> None:
        with self._lock:
            if self._status == StreamStatus.PAUSED:
                self._status = StreamStatus.STREAMING
                self._pause_event.set()

    def cancel(self) -> None:
        with self._lock:
            self._status = StreamStatus.CANCELLED
            self._cancel_event.set()
            self._pause_event.set()  # Unblock paused threads so they can exit cleanly

    def fail(self, message: str) -> None:
        with self._lock:
            self._status = StreamStatus.FAILED
            self._error_message = message
            self._cancel_event.set()
            self._pause_event.set()

    def set_status(self, status: str) -> None:
        with self._lock:
            for s in StreamStatus:
                if s.value == status:
                    self._status = s
                    break

    def reset(self) -> None:
        with self._lock:
            self._status = StreamStatus.IDLE
            self._pause_event.set()
            self._cancel_event.clear()
            self._error_message = None

    def check_and_wait(self) -> bool:
        """
        Called by worker threads before processing each chunk or file.
        Returns True if execution should continue, or False if cancelled.
        """
        if self._cancel_event.is_set():
            return False

        # If paused, wait until resume() or cancel() is signaled
        while not self._pause_event.is_set():
            if self._cancel_event.is_set():
                return False
            time.sleep(0.05)

        return not self._cancel_event.is_set()
