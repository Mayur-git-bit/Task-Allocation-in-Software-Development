from __future__ import annotations

import itertools
import json
import random
import uuid
from datetime import datetime, timezone
from typing import Any

import networkx as nx
import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .db import DEFAULT_DB_PATH, ensure_schema, get_conn, parse_json_list


def _id(prefix: str) -> str:
	return f"{prefix}_{uuid.uuid4().hex[:10]}"


def _human_state(workload: float) -> str:
	if workload < 0.35:
		return "idle"
	if workload <= 0.85:
		return "optimal"
	return "overloaded"


class ProjectCreateRequest(BaseModel):
	name: str
	description: str | None = None
	status: str = Field(default="in_progress", pattern="^(in_progress|completed)$")
	deadline: str


class ProjectUpdateRequest(BaseModel):
	status: str | None = Field(default=None, pattern="^(in_progress|completed)$")
	deadline: str | None = None


class DeveloperCreateRequest(BaseModel):
	name: str
	skills: list[str] = Field(default_factory=list)
	availability: float = Field(default=1.0, ge=0.0, le=1.0)
	current_workload: float = Field(default=0.0, ge=0.0, le=1.0)
	status: str = Field(default="available", pattern="^(available|busy)$")


class TaskCreateRequest(BaseModel):
	title: str
	description: str | None = None
	priority: int = 3
	estimated_hours: float = 1.0
	deadline: str | None = None
	required_skills: list[str] = Field(default_factory=list)
	complexity: float = 1.0
	developers_required: int = Field(default=1, ge=1, le=6)
	dependency_ids: list[str] = Field(default_factory=list)


class TaskUpdateRequest(BaseModel):
	status: str | None = Field(default=None, pattern="^(pending|in_progress|completed)$")


class OptimizeRequest(BaseModel):
	simulation_runs: int = Field(default=300, ge=30, le=5000)
	seed: int | None = None
	task_id: str | None = None


class FeasibilityPreviewRequest(BaseModel):
	deadline: str
	project_id: str | None = None
	simulation_runs: int = Field(default=500, ge=50, le=8000)


class ConfirmAllocationRequest(BaseModel):
	task_id: str
	developer_ids: list[str] = Field(default_factory=list, min_length=1)
	estimated_completion_time: float | None = Field(default=None, gt=0)


def _parse_dt(raw: str | None) -> datetime | None:
	if not raw:
		return None
	try:
		dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
		if dt.tzinfo is None:
			dt = dt.replace(tzinfo=timezone.utc)
		return dt.astimezone(timezone.utc)
	except Exception:
		return None


def _deadline_hours_from_now(deadline: str | None) -> float | None:
	dt = _parse_dt(deadline)
	if not dt:
		return None
	now = datetime.now(timezone.utc)
	return (dt - now).total_seconds() / 3600.0


def _feasibility_category(score: float) -> str:
	if score >= 75:
		return "Feasible"
	if score >= 40:
		return "Risky"
	return "Unlikely"


def _build_project_graph(tasks: list[dict[str, Any]]) -> tuple[nx.DiGraph, list[str], dict[str, list[str]]]:
	g = nx.DiGraph()
	task_ids = {t["id"] for t in tasks}
	for t in tasks:
		g.add_node(t["id"])
	for t in tasks:
		deps = [d for d in parse_json_list(t.get("dependency_ids")) if d in task_ids]
		for dep in deps:
			g.add_edge(dep, t["id"])
	if not nx.is_directed_acyclic_graph(g):
		raise ValueError("Task dependency graph contains a cycle")
	topo = list(nx.topological_sort(g))
	dep_map = {tid: list(g.predecessors(tid)) for tid in topo}
	return g, topo, dep_map


def _task_team(
	task: dict[str, Any],
	all_devs: list[dict[str, Any]],
	existing_assignments: dict[str, list[str]],
) -> list[dict[str, Any]]:
	assigned_ids = existing_assignments.get(task["id"], [])
	if assigned_ids:
		by_id = {d["id"]: d for d in all_devs}
		return [by_id[d] for d in assigned_ids if d in by_id]

	required = set(parse_json_list(task.get("required_skills")))
	count = max(1, int(task.get("developers_required") or 1))
	scored: list[tuple[dict[str, Any], float]] = []
	for d in all_devs:
		dskills = set(parse_json_list(d.get("skills")))
		skill_match = len(required & dskills) / max(1, len(required)) if required else 0.7
		fitness = 0.65 * skill_match + 0.35 * (1 - float(d.get("current_workload") or 0.0))
		scored.append((d, fitness))
	scored.sort(key=lambda x: x[1], reverse=True)
	return [x[0] for x in scored[: min(count, len(scored))]]


