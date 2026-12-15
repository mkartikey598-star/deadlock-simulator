# Deadlock Detection & Resource Allocation Simulator

An Operating Systems project on **deadlocks**: how they form, how an OS can
detect them, and how it can recover or prevent them.

It has two parts that work together:

- **`deadlock.sh`**: a Bash program that creates a *real* deadlock between
  real OS processes, detects it, and recovers from it.
- **The simulator GUI** (`src/`, Python): a live Resource Allocation Graph
  (RAG). You can build scenarios by hand, or press **Run Bash Demo** to watch
  `deadlock.sh` play out on the graph as it runs.

## The Bash program: `deadlock.sh`

```bash
./deadlock.sh            # 2 processes deadlock, then get detected and recovered
./deadlock.sh -n 4       # a ring of 4 processes
./deadlock.sh -n 3 -o    # ordered locking: prevention, no deadlock forms
./deadlock.sh -v P1      # choose which process gets killed during recovery
./deadlock.sh -h         # all options
```

What it does, step by step:

1. **Setup.** Starts `n` background Bash processes (`&`), each with its own
   PID. Each resource is a lock made with `mkdir`, which creates the directory
   or fails in one atomic step, so only one process can hold a lock.
2. **Run.** Process `Pi` locks `Ri`, holds it, then asks for `R(i+1)`. The
   last one asks for `R1`, which closes the circle. All four Coffman
   conditions now hold (mutual exclusion, hold and wait, no preemption,
   circular wait), and every process is stuck.
3. **Detect.** The script builds the wait-for graph from what each process is
   waiting for and who owns each lock, then follows it until it loops back:
   `P1 -> R2 -> P2 -> R1 -> P1`.
4. **Recover.** It `kill -9`s one process in the cycle. The OS does not free
   a `mkdir` lock when its owner dies (unlike `flock`), so the script also
   removes the stale lock. The other processes then finish.

With `-o`, every process locks the lower-numbered resource first. A circular
wait becomes impossible, so the deadlock never forms (**prevention**).

It runs in any Bash: Linux, macOS, WSL, or Git Bash on Windows.

## The simulator GUI

```bash
python -m venv .venv
.venv/Scripts/activate          # Windows; on Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python src/main.py
```

- **Load Demo Scenario**: a preset two-process deadlock.
- **Panels 1–4**: create processes and resources, request and release, and
  recover by killing a process or preempting a resource.
- **Detect Deadlock / Auto-Recover**: run cycle detection on the graph.
- **Panel 5, Run Bash Demo**: runs `deadlock.sh` and replays what its real
  processes do on the graph. When Bash reports the deadlock, the Python
  detector checks the same graph and the log says whether they agree.

On Windows the GUI finds Git Bash automatically. Set `DEADLOCK_BASH` to a
`bash` path to use a different one.

### How the two talk

Run with `-e`, `deadlock.sh` also prints machine-readable lines such as
`EVENT REQUEST P1 R2` or `EVENT KILL P2`. `src/bash_bridge.py` turns those
into calls on the Python model, which redraws the graph.

## Tests

```bash
pytest
```

`tests/test_bash_bridge.py` runs the real script (circular and ordered
modes) and checks that the Python model ends up agreeing with it. Those tests
are skipped where no Bash is installed.

## Project layout

```
deadlock.sh          Bash program: real processes, real locks
src/main.py          Tkinter GUI
src/bash_bridge.py   runs deadlock.sh, applies its EVENT lines
src/allocator.py     processes, resources, request/release
src/detector.py      builds the RAG, finds cycles
src/recovery.py      termination and preemption
src/visualizer.py    draws the RAG with matplotlib
tests/               pytest suite
```
