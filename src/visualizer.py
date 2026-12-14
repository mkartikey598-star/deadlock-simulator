from typing import Dict, List, Optional, Tuple
import matplotlib.patches as mpatches
import matplotlib.lines as mlines
from matplotlib.axes import Axes
from matplotlib.figure import Figure
import networkx as nx

from src.detector import DetectionResult


class RAGVisualizer:
    def __init__(self, figsize: Tuple[float, float] = (6.8, 4.6), dpi: int = 100) -> None:
        self.figure = Figure(figsize=figsize, dpi=dpi, facecolor="#FFFFFF")
        self.ax: Axes = self.figure.add_subplot(111)

    def render(self, result: Optional[DetectionResult]) -> Figure:
        self.ax.clear()
        self.ax.set_facecolor("#F8FAFC")
        self.ax.set_xticks([])
        self.ax.set_yticks([])

        if result is None or result.graph.number_of_nodes() == 0:
            self.ax.text(
                0.5,
                0.5,
                "No processes or resources in the system.\nAdd entities or load the Demo Scenario to begin.",
                ha="center",
                va="center",
                fontsize=11,
                color="#64748B",
                transform=self.ax.transAxes,
            )
            self.ax.set_title("Resource Allocation Graph (RAG)", fontsize=12, fontweight="bold", pad=12)
            self.figure.tight_layout()
            return self.figure

        graph = result.graph
        process_nodes = sorted(
            [n for n, d in graph.nodes(data=True) if d.get("node_type") == "process"],
            key=self._natural_sort_key,
        )
        resource_nodes = sorted(
            [n for n, d in graph.nodes(data=True) if d.get("node_type") == "resource"],
            key=self._natural_sort_key,
        )

        pos = self._compute_bipartite_layout(process_nodes, resource_nodes)

        if process_nodes:
            proc_colors = []
            for pid in process_nodes:
                if pid in result.deadlocked_processes:
                    proc_colors.append("#DC2626")
                elif pid in result.blocked_processes:
                    proc_colors.append("#D97706")
                else:
                    proc_colors.append("#2563EB")

            nx.draw_networkx_nodes(
                graph,
                pos,
                nodelist=process_nodes,
                node_shape="o",
                node_size=1450,
                node_color=proc_colors,
                edgecolors="#0F172A",
                linewidths=1.8,
                ax=self.ax,
            )

        if resource_nodes:
            res_colors = []
            for rid in resource_nodes:
                if rid in result.deadlocked_resources:
                    res_colors.append("#991B1B")
                elif graph.nodes[rid].get("is_available", True):
                    res_colors.append("#16A34A")
                else:
                    res_colors.append("#475569")

            nx.draw_networkx_nodes(
                graph,
                pos,
                nodelist=resource_nodes,
                node_shape="s",
                node_size=1350,
                node_color=res_colors,
                edgecolors="#0F172A",
                linewidths=1.8,
                ax=self.ax,
            )

        nx.draw_networkx_labels(
            graph,
            pos,
            font_size=10,
            font_weight="bold",
            font_color="#FFFFFF",
            ax=self.ax,
        )

        alloc_normal, alloc_deadlock = [], []
        req_normal, req_deadlock = [], []

        for u, v, data in graph.edges(data=True):
            is_deadlock_edge = (u, v) in result.deadlocked_edges
            edge_type = data.get("edge_type")
            if edge_type == "allocation":
                (alloc_deadlock if is_deadlock_edge else alloc_normal).append((u, v))
            elif edge_type == "request":
                (req_deadlock if is_deadlock_edge else req_normal).append((u, v))

        common_edge_kwargs = dict(
            ax=self.ax,
            arrows=True,
            arrowstyle="-|>",
            arrowsize=18,
            node_size=1450,
            connectionstyle="arc3,rad=0.14",
        )

        if alloc_normal:
            nx.draw_networkx_edges(
                graph,
                pos,
                edgelist=alloc_normal,
                edge_color="#1E293B",
                style="solid",
                width=2.0,
                **common_edge_kwargs,
            )

        if alloc_deadlock:
            nx.draw_networkx_edges(
                graph,
                pos,
                edgelist=alloc_deadlock,
                edge_color="#DC2626",
                style="solid",
                width=2.8,
                **common_edge_kwargs,
            )

        if req_normal:
            nx.draw_networkx_edges(
                graph,
                pos,
                edgelist=req_normal,
                edge_color="#D97706",
                style="dashed",
                width=2.0,
                **common_edge_kwargs,
            )

        if req_deadlock:
            nx.draw_networkx_edges(
                graph,
                pos,
                edgelist=req_deadlock,
                edge_color="#DC2626",
                style="dashed",
                width=2.8,
                **common_edge_kwargs,
            )

        self.ax.set_xlim(-0.15, 1.15)
        self.ax.set_ylim(-0.32, 1.35)

        status_suffix = " [DEADLOCK DETECTED]" if result.has_deadlock else " [SAFE / NO DEADLOCK]"
        title_color = "#DC2626" if result.has_deadlock else "#0F172A"
        self.ax.set_title(
            f"Resource Allocation Graph{status_suffix}",
            fontsize=11.5,
            fontweight="bold",
            color=title_color,
            pad=10,
        )

        self._add_legend()
        self.figure.tight_layout()
        return self.figure

    def _add_legend(self) -> None:
        legend_items = [
            mpatches.Patch(color="#2563EB", label="Process (Active)"),
            mpatches.Patch(color="#D97706", label="Process (Waiting)"),
            mpatches.Patch(color="#DC2626", label="Deadlocked"),
            mpatches.Patch(color="#16A34A", label="Resource (Free)"),
            mpatches.Patch(color="#475569", label="Resource (Held)"),
            mlines.Line2D([], [], color="#1E293B", linestyle="-", linewidth=2, label="Allocated (R→P)"),
            mlines.Line2D([], [], color="#D97706", linestyle="--", linewidth=2, label="Request (P→R)"),
        ]
        self.ax.legend(
            handles=legend_items,
            loc="lower center",
            bbox_to_anchor=(0.5, -0.02),
            ncol=4,
            fontsize=7.5,
            frameon=True,
            facecolor="#FFFFFF",
            edgecolor="#CBD5E1",
        )

    @staticmethod
    def _compute_bipartite_layout(
        processes: List[str], resources: List[str]
    ) -> Dict[str, Tuple[float, float]]:
        pos: Dict[str, Tuple[float, float]] = {}

        def spread_x(count: int) -> List[float]:
            if count == 1:
                return [0.5]
            return [i / (count - 1) for i in range(count)]

        for pid, x in zip(processes, spread_x(len(processes))):
            pos[pid] = (x, 0.92)

        for rid, x in zip(resources, spread_x(len(resources))):
            pos[rid] = (x, 0.18)

        return pos

    @staticmethod
    def _natural_sort_key(label: str) -> Tuple[str, int]:
        prefix = "".join(ch for ch in label if not ch.isdigit())
        digits = "".join(ch for ch in label if ch.isdigit())
        return (prefix, int(digits) if digits else 0)