def _task_duration_distribution(task: dict[str, Any], team: list[dict[str, Any]]) -> tuple[float, float, float]:
	base = max(float(task.get("estimated_hours") or 1.0), 0.2)
	required = set(parse_json_list(task.get("required_skills")))
	if not team:
		mean = base * 1.4
		return mean, max(0.2, mean * 0.20), 1.0

	eff_parts = []
	workloads = []
	for dev in team:
		workload = float(dev.get("current_workload") or 0.0)
		availability = float(dev.get("availability") or 1.0)
		dskills = set(parse_json_list(dev.get("skills")))
		skill_match = len(required & dskills) / max(1, len(required)) if required else 0.75
		individual = availability * (1.15 - 0.75 * workload) * (0.55 + 0.9 * skill_match)
		eff_parts.append(max(0.12, individual))
		workloads.append(workload)

	team_speed = sum(eff_parts)
	avg_workload = float(np.mean(workloads)) if workloads else 0.0
	overload_penalty = 1.0 + max(0.0, avg_workload - 0.75) * 0.8
	mean = (base / max(team_speed, 0.2)) * overload_penalty
	std = max(0.15 * mean, 0.2)
	return mean, std, avg_workload


def _critical_path_estimate(
	topo: list[str],
	dep_map: dict[str, list[str]],
	mean_duration: dict[str, float],
) -> float:
	dp: dict[str, float] = {}
	for tid in topo:
		dep_end = max((dp[d] for d in dep_map[tid]), default=0.0)
		dp[tid] = dep_end + mean_duration[tid]
	return max(dp.values(), default=0.0)


def _simulate_project_feasibility(
	conn: Any,
	project_id: str,
	deadline: str,
	runs: int = 500,
) -> dict[str, Any]:
	deadline_hours = _deadline_hours_from_now(deadline)
	if deadline_hours is None:
		raise ValueError("Invalid deadline format")

	tasks = [
		dict(r)
		for r in conn.execute(
			"SELECT * FROM tasks WHERE project_id = ? AND status != 'completed' ORDER BY created_at ASC",
			(project_id,),
		).fetchall()
	]
	if not tasks:
		score = 100.0 if deadline_hours >= 0 else 0.0
		return {
			"feasibility_score": round(score, 2),
			"category": _feasibility_category(score),
			"expected_completion_time": 0.0,
			"worst_case_time": 0.0,
			"reasoning": "No pending tasks yet; add tasks for a meaningful simulation.",
			"distribution": [0.0],
			"deadline_hours_from_now": round(deadline_hours, 2),
		}

	all_devs = [dict(r) for r in conn.execute("SELECT * FROM developers ORDER BY created_at ASC").fetchall()]
	if not all_devs:
		raise ValueError("No developers found")

	g, topo, dep_map = _build_project_graph(tasks)
	indegree_max = max((g.in_degree(n) for n in g.nodes), default=0)

	assignment_rows = conn.execute(
		"""
		SELECT a.task_id, a.developer_id
		FROM task_assignments a
		JOIN tasks t ON t.id = a.task_id
		WHERE t.project_id = ?
		""",
		(project_id,),
	).fetchall()
	existing_assignments: dict[str, list[str]] = {}
	for r in assignment_rows:
		existing_assignments.setdefault(r["task_id"], []).append(r["developer_id"])

	task_map = {t["id"]: t for t in tasks}
	teams: dict[str, list[dict[str, Any]]] = {}
	means: dict[str, float] = {}
	stds: dict[str, float] = {}
	avg_workloads: dict[str, float] = {}
	for tid, task in task_map.items():
		team = _task_team(task, all_devs, existing_assignments)
		teams[tid] = team
		mean, std, avg_wl = _task_duration_distribution(task, team)
		means[tid] = mean
		stds[tid] = std
		avg_workloads[tid] = avg_wl

	critical_path_hours = _critical_path_estimate(topo, dep_map, means)

	results: list[float] = []
	for _ in range(max(1, runs)):
		dev_available = {d["id"]: 0.0 for d in all_devs}
		end_times: dict[str, float] = {}
		for tid in topo:
			dep_ready = max((end_times.get(dep, 0.0) for dep in dep_map[tid]), default=0.0)
			team = teams[tid]
			resource_ready = max((dev_available[d["id"]] for d in team), default=0.0)
			start = max(dep_ready, resource_ready)

			duration = float(np.random.normal(means[tid], stds[tid]))
			duration = max(0.1, duration)
			if avg_workloads[tid] > 0.85:
				duration *= 1.1

			end = start + duration
			end_times[tid] = end
			for d in team:
				dev_available[d["id"]] = end

		results.append(max(end_times.values(), default=0.0))

	arr = np.array(results, dtype=float)
	expected = float(np.mean(arr)) if len(arr) else 0.0
	p95 = float(np.percentile(arr, 95)) if len(arr) else 0.0
	on_time = int(np.sum(arr <= deadline_hours)) if deadline_hours is not None else 0
	score = float((on_time / max(1, len(results))) * 100.0)
	category = _feasibility_category(score)

	reasons: list[str] = []
	if critical_path_hours > deadline_hours:
		reasons.append("Critical path exceeds deadline")
	if indegree_max >= 3:
		reasons.append("High dependency bottleneck")
	if float(np.mean(list(avg_workloads.values()) or [0.0])) > 0.75:
		reasons.append("Workload penalties likely to delay execution")
	if not reasons:
		reasons.append("Schedule appears balanced against current resource capacity")

	return {
		"feasibility_score": round(score, 2),
		"category": category,
		"expected_completion_time": round(expected, 2),
		"worst_case_time": round(p95, 2),
		"reasoning": "; ".join(reasons),
		"distribution": [float(x) for x in results],
		"deadline_hours_from_now": round(deadline_hours, 2),
		"critical_path_hours": round(float(critical_path_hours), 2),
	}


