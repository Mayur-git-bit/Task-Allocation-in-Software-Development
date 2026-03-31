from __future__ import annotations

import json
import sqlite3
from typing import Any, Iterable

from .models import Developer, Task


def _safe_json_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    try:
        parsed = json.loads(raw)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    return [str(x).strip() for x in parsed if str(x).strip()]


def normalize(values: Iterable[float]) -> list[float]:
    vals = [float(v) for v in values]
    if not vals:
        return []
    min_v, max_v = min(vals), max(vals)
    denom = max_v - min_v + 1e-6
    return [(v - min_v) / denom for v in vals]


def _as_rows(conn: sqlite3.Connection, query: str) -> list[dict[str, Any]]:
    rows = conn.execute(query).fetchall()
    return [dict(r) for r in rows]


def load_data(db_path: str) -> tuple[list[Developer], list[Task], list[tuple[int, int]]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    try:
        dev_rows = _as_rows(conn, "SELECT * FROM developers")
        task_rows = _as_rows(conn, "SELECT * FROM tasks")
    except sqlite3.Error as exc:
        conn.close()
        raise RuntimeError(f"Failed to read developers/tasks: {exc}") from exc

    exp_norm = normalize([r.get("experience_years", 0.0) or 0.0 for r in dev_rows])
    quality_norm = normalize([r.get("quality_score", 0.0) or 0.0 for r in dev_rows])
    commits_norm = normalize([r.get("commit_count", 0.0) or 0.0 for r in dev_rows])

    developers: list[Developer] = []
    for idx, row in enumerate(dev_rows):
        skills = set(_safe_json_list(row.get("skills_vector")))
        delay_ratio = float(row.get("delay_ratio", 0.2) or 0.2)

        efficiency = (
            0.5 * quality_norm[idx]
            + 0.3 * exp_norm[idx]
            + 0.2 * commits_norm[idx]
        ) / (1.0 + max(0.0, delay_ratio))

        if not skills:
            efficiency *= 0.25

        developers.append(
            Developer(
                developer_id=int(row["developer_id"]),
                skills=skills,
                experience_years=float(row.get("experience_years", 0.0) or 0.0),
                quality_score=float(row.get("quality_score", 0.0) or 0.0),
                delay_ratio=delay_ratio,
                commit_count=float(row.get("commit_count", 0.0) or 0.0),
                avg_hours_per_day=float(row.get("avg_hours_per_day", 6.0) or 6.0),
                efficiency=max(efficiency, 0.05),
                available_at=0.0,
            )
        )

    tasks: list[Task] = []
    for row in task_rows:
        tasks.append(
            Task(
                task_id=int(row["task_id"]),
                required_skills=set(_safe_json_list(row.get("required_skills"))),
                estimated_hours=max(float(row.get("estimated_hours", 1.0) or 1.0), 0.1),
            )
        )

    dependencies: list[tuple[int, int]] = []
    try:
        dep_rows = _as_rows(conn, "SELECT * FROM dependencies")
        for row in dep_rows:
            parent = row.get("parent_task_id", row.get("parent"))
            child = row.get("child_task_id", row.get("child"))
            if parent is None or child is None:
                continue
            dependencies.append((int(child), int(parent)))
    except sqlite3.Error:
        dependencies = []

    conn.close()
    return developers, tasks, dependencies


def load_task_history(db_path: str) -> dict[int, list[float]]:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    history: dict[int, list[float]] = {}
    try:
        rows = conn.execute("SELECT task_id, actual_hours FROM task_history").fetchall()
        for r in rows:
            t_id = int(r["task_id"])
            history.setdefault(t_id, []).append(float(r["actual_hours"]))
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return history
