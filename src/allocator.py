from typing import Dict, List, Optional, Tuple

from src.process import Process, ProcessState
from src.resource import Resource


class ResourceAllocator:
    def __init__(self) -> None:
        self.processes: Dict[str, Process] = {}
        self.resources: Dict[str, Resource] = {}
        self._process_counter: int = 1
        self._resource_counter: int = 1

    def next_process_id(self) -> str:
        while f"P{self._process_counter}" in self.processes:
            self._process_counter += 1
        return f"P{self._process_counter}"

    def next_resource_id(self) -> str:
        while f"R{self._resource_counter}" in self.resources:
            self._resource_counter += 1
        return f"R{self._resource_counter}"

    def reset(self) -> None:
        self.processes.clear()
        self.resources.clear()
        self._process_counter = 1
        self._resource_counter = 1

    def create_process(self, pid: Optional[str] = None) -> Process:
        pid = pid.strip() if pid else self.next_process_id()
        if not pid:
            raise ValueError("Process ID cannot be empty.")
        if pid in self.processes:
            raise ValueError(f"Process '{pid}' already exists.")

        process = Process(pid)
        self.processes[pid] = process
        return process

    def remove_process(self, pid: str) -> List[str]:
        process = self._get_process(pid)
        logs: List[str] = []

        if process.requested_resource:
            req_res = self.resources.get(process.requested_resource)
            if req_res:
                req_res.remove_waiter(pid)

        released_rids = sorted(process.terminate())
        del self.processes[pid]

        for rid in released_rids:
            resource = self.resources.get(rid)
            if resource:
                resource.release()
                grant_msg = self._assign_to_next_waiter(resource)
                if grant_msg:
                    logs.append(grant_msg)

        return logs

    def create_resource(self, rid: Optional[str] = None) -> Resource:
        rid = rid.strip() if rid else self.next_resource_id()
        if not rid:
            raise ValueError("Resource ID cannot be empty.")
        if rid in self.resources:
            raise ValueError(f"Resource '{rid}' already exists.")

        resource = Resource(rid)
        self.resources[rid] = resource
        return resource

    def remove_resource(self, rid: str) -> None:
        resource = self._get_resource(rid)
        if not resource.is_available:
            raise RuntimeError(
                f"Cannot remove resource '{rid}' while allocated to '{resource.holder}'."
            )
        if resource.wait_queue:
            raise RuntimeError(
                f"Cannot remove resource '{rid}' while processes are waiting for it."
            )
        del self.resources[rid]

    def request_resource(self, pid: str, rid: str) -> Tuple[bool, str]:
        process = self._get_process(pid)
        resource = self._get_resource(rid)

        if process.state == ProcessState.TERMINATED:
            raise RuntimeError(f"Process '{pid}' is terminated.")
        if rid in process.held_resources:
            raise ValueError(f"Process '{pid}' already holds resource '{rid}'.")
        if process.requested_resource is not None:
            raise RuntimeError(
                f"Process '{pid}' is already waiting for '{process.requested_resource}'."
            )

        if resource.is_available:
            resource.allocate_to(pid)
            process.grant_resource(rid)
            return True, f"Allocated {rid} to {pid}."

        process.request_resource(rid)
        resource.enqueue_waiter(pid)
        return (
            False,
            f"{pid} requested {rid} (held by {resource.holder}) -> {pid} is now WAITING.",
        )

    def release_resource(self, pid: str, rid: str) -> List[str]:
        process = self._get_process(pid)
        resource = self._get_resource(rid)

        if resource.holder != pid or rid not in process.held_resources:
            raise ValueError(f"Process '{pid}' does not hold resource '{rid}'.")

        process.release_resource(rid)
        resource.release()

        logs = [f"{pid} released {rid}."]
        grant_msg = self._assign_to_next_waiter(resource)
        if grant_msg:
            logs.append(grant_msg)
        return logs

    def _assign_to_next_waiter(self, resource: Resource) -> Optional[str]:
        while resource.wait_queue:
            next_pid = resource.pop_next_waiter()
            if next_pid and next_pid in self.processes:
                next_proc = self.processes[next_pid]
                if next_proc.state != ProcessState.TERMINATED:
                    resource.allocate_to(next_pid)
                    next_proc.grant_resource(resource.rid)
                    return (
                        f"{resource.rid} became free and was granted to waiting process {next_pid}."
                    )
        return None

    def get_active_processes(self) -> List[Process]:
        return [
            p for p in self.processes.values() if p.state != ProcessState.TERMINATED
        ]

    def get_all_resources(self) -> List[Resource]:
        return list(self.resources.values())

    def _get_process(self, pid: str) -> Process:
        if pid not in self.processes:
            raise KeyError(f"Process '{pid}' does not exist.")
        return self.processes[pid]

    def _get_resource(self, rid: str) -> Resource:
        if rid not in self.resources:
            raise KeyError(f"Resource '{rid}' does not exist.")
        return self.resources[rid]
