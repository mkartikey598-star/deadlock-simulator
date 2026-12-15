"""Runs deadlock.sh and replays its EVENT lines on the Python model.

deadlock.sh does the real work: real background processes and real locks.
With -e it also prints lines like "EVENT REQUEST P1 R2". This module finds a
Bash to run it with and turns those lines into allocator calls, so the GUI's
resource allocation graph shows what the Bash processes are doing.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from src.allocator import ResourceAllocator
from src.detector import DeadlockDetector

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_NAME = "deadlock.sh"


def find_bash() -> Optional[str]:
    """Return a Bash executable, or None.

    Set DEADLOCK_BASH to override. On Windows, Git Bash is preferred over
    C:\\Windows\\System32\\bash.exe (WSL), which also works but starts slower.
    """
    override = os.environ.get("DEADLOCK_BASH")
    if override:
        return override

    if sys.platform == "win32":
        candidates: List[Path] = []
        git = shutil.which("git")
        if git:
            git_dir = Path(git).resolve().parent
            for root in (git_dir.parent, git_dir.parent.parent):
                candidates.append(root / "bin" / "bash.exe")
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                candidates.append(Path(base) / "Git" / "bin" / "bash.exe")
                candidates.append(Path(base) / "Programs" / "Git" / "bin" / "bash.exe")
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)

    return shutil.which("bash")


def build_command(bash: str, processes: int, ordered: bool, step: float) -> List[str]:
    # A relative script path works for Git Bash and WSL alike, because the
    # process is started with cwd=PROJECT_ROOT.
    cmd = [bash, SCRIPT_NAME, "-e", "-n", str(processes), "-s", str(step)]
    if ordered:
        cmd.append("-o")
    return cmd


def start(processes: int = 2, ordered: bool = False, step: float = 1.0) -> subprocess.Popen:
    bash = find_bash()
    if bash is None:
        raise FileNotFoundError(
            "No Bash found. Install Git for Windows (Git Bash) or WSL, "
            "or set DEADLOCK_BASH to the path of bash."
        )
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    return subprocess.Popen(
        build_command(bash, processes, ordered, step),
        cwd=PROJECT_ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=flags,
    )


def apply_event(
    line: str, allocator: ResourceAllocator, detector: DeadlockDetector
) -> List[str]:
    """Apply one "EVENT ..." line to the model. Returns messages for the log.

    The Bash side prints REQUEST before it tries a lock and RELEASE before it
    frees one, so the events arrive in an order the allocator can follow.
    When the allocator has already handed a freed resource to its waiter, the
    matching GRANT from Bash is just a confirmation and is skipped.
    """
    parts = line.split()
    if len(parts) < 2 or parts[0] != "EVENT":
        return []
    kind, args = parts[1], parts[2:]

    if kind == "RESOURCE":
        if args[0] not in allocator.resources:
            allocator.create_resource(args[0])
        return []

    if kind == "PROCESS":
        pid, os_pid = args[0], args[1]
        if pid not in allocator.processes:
            allocator.create_process(pid)
        return [f"{pid} is a real OS process: PID {os_pid}"]

    if kind in ("REQUEST", "GRANT"):
        pid, rid = args
        proc = allocator.processes.get(pid)
        if proc is None or rid in proc.held_resources or proc.requested_resource == rid:
            return []
        _, msg = allocator.request_resource(pid, rid)
        return [msg]

    if kind == "RELEASE":
        pid, rid = args
        proc = allocator.processes.get(pid)
        if proc is None or rid not in proc.held_resources:
            return []
        return allocator.release_resource(pid, rid)

    if kind in ("KILL", "EXIT"):
        pid = args[0]
        if pid not in allocator.processes:
            return []
        logs = allocator.remove_process(pid)
        verb = "was killed (kill -9)" if kind == "KILL" else "exited"
        return [f"{pid} {verb}."] + logs

    if kind == "DEADLOCK":
        bash_set = set(args)
        result = detector.detect(allocator)
        cycles = "; ".join(result.format_cycles()) or "none"
        if result.deadlocked_processes == bash_set:
            verdict = "agrees"
        else:
            verdict = f"DISAGREES (Python sees {sorted(result.deadlocked_processes)})"
        return [
            f"[BASH DETECTED DEADLOCK] {', '.join(sorted(bash_set))}",
            f"  Python detector on the same graph {verdict}: {cycles}",
        ]

    if kind == "DONE":
        return ["Bash demo finished."]

    return []
