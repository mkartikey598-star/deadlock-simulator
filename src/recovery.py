from dataclasses import dataclass
from typing import List, Optional

from src.allocator import ResourceAllocator
from src.detector import DeadlockDetector


@dataclass
class RecoveryReport:
    strategy: str
    target: str
    messages: List[str]
    deadlock_resolved: bool


class DeadlockRecovery:
    def __init__(self, detector: Optional[DeadlockDetector] = None) -> None:
        self.detector = detector or DeadlockDetector()

    def terminate_process(
        self, allocator: ResourceAllocator, pid: str
    ) -> RecoveryReport:
        if pid not in allocator.processes:
            raise KeyError(f"Process '{pid}' does not exist.")

        held = sorted(allocator.processes[pid].held_resources)
        cascade_logs = allocator.remove_process(pid)

        messages = [
            f"Recovery (Termination): Terminated process {pid} "
            f"(released {', '.join(held) if held else 'no resources'})."
        ]
        messages.extend(cascade_logs)

        post_check = self.detector.detect(allocator)
        if post_check.has_deadlock:
            messages.append(
                f"Warning: Deadlock still persists among {sorted(post_check.deadlocked_processes)}."
            )
        else:
            messages.append("Deadlock resolved. System is now in a safe/non-deadlocked state.")

        return RecoveryReport(
            strategy="Process Termination",
            target=pid,
            messages=messages,
            deadlock_resolved=not post_check.has_deadlock,
        )

    def preempt_resource(
        self, allocator: ResourceAllocator, rid: str
    ) -> RecoveryReport:
        if rid not in allocator.resources:
            raise KeyError(f"Resource '{rid}' does not exist.")

        resource = allocator.resources[rid]
        if resource.is_available or resource.holder is None:
            raise RuntimeError(f"Resource '{rid}' is currently unallocated; nothing to preempt.")

        previous_holder = resource.holder
        release_logs = allocator.release_resource(previous_holder, rid)

        messages = [
            f"Recovery (Preemption): Preempted {rid} from {previous_holder}."
        ]
        messages.extend(release_logs)

        post_check = self.detector.detect(allocator)
        if post_check.has_deadlock:
            messages.append(
                f"Warning: Deadlock still persists among {sorted(post_check.deadlocked_processes)}."
            )
        else:
            messages.append("Deadlock resolved. System is now in a safe/non-deadlocked state.")

        return RecoveryReport(
            strategy="Resource Preemption",
            target=f"{rid} (from {previous_holder})",
            messages=messages,
            deadlock_resolved=not post_check.has_deadlock,
        )

    def auto_recover(self, allocator: ResourceAllocator) -> RecoveryReport:
        detection = self.detector.detect(allocator)
        if not detection.has_deadlock:
            return RecoveryReport(
                strategy="None",
                target="None",
                messages=["No deadlock detected; no recovery action required."],
                deadlock_resolved=True,
            )

        victim_pid = min(
            detection.deadlocked_processes,
            key=lambda pid: (len(allocator.processes[pid].held_resources), -int(pid[1:]) if pid[1:].isdigit() else 0),
        )
        return self.terminate_process(allocator, victim_pid)
