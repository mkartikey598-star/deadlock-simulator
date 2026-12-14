from dataclasses import dataclass, field
from typing import List, Set, Tuple
import networkx as nx

from src.allocator import ResourceAllocator
from src.process import ProcessState


@dataclass
class DetectionResult:
    has_deadlock: bool
    graph: nx.DiGraph
    cycles: List[List[str]] = field(default_factory=list)
    deadlocked_processes: Set[str] = field(default_factory=set)
    deadlocked_resources: Set[str] = field(default_factory=set)
    blocked_processes: Set[str] = field(default_factory=set)
    deadlocked_edges: Set[Tuple[str, str]] = field(default_factory=set)

    def format_cycles(self) -> List[str]:
        formatted: List[str] = []
        for cycle in self.cycles:
            if cycle:
                closed_path = cycle + [cycle[0]]
                formatted.append(" -> ".join(closed_path))
        return formatted


class DeadlockDetector:
    def build_rag(self, allocator: ResourceAllocator) -> nx.DiGraph:
        graph = nx.DiGraph()

        for process in allocator.get_active_processes():
            graph.add_node(
                process.pid,
                node_type="process",
                state=process.state.value,
            )

        for resource in allocator.get_all_resources():
            graph.add_node(
                resource.rid,
                node_type="resource",
                is_available=resource.is_available,
                holder=resource.holder,
            )

        for resource in allocator.get_all_resources():
            if resource.holder is not None and resource.holder in graph:
                graph.add_edge(resource.rid, resource.holder, edge_type="allocation")

        for process in allocator.get_active_processes():
            if (
                process.state == ProcessState.WAITING
                and process.requested_resource is not None
                and process.requested_resource in graph
            ):
                graph.add_edge(
                    process.pid,
                    process.requested_resource,
                    edge_type="request",
                )

        return graph

    def detect(self, allocator: ResourceAllocator) -> DetectionResult:
        graph = self.build_rag(allocator)
        raw_cycles = list(nx.simple_cycles(graph))

        deadlocked_processes: Set[str] = set()
        deadlocked_resources: Set[str] = set()
        deadlocked_edges: Set[Tuple[str, str]] = set()

        for cycle in raw_cycles:
            cycle_len = len(cycle)
            for i, node in enumerate(cycle):
                node_type = graph.nodes[node].get("node_type")
                if node_type == "process":
                    deadlocked_processes.add(node)
                elif node_type == "resource":
                    deadlocked_resources.add(node)

                next_node = cycle[(i + 1) % cycle_len]
                deadlocked_edges.add((node, next_node))

        blocked_processes: Set[str] = {
            p.pid
            for p in allocator.get_active_processes()
            if p.state == ProcessState.WAITING and p.pid not in deadlocked_processes
        }

        return DetectionResult(
            has_deadlock=len(deadlocked_processes) > 0,
            graph=graph,
            cycles=raw_cycles,
            deadlocked_processes=deadlocked_processes,
            deadlocked_resources=deadlocked_resources,
            blocked_processes=blocked_processes,
            deadlocked_edges=deadlocked_edges,
        )
