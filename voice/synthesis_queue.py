"""Cancellable speech work, coalescing already waiting sentences without delaying onset."""

from __future__ import annotations

import threading
from collections import deque

from .text_chunker import WORD_RE


class SynthesisQueue:
    def __init__(self, *, adaptive: bool = False, max_chars: int = 240, max_words: int = 55):
        self.adaptive = adaptive
        self.max_chars, self.max_words = max_chars, max_words
        self._condition = threading.Condition()
        self._tasks: deque[dict] = deque()
        self._closed = False
        # Request IDs increase for the lifetime of this worker. A cutoff also
        # rejects late producer commands without retaining canceled IDs forever.
        self._canceled_through = 0
        self._started_id = None
        self._current_id = None
        self._current_cancel = None

    def put(self, task: dict) -> None:
        with self._condition:
            if not self._closed and int(task["request_id"]) > self._canceled_through:
                self._tasks.append(dict(task))
                self._condition.notify()

    def canceled(self, request_id: int) -> bool:
        with self._condition:
            return self._closed or request_id <= self._canceled_through

    def cancel(self, request_id: int) -> None:
        with self._condition:
            self._canceled_through = max(self._canceled_through, request_id)
            self._tasks = deque(
                task for task in self._tasks if int(task["request_id"]) > self._canceled_through
            )
            if self._current_id is not None and self._current_id <= self._canceled_through:
                self._current_cancel.set()
            self._condition.notify_all()

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._tasks.clear()
            if self._current_cancel is not None:
                self._current_cancel.set()
            self._condition.notify_all()

    def complete(self, request_id: int, cancel: threading.Event) -> None:
        with self._condition:
            if self._current_id == request_id and self._current_cancel is cancel:
                self._current_id = self._current_cancel = None

    def get(self) -> tuple[dict, threading.Event | None] | None:
        with self._condition:
            self._condition.wait_for(lambda: self._closed or bool(self._tasks))
            if self._closed:
                return None
            task = self._tasks.popleft()
            request_id = int(task["request_id"])
            if task["kind"] == "finish":
                if self._started_id == request_id:
                    self._started_id = None
                return task, None
            count = 1
            if self.adaptive and self._started_id == request_id:
                while self._tasks:
                    following = self._tasks[0]
                    if following["kind"] != "synthesize" or following["request_id"] != request_id:
                        break
                    joined = f"{task['text']} {following['text']}"
                    if (
                        len(joined) > self.max_chars
                        or len(WORD_RE.findall(joined)) > self.max_words
                    ):
                        break
                    self._tasks.popleft()
                    task["text"] = joined
                    task["pause_after_ms"] = following.get("pause_after_ms", 0)
                    count += 1
            task["batched_chunks"] = count
            self._started_id = self._current_id = request_id
            cancel = self._current_cancel = threading.Event()
            return task, cancel
