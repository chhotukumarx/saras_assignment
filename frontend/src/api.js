const backend = (import.meta.env.VITE_BACKEND_URL || 'http://localhost:8000').replace(/\/$/, '')

export const transcriptPath = (id, action) => `/api/transcripts/${encodeURIComponent(id)}/${action}`
export const backendLink = (path) => `${backend}${path}`

export async function request(path, options) {
  const response = await fetch(path, options)
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const error = new Error(data?.detail || `Request failed (HTTP ${response.status}).`)
    error.status = response.status
    throw error
  }
  if (data === null) throw new Error("The backend returned an invalid response.")
  return data
}
