from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = str(Path(__file__).resolve().parents[2] / "app.sqlite")


def get_conn(db_path: str = DEFAULT_DB_PATH) -> sqlite3.Connection:
	conn = sqlite3.connect(db_path)
	conn.row_factory = sqlite3.Row
	conn.execute("PRAGMA foreign_keys = ON")
	return conn


def parse_json_list(raw: Any) -> list[str]:
	if raw is None:
		return []
	if isinstance(raw, list):
		return [str(x).strip() for x in raw if str(x).strip()]
	try:
		parsed = json.loads(raw)
		if isinstance(parsed, list):
			return [str(x).strip() for x in parsed if str(x).strip()]
	except Exception:
		pass
	return []


def ensure_schema(db_path: str = DEFAULT_DB_PATH) -> None:
	conn = get_conn(db_path)
	conn.executescript(
		"""
		CREATE TABLE IF NOT EXISTS projects (
			id TEXT PRIMARY KEY,
			name TEXT NOT NULL,
			description TEXT,
			status TEXT CHECK(status IN ('in_progress','completed')) DEFAULT 'in_progress',
			deadline DATETIME,
			feasibility_score REAL DEFAULT 0.0,
			created_at DATETIME DEFAULT CURRENT_TIMESTAMP
		);

		CREATE TABLE IF NOT EXISTS developers (
			id TEXT PRIMARY KEY,
			name TEXT NOT NULL,
			skills TEXT,
			availability REAL DEFAULT 1.0,
			current_workload REAL DEFAULT 0.0,
			status TEXT CHECK(status IN ('available','busy')) DEFAULT 'available',
			created_at DATETIME DEFAULT CURRENT_TIMESTAMP
		);

		CREATE TABLE IF NOT EXISTS tasks (
			id TEXT PRIMARY KEY,
			project_id TEXT NOT NULL,
			title TEXT NOT NULL,
			description TEXT,
			status TEXT CHECK(status IN ('pending','in_progress','completed')) DEFAULT 'pending',
			priority INTEGER,
			estimated_hours REAL,
			deadline DATETIME,
			required_skills TEXT,
			complexity REAL,
			developers_required INTEGER DEFAULT 1,
			dependency_ids TEXT DEFAULT '[]',
			completed_at DATETIME,
			created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
			FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
		);

		CREATE TABLE IF NOT EXISTS task_assignments (
			id TEXT PRIMARY KEY,
			task_id TEXT NOT NULL,
			developer_id TEXT NOT NULL,
			assigned_hours REAL,
			status TEXT DEFAULT 'assigned',
			FOREIGN KEY(task_id) REFERENCES tasks(id) ON DELETE CASCADE,
			FOREIGN KEY(developer_id) REFERENCES developers(id) ON DELETE CASCADE
		);

		CREATE TABLE IF NOT EXISTS feasibility_history (
			id TEXT PRIMARY KEY,
			project_id TEXT NOT NULL,
			deadline DATETIME,
			feasibility_score REAL NOT NULL,
			expected_completion_time REAL NOT NULL,
			worst_case_time REAL NOT NULL,
			category TEXT,
			reasoning TEXT,
			distribution_json TEXT,
			created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
			FOREIGN KEY(project_id) REFERENCES projects(id) ON DELETE CASCADE
		);

		CREATE INDEX IF NOT EXISTS idx_tasks_project_id ON tasks(project_id);
		CREATE INDEX IF NOT EXISTS idx_assignments_task_id ON task_assignments(task_id);
		CREATE INDEX IF NOT EXISTS idx_assignments_dev_id ON task_assignments(developer_id);
		CREATE INDEX IF NOT EXISTS idx_feasibility_project ON feasibility_history(project_id);
		"""
	)

	# Migration safety for existing DB files.
	project_cols = {row["name"] for row in conn.execute("PRAGMA table_info(projects)").fetchall()}
	if "feasibility_score" not in project_cols:
		conn.execute("ALTER TABLE projects ADD COLUMN feasibility_score REAL DEFAULT 0.0")

	task_cols = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
	if "completed_at" not in task_cols:
		conn.execute("ALTER TABLE tasks ADD COLUMN completed_at DATETIME")

	conn.commit()
	conn.close()
