from enum import Enum
from typing import Optional, Set


class ProcessState(Enum):
    ACTIVE = "ACTIVE"
    WAITING = "WAITING"
    TERMINATED = "TERMINATED"


class Process:
    def __init__(self, pid: str) -> None:
        if not pid or not pid.strip():
            raise ValueError("Process ID cannot be empty.")
        self.pid: str = pid.strip()
        self.state: ProcessState = ProcessState.ACTIVE
        self.held_resources: Set[str] = set()
        self.requested_resource: Optional[str] = None

    def request_resource(self, rid: str) -> None:
        if self.state == ProcessState.TERMINATED:
            raise RuntimeError(f"Terminated process {self.pid} cannot request resources.")
        if self.requested_resource is not None:
            raise RuntimeError(
                f"Process {self.pid} is already waiting for {self.requested_resource}."
            )
        if rid in self.held_resources:
            raise ValueError(f"Process {self.pid} already holds resource {rid}.")
        self.requested_resource = rid
        self.state = ProcessState.WAITING

    def grant_resource(self, rid: str) -> None:
        if self.state == ProcessState.TERMINATED:
            raise RuntimeError(f"Cannot grant resource to terminated process {self.pid}.")
        self.held_resources.add(rid)
        if self.requested_resource == rid:
            self.requested_resource = None
            self.state = ProcessState.ACTIVE

    def release_resource(self, rid: str) -> None:
        if rid not in self.held_resources:
            raise ValueError(f"Process {self.pid} does not hold resource {rid}.")
        self.held_resources.remove(rid)

    def terminate(self) -> Set[str]:
        released = set(self.held_resources)
        self.held_resources.clear()
        self.requested_resource = None
        self.state = ProcessState.TERMINATED
        return released

    def __repr__(self) -> str:
        return (
            f"Process(pid={self.pid!r}, state={self.state.value}, "
            f"held={sorted(self.held_resources)}, req={self.requested_resource!r})"
        )
