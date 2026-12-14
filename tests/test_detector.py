from src.allocator import ResourceAllocator
from src.detector import DeadlockDetector
from src.process import ProcessState
from src.recovery import DeadlockRecovery


def build_demo_scenario() -> ResourceAllocator:
    allocator = ResourceAllocator()
    for pid in ("P1", "P2", "P3"):
        allocator.create_process(pid)
    for rid in ("R1", "R2", "R3"):
        allocator.create_resource(rid)

    allocator.request_resource("P1", "R1")
    allocator.request_resource("P2", "R2")
    allocator.request_resource("P3", "R3")
    allocator.request_resource("P1", "R2")
    allocator.request_resource("P2", "R1")
    return allocator


def test_no_deadlock_on_linear_wait_chain() -> None:
    allocator = ResourceAllocator()
    allocator.create_process("P1")
    allocator.create_process("P2")
    allocator.create_resource("R1")

    allocator.request_resource("P1", "R1")
    allocator.request_resource("P2", "R1")

    result = DeadlockDetector().detect(allocator)
    assert result.has_deadlock is False
    assert result.deadlocked_processes == set()
    assert result.blocked_processes == {"P2"}


def test_demo_scenario_detects_p1_and_p2_deadlock() -> None:
    allocator = build_demo_scenario()
    result = DeadlockDetector().detect(allocator)

    assert result.has_deadlock is True
    assert result.deadlocked_processes == {"P1", "P2"}
    assert result.deadlocked_resources == {"R1", "R2"}
    assert "P3" not in result.deadlocked_processes


def test_distinguishes_deadlocked_vs_indirectly_blocked_process() -> None:
    allocator = build_demo_scenario()
    allocator.create_process("P4")
    allocator.request_resource("P4", "R1")

    result = DeadlockDetector().detect(allocator)
    assert result.deadlocked_processes == {"P1", "P2"}
    assert result.blocked_processes == {"P4"}


def test_recovery_by_terminating_p2_unblocks_p1() -> None:
    allocator = build_demo_scenario()
    recovery = DeadlockRecovery()

    report = recovery.terminate_process(allocator, "P2")

    assert report.deadlock_resolved is True
    assert "P2" not in allocator.processes
    assert allocator.resources["R2"].holder == "P1"
    assert allocator.processes["P1"].held_resources == {"R1", "R2"}
    assert allocator.processes["P1"].state == ProcessState.ACTIVE


def test_recovery_by_resource_preemption() -> None:
    allocator = build_demo_scenario()
    recovery = DeadlockRecovery()

    report = recovery.preempt_resource(allocator, "R1")

    assert report.deadlock_resolved is True
    assert allocator.resources["R1"].holder == "P2"
    assert allocator.processes["P2"].held_resources == {"R1", "R2"}
    assert allocator.processes["P2"].state == ProcessState.ACTIVE
    assert allocator.processes["P1"].state == ProcessState.WAITING
