from __future__ import annotations

from typing import Dict

import numpy as np

from .models import Developer, SkillMatrix, Task, TaskDistribution


def build_skill_matrix(tasks: list[Task], developers: list[Developer]) -> SkillMatrix:
    matrix: SkillMatrix = {}
    for task in tasks:
        row: Dict[int, float] = {}
        required = task.required_skills
        for dev in developers:
            if not required:
                score = 0.0
            else:
                score = len(required & dev.skills) / len(required)
            row[dev.developer_id] = float(score)
        matrix[task.task_id] = row
    return matrix


def build_task_distributions(
    tasks: list[Task],
    history_map: dict[int, list[float]],
) -> TaskDistribution:
    dist: TaskDistribution = {}
    for task in tasks:
        mean = max(task.estimated_hours, 0.1)
        history = history_map.get(task.task_id, [])
        if len(history) > 3:
            std = float(np.std(np.array(history, dtype=float)))
        else:
            std = 0.2 * mean
        dist[task.task_id] = (float(mean), max(float(std), 0.05))
    return dist
