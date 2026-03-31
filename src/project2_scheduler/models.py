from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Set, Tuple


@dataclass(slots=True)
class Developer:
    developer_id: int
    skills: Set[str]
    experience_years: float
    quality_score: float
    delay_ratio: float
    commit_count: float
    avg_hours_per_day: float
    efficiency: float = 0.0
    available_at: float = 0.0


@dataclass(slots=True)
class Task:
    task_id: int
    required_skills: Set[str]
    estimated_hours: float


SkillMatrix = Dict[int, Dict[int, float]]
DependencyMap = Dict[int, List[int]]
TaskDistribution = Dict[int, Tuple[float, float]]
Schedule = Dict[int, Dict[str, float | int]]
