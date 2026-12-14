import pytest

from src.allocator import ResourceAllocator
from src.process import ProcessState


def test_create_and_auto_increment_ids() -> None:
    allocator = ResourceAllocator()
    p1 = allocator.create_process()
    p2 = allocator.create_process()
    r1 = allocator.create_resource()
    r2 = allocator.create_resource()

    assert p1.pid == "P1"
    assert p2.pid == "P2"
    assert r1.rid == "R1"
    assert r2.rid == "R2"


def test_duplicate_ids_raise_error() -> None:
    allocator = ResourceAllocator()
    allocator.create_process("P1")
    allocator.create_resource("R1")

    with pytest.raises(ValueError):
        allocator.create_process("P1")

    with pytest.raises(ValueError):
        allocator.create_resource("R1")


def test_immediate_allocation_and_blocking_wait_queue() -> None:
    allocator = ResourceAllocator()
    allocator.create_process("P1")
    allocator.create_process("P2")
    allocator.create_resource("R1")

    granted1, _ = allocator.request_resource("P1", "R1")
    assert granted1 is True
    assert allocator.resources["R1"].holder == "P1"
    assert allocator.processes["P1"].state == ProcessState.ACTIVE

    granted2, _ = allocator.request_resource("P2", "R1")
    assert granted2 is False
    assert allocator.processes["P2"].state == ProcessState.WAITING
    assert allocator.processes["P2"].requested_resource == "R1"
    assert allocator.resources["R1"].get_waiters() == ["P2"]


def test_invalid_requests_rejected() -> None:
    allocator = ResourceAllocator()
    allocator.create_process("P1")
    allocator.create_process("P2")
    allocator.create_resource("R1")
    allocator.create_resource("R2")

    allocator.request_resource("P1", "R1")

    with pytest.raises(ValueError):
        allocator.request_resource("P1", "R1")

    allocator.request_resource("P2", "R1")
    with pytest.raises(RuntimeError):
        allocator.request_resource("P2", "R2")


def test_release_triggers_fifo_reallocation() -> None:
    allocator = ResourceAllocator()
    for pid in ("P1", "P2", "P3"):
        allocator.create_process(pid)
    allocator.create_resource("R1")

    allocator.request_resource("P1", "R1")
    allocator.request_resource("P2", "R1")
    allocator.request_resource("P3", "R1")

    allocator.release_resource("P1", "R1")
    assert allocator.resources["R1"].holder == "P2"
    assert allocator.processes["P2"].state == ProcessState.ACTIVE
    assert "R1" in allocator.processes["P2"].held_resources
    assert allocator.resources["R1"].get_waiters() == ["P3"]


def test_cannot_remove_allocated_resource() -> None:
    allocator = ResourceAllocator()
    allocator.create_process("P1")
    allocator.create_resource("R1")
    allocator.request_resource("P1", "R1")

    with pytest.raises(RuntimeError):
        allocator.remove_resource("R1")
