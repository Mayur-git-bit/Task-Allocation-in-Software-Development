from __future__ import annotations

import networkx as nx

from .models import DependencyMap, Task


def build_task_graph(
    tasks: list[Task], dependencies: list[tuple[int, int]]
) -> tuple[nx.DiGraph, list[int], DependencyMap]:
    graph = nx.DiGraph()

    for task in tasks:
        graph.add_node(task.task_id)

    for child, parent in dependencies:
        if parent in graph and child in graph:
            graph.add_edge(parent, child)

    if not nx.is_directed_acyclic_graph(graph):
        raise ValueError("Cycle detected in task dependencies")

    topo_order = list(nx.topological_sort(graph))
    dependency_map: DependencyMap = {
        task_id: list(graph.predecessors(task_id)) for task_id in topo_order
    }
    return graph, topo_order, dependency_map
