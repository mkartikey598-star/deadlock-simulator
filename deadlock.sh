#!/usr/bin/env bash
#
# deadlock.sh - a real deadlock between real processes, in plain Bash.
#
# Processes: P1..Pn are background Bash processes, each with a real PID.
# Resources: R1..Rn are locks made with mkdir. mkdir either creates the
#            directory or fails, in one atomic step, so only one process
#            can hold a lock at a time (mutual exclusion).
#
# Circular mode (default): Pi locks Ri, holds it, then asks for R(i+1).
#   The last process asks for R1, which closes the circle. Every process
#   now holds one lock and waits for the next process's lock, forever.
#   All four Coffman conditions hold: mutual exclusion, hold and wait,
#   no preemption, circular wait.
#   The script then DETECTS the deadlock (it builds the wait-for graph from
#   the lock owners and follows it until it loops back) and RECOVERS (it
#   kills one process and frees its locks, so the rest can finish).
#
# Ordered mode (-o): every process locks the lower-numbered resource first.
#   That makes a circular wait impossible, so no deadlock forms. This is
#   deadlock PREVENTION by resource ordering.
#
# Usage: ./deadlock.sh [-n PROCESSES] [-o] [-v VICTIM] [-s SECONDS] [-e]
#   -n  processes (and resources) in the ring, 2 to 6 (default 2)
#   -o  ordered locking (prevention) instead of circular
#   -v  process to kill during recovery, e.g. P1
#       (default: the highest-numbered process in the cycle)
#   -s  pause between steps in seconds, for live demos (default 1)
#   -e  also print machine-readable EVENT lines (used by the GUI)
#   -h  show this help

set -u

N=2
ORDERED=0
VICTIM=""
STEP=1
EVENTS=0

usage() { sed -n '3,/^$/s/^# \{0,1\}//p' "$0"; exit "${1:-0}"; }

while getopts "n:ov:s:eh" opt; do
    case $opt in
        n) N=$OPTARG ;;
        o) ORDERED=1 ;;
        v) VICTIM=$OPTARG ;;
        s) STEP=$OPTARG ;;
        e) EVENTS=1 ;;
        h) usage 0 ;;
        *) usage 1 ;;
    esac
done

case $N in
    [2-6]) ;;
    *) echo "deadlock.sh: -n must be between 2 and 6" >&2; exit 1 ;;
esac

# --- output helpers ----------------------------------------------------------

if [ -t 1 ]; then
    RED=$'\e[31m' GRN=$'\e[32m' YEL=$'\e[33m' BLD=$'\e[1m' RST=$'\e[0m'
else
    RED="" GRN="" YEL="" BLD="" RST=""
fi

say()  { printf '%s\n' "$*"; }
step() { printf '\n%s== %s ==%s\n' "$BLD" "$*" "$RST"; }
emit() { [ "$EVENTS" = 1 ] && printf 'EVENT %s\n' "$*"; return 0; }

# --- shared state on disk ----------------------------------------------------
#   $LOCKS/Rk/        exists while someone holds Rk
#   $LOCKS/Rk/owner   which process holds it
#   $STATE/Pi.wants   the resource Pi is waiting for (only while waiting)
#   $STATE/Pi.done    Pi finished normally

WORK=$(mktemp -d "${TMPDIR:-/tmp}/deadlock.XXXXXX") || exit 1
LOCKS=$WORK/locks
STATE=$WORK/state
mkdir "$LOCKS" "$STATE"
MAIN=$$
PIDS=()

cleanup() {
    local pid
    for pid in "${PIDS[@]:-}"; do
        [ -n "$pid" ] && kill -9 "$pid" 2>/dev/null
    done
    rm -rf "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

owner_of() { cat "$LOCKS/$1/owner" 2>/dev/null; }   # who holds resource $1
wants_of() { cat "$STATE/$1.wants" 2>/dev/null; }   # what process $1 waits for

holds_of() {                                         # resources process $1 holds
    local d list=""
    for d in "$LOCKS"/*/; do
        [ -d "$d" ] || continue
        if [ "$(cat "$d/owner" 2>/dev/null)" = "$1" ]; then
            d=${d%/}
            list="$list ${d##*/}"
        fi
    done
    echo "${list# }"
}

# lock ME RES: spin until mkdir succeeds. This is a blocking request.
lock() {
    local me=$1 res=$2
    emit REQUEST "$me" "$res"
    echo "$res" > "$STATE/$me.wants"
    until mkdir "$LOCKS/$res" 2>/dev/null; do
        kill -0 "$MAIN" 2>/dev/null || exit 1   # main script is gone: don't linger
        sleep 0.1
    done
    echo "$me" > "$LOCKS/$res/owner"
    rm -f "$STATE/$me.wants"
    emit GRANT "$me" "$res"
}

# unlock ME RES (the event goes out first, so it is printed before anyone
# else can take the lock)
unlock() {
    emit RELEASE "$1" "$2"
    rm -rf "${LOCKS:?}/$2"
}

# worker ME FIRST SECOND: the life of one process
worker() {
    local me=$1 a=$2 b=$3
    until [ -e "$WORK/go" ]; do                 # wait for the starting gun
        kill -0 "$MAIN" 2>/dev/null || exit 1
        sleep 0.05
    done
    lock "$me" "$a"
    say "  $me locked $a"
    sleep "$STEP"; sleep 0.3                    # hold it, so everyone gets a first lock
    say "  $me wants $b ..."
    lock "$me" "$b"
    say "  ${GRN}$me got $b and does its work${RST}"
    sleep "$STEP"
    unlock "$me" "$b"
    unlock "$me" "$a"
    say "  $me released $a and $b and exited"
    touch "$STATE/$me.done"
    emit EXIT "$me"
}

