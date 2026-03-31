const configuredBase = import.meta.env.VITE_API_BASE
const API_CANDIDATES = [
	configuredBase,
	'http://127.0.0.1:8001',
	'http://localhost:8001',
	'http://127.0.0.1:8000',
	'http://localhost:8000',
].filter(Boolean)

let resolvedApiBase = null

async function resolveApiBase() {
	if (resolvedApiBase) return resolvedApiBase
	for (const base of API_CANDIDATES) {
		try {
			const res = await fetch(`${base}/health`)
			if (res.ok) {
				resolvedApiBase = base
				return base
			}
		} catch {
			// continue
		}
	}
	resolvedApiBase = API_CANDIDATES[0]
	return resolvedApiBase
}

async function call(path, options = {}) {
	const base = await resolveApiBase()
	const res = await fetch(`${base}${path}`, {
		headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
		...options,
	})
	const data = await res.json()
	if (!res.ok) throw new Error(data?.detail || 'Request failed')
	return data
}

export function getProjectsFiltered(params = {}) {
	const q = new URLSearchParams()
	if (params.status) q.set('status', params.status)
	if (params.risk_level) q.set('risk_level', params.risk_level)
	if (params.search) q.set('search', params.search)
	const suffix = q.toString() ? `?${q.toString()}` : ''
	return call(`/projects${suffix}`)
}

export function createProject(payload) {
	return call('/projects', { method: 'POST', body: JSON.stringify(payload) })
}

export function previewFeasibility(payload) {
	return call('/projects/feasibility-preview', { method: 'POST', body: JSON.stringify(payload) })
}

export function updateProject(projectId, payload) {
	return call(`/projects/${projectId}`, { method: 'PATCH', body: JSON.stringify(payload) })
}

export function getProjectAnalytics(projectId) {
	return call(`/projects/${projectId}/analytics`)
}

export function getDevelopers(search = '') {
	const q = new URLSearchParams()
	if (search) q.set('search', search)
	const suffix = q.toString() ? `?${q.toString()}` : ''
	return call(`/developers${suffix}`)
}

export function createDeveloper(payload) {
	return call('/developers', { method: 'POST', body: JSON.stringify(payload) })
}

export function getTasksWithFilters(projectId) {
	return call(`/projects/${projectId}/tasks`)
}

export function createTask(projectId, payload) {
	return call(`/projects/${projectId}/tasks`, { method: 'POST', body: JSON.stringify(payload) })
}

export function updateTask(projectId, taskId, payload) {
	return call(`/projects/${projectId}/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(payload) })
}

export function getDag(projectId) {
	return call(`/projects/${projectId}/dag`)
}

export function runOptimization(projectId, payload) {
	return call(`/projects/${projectId}/optimize`, { method: 'POST', body: JSON.stringify(payload) })
}

export function confirmAllocation(projectId, payload) {
	return call(`/projects/${projectId}/confirm-allocation`, { method: 'POST', body: JSON.stringify(payload) })
}

export function getDevelopersAnalytics() {
	return call('/developers/analytics')
}

export function getInferenceLogs() {
	return Promise.resolve([])
}
