from __future__ import annotations

from typing import Any

import numpy as np

from .models import DependencyMap, TaskDistribution


def run_monte_carlo(
    best_solution: dict[int, int],
    topo_order: list[int],
    dependency_map: DependencyMap,
    task_distribution: TaskDistribution,
    developer_efficiency: dict[int, float],
    runs: int = 50,
) -> dict[str, Any]:
    results: list[float] = []

    for _ in range(max(runs, 1)):
        dev_available = {d_id: 0.0 for d_id in developer_efficiency.keys()}
        end_times: dict[int, float] = {}

        for task_id in topo_order:
            dev_id = best_solution[task_id]
            mean, std = task_distribution[task_id]

            duration = float(np.random.normal(mean, std))
            duration = max(duration, 0.1)
            duration /= max(developer_efficiency[dev_id], 0.05)

            dep_end = max((end_times.get(dep, 0.0) for dep in dependency_map[task_id]), default=0.0)
            start = max(dep_end, dev_available[dev_id])
            end = start + duration

            dev_available[dev_id] = end
            end_times[task_id] = end

        results.append(max(end_times.values(), default=0.0))

    arr = np.array(results, dtype=float)
    return {
        "mean": float(np.mean(arr)),
        "variance": float(np.var(arr)),
        "p50": float(np.percentile(arr, 50)),
        "p80": float(np.percentile(arr, 80)),
        "p95": float(np.percentile(arr, 95)),
        "distribution": results,
    }
