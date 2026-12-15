import subprocess

import pytest

from src import bash_bridge
from src.allocator import ResourceAllocator
from src.detector import DeadlockDetector

BASH = bash_bridge.find_bash()
pytestmark = pytest.mark.skipif(BASH is None, reason="bash is not installed")


def run_script(processes: int, ordered: bool):
    cmd = bash_bridge.build_command(BASH, processes, ordered, step=0.2)
    out = subprocess.run(
        cmd,
        cwd=bash_bridge.PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stdout + out.stderr

    allocator = ResourceAllocator()
    detector = DeadlockDetector()
    events, logs = [], []
    for line in out.stdout.splitlines():
        if line.startswith("EVENT "):
            events.append(line.split()[1])
            logs += bash_bridge.apply_event(line, allocator, detector)
    return events, logs, allocator


@pytest.mark.parametrize("processes", [2, 4])
def test_circular_mode_deadlocks_and_recovers(processes):
    events, logs, allocator = run_script(processes, ordered=False)

    assert "DEADLOCK" in events
    assert events.count("KILL") == 1
    assert events.count("EXIT") == processes - 1
    assert events[-1] == "DONE"
    assert any("Python detector on the same graph agrees" in m for m in logs)
    # Everyone left: one was killed, the rest finished and released everything.
    assert allocator.processes == {}
    assert all(r.is_available for r in allocator.resources.values())


def test_ordered_mode_never_deadlocks():
    events, _, allocator = run_script(3, ordered=True)

    assert "DEADLOCK" not in events
    assert "KILL" not in events
    assert events.count("EXIT") == 3
    assert allocator.processes == {}


def test_apply_event_ignores_other_lines():
    allocator = ResourceAllocator()
    assert bash_bridge.apply_event("  P1 locked R1", allocator, DeadlockDetector()) == []
