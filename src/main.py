import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from src import bash_bridge
from src.allocator import ResourceAllocator
from src.detector import DeadlockDetector
from src.recovery import DeadlockRecovery
from src.visualizer import RAGVisualizer


class DeadlockSimulatorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Deadlock Detection & Resource Allocation Simulator")
        self.root.geometry("1320x820")
        self.root.minsize(1120, 700)

        self.allocator = ResourceAllocator()
        self.detector = DeadlockDetector()
        self.recovery = DeadlockRecovery(self.detector)
        self.visualizer = RAGVisualizer(figsize=(6.2, 4.8), dpi=100)

        self.bash_proc: "subprocess.Popen | None" = None
        self.bash_lines: "queue.Queue[str | None]" = queue.Queue()
        self.bash_run = 0  # bumps on every start/stop, so stale output is ignored
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.style = ttk.Style()
        if "clam" in self.style.theme_names():
            self.style.theme_use("clam")

        self._build_layout()
        self._refresh_ui()
        self._log("Simulator initialized. Click 'Load Demo Scenario' or add processes and resources.")

    def _build_layout(self) -> None:
        top_frame = ttk.Frame(self.root, padding=(12, 8))
        top_frame.pack(fill=tk.X)

        toolbar = ttk.Frame(top_frame)
        toolbar.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(
            toolbar,
            text="OS Deadlock Simulator",
            font=("Helvetica", 15, "bold"),
        ).pack(side=tk.LEFT)

        btn_frame = ttk.Frame(toolbar)
        btn_frame.pack(side=tk.RIGHT)

        ttk.Button(
            btn_frame,
            text="Load Demo Scenario",
            command=self.load_demo_scenario,
        ).pack(side=tk.LEFT, padx=4)

        ttk.Button(
            btn_frame,
            text="Detect Deadlock",
            command=self.run_detection,
        ).pack(side=tk.LEFT, padx=4)

        ttk.Button(
            btn_frame,
            text="Auto-Recover",
            command=self.run_auto_recovery,
        ).pack(side=tk.LEFT, padx=4)

        ttk.Button(
            btn_frame,
            text="Reset All",
            command=self.reset_simulation,
        ).pack(side=tk.LEFT, padx=4)

        dash_frame = ttk.LabelFrame(top_frame, text="System Dashboard", padding=(10, 6))
        dash_frame.pack(fill=tk.X)

        self.var_total_proc = tk.StringVar(value="Active Processes: 0")
        self.var_waiting_proc = tk.StringVar(value="Waiting Processes: 0")
        self.var_total_res = tk.StringVar(value="Total Resources: 0")
        self.var_free_res = tk.StringVar(value="Available Resources: 0")
        self.var_sys_status = tk.StringVar(value="Status: SAFE")

        for var in (
            self.var_total_proc,
            self.var_waiting_proc,
            self.var_total_res,
            self.var_free_res,
        ):
            ttk.Label(dash_frame, textvariable=var, font=("Helvetica", 10, "bold")).pack(
                side=tk.LEFT, padx=(0, 22)
            )

        self.lbl_status = ttk.Label(
            dash_frame,
            textvariable=self.var_sys_status,
            font=("Helvetica", 10, "bold"),
            foreground="#16A34A",
        )
        self.lbl_status.pack(side=tk.RIGHT)

        main_pane = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        main_pane.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 12))

        left_col = ttk.Frame(main_pane, width=300)
        center_col = ttk.Frame(main_pane, width=580)
        right_col = ttk.Frame(main_pane, width=400)

        main_pane.add(left_col, weight=1)
        main_pane.add(center_col, weight=3)
        main_pane.add(right_col, weight=2)

        self._build_left_controls(left_col)
        self._build_center_graph(center_col)
        self._build_right_panels(right_col)

    def _build_left_controls(self, parent: ttk.Frame) -> None:
        proc_box = ttk.LabelFrame(parent, text="1. Process Management", padding=8)
        proc_box.pack(fill=tk.X, pady=(0, 8))

        row1 = ttk.Frame(proc_box)
        row1.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(row1, text="Process ID:").pack(side=tk.LEFT)
        self.entry_pid = ttk.Entry(row1, width=10)
        self.entry_pid.pack(side=tk.LEFT, padx=6)
        ttk.Button(row1, text="Create", command=self.on_create_process).pack(side=tk.LEFT)

        row2 = ttk.Frame(proc_box)
        row2.pack(fill=tk.X)
        ttk.Label(row2, text="Select PID:").pack(side=tk.LEFT)
        self.combo_remove_pid = ttk.Combobox(row2, state="readonly", width=9)
        self.combo_remove_pid.pack(side=tk.LEFT, padx=6)
        ttk.Button(row2, text="Remove", command=self.on_remove_process).pack(side=tk.LEFT)

        res_box = ttk.LabelFrame(parent, text="2. Resource Management", padding=8)
        res_box.pack(fill=tk.X, pady=(0, 8))

        r_row1 = ttk.Frame(res_box)
        r_row1.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(r_row1, text="Resource ID:").pack(side=tk.LEFT)
        self.entry_rid = ttk.Entry(r_row1, width=10)
        self.entry_rid.pack(side=tk.LEFT, padx=6)
        ttk.Button(r_row1, text="Create", command=self.on_create_resource).pack(side=tk.LEFT)

        r_row2 = ttk.Frame(res_box)
        r_row2.pack(fill=tk.X)
        ttk.Label(r_row2, text="Select RID:").pack(side=tk.LEFT)
        self.combo_remove_rid = ttk.Combobox(r_row2, state="readonly", width=9)
        self.combo_remove_rid.pack(side=tk.LEFT, padx=6)
        ttk.Button(r_row2, text="Remove", command=self.on_remove_resource).pack(side=tk.LEFT)

        alloc_box = ttk.LabelFrame(parent, text="3. Allocate / Request / Release", padding=8)
        alloc_box.pack(fill=tk.X, pady=(0, 8))

        a_row1 = ttk.Frame(alloc_box)
        a_row1.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(a_row1, text="Process:", width=9).pack(side=tk.LEFT)
        self.combo_alloc_pid = ttk.Combobox(a_row1, state="readonly", width=12)
        self.combo_alloc_pid.pack(side=tk.LEFT, padx=4)

        a_row2 = ttk.Frame(alloc_box)
        a_row2.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(a_row2, text="Resource:", width=9).pack(side=tk.LEFT)
        self.combo_alloc_rid = ttk.Combobox(a_row2, state="readonly", width=12)
        self.combo_alloc_rid.pack(side=tk.LEFT, padx=4)

        a_btns = ttk.Frame(alloc_box)
        a_btns.pack(fill=tk.X)
        ttk.Button(
            a_btns,
            text="Request / Allocate",
            command=self.on_request_resource,
        ).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(
            a_btns,
            text="Release",
            command=self.on_release_resource,
        ).pack(side=tk.LEFT)

        rec_box = ttk.LabelFrame(parent, text="4. Deadlock Recovery", padding=8)
        rec_box.pack(fill=tk.X, pady=(0, 8))

        rec_row1 = ttk.Frame(rec_box)
        rec_row1.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(rec_row1, text="Terminate:", width=9).pack(side=tk.LEFT)
        self.combo_rec_pid = ttk.Combobox(rec_row1, state="readonly", width=9)
        self.combo_rec_pid.pack(side=tk.LEFT, padx=4)
        ttk.Button(
            rec_row1,
            text="Kill Process",
            command=self.on_recover_terminate,
        ).pack(side=tk.LEFT)

        rec_row2 = ttk.Frame(rec_box)
        rec_row2.pack(fill=tk.X)
        ttk.Label(rec_row2, text="Preempt:", width=9).pack(side=tk.LEFT)
        self.combo_rec_rid = ttk.Combobox(rec_row2, state="readonly", width=9)
        self.combo_rec_rid.pack(side=tk.LEFT, padx=4)
        ttk.Button(
            rec_row2,
            text="Free Resource",
            command=self.on_recover_preempt,
        ).pack(side=tk.LEFT)

        bash_box = ttk.LabelFrame(parent, text="5. Bash: Real Processes (deadlock.sh)", padding=8)
        bash_box.pack(fill=tk.X, pady=(0, 8))

        b_row1 = ttk.Frame(bash_box)
        b_row1.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(b_row1, text="Processes:", width=9).pack(side=tk.LEFT)
        self.var_bash_n = tk.IntVar(value=2)
        ttk.Spinbox(
            b_row1, from_=2, to=6, width=4, textvariable=self.var_bash_n, state="readonly"
        ).pack(side=tk.LEFT, padx=4)
        self.var_bash_ordered = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            b_row1, text="Ordered locks", variable=self.var_bash_ordered
        ).pack(side=tk.LEFT, padx=4)

        b_row2 = ttk.Frame(bash_box)
        b_row2.pack(fill=tk.X)
        self.btn_bash = ttk.Button(b_row2, text="Run Bash Demo", command=self.run_bash_demo)
        self.btn_bash.pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(b_row2, text="Stop", command=self.stop_bash_demo).pack(side=tk.LEFT)

    def _build_center_graph(self, parent: ttk.Frame) -> None:
        graph_box = ttk.LabelFrame(
            parent,
            text="Live Resource Allocation Graph (RAG)",
            padding=6,
        )
        graph_box.pack(fill=tk.BOTH, expand=True)

        self.canvas = FigureCanvasTkAgg(self.visualizer.figure, master=graph_box)
        self.canvas_widget = self.canvas.get_tk_widget()
        self.canvas_widget.pack(fill=tk.BOTH, expand=True)

    def _build_right_panels(self, parent: ttk.Frame) -> None:
        proc_table_box = ttk.LabelFrame(parent, text="Active Processes", padding=6)
        proc_table_box.pack(fill=tk.BOTH, expand=True, pady=(0, 6))

        self.tree_proc = ttk.Treeview(
            proc_table_box,
            columns=("pid", "state", "held", "waiting"),
            show="headings",
            height=5,
        )
        self.tree_proc.heading("pid", text="PID")
        self.tree_proc.heading("state", text="State")
        self.tree_proc.heading("held", text="Holding")
        self.tree_proc.heading("waiting", text="Waiting For")

        self.tree_proc.column("pid", width=55, anchor=tk.CENTER)
        self.tree_proc.column("state", width=85, anchor=tk.CENTER)
        self.tree_proc.column("held", width=110, anchor=tk.W)
        self.tree_proc.column("waiting", width=85, anchor=tk.CENTER)
        self.tree_proc.pack(fill=tk.BOTH, expand=True)

        res_table_box = ttk.LabelFrame(parent, text="System Resources", padding=6)
        res_table_box.pack(fill=tk.BOTH, expand=True, pady=(0, 6))

        self.tree_res = ttk.Treeview(
            res_table_box,
            columns=("rid", "status", "holder", "queue"),
            show="headings",
            height=5,
        )
        self.tree_res.heading("rid", text="RID")
        self.tree_res.heading("status", text="Status")
        self.tree_res.heading("holder", text="Holder")
        self.tree_res.heading("queue", text="Wait Queue")

        self.tree_res.column("rid", width=55, anchor=tk.CENTER)
        self.tree_res.column("status", width=85, anchor=tk.CENTER)
        self.tree_res.column("holder", width=70, anchor=tk.CENTER)
        self.tree_res.column("queue", width=125, anchor=tk.W)
        self.tree_res.pack(fill=tk.BOTH, expand=True)

        diag_box = ttk.LabelFrame(parent, text="Deadlock Analysis & Event Log", padding=6)
        diag_box.pack(fill=tk.BOTH, expand=True)

        self.txt_log = tk.Text(
            diag_box,
            height=11,
            wrap=tk.WORD,
            font=("Courier", 9),
            state=tk.DISABLED,
            bg="#F8FAFC",
            fg="#0F172A",
        )
        scrollbar = ttk.Scrollbar(diag_box, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=scrollbar.set)

        self.txt_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    def on_create_process(self) -> None:
        raw_pid = self.entry_pid.get().strip() or None
        try:
            proc = self.allocator.create_process(raw_pid)
            self._log(f"Created process {proc.pid}.")
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Process Error", str(exc))

    def on_remove_process(self) -> None:
        pid = self.combo_remove_pid.get()
        if not pid:
            messagebox.showwarning("Selection Required", "Select a process to remove.")
            return
        try:
            logs = self.allocator.remove_process(pid)
            self._log(f"Removed process {pid}.")
            for msg in logs:
                self._log(f"  -> {msg}")
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Process Error", str(exc))

    def on_create_resource(self) -> None:
        raw_rid = self.entry_rid.get().strip() or None
        try:
            res = self.allocator.create_resource(raw_rid)
            self._log(f"Created single-instance resource {res.rid}.")
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Resource Error", str(exc))

    def on_remove_resource(self) -> None:
        rid = self.combo_remove_rid.get()
        if not rid:
            messagebox.showwarning("Selection Required", "Select a resource to remove.")
            return
        try:
            self.allocator.remove_resource(rid)
            self._log(f"Removed resource {rid}.")
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Resource Error", str(exc))

    def on_request_resource(self) -> None:
        pid = self.combo_alloc_pid.get()
        rid = self.combo_alloc_rid.get()
        if not pid or not rid:
            messagebox.showwarning("Selection Required", "Select both a Process and a Resource.")
            return
        try:
            _, msg = self.allocator.request_resource(pid, rid)
            self._log(msg)
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Allocation Error", str(exc))

    def on_release_resource(self) -> None:
        pid = self.combo_alloc_pid.get()
        rid = self.combo_alloc_rid.get()
        if not pid or not rid:
            messagebox.showwarning("Selection Required", "Select both a Process and a Resource.")
            return
        try:
            logs = self.allocator.release_resource(pid, rid)
            for msg in logs:
                self._log(msg)
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Release Error", str(exc))

    def on_recover_terminate(self) -> None:
        pid = self.combo_rec_pid.get()
        if not pid:
            messagebox.showwarning("Selection Required", "Select a process to terminate.")
            return
        try:
            report = self.recovery.terminate_process(self.allocator, pid)
            for msg in report.messages:
                self._log(msg)
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Recovery Error", str(exc))

    def on_recover_preempt(self) -> None:
        rid = self.combo_rec_rid.get()
        if not rid:
            messagebox.showwarning("Selection Required", "Select an allocated resource to preempt.")
            return
        try:
            report = self.recovery.preempt_resource(self.allocator, rid)
            for msg in report.messages:
                self._log(msg)
            self._refresh_ui()
        except Exception as exc:
            messagebox.showerror("Recovery Error", str(exc))

    def run_detection(self) -> None:
        result = self.detector.detect(self.allocator)
        self._refresh_ui()

        if result.has_deadlock:
            deadlocked = ", ".join(sorted(result.deadlocked_processes))
            cycles_str = "\n  • ".join(result.format_cycles())
            self._log(f"[DEADLOCK DETECTED] Processes in cycle: {deadlocked}")
            self._log(f"  Cycle path(s):\n  • {cycles_str}")
            if result.blocked_processes:
                blocked = ", ".join(sorted(result.blocked_processes))
                self._log(f"  Indirectly waiting (non-cycle): {blocked}")
            messagebox.showwarning(
                "Deadlock Detected",
                f"Circular wait detected!\n\nDeadlocked Processes: {deadlocked}\n\nCycle:\n• {cycles_str}",
            )
        else:
            self._log("[DETECTION CHECK] No circular wait found. System is SAFE.")
            messagebox.showinfo(
                "No Deadlock Detected",
                "No circular wait conditions exist in the Resource Allocation Graph.",
            )

    def run_auto_recovery(self) -> None:
        report = self.recovery.auto_recover(self.allocator)
        for msg in report.messages:
            self._log(msg)
        self._refresh_ui()

    def run_bash_demo(self) -> None:
        if self.bash_proc is not None:
            messagebox.showinfo("Bash Demo", "The Bash demo is already running.")
            return
        n = self.var_bash_n.get()
        ordered = self.var_bash_ordered.get()
        try:
            self.bash_proc = bash_bridge.start(processes=n, ordered=ordered, step=1.0)
        except Exception as exc:
            messagebox.showerror("Bash Demo", str(exc))
            return

        self.allocator.reset()
        self._clear_log()
        mode = "ordered locking (prevention)" if ordered else "circular locking"
        self._log(f"=== Running deadlock.sh: {n} real Bash processes, {mode} ===")
        self._log(f"$ {' '.join(bash_bridge.build_command('bash', n, ordered, 1.0))}")
        self._refresh_ui()
        self.btn_bash.state(["disabled"])

        self.bash_run += 1
        self.bash_lines = queue.Queue()
        threading.Thread(
            target=self._read_bash_output,
            args=(self.bash_proc, self.bash_lines),
            daemon=True,
        ).start()
        self.root.after(50, self._poll_bash_output, self.bash_run)

    @staticmethod
    def _read_bash_output(proc: subprocess.Popen, lines: "queue.Queue[str | None]") -> None:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.put(line.rstrip("\n"))
        proc.wait()
        lines.put(None)

    def _poll_bash_output(self, run: int) -> None:
        if run != self.bash_run:
            return
        changed = False
        finished = False
        while True:
            try:
                line = self.bash_lines.get_nowait()
            except queue.Empty:
                break
            if line is None:
                finished = True
                break
            if line.startswith("EVENT "):
                try:
                    for msg in bash_bridge.apply_event(line, self.allocator, self.detector):
                        self._log(msg)
                except Exception as exc:
                    self._log(f"(could not apply '{line}': {exc})")
                changed = True
            elif line.strip():
                self._log(f"[bash] {line}")

        if changed:
            self._refresh_ui()
        if finished:
            if self.bash_proc is not None and self.bash_proc.returncode not in (0, None):
                self._log(f"deadlock.sh exited with code {self.bash_proc.returncode}.")
            self.bash_proc = None
            self.btn_bash.state(["!disabled"])
        elif self.bash_proc is not None:
            self.root.after(50, self._poll_bash_output, run)

    def stop_bash_demo(self) -> None:
        # The script's worker processes exit on their own once the main script
        # is gone, even when it is killed without a chance to clean up.
        if self.bash_proc is not None:
            self.bash_proc.terminate()
            self.bash_proc = None
            self.bash_run += 1
            self.btn_bash.state(["!disabled"])
            self._log("Stopped the Bash demo.")

    def on_close(self) -> None:
        self.stop_bash_demo()
        self.root.destroy()

    def load_demo_scenario(self) -> None:
        self.stop_bash_demo()
        self.allocator.reset()
        for pid in ("P1", "P2", "P3"):
            self.allocator.create_process(pid)
        for rid in ("R1", "R2", "R3"):
            self.allocator.create_resource(rid)

        self.allocator.request_resource("P1", "R1")
        self.allocator.request_resource("P2", "R2")
        self.allocator.request_resource("P3", "R3")
        self.allocator.request_resource("P1", "R2")
        self.allocator.request_resource("P2", "R1")

        self._clear_log()
        self._log("=== Loaded Predefined Deadlock Demo Scenario ===")
        self._log("• P1 holds R1 and requests R2 (WAITING)")
        self._log("• P2 holds R2 and requests R1 (WAITING)")
        self._log("• P3 holds R3 and has no pending requests (ACTIVE)")
        self._log("Click 'Detect Deadlock' to inspect the cycle, or terminate P2 to recover.")
        self._refresh_ui()

    def reset_simulation(self) -> None:
        self.stop_bash_demo()
        self.allocator.reset()
        self._clear_log()
        self._log("Simulation reset. All processes and resources cleared.")
        self._refresh_ui()

    def _refresh_ui(self) -> None:
        detection = self.detector.detect(self.allocator)
        active_procs = self.allocator.get_active_processes()
        all_res = self.allocator.get_all_resources()

        waiting_count = sum(1 for p in active_procs if p.state.value == "WAITING")
        free_res_count = sum(1 for r in all_res if r.is_available)

        self.var_total_proc.set(f"Active Processes: {len(active_procs)}")
        self.var_waiting_proc.set(f"Waiting Processes: {waiting_count}")
        self.var_total_res.set(f"Total Resources: {len(all_res)}")
        self.var_free_res.set(f"Available Resources: {free_res_count}")

        if detection.has_deadlock:
            self.var_sys_status.set(
                f"Status: DEADLOCK ({', '.join(sorted(detection.deadlocked_processes))})"
            )
            self.lbl_status.configure(foreground="#DC2626")
        else:
            self.var_sys_status.set("Status: SAFE / NO DEADLOCK")
            self.lbl_status.configure(foreground="#16A34A")

        self.entry_pid.delete(0, tk.END)
        self.entry_pid.insert(0, self.allocator.next_process_id())

        self.entry_rid.delete(0, tk.END)
        self.entry_rid.insert(0, self.allocator.next_resource_id())

        pids = [p.pid for p in active_procs]
        rids = [r.rid for r in all_res]
        allocated_rids = [r.rid for r in all_res if not r.is_available]

        for combo, values in (
            (self.combo_remove_pid, pids),
            (self.combo_alloc_pid, pids),
            (self.combo_rec_pid, pids),
            (self.combo_remove_rid, rids),
            (self.combo_alloc_rid, rids),
            (self.combo_rec_rid, allocated_rids),
        ):
            current = combo.get()
            combo["values"] = values
            if current in values:
                combo.set(current)
            elif values:
                combo.set(values[0])
            else:
                combo.set("")

        for item in self.tree_proc.get_children():
            self.tree_proc.delete(item)
        for p in active_procs:
            state_label = (
                "DEADLOCKED" if p.pid in detection.deadlocked_processes else p.state.value
            )
            held_str = ", ".join(sorted(p.held_resources)) if p.held_resources else "-"
            req_str = p.requested_resource if p.requested_resource else "-"
            self.tree_proc.insert("", tk.END, values=(p.pid, state_label, held_str, req_str))

        for item in self.tree_res.get_children():
            self.tree_res.delete(item)
        for r in all_res:
            status_str = "Available" if r.is_available else "Allocated"
            holder_str = r.holder if r.holder else "-"
            queue_str = ", ".join(r.get_waiters()) if r.wait_queue else "-"
            self.tree_res.insert("", tk.END, values=(r.rid, status_str, holder_str, queue_str))

        self.visualizer.render(detection)
        self.canvas.draw()

    def _log(self, message: str) -> None:
        self.txt_log.configure(state=tk.NORMAL)
        self.txt_log.insert(tk.END, f"{message}\n")
        self.txt_log.see(tk.END)
        self.txt_log.configure(state=tk.DISABLED)

    def _clear_log(self) -> None:
        self.txt_log.configure(state=tk.NORMAL)
        self.txt_log.delete("1.0", tk.END)
        self.txt_log.configure(state=tk.DISABLED)


def main() -> None:
    root = tk.Tk()
    DeadlockSimulatorApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
