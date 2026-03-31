from __future__ import annotations

import random
from dataclasses import dataclass

from .models import DependencyMap, Developer, Schedule, SkillMatrix, Task, TaskDistribution


@dataclass
class GAConfig:
    population_size: int = 50
    generations: int = 100
    mutation_rate: float = 0.10
    tournament_size: int = 3


@dataclass
class Chromosome:
    assignment: dict[int, int]
    fitness: float | None = None


def _generate_chromosome(
    tasks: list[Task], developers: list[Developer], skill_matrix: SkillMatrix
) -> Chromosome:
    dev_ids = [d.developer_id for d in developers]
    assignment: dict[int, int] = {}

    for task in tasks:
        candidates = [
            d_id for d_id in dev_ids if skill_matrix[task.task_id].get(d_id, 0.0) > 0.0
        ]
        if not candidates:
            candidates = dev_ids
        assignment[task.task_id] = random.choice(candidates)

    return Chromosome(assignment=assignment)


def evaluate_assignment(
    assignment: dict[int, int],
    topo_order: list[int],
    dependency_map: DependencyMap,
    task_distribution: TaskDistribution,
    developer_efficiency: dict[int, float],
) -> tuple[float, Schedule]:
    dev_available = {d_id: 0.0 for d_id in developer_efficiency.keys()}
    end_times: dict[int, float] = {}
    schedule: Schedule = {}

    for task_id in topo_order:
        dev_id = assignment[task_id]

        dep_end = max((end_times.get(dep, 0.0) for dep in dependency_map[task_id]), default=0.0)
        start = max(dep_end, dev_available[dev_id])

        mean_duration = task_distribution[task_id][0]
        duration = max(mean_duration / max(developer_efficiency[dev_id], 0.05), 0.1)

        end = start + duration

        end_times[task_id] = end
        dev_available[dev_id] = end
        schedule[task_id] = {
            "developer_id": dev_id,
            "start": start,
            "end": end,
            "duration": duration,
        }

    makespan = max(end_times.values(), default=0.0)
    return makespan, schedule


def _select(population: list[Chromosome], tournament_size: int) -> Chromosome:
    pool = random.sample(population, min(tournament_size, len(population)))
    return min(pool, key=lambda c: c.fitness if c.fitness is not None else float("inf"))


def _crossover(p1: Chromosome, p2: Chromosome, task_ids: list[int]) -> Chromosome:
    child: dict[int, int] = {}
    for task_id in task_ids:
        child[task_id] = p1.assignment[task_id] if random.random() < 0.5 else p2.assignment[task_id]
    return Chromosome(assignment=child)


def _mutate(chromosome: Chromosome, task_ids: list[int], dev_ids: list[int]) -> None:
    task_id = random.choice(task_ids)
    chromosome.assignment[task_id] = random.choice(dev_ids)


def run_ga(
    tasks: list[Task],
    developers: list[Developer],
    skill_matrix: SkillMatrix,
    topo_order: list[int],
    dependency_map: DependencyMap,
    task_distribution: TaskDistribution,
    ga_config: GAConfig,
) -> tuple[dict[int, int], float, Schedule]:
    task_ids = [t.task_id for t in tasks]
    dev_ids = [d.developer_id for d in developers]
    efficiency = {d.developer_id: d.efficiency for d in developers}

    population = [
        _generate_chromosome(tasks, developers, skill_matrix)
        for _ in range(max(ga_config.population_size, 2))
    ]

    best_assignment: dict[int, int] = {}
    best_fitness = float("inf")
    best_schedule: Schedule = {}

    for _ in range(max(ga_config.generations, 1)):
        for chrom in population:
            chrom.fitness, _ = evaluate_assignment(
                chrom.assignment,
                topo_order,
                dependency_map,
                task_distribution,
                efficiency,
            )
            if chrom.fitness < best_fitness:
                best_fitness, best_schedule = evaluate_assignment(
                    chrom.assignment,
                    topo_order,
                    dependency_map,
                    task_distribution,
                    efficiency,
                )
                best_assignment = dict(chrom.assignment)

        new_population: list[Chromosome] = []
        while len(new_population) < len(population):
            p1 = _select(population, ga_config.tournament_size)
            p2 = _select(population, ga_config.tournament_size)
            child = _crossover(p1, p2, task_ids)
            if random.random() < ga_config.mutation_rate:
                _mutate(child, task_ids, dev_ids)
            new_population.append(child)

        population = new_population

    return best_assignment, best_fitness, best_schedule