# find_cycle: follow "Pi waits for Rk, Rk is held by Pj" until it loops.
# Prints the cycle as "P1 -> R2 -> P2 -> R1 -> P1", or nothing.
find_cycle() {
    local i steps start cur res own path
    for ((i = 1; i <= N; i++)); do
        start=P$i
        cur=$start
        path=$start
        for ((steps = 0; steps < N; steps++)); do
            res=$(wants_of "$cur");  [ -n "$res" ] || break
            own=$(owner_of "$res");  [ -n "$own" ] || break
            path="$path -> $res -> $own"
            if [ "$own" = "$start" ]; then
                echo "$path"
                return 0
            fi
            cur=$own
        done
    done
    return 1
}

all_done() {
    local i
    for ((i = 1; i <= N; i++)); do
        [ -e "$STATE/P$i.done" ] || return 1
    done
}

# --- 1. setup ----------------------------------------------------------------

if [ "$ORDERED" = 1 ]; then
    step "Setup: $N processes, $N locks, ORDERED locking (prevention)"
else
    step "Setup: $N processes, $N locks, CIRCULAR locking"
fi
say "  Lock directory: $LOCKS"

for ((i = 1; i <= N; i++)); do
    emit RESOURCE "R$i"
done

for ((i = 1; i <= N; i++)); do
    first=$i
    second=$(( i % N + 1 ))
    if [ "$ORDERED" = 1 ] && [ "$second" -lt "$first" ]; then
        first=$second
        second=$i
    fi
    worker "P$i" "R$first" "R$second" &
    PIDS[i]=$!
    emit PROCESS "P$i" "${PIDS[i]}"
    say "  P$i is PID ${PIDS[i]}: will lock R$first, then R$second"
done

sleep "$STEP"

# --- 2. run ------------------------------------------------------------------

step "Run: every process takes its first lock, then asks for its second"
touch "$WORK/go"

# --- 3. detect ---------------------------------------------------------------

sleep "$STEP"
step "Detect: build the wait-for graph and look for a cycle"

cycle=""
prev=""
deadline=$(( SECONDS + 30 ))
while :; do
    if all_done; then
        break
    fi
    now=$(find_cycle)
    if [ -n "$now" ] && [ "$now" = "$prev" ]; then
        cycle=$now                              # same cycle twice in a row: confirmed
        break
    fi
    prev=$now
    if [ "$SECONDS" -gt "$deadline" ]; then
        say "${RED}  Gave up waiting after 30 seconds.${RST}"
        exit 1
    fi
    sleep 0.5
done

if [ -z "$cycle" ]; then
    say "  ${GRN}No cycle ever formed. All $N processes finished.${RST}"
    if [ "$ORDERED" = 1 ]; then
        say "  Everyone locked the lower-numbered resource first, so nobody could"
        say "  hold a 'higher' lock while waiting for a 'lower' one: no circular wait."
    fi
    emit DONE
    step "Done: no deadlock"
    exit 0
fi

say "  ${RED}${BLD}DEADLOCK: $cycle${RST}"
members=$(printf '%s\n' $cycle | grep '^P' | sort -u | tr '\n' ' ')
members=${members% }
emit DEADLOCK $members

for ((i = 1; i <= N; i++)); do
    res=$(wants_of "P$i")
    [ -n "$res" ] || continue
    if kill -0 "${PIDS[i]}" 2>/dev/null; then
        say "  P$i (PID ${PIDS[i]}) is alive, holds $(holds_of "P$i"), stuck waiting for $res (held by $(owner_of "$res"))"
    fi
done
say "  Nobody can move: each one is waiting for a lock the next one will never release."

# --- 4. recover --------------------------------------------------------------

if [ -n "$VICTIM" ] && ! printf '%s\n' $members | grep -qx "$VICTIM"; then
    say "${YEL}  $VICTIM is not in the cycle; picking a victim from the cycle instead.${RST}"
    VICTIM=""
fi
if [ -z "$VICTIM" ]; then
    VICTIM=$(printf '%s\n' $members | sort -t P -k 2 -n | tail -1)
fi
v=${VICTIM#P}
vpid=${PIDS[v]}
held=$(holds_of "$VICTIM")

sleep "$STEP"
step "Recover: terminate $VICTIM (PID $vpid) to break the cycle"
{ kill -9 "$vpid"; wait "$vpid"; } 2>/dev/null
emit KILL "$VICTIM"
say "  kill -9 $vpid: $VICTIM is gone."
say "  Its locks ($held) are NOT released by the OS: a mkdir lock is just a"
say "  directory, and it outlives the process. Removing the stale locks:"
for r in $held; do
    say "    rm -r $LOCKS/$r"
    rm -rf "${LOCKS:?}/$r"
done
rm -f "$STATE/$VICTIM.wants"
PIDS[v]=""

step "Continue: the other processes can move again"
for ((i = 1; i <= N; i++)); do
    [ -n "${PIDS[i]}" ] && wait "${PIDS[i]}"
done

emit DONE
step "Done: deadlock detected and broken by killing $VICTIM"
say "  To restart $VICTIM's work, the OS (or you) would run it again from the start."
