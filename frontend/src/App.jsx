import { useEffect, useMemo, useState } from 'react'
import {
	Bar,
	BarChart,
	CartesianGrid,
	Line,
	LineChart,
	ResponsiveContainer,
	Tooltip,
	XAxis,
	YAxis,
} from 'recharts'
import {
	confirmAllocation,
	createDeveloper,
	createProject,
	createTask,
	getDevelopers,
	getDevelopersAnalytics,
	getProjectAnalytics,
	getProjectsFiltered,
	getTasksWithFilters,
	previewFeasibility,
	runOptimization,
	updateProject,
	updateTask,
} from './api'

function deadlineText(hours) {
	if (hours === null || hours === undefined) return 'No deadline'
	if (hours < 0) return `${Math.abs(hours).toFixed(1)}h overdue`
	return `${hours.toFixed(1)}h left`
}

function toDateTimeLocal(raw) {
	if (!raw) return ''
	const d = new Date(raw)
	if (Number.isNaN(d.getTime())) return ''
	const pad = (n) => String(n).padStart(2, '0')
	return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export default function App() {
	const [page, setPage] = useState('home')
	const [sidebarOpen, setSidebarOpen] = useState(false)
	const [loading, setLoading] = useState(false)
	const [error, setError] = useState('')
	const [notice, setNotice] = useState('')

	const [projects, setProjects] = useState([])
	const [selectedProjectId, setSelectedProjectId] = useState('')
	const [projectSearch, setProjectSearch] = useState('')
	const [projectStatusFilter, setProjectStatusFilter] = useState('')
	const [projectRiskFilter, setProjectRiskFilter] = useState('')

	const [developers, setDevelopers] = useState([])
	const [devSearch, setDevSearch] = useState('')

	const [tasksPayload, setTasksPayload] = useState({ tasks: [], analytics: { completion_rate: 0, pending_count: 0, overdue_count: 0 } })
	const [scenarios, setScenarios] = useState(null)
	const [simulationTaskId, setSimulationTaskId] = useState('')

	const [projectAnalytics, setProjectAnalytics] = useState({ histogram: [], trend: [], mean_completion_time: 0, p95_completion_time: 0, deadline_hours_from_now: 0 })
	const [developerAnalytics, setDeveloperAnalytics] = useState({ workload_distribution: [], task_completion_rate: [], skill_utilization: [] })

	const [projectForm, setProjectForm] = useState({ name: '', description: '', deadline: '' })
	const [createPreview, setCreatePreview] = useState(null)
	const [readyToCreate, setReadyToCreate] = useState(false)
	const [deadlineEdit, setDeadlineEdit] = useState('')

	const [developerForm, setDeveloperForm] = useState({
		name: '',
		skills: '',
		availability: 1,
		current_workload: 0,
		status: 'available',
	})
	const [taskForm, setTaskForm] = useState({
		project_id: '',
		title: '',
		description: '',
		priority: 3,
		estimated_hours: 8,
		deadline: '',
		required_skills: '',
		complexity: 1,
		developers_required: 1,
	})

	const [simRuns, setSimRuns] = useState(300)
	const [seed, setSeed] = useState(42)

	const parseSkills = (x) => x.split(',').map((s) => s.trim()).filter(Boolean)
	const selectedProject = useMemo(() => projects.find((p) => p.id === selectedProjectId), [projects, selectedProjectId])

	const refreshProjects = async () => {
		const data = await getProjectsFiltered({
			status: projectStatusFilter || undefined,
			risk_level: projectRiskFilter || undefined,
			search: projectSearch || undefined,
		})
		setProjects(data)
		if (data.length > 0) {
			setSelectedProjectId((prev) => prev || data[0].id)
			setTaskForm((prev) => ({ ...prev, project_id: prev.project_id || data[0].id }))
		}
	}

	const refreshDevelopers = async () => {
		setDevelopers(await getDevelopers(devSearch || ''))
	}

	const refreshProjectTasks = async (projectId) => {
		if (!projectId) return
		const payload = await getTasksWithFilters(projectId)
		setTasksPayload(payload)
		if (payload.tasks.length > 0) {
			setSimulationTaskId((prev) => prev || payload.tasks[0].id)
		}
	}

	const refreshProjectAnalytics = async (projectId) => {
		if (!projectId) return
		setProjectAnalytics(await getProjectAnalytics(projectId))
	}

	const refreshDeveloperAnalytics = async () => {
		setDeveloperAnalytics(await getDevelopersAnalytics())
	}

	useEffect(() => {
		Promise.all([refreshProjects(), refreshDevelopers(), refreshDeveloperAnalytics()]).catch((e) => setError(e.message))
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [])

	useEffect(() => {
		refreshProjects().catch((e) => setError(e.message))
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [projectSearch, projectStatusFilter, projectRiskFilter])

	useEffect(() => {
		refreshDevelopers().catch((e) => setError(e.message))
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [devSearch])

	useEffect(() => {
		if (!selectedProjectId) return
		Promise.all([
			refreshProjectTasks(selectedProjectId),
			refreshProjectAnalytics(selectedProjectId),
		]).catch((e) => setError(e.message))
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [selectedProjectId])

	useEffect(() => {
		if (!selectedProject) return
		setDeadlineEdit(toDateTimeLocal(selectedProject.deadline))
	}, [selectedProject])

	const onCheckCreateFeasibility = async () => {
		if (!projectForm.name.trim()) return setError('Project name is required')
		if (!projectForm.deadline) return setError('Project deadline is required')
		setLoading(true)
		setError('')
		setNotice('')
		try {
			const preview = await previewFeasibility({ deadline: projectForm.deadline, simulation_runs: 500 })
			setCreatePreview(preview)
			setReadyToCreate(true)
		} catch (e) {
			setError(e.message)
			setReadyToCreate(false)
		} finally {
			setLoading(false)
		}
	}

	const onCreateProject = async () => {
		if (!readyToCreate) return setError('Check deadline feasibility first')
		setLoading(true)
		setError('')
		setNotice('')
		try {
			const created = await createProject({
				name: projectForm.name,
				description: projectForm.description,
				status: 'in_progress',
				deadline: projectForm.deadline,
			})
			setNotice(`Project created. Feasibility: ${created?.feasibility?.feasibility_score ?? 0}%`)
			setProjectForm({ name: '', description: '', deadline: '' })
			setCreatePreview(null)
			setReadyToCreate(false)
			await refreshProjects()
		} catch (e) {
			setError(e.message)
		} finally {
			setLoading(false)
		}
	}

	const onUpdateDeadline = async () => {
		if (!selectedProjectId || !deadlineEdit) return
		setLoading(true)
		setError('')
		setNotice('')
		try {
			const res = await updateProject(selectedProjectId, { deadline: deadlineEdit })
			const f = res?.feasibility
			setNotice(f ? `Deadline updated. ${f.category} (${f.feasibility_score}%)` : 'Deadline updated')
			await Promise.all([
				refreshProjects(),
				refreshProjectAnalytics(selectedProjectId),
			])
		} catch (e) {
			setError(e.message)
		} finally {
			setLoading(false)
		}
	}

	const onCreateDeveloper = async () => {
		if (!developerForm.name.trim()) return
		setLoading(true)
		setError('')
		try {
			await createDeveloper({
				...developerForm,
				skills: parseSkills(developerForm.skills),
				availability: Number(developerForm.availability),
				current_workload: Number(developerForm.current_workload),
			})
			setDeveloperForm({ ...developerForm, name: '', skills: '' })
			await Promise.all([refreshDevelopers(), refreshDeveloperAnalytics()])
		} catch (e) {
			setError(e.message)
		} finally {
			setLoading(false)
		}
	}

	const onCreateTask = async () => {
		const projectId = taskForm.project_id || selectedProjectId
		if (!projectId) return setError('Task must have a project_id')
		setLoading(true)
		setError('')
		try {
			await createTask(projectId, {
				title: taskForm.title,
				description: taskForm.description,
				priority: Number(taskForm.priority),
				estimated_hours: Number(taskForm.estimated_hours),
				deadline: taskForm.deadline || null,
				required_skills: parseSkills(taskForm.required_skills),
				complexity: Number(taskForm.complexity),
				developers_required: Number(taskForm.developers_required),
				dependency_ids: [],
			})
			setTaskForm((s) => ({ ...s, title: '', description: '', required_skills: '', project_id: projectId }))
			await Promise.all([
				refreshProjectTasks(projectId),
				refreshProjects(),
				refreshProjectAnalytics(projectId),
			])
		} catch (e) {
			setError(e.message)
		} finally {
			setLoading(false)
		}
	}

	const onRunSimulation = async () => {
		const projectId = selectedProjectId || taskForm.project_id
		if (!projectId) return setError('Select a project for simulation')
		if (!simulationTaskId) return setError('Select a task for simulation')
		setLoading(true)
		setError('')
		setNotice('')
		try {
			const data = await runOptimization(projectId, {
				simulation_runs: Number(simRuns),
				seed: seed === '' ? null : Number(seed),
				task_id: simulationTaskId,
			})
			setScenarios(data.scenarios)
			setTasksPayload((prev) => ({ ...prev, tasks: data.tasks || prev.tasks }))
			setDevelopers(data.developers || [])
		} catch (e) {
			setError(e.message)
		} finally {
			setLoading(false)
		}
	}

	const onConfirmBestCase = async () => {
		const projectId = selectedProjectId || taskForm.project_id
		const best = scenarios?.best_case
		if (!projectId) return setError('Select a project first')
		if (!best?.task_id || !best?.developers?.length) return setError('Run simulation first to get a best-case allocation')
		setLoading(true)
		setError('')
		setNotice('')
		try {
			await confirmAllocation(projectId, {
				task_id: best.task_id,
				developer_ids: best.developers.map((d) => d.id),
				estimated_completion_time: Number(best.estimated_completion_time),
			})
			setNotice('Best-case allocation confirmed and saved.')
			await Promise.all([
				refreshProjectTasks(projectId),
				refreshDevelopers(),
				refreshProjects(),
				refreshProjectAnalytics(projectId),
				refreshDeveloperAnalytics(),
			])
		} catch (e) {
			setError(e.message)
		} finally {
			setLoading(false)
		}
	}

	const onTaskStatusChange = async (taskId, status) => {
		if (!selectedProjectId) return
		try {
			await updateTask(selectedProjectId, taskId, { status })
			await Promise.all([
				refreshProjectTasks(selectedProjectId),
				refreshDevelopers(),
				refreshProjects(),
				refreshProjectAnalytics(selectedProjectId),
				refreshDeveloperAnalytics(),
			])
		} catch (e) {
			setError(e.message)
		}
	}

	const onMarkProjectCompleted = async () => {
		if (!selectedProjectId) return
		try {
			await updateProject(selectedProjectId, { status: 'completed' })
			await refreshProjects()
		} catch (e) {
			setError(e.message)
		}
	}

	const histogramData = (projectAnalytics.histogram || []).map((h) => ({
		range: `${h.bucket_start}-${h.bucket_end}`,
		count: h.count,
	}))

	const heatmapMatrix = useMemo(() => {
		const rows = developerAnalytics.skill_utilization || []
		const devs = [...new Set(rows.map((r) => r.developer))]
		const skills = [...new Set(rows.map((r) => r.skill))]
		const maxUsage = Math.max(1, ...rows.map((r) => r.usage || 0))
		return { devs, skills, maxUsage }
	}, [developerAnalytics])

	const heatValue = (developer, skill) => {
		const item = (developerAnalytics.skill_utilization || []).find((x) => x.developer === developer && x.skill === skill)
		return item?.usage || 0
	}

	return (
		<div className="app-shell">
			<button className="menu-btn" onClick={() => setSidebarOpen(true)}>☰</button>

			{sidebarOpen && (
				<>
					<div className="drawer-backdrop" onClick={() => setSidebarOpen(false)} />
					<aside className="drawer">
						<h3>Navigation</h3>
						<button onClick={() => { setPage('home'); setSidebarOpen(false) }}>Home</button>
						<button onClick={() => { setPage('developers'); setSidebarOpen(false) }}>Developers</button>
						<button onClick={() => { setPage('projects'); setSidebarOpen(false) }}>Projects</button>
					</aside>
				</>
			)}

			<main className="page-main">
				<header className="header">
					<h1>Intelligent Task Allocation</h1>
					{error && <p className="error">{error}</p>}
					{notice && <p className="notice">{notice}</p>}
				</header>

				{page === 'home' && (
					<>
						<section className="panel">
							<h2>Create Task</h2>
							<div className="grid three">
								<label>Project<select value={taskForm.project_id} onChange={(e) => { setTaskForm((s) => ({ ...s, project_id: e.target.value })); setSelectedProjectId(e.target.value) }}><option value="">-- Select Project --</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
								<label>Title<input value={taskForm.title} onChange={(e) => setTaskForm((s) => ({ ...s, title: e.target.value }))} /></label>
								<label>Required Skills<input value={taskForm.required_skills} onChange={(e) => setTaskForm((s) => ({ ...s, required_skills: e.target.value }))} /></label>
								<label>Priority<input type="number" value={taskForm.priority} onChange={(e) => setTaskForm((s) => ({ ...s, priority: e.target.value }))} /></label>
								<label>Estimated Hours<input type="number" value={taskForm.estimated_hours} onChange={(e) => setTaskForm((s) => ({ ...s, estimated_hours: e.target.value }))} /></label>
								<label>Developers Required<input type="number" value={taskForm.developers_required} onChange={(e) => setTaskForm((s) => ({ ...s, developers_required: e.target.value }))} /></label>
							</div>
							<div className="actions"><button onClick={onCreateTask} disabled={loading}>Create Task</button></div>
						</section>

						<section className="panel">
							<h2>Run Simulation (Selected Task Only)</h2>
							<div className="grid four">
								<label>Project<select value={selectedProjectId} onChange={(e) => setSelectedProjectId(e.target.value)}><option value="">-- Select Project --</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
								<label>Task<select value={simulationTaskId} onChange={(e) => setSimulationTaskId(e.target.value)}><option value="">-- Select Task --</option>{tasksPayload.tasks.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select></label>
								<label>Simulation Runs<input type="number" value={simRuns} onChange={(e) => setSimRuns(e.target.value)} /></label>
								<label>Seed<input type="number" value={seed} onChange={(e) => setSeed(e.target.value)} /></label>
							</div>
							<div className="actions"><button onClick={onRunSimulation} disabled={loading}>Run Simulation</button></div>

							<div className="scenario-grid">
								{['best_case', 'balanced_case', 'worst_case'].map((k) => {
									const s = scenarios?.[k]
									return (
										<div key={k} className="scenario-card">
											<h3>{k.replace('_', ' ').toUpperCase()}</h3>
											{!s ? <p className="muted">No simulation yet</p> : (
												<>
													<p><strong>Task:</strong> {s.task_title}</p>
													<p><strong>Developers:</strong> {s.developers.map((d) => d.name).join(', ')}</p>
													<p><strong>Completion:</strong> {s.estimated_completion_time.toFixed(2)}h</p>
													<p><strong>Workload:</strong> {s.workload_percent}%</p>
													<p><strong>Reason:</strong> {s.reasoning}</p>
													{k === 'best_case' && (
														<div className="actions">
															<button onClick={onConfirmBestCase} disabled={loading}>Confirm Allocation</button>
														</div>
													)}
												</>
											)}
										</div>
									)
								})}
							</div>
						</section>
					</>
				)}

				{page === 'developers' && (
					<>
						<section className="panel">
							<h2>Developers</h2>
							<div className="grid three">
								<label>Search<input value={devSearch} onChange={(e) => setDevSearch(e.target.value)} /></label>
								<label>Name<input value={developerForm.name} onChange={(e) => setDeveloperForm((s) => ({ ...s, name: e.target.value }))} /></label>
								<label>Skills<input value={developerForm.skills} onChange={(e) => setDeveloperForm((s) => ({ ...s, skills: e.target.value }))} /></label>
							</div>
							<div className="actions"><button onClick={onCreateDeveloper} disabled={loading}>Add Developer</button></div>
							<div className="list">
								{developers.map((d) => (
									<div className="list-item" key={d.id}>
										<div className="row between"><strong>{d.name}</strong><span>{d.workload_percent}%</span></div>
										<div className="muted">State: {d.human_state}</div>
										<div className="muted">Projects: {d.assigned_projects?.join(', ') || '-'}</div>
										<div className="muted">Tasks: {d.assigned_tasks?.map((t) => t.task_title).join(', ') || '-'}</div>
									</div>
								))}
							</div>
						</section>

						<section className="panel">
							<h2>Workload Distribution</h2>
							<div className="chart-wrap">
								<ResponsiveContainer width="100%" height={280}>
									<BarChart data={developerAnalytics.workload_distribution || []}>
										<CartesianGrid strokeDasharray="3 3" />
										<XAxis dataKey="developer" />
										<YAxis />
										<Tooltip />
										<Bar dataKey="workload_percent" fill="#3b82f6" />
									</BarChart>
								</ResponsiveContainer>
							</div>
						</section>

						<section className="panel">
							<h2>Task Completion Rate</h2>
							<div className="chart-wrap">
								<ResponsiveContainer width="100%" height={280}>
									<LineChart data={developerAnalytics.task_completion_rate || []}>
										<CartesianGrid strokeDasharray="3 3" />
										<XAxis dataKey="day" />
										<YAxis />
										<Tooltip />
										<Line type="monotone" dataKey="completed" stroke="#22c55e" strokeWidth={2} dot={false} />
									</LineChart>
								</ResponsiveContainer>
							</div>
						</section>

						<section className="panel">
							<h2>Skill Utilization Heatmap</h2>
							<div className="heatmap-grid" style={{ gridTemplateColumns: `160px repeat(${Math.max(1, heatmapMatrix.skills.length)}, minmax(80px, 1fr))` }}>
								<div className="heat-head">Developer / Skill</div>
								{heatmapMatrix.skills.map((s) => <div key={`h-${s}`} className="heat-head">{s}</div>)}
								{heatmapMatrix.devs.map((d) => (
									<div key={`row-${d}`} className="heat-row">
										<div className="heat-head">{d}</div>
										{heatmapMatrix.skills.map((s) => {
											const v = heatValue(d, s)
											const alpha = Math.max(0.08, v / heatmapMatrix.maxUsage)
											return <div key={`c-${d}-${s}`} className="heat-cell" style={{ background: `rgba(59,130,246,${alpha})` }}>{v}</div>
										})}
									</div>
								))}
							</div>
						</section>
					</>
				)}

				{page === 'projects' && (
					<>
						<section className="panel">
							<h2>Projects</h2>
							<div className="grid four">
								<label>Search<input value={projectSearch} onChange={(e) => setProjectSearch(e.target.value)} /></label>
								<label>Status<select value={projectStatusFilter} onChange={(e) => setProjectStatusFilter(e.target.value)}><option value="">All</option><option value="in_progress">in_progress</option><option value="completed">completed</option></select></label>
								<label>Risk<select value={projectRiskFilter} onChange={(e) => setProjectRiskFilter(e.target.value)}><option value="">All</option><option value="low">low</option><option value="medium">medium</option><option value="high">high</option></select></label>
								<label>Select Project<select value={selectedProjectId} onChange={(e) => setSelectedProjectId(e.target.value)}><option value="">-- Select --</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
							</div>

							<div className="grid three mt">
								<label>New Project Name<input value={projectForm.name} onChange={(e) => { setProjectForm((s) => ({ ...s, name: e.target.value })); setReadyToCreate(false) }} /></label>
								<label>Description<input value={projectForm.description} onChange={(e) => { setProjectForm((s) => ({ ...s, description: e.target.value })); setReadyToCreate(false) }} /></label>
								<label>Deadline (required)<input type="datetime-local" value={projectForm.deadline} onChange={(e) => { setProjectForm((s) => ({ ...s, deadline: e.target.value })); setReadyToCreate(false) }} /></label>
							</div>
							<div className="actions">
								<button onClick={onCheckCreateFeasibility} disabled={loading}>Check Deadline Feasibility</button>
								<button onClick={onCreateProject} disabled={loading || !readyToCreate}>Proceed Anyway / Create Project</button>
								<button onClick={onMarkProjectCompleted} disabled={!selectedProjectId}>Mark Completed</button>
							</div>
							{createPreview && (
								<div className="feasibility-box mt">
									<p><strong>Feasibility:</strong> {createPreview.feasibility_score}% ({createPreview.category})</p>
									<p><strong>Expected:</strong> {createPreview.expected_completion_time}h | <strong>Worst (P95):</strong> {createPreview.worst_case_time}h</p>
									<p><strong>Reasoning:</strong> {createPreview.reasoning}</p>
								</div>
							)}

							<div className="grid two mt">
								<label>Update Selected Project Deadline<input type="datetime-local" value={deadlineEdit} onChange={(e) => setDeadlineEdit(e.target.value)} /></label>
								<div className="actions"><button onClick={onUpdateDeadline} disabled={!selectedProjectId || loading}>Save Deadline + Re-evaluate</button></div>
							</div>

							<div className="list">
								{projects.map((p) => (
									<div key={p.id} className={`list-item ${selectedProjectId === p.id ? 'selected' : ''}`} onClick={() => setSelectedProjectId(p.id)}>
										<div className="row between"><strong>{p.name}</strong><span>{p.status}</span></div>
										<div className="muted">Risk: {p.risk_level} | Feasibility: {Number(p.feasibility_score || 0).toFixed(2)}% ({p.feasibility_category})</div>
									</div>
								))}
							</div>
						</section>

						<section className="panel">
							<h2>Completion Probability Distribution</h2>
							<div className="chart-wrap">
								<ResponsiveContainer width="100%" height={300}>
									<BarChart data={histogramData}>
										<CartesianGrid strokeDasharray="3 3" />
										<XAxis dataKey="range" />
										<YAxis />
										<Tooltip />
										<Bar dataKey="count" fill="#60a5fa" />
									</BarChart>
								</ResponsiveContainer>
							</div>
							<div className="muted">Mean: {projectAnalytics.mean_completion_time}h | P95: {projectAnalytics.p95_completion_time}h | Deadline: {projectAnalytics.deadline_hours_from_now}h</div>
						</section>

						<section className="panel">
							<h2>Deadline Risk Trend</h2>
							<div className="chart-wrap">
								<ResponsiveContainer width="100%" height={280}>
									<LineChart data={projectAnalytics.trend || []}>
										<CartesianGrid strokeDasharray="3 3" />
										<XAxis dataKey="time" />
										<YAxis domain={[0, 100]} />
										<Tooltip />
										<Line type="monotone" dataKey="feasibility_score" stroke="#f59e0b" strokeWidth={2} dot={false} />
									</LineChart>
								</ResponsiveContainer>
							</div>
						</section>

						<section className="panel">
							<h2>Project Tasks (DB Linked)</h2>
							<div className="muted">Completion: {(tasksPayload.analytics.completion_rate * 100).toFixed(1)}% | Pending: {tasksPayload.analytics.pending_count} | Overdue: {tasksPayload.analytics.overdue_count}</div>
							<div className="list">
								{tasksPayload.tasks.map((t) => (
									<div key={t.id} className="list-item">
										<div className="row between"><strong>{t.title}</strong><span>{deadlineText(t.deadline_countdown_hours)}</span></div>
										<div className="muted">Assigned: {(t.assigned_developers || []).map((d) => d.developer_name).join(', ') || '-'}</div>
										<select value={t.status} onChange={(e) => onTaskStatusChange(t.id, e.target.value)}>
											<option value="pending">pending</option>
											<option value="in_progress">in_progress</option>
											<option value="completed">completed</option>
										</select>
									</div>
								))}
							</div>
						</section>
					</>
				)}
			</main>
		</div>
	)
}