def _record_feasibility(conn: Any, project_id: str, deadline: str, result: dict[str, Any]) -> None:
	conn.execute(
		"UPDATE projects SET feasibility_score = ?, deadline = ? WHERE id = ?",
		(float(result["feasibility_score"]), deadline, project_id),
	)
	conn.execute(
		"""
		INSERT INTO feasibility_history(
			id, project_id, deadline, feasibility_score, expected_completion_time,
			worst_case_time, category, reasoning, distribution_json
		) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
		""",
		(
			_id("fhs"),
			project_id,
			deadline,
			float(result["feasibility_score"]),
			float(result["expected_completion_time"]),
			float(result["worst_case_time"]),
			str(result["category"]),
			str(result["reasoning"]),
			json.dumps(result.get("distribution") or []),
		),
	)


def _tasks_analytics(tasks: list[dict[str, Any]]) -> dict[str, Any]:
	total = len(tasks)
	completed = sum(1 for t in tasks if t.get("status") == "completed")
	pending = sum(1 for t in tasks if t.get("status") == "pending")
	overdue = 0
	now = datetime.now(timezone.utc)
	for t in tasks:
		if t.get("status") == "completed":
			continue
		deadline = t.get("deadline")
		if not deadline:
			continue
		try:
			dline = datetime.fromisoformat(str(deadline).replace("Z", "+00:00"))
			if dline.tzinfo is None:
				dline = dline.replace(tzinfo=timezone.utc)
			if dline < now:
				overdue += 1
		except Exception:
			continue
	return {
		"completion_rate": round((completed / total), 3) if total else 0.0,
		"pending_count": pending,
		"overdue_count": overdue,
	}


def _project_risk(tasks: list[dict[str, Any]]) -> str:
	a = _tasks_analytics(tasks)
	ratio = a["overdue_count"] / max(1, len(tasks))
	if ratio > 0.35:
		return "high"
	if ratio > 0.15:
		return "medium"
	return "low"


