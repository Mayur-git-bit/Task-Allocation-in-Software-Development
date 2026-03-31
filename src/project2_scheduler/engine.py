from __future__ import annotations

import random
from typing import Any

import numpy as np

from .data_loader import load_data, load_task_history
from .features import build_skill_matrix, build_task_distributions
from .ga_optimizer import GAConfig, run_ga
from .graph_engine import build_task_graph
from .monte_carlo import run_monte_carlo
from .visualization import (
    build_dag_payload,
    build_gantt_payload,
    build_histogram_payload,
)


def run_optimizer(
    db_path: str,
    population_size: int = 50,
    generations: int = 100,
    mutation_rate: float = 0.10,
    mc_runs: int = 50,
    seed: int | None = None,
) -> dict[str, Any]:
    if seed is not None:
        random.seed(seed)
        np.random.seed(seed)

    developers, tasks, dependencies = load_data(db_path)
    if not developers:
        raise ValueError("No developers found")
    if not tasks:
        raise ValueError("No tasks found")

    skill_matrix = build_skill_matrix(tasks, developers)
    history_map = load_task_history(db_path)
    task_distribution = build_task_distributions(tasks, history_map)

    _, topo_order, dependency_map = build_task_graph(tasks, dependencies)

    best_assignment, best_makespan, best_schedule = run_ga(
        tasks=tasks,
        developers=developers,
        skill_matrix=skill_matrix,
        topo_order=topo_order,
        dependency_map=dependency_map,
        task_distribution=task_distribution,
        ga_config=GAConfig(
            population_size=population_size,
            generations=generations,
            mutation_rate=mutation_rate,
        ),
    )

    efficiency = {d.developer_id: d.efficiency for d in developers}
    mc_metrics = run_monte_carlo(
        best_solution=best_assignment,
        topo_order=topo_order,
        dependency_map=dependency_map,
        task_distribution=task_distribution,
        developer_efficiency=efficiency,
        runs=mc_runs,
    )

    dag_payload = build_dag_payload(tasks, dependencies)
    gantt_payload = build_gantt_payload(best_schedule)
    histogram_payload = build_histogram_payload(mc_metrics["distribution"])

    return {
        "allocation": best_assignment,
        "schedule": best_schedule,
        "metrics": {
            "deterministic_makespan": best_makespan,
            **mc_metrics,
        },
        "visualization": {
            "dag": dag_payload,
            "gantt": gantt_payload,
            "monte_carlo_histogram": histogram_payload,
        },
    }
