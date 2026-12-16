const BASE = import.meta.env.VITE_API_URL || ''

async function request(path, options) {
  const res = await fetch(`${BASE}${path}`, options)
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const err = new Error(errorText(data) || `Request failed (${res.status})`)
    err.status = res.status
    throw err
  }
  return data
}

function errorText(data) {
  if (data.detail) return data.detail
  return Object.entries(data)
    .map(([field, msgs]) => `${field === 'non_field_errors' ? '' : field + ': '}${[].concat(msgs).join(' ')}`)
    .join(' ')
}

export function planTrip(body, signal) {
  return request('/api/plan/', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

// Suggestions are cached per query, and paused for a while if search is down,
// so typing doesn't hammer the server or the geocoding providers.
const suggestCache = new Map()
let pausedUntil = 0

export function searchPlaces(q, signal) {
  const key = q.trim().toLowerCase()
  if (suggestCache.has(key)) return Promise.resolve(suggestCache.get(key))
  if (Date.now() < pausedUntil) return Promise.resolve([])
  return request(`/api/geocode/?q=${encodeURIComponent(q)}`, { signal })
    .then((d) => { suggestCache.set(key, d.results); return d.results })
    .catch((err) => {
      if (err.status === 503) pausedUntil = Date.now() + 30_000
      throw err
    })
}

/** One best match for a typed place. Throws with status 404 (not found) or 503 (lookup down). */
export function resolvePlace(q, signal) {
  return request(`/api/geocode/?exact=1&q=${encodeURIComponent(q)}`, { signal }).then((d) => d.results[0])
}
