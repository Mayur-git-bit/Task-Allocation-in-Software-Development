# Project 2 - Task Allocation Optimizer

Implements an end-to-end optimizer pipeline:

1. Load developer/task/dependency data from SQLite
2. Build engineered features (skill matrix, efficiency, uncertainty distributions)
3. Build DAG and validate dependencies
4. Run Genetic Algorithm to optimize task→developer assignment
5. Run Monte Carlo simulation for schedule uncertainty
6. Return allocation, deterministic schedule, and probabilistic metrics

## Expected SQLite Tables

### `developers`
- `developer_id` (int, PK)
- `skills_vector` (JSON string list)
- `experience_years` (float)
- `quality_score` (float)
- `delay_ratio` (float)
- `commit_count` (int)
- `avg_hours_per_day` (float)

### `tasks`
- `task_id` (int, PK)
- `required_skills` (JSON string list)
- `estimated_hours` (float)

### `dependencies`
- `parent_task_id` (int)
- `child_task_id` (int)

Alternative dependency columns are also accepted: `parent`, `child`.

### `task_history` (optional)
- `task_id` (int)
- `actual_hours` (float)

If task history is missing or sparse, default std dev is `0.2 * estimated_hours`.

## Run

```bash
python -m src.project2_scheduler.cli --db path/to/db.sqlite --mc-runs 200 --seed 42
```

The command prints a JSON response with:
- `allocation`
- `schedule`
- `metrics`
