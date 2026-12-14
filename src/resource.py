from collections import deque
from typing import Deque, List, Optional


class Resource:
    def __init__(self, rid: str) -> None:
        if not rid or not rid.strip():
            raise ValueError("Resource ID cannot be empty.")
        self.rid: str = rid.strip()
        self.holder: Optional[str] = None
        self.wait_queue: Deque[str] = deque()

    @property
    def is_available(self) -> bool:
        return self.holder is None

    def allocate_to(self, pid: str) -> None:
        if not self.is_available:
            raise RuntimeError(
                f"Resource {self.rid} is already held by {self.holder}; cannot allocate to {pid}."
            )
        if pid in self.wait_queue:
            self.wait_queue.remove(pid)
        self.holder = pid

    def enqueue_waiter(self, pid: str) -> None:
        if self.holder == pid:
            raise ValueError(f"Process {pid} already holds {self.rid}.")
        if pid not in self.wait_queue:
            self.wait_queue.append(pid)

    def remove_waiter(self, pid: str) -> None:
        if pid in self.wait_queue:
            self.wait_queue.remove(pid)

    def release(self) -> Optional[str]:
        previous_holder = self.holder
        self.holder = None
        return previous_holder

    def pop_next_waiter(self) -> Optional[str]:
        return self.wait_queue.popleft() if self.wait_queue else None

    def get_waiters(self) -> List[str]:
        return list(self.wait_queue)

    def __repr__(self) -> str:
        return (
            f"Resource(rid={self.rid!r}, holder={self.holder!r}, "
            f"wait_queue={list(self.wait_queue)})"
        )
