from __future__ import annotations

from typing import Any

import numpy as np

from .models import Schedule, Task


def build_dag_payload(
    tasks: list[Task], dependencies: list[tuple[int, int]]
) -> dict[str, list[dict[str, Any]]]:
    nodes = [{"id": str(t.task_id), "label": f"Task {t.task_id}"} for t in tasks]
    edges = [
        {"id": f"{parent}->{child}", "source": str(parent), "target": str(child)}
        for child, parent in dependencies
    ]
    return {"nodes": nodes, "edges": edges}


def build_gantt_payload(schedule: Schedule) -> list[dict[str, Any]]:
    rows = []
    for task_id, item in schedule.items():
        rows.append(
            {
                "task_id": task_id,
                "developer_id": item["developer_id"],
                "start": item["start"],
                "end": item["end"],
            }
        )
    rows.sort(key=lambda x: (x["start"], x["task_id"]))
    return rows


def build_histogram_payload(values: list[float], bins: int = 20) -> list[dict[str, float | int]]:
    if not values:
        return []
    counts, edges = np.histogram(np.array(values, dtype=float), bins=bins)
    return [
        {
            "x0": float(edges[i]),
            "x1": float(edges[i + 1]),
            "count": int(counts[i]),
        }
        for i in range(len(counts))
    ]