def _simulate(conn: Any, project_id: str, runs: int, seed: int | None) -> dict[str, Any]:
	if seed is not None:
		random.seed(seed)
		np.random.seed(seed)

	tasks_all = [
		dict(r)
		for r in conn.execute(
			"SELECT * FROM tasks WHERE project_id = ? AND status != 'completed' ORDER BY created_at ASC",
			(project_id,),
		).fetchall()
	]
	if not tasks_all:
		raise ValueError("No pending tasks found")
	selected = tasks_all[0]
	tasks = [selected]
	# If caller passes a specific task_id through context, it will be added externally.

	developers = [dict(r) for r in conn.execute("SELECT * FROM developers ORDER BY created_at ASC").fetchall()]
	if not developers:
		raise ValueError("No developers found")

	scenarios = []
	for task in tasks:
		req = set(parse_json_list(task.get("required_skills")))
		k = max(1, int(task.get("developers_required") or 1))
		scored = []
		for d in developers:
			dskills = set(parse_json_list(d.get("skills")))
			sm = len(req & dskills) / max(1, len(req)) if req else 0.7
			scored.append((d, sm))
		scored.sort(key=lambda x: (x[1], 1 - float(x[0].get("current_workload") or 0.0)), reverse=True)
		top = scored[: min(6, len(scored))]

		combos = []
		for cmb in itertools.combinations(top, min(k, len(top))):
			devs = [x[0] for x in cmb]
			sm = float(np.mean([x[1] for x in cmb]))
			wl = float(np.mean([float(d.get("current_workload") or 0.0) for d in devs]))
			av = float(np.mean([float(d.get("availability") or 1.0) for d in devs]))
			samples = []
			scores = []
			base_h = max(float(task.get("estimated_hours") or 1), 0.2)
			for _ in range(max(15, runs // 2)):
				vel = sum(max(0.1, float(d.get("availability") or 1.0) * (1.1 - float(d.get("current_workload") or 0))) for d in devs)
				vel *= max(0.3, np.random.normal(1, 0.12))
				t = max(0.2, base_h / max(vel, 0.1))
				samples.append(t)
				score = 0.45 * sm + 0.35 * (1 / (1 + t)) + 0.20 * (1 - min(1.0, wl)) - 0.15 * max(0.0, 0.8 - av)
				scores.append(float(score))
			combos.append(
				{
					"task_id": task["id"],
					"task_title": task["title"],
					"developers": [{"id": d["id"], "name": d["name"]} for d in devs],
					"estimated_completion_time": float(np.mean(samples)),
					"workload_percent": round(wl * 100, 2),
					"score": float(np.mean(scores)),
					"skill_match": sm,
					"availability": av,
				}
			)
		if combos:
			scenarios.extend(combos)

	if not scenarios:
		raise ValueError("No feasible combinations")

	best = max(scenarios, key=lambda x: (x["score"], -x["estimated_completion_time"]))
	med = float(np.median([x["score"] for x in scenarios]))
	balanced = min(scenarios, key=lambda x: abs(x["score"] - med))
	feasible = sorted([x for x in scenarios if x["score"] > 0.15], key=lambda x: x["score"])
	worst = feasible[0] if feasible else min(scenarios, key=lambda x: x["score"])

	def _reason(label: str, x: dict[str, Any]) -> str:
		return (
			f"{label}: skill={x['skill_match']:.2f}, availability={x['availability']:.2f}, "
			f"workload={x['workload_percent']:.1f}%, expected={x['estimated_completion_time']:.2f}h"
		)

	return {
		"best_case": {**best, "reasoning": _reason("Best case", best)},
		"balanced_case": {**balanced, "reasoning": _reason("Balanced case", balanced)},
		"worst_case": {**worst, "reasoning": _reason("Worst feasible case", worst)},
	}


def _simulate_selected_task(
	conn: Any,
	project_id: str,
	runs: int,
	seed: int | None,
	task_id: str | None,
) -> dict[str, Any]:
	if seed is not None:
		random.seed(seed)
		np.random.seed(seed)

	tasks_all = [
		dict(r)
		for r in conn.execute(
			"SELECT * FROM tasks WHERE project_id = ? AND status != 'completed' ORDER BY created_at ASC",
			(project_id,),
		).fetchall()
	]
	if not tasks_all:
		raise ValueError("No pending tasks found")
	if task_id:
		tasks = [t for t in tasks_all if t["id"] == task_id]
		if not tasks:
			raise ValueError("Selected task not found in this project")
	else:
		tasks = [tasks_all[0]]

	developers = [dict(r) for r in conn.execute("SELECT * FROM developers ORDER BY created_at ASC").fetchall()]
	if not developers:
		raise ValueError("No developers found")

	task = tasks[0]
	req = set(parse_json_list(task.get("required_skills")))
	k = max(1, int(task.get("developers_required") or 1))
	scored = []
	for d in developers:
		dskills = set(parse_json_list(d.get("skills")))
		sm = len(req & dskills) / max(1, len(req)) if req else 0.7
		scored.append((d, sm))
	scored.sort(key=lambda x: (x[1], 1 - float(x[0].get("current_workload") or 0.0)), reverse=True)
	top = scored[: min(6, len(scored))]

	combos = []
	for cmb in itertools.combinations(top, min(k, len(top))):
		devs = [x[0] for x in cmb]
		sm = float(np.mean([x[1] for x in cmb]))
		wl = float(np.mean([float(d.get("current_workload") or 0.0) for d in devs]))
		av = float(np.mean([float(d.get("availability") or 1.0) for d in devs]))
		samples = []
		scores = []
		base_h = max(float(task.get("estimated_hours") or 1), 0.2)
		for _ in range(max(20, runs)):
			vel = sum(max(0.1, float(d.get("availability") or 1.0) * (1.1 - float(d.get("current_workload") or 0))) for d in devs)
			vel *= max(0.3, np.random.normal(1, 0.12))
			t = max(0.2, base_h / max(vel, 0.1))
			samples.append(t)
			score = 0.45 * sm + 0.35 * (1 / (1 + t)) + 0.20 * (1 - min(1.0, wl)) - 0.15 * max(0.0, 0.8 - av)
			scores.append(float(score))
		combos.append(
			{
				"task_id": task["id"],
				"task_title": task["title"],
				"developers": [{"id": d["id"], "name": d["name"]} for d in devs],
				"estimated_completion_time": float(np.mean(samples)),
				"workload_percent": round(wl * 100, 2),
				"score": float(np.mean(scores)),
				"skill_match": sm,
				"availability": av,
			}
		)

	if not combos:
		raise ValueError("No feasible combinations")

	best = max(combos, key=lambda x: (x["score"], -x["estimated_completion_time"]))
	med = float(np.median([x["score"] for x in combos]))
	balanced = min(combos, key=lambda x: abs(x["score"] - med))
	feasible = sorted([x for x in combos if x["score"] > 0.15], key=lambda x: x["score"])
	worst = feasible[0] if feasible else min(combos, key=lambda x: x["score"])

	def _reason(label: str, x: dict[str, Any]) -> str:
		return (
			f"{label}: skill={x['skill_match']:.2f}, availability={x['availability']:.2f}, "
			f"workload={x['workload_percent']:.1f}%, expected={x['estimated_completion_time']:.2f}h"
		)

	return {
		"best_case": {**best, "reasoning": _reason("Best case", best)},
		"balanced_case": {**balanced, "reasoning": _reason("Balanced case", balanced)},
		"worst_case": {**worst, "reasoning": _reason("Worst feasible case", worst)},
	}


def create_app() -> FastAPI:
	app = FastAPI(title="Task Allocation API", version="1.0.0")

	app.add_middleware(
		CORSMiddleware,
		allow_origins=["*"],
		allow_credentials=True,
		allow_methods=["*"],
		allow_headers=["*"],
	)

	ensure_schema(DEFAULT_DB_PATH)

	@app.get("/health")
	def health() -> dict[str, str]:
		return {"status": "ok"}

	@app.get("/projects")
	def list_projects(
		status: str | None = None,
		risk_level: str | None = Query(default=None, pattern="^(low|medium|high)$"),
		search: str | None = None,
	) -> list[dict[str, Any]]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			rows = [dict(r) for r in conn.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()]
			out = []
			for p in rows:
				tasks = [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE project_id = ?", (p["id"],)).fetchall()]
				p["task_count"] = len(tasks)
				p["risk_level"] = _project_risk(tasks)
				p["feasibility_category"] = _feasibility_category(float(p.get("feasibility_score") or 0.0))
				if status and p.get("status") != status:
					continue
				if risk_level and p.get("risk_level") != risk_level:
					continue
				if search and search.lower() not in (p.get("name") or "").lower():
					continue
				out.append(p)
			return out
		finally:
			conn.close()

	@app.post("/projects/feasibility-preview")
	def feasibility_preview(request: FeasibilityPreviewRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			if request.project_id:
				if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (request.project_id,)).fetchone():
					raise HTTPException(status_code=404, detail="Project not found")
				result = _simulate_project_feasibility(conn, request.project_id, request.deadline, request.simulation_runs)
				return {
					"project_id": request.project_id,
					**result,
				}

			# Project is not created yet. Return a structured, pre-confirmation response.
			delta = _deadline_hours_from_now(request.deadline)
			if delta is None:
				raise HTTPException(status_code=400, detail="Invalid deadline format")
			score = 100.0 if delta >= 0 else 0.0
			return {
				"project_id": None,
				"feasibility_score": round(score, 2),
				"category": _feasibility_category(score),
				"expected_completion_time": 0.0,
				"worst_case_time": 0.0,
				"reasoning": "Pre-creation preview has no tasks yet. Add tasks/resources after creation for realistic feasibility.",
				"distribution": [0.0],
				"deadline_hours_from_now": round(delta, 2),
			}
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		finally:
			conn.close()

	@app.post("/projects")
	def create_project(request: ProjectCreateRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			if _parse_dt(request.deadline) is None:
				raise HTTPException(status_code=400, detail="Invalid deadline format")
			pid = _id("proj")
			conn.execute(
				"INSERT INTO projects(id, name, description, status, deadline, feasibility_score) VALUES (?, ?, ?, ?, ?, ?)",
				(pid, request.name.strip(), request.description, request.status, request.deadline, 0.0),
			)
			result = _simulate_project_feasibility(conn, pid, request.deadline, runs=500)
			_record_feasibility(conn, pid, request.deadline, result)
			conn.commit()
			return {"id": pid, "message": "Project created", "feasibility": result}
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		finally:
			conn.close()

	@app.patch("/projects/{project_id}")
	def patch_project(project_id: str, request: ProjectUpdateRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
			if not row:
				raise HTTPException(status_code=404, detail="Project not found")
			current = dict(row)
			new_deadline = request.deadline if request.deadline is not None else current.get("deadline")
			if new_deadline and _parse_dt(new_deadline) is None:
				raise HTTPException(status_code=400, detail="Invalid deadline format")
			conn.execute(
				"UPDATE projects SET status = ?, deadline = ? WHERE id = ?",
				(request.status or current["status"], new_deadline, project_id),
			)
			if request.deadline is not None:
				result = _simulate_project_feasibility(conn, project_id, new_deadline, runs=500)
				_record_feasibility(conn, project_id, new_deadline, result)
			else:
				result = None
			conn.commit()
			return {"message": "Project updated", "feasibility": result}
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		finally:
			conn.close()

	@app.get("/projects/{project_id}/analytics")
	def project_analytics(project_id: str) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
			if not proj:
				raise HTTPException(status_code=404, detail="Project not found")

			history = [
				dict(r)
				for r in conn.execute(
					"SELECT * FROM feasibility_history WHERE project_id = ? ORDER BY created_at ASC",
					(project_id,),
				).fetchall()
			]
			latest = history[-1] if history else None
			distribution = []
			if latest and latest.get("distribution_json"):
				try:
					distribution = json.loads(latest["distribution_json"]) or []
				except Exception:
					distribution = []

			histogram: list[dict[str, Any]] = []
			if distribution:
				arr = np.array(distribution, dtype=float)
				counts, edges = np.histogram(arr, bins=min(12, max(4, int(np.sqrt(len(arr))))))
				for i, c in enumerate(counts):
					histogram.append(
						{
							"bucket_start": round(float(edges[i]), 2),
							"bucket_end": round(float(edges[i + 1]), 2),
							"count": int(c),
						}
					)

			trend = [
				{
					"time": h.get("created_at"),
					"feasibility_score": float(h.get("feasibility_score") or 0.0),
				}
				for h in history
			]

			return {
				"project_id": project_id,
				"deadline": proj["deadline"],
				"deadline_hours_from_now": round(float(_deadline_hours_from_now(proj["deadline"]) or 0.0), 2),
				"mean_completion_time": float(latest.get("expected_completion_time") or 0.0) if latest else 0.0,
				"p95_completion_time": float(latest.get("worst_case_time") or 0.0) if latest else 0.0,
				"histogram": histogram,
				"trend": trend,
			}
		finally:
			conn.close()

	@app.get("/developers")
	def list_developers(search: str | None = None) -> list[dict[str, Any]]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			q = "SELECT * FROM developers"
			args: list[Any] = []
			if search:
				q += " WHERE LOWER(name) LIKE ?"
				args.append(f"%{search.lower()}%")
			q += " ORDER BY created_at DESC"
			devs = [dict(r) for r in conn.execute(q, args).fetchall()]
			out = []
			for d in devs:
				assignments = [
					dict(r)
					for r in conn.execute(
						"""
						SELECT t.project_id, p.name AS project_name, t.title AS task_title
						FROM task_assignments a
						JOIN tasks t ON t.id = a.task_id
						JOIN projects p ON p.id = t.project_id
						WHERE a.developer_id = ?
						""",
						(d["id"],),
					).fetchall()
				]
				out.append(
					{
						**d,
						"skills": parse_json_list(d.get("skills")),
						"assigned_projects": sorted(list({x["project_name"] for x in assignments})),
						"assigned_tasks": assignments,
						"workload_percent": round(float(d.get("current_workload") or 0) * 100, 2),
						"human_state": _human_state(float(d.get("current_workload") or 0)),
					}
				)
			return out
		finally:
			conn.close()

	@app.post("/developers")
	def create_developer(request: DeveloperCreateRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			did = _id("dev")
			conn.execute(
				"INSERT INTO developers(id, name, skills, availability, current_workload, status) VALUES (?, ?, ?, ?, ?, ?)",
				(
					did,
					request.name.strip(),
					json.dumps(request.skills),
					request.availability,
					request.current_workload,
					request.status,
				),
			)
			conn.commit()
			return {"id": did, "message": "Developer created"}
		finally:
			conn.close()

	@app.get("/projects/{project_id}/tasks")
	def list_tasks(project_id: str) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			project = conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
			if not project:
				raise HTTPException(status_code=404, detail="Project not found")
			tasks = [dict(r) for r in conn.execute("SELECT * FROM tasks WHERE project_id = ? ORDER BY created_at DESC", (project_id,)).fetchall()]
			now = datetime.now(timezone.utc)
			for t in tasks:
				assigned = [
					dict(r)
					for r in conn.execute(
						"""
						SELECT d.id AS developer_id, d.name AS developer_name
						FROM task_assignments a
						JOIN developers d ON d.id = a.developer_id
						WHERE a.task_id = ?
						""",
						(t["id"],),
					).fetchall()
				]
				t["assigned_developers"] = assigned
				t["deadline_countdown_hours"] = None
				if t.get("deadline"):
					try:
						dline = datetime.fromisoformat(str(t["deadline"]).replace("Z", "+00:00"))
						if dline.tzinfo is None:
							dline = dline.replace(tzinfo=timezone.utc)
						t["deadline_countdown_hours"] = round((dline - now).total_seconds() / 3600, 2)
					except Exception:
						pass
			return {"tasks": tasks, "analytics": _tasks_analytics(tasks)}
		finally:
			conn.close()

	@app.post("/projects/{project_id}/tasks")
	def create_task(project_id: str, request: TaskCreateRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
				raise HTTPException(status_code=404, detail="Project not found")
			tid = _id("task")
			conn.execute(
				"""
				INSERT INTO tasks(
					id, project_id, title, description, priority, estimated_hours,
					deadline, required_skills, complexity, developers_required, dependency_ids
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
				""",
				(
					tid,
					project_id,
					request.title,
					request.description,
					request.priority,
					request.estimated_hours,
					request.deadline,
					json.dumps(request.required_skills),
					request.complexity,
					request.developers_required,
					json.dumps(request.dependency_ids),
				),
			)
			project_row = conn.execute("SELECT deadline FROM projects WHERE id = ?", (project_id,)).fetchone()
			if project_row and project_row["deadline"]:
				try:
					result = _simulate_project_feasibility(conn, project_id, project_row["deadline"], runs=400)
					_record_feasibility(conn, project_id, project_row["deadline"], result)
				except Exception:
					pass
			conn.commit()
			return {"id": tid, "message": "Task created"}
		finally:
			conn.close()

	@app.patch("/projects/{project_id}/tasks/{task_id}")
	def patch_task(project_id: str, task_id: str, request: TaskUpdateRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			row = conn.execute("SELECT * FROM tasks WHERE id = ? AND project_id = ?", (task_id, project_id)).fetchone()
			if not row:
				raise HTTPException(status_code=404, detail="Task not found")
			curr = dict(row)
			new_status = request.status or curr["status"]
			completed_at = datetime.now(timezone.utc).isoformat() if new_status == "completed" else None
			conn.execute(
				"UPDATE tasks SET status = ?, completed_at = ? WHERE id = ? AND project_id = ?",
				(new_status, completed_at, task_id, project_id),
			)
			project_row = conn.execute("SELECT deadline FROM projects WHERE id = ?", (project_id,)).fetchone()
			if project_row and project_row["deadline"]:
				try:
					result = _simulate_project_feasibility(conn, project_id, project_row["deadline"], runs=400)
					_record_feasibility(conn, project_id, project_row["deadline"], result)
				except Exception:
					pass
			conn.commit()
			return {"message": "Task updated"}
		finally:
			conn.close()

	@app.get("/projects/{project_id}/dag")
	def dag_stub(project_id: str) -> dict[str, Any]:
		return {"project_id": project_id, "nodes": [], "edges": [], "critical_path": []}

	@app.post("/projects/{project_id}/confirm-allocation")
	def confirm_allocation(project_id: str, request: ConfirmAllocationRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			project = conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
			if not project:
				raise HTTPException(status_code=404, detail="Project not found")

			task = conn.execute("SELECT * FROM tasks WHERE id = ? AND project_id = ?", (request.task_id, project_id)).fetchone()
			if not task:
				raise HTTPException(status_code=404, detail="Task not found for this project")

			rows = conn.execute(
				f"SELECT id, current_workload FROM developers WHERE id IN ({','.join(['?'] * len(request.developer_ids))})",
				request.developer_ids,
			).fetchall()
			found_ids = {r["id"] for r in rows}
			missing = [x for x in request.developer_ids if x not in found_ids]
			if missing:
				raise HTTPException(status_code=404, detail=f"Developer(s) not found: {', '.join(missing)}")

			# Replace current assignment set for this task.
			conn.execute("DELETE FROM task_assignments WHERE task_id = ?", (request.task_id,))

			task_estimated = float(dict(task).get("estimated_hours") or 1.0)
			assign_hours_total = float(request.estimated_completion_time or task_estimated)
			per_dev_hours = max(0.1, assign_hours_total / max(1, len(request.developer_ids)))

			for dev_id in request.developer_ids:
				conn.execute(
					"INSERT INTO task_assignments(id, task_id, developer_id, assigned_hours, status) VALUES (?, ?, ?, ?, ?)",
					(_id("asg"), request.task_id, dev_id, per_dev_hours, "assigned"),
				)
				curr = conn.execute("SELECT current_workload FROM developers WHERE id = ?", (dev_id,)).fetchone()
				curr_workload = float(curr["current_workload"] or 0.0) if curr else 0.0
				workload_bump = per_dev_hours / 40.0
				new_workload = min(1.0, curr_workload + workload_bump)
				status = "busy" if new_workload >= 0.7 else "available"
				conn.execute(
					"UPDATE developers SET current_workload = ?, status = ? WHERE id = ?",
					(new_workload, status, dev_id),
				)

			conn.execute(
				"UPDATE tasks SET status = CASE WHEN status = 'completed' THEN 'completed' ELSE 'in_progress' END WHERE id = ? AND project_id = ?",
				(request.task_id, project_id),
			)
			project_row = conn.execute("SELECT deadline FROM projects WHERE id = ?", (project_id,)).fetchone()
			if project_row and project_row["deadline"]:
				try:
					result = _simulate_project_feasibility(conn, project_id, project_row["deadline"], runs=400)
					_record_feasibility(conn, project_id, project_row["deadline"], result)
				except Exception:
					pass
			conn.commit()
			return {
				"message": "Allocation confirmed",
				"task_id": request.task_id,
				"developer_ids": request.developer_ids,
				"assigned_hours_per_developer": round(per_dev_hours, 2),
			}
		finally:
			conn.close()

	@app.post("/projects/{project_id}/optimize")
	def optimize(project_id: str, request: OptimizeRequest) -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			if not conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone():
				raise HTTPException(status_code=404, detail="Project not found")
			scenarios = _simulate_selected_task(conn, project_id, request.simulation_runs, request.seed, request.task_id)
			return {
				"project_id": project_id,
				"task_id": scenarios.get("best_case", {}).get("task_id"),
				"scenarios": scenarios,
				"tasks": list_tasks(project_id)["tasks"],
				"developers": list_developers(None),
				"dag": {"nodes": [], "edges": [], "critical_path": []},
			}
		except ValueError as exc:
			raise HTTPException(status_code=400, detail=str(exc)) from exc
		finally:
			conn.close()

	@app.get("/developers/analytics")
	def developers_analytics() -> dict[str, Any]:
		conn = get_conn(DEFAULT_DB_PATH)
		try:
			devs = [dict(r) for r in conn.execute("SELECT * FROM developers ORDER BY name ASC").fetchall()]
			workload_distribution = [
				{
					"developer": d["name"],
					"workload_percent": round(float(d.get("current_workload") or 0.0) * 100, 2),
				}
				for d in devs
			]

			rows = conn.execute(
				"SELECT completed_at FROM tasks WHERE completed_at IS NOT NULL ORDER BY completed_at ASC"
			).fetchall()
			by_day: dict[str, int] = {}
			for r in rows:
				ts = str(r["completed_at"])[:10]
				by_day[ts] = by_day.get(ts, 0) + 1
			cum = 0
			task_completion_rate = []
			for day in sorted(by_day.keys()):
				cum += by_day[day]
				task_completion_rate.append({"day": day, "completed": cum})

			heat = []
			assignments = conn.execute(
				"""
				SELECT d.name AS developer_name, d.skills, t.required_skills
				FROM task_assignments a
				JOIN developers d ON d.id = a.developer_id
				JOIN tasks t ON t.id = a.task_id
				"""
			).fetchall()
			counter: dict[tuple[str, str], int] = {}
			for r in assignments:
				dev = r["developer_name"]
				dev_skills = set(parse_json_list(r["skills"]))
				req = set(parse_json_list(r["required_skills"]))
				used = req & dev_skills if req else dev_skills
				for s in used:
					key = (dev, s)
					counter[key] = counter.get(key, 0) + 1
			for (dev, skill), usage in counter.items():
				heat.append({"developer": dev, "skill": skill, "usage": usage})

			return {
				"workload_distribution": workload_distribution,
				"task_completion_rate": task_completion_rate,
				"skill_utilization": heat,
			}
		finally:
			conn.close()

	return app


app = create_app()
