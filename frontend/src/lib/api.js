const BASE = import.meta.env.VITE_API_URL || ''

async function request(path, options) {
  const res = await fetch(`${BASE}${path}`, options)
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const err = new Error(errorText(data) || `Request failed (${res.status})`)
    err.status = res.status
    err.data = data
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

const postPlan = (body, signal) => request('/api/plan/', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
  signal,
})

/**
 * Plan a trip. When the free weather service refuses the server (its limit is shared
 * with other apps), the browser asks Open-Meteo itself, under its own limit, and plans again.
 */
export async function planTrip(body, signal) {
  try {
    return await postPlan(body, signal)
  } catch (err) {
    const reqs = err.data?.weather_requests
    if (err.status !== 503 || !reqs?.length) throw err
    let weather
    try {
      weather = await fetchWeather(reqs, signal)
    } catch (e) {
      if (e.name === 'AbortError') throw e
      throw err
    }
    return postPlan({ ...body, weather }, signal)
  }
}

async function fetchWeather(reqs, signal) {
  const out = []
  for (const r of reqs) {
    const res = await fetch(`${r.url}?${new URLSearchParams(r.params)}`, { signal })
    if (!res.ok) throw new Error(`Weather request failed (${res.status})`)
    const data = await res.json()
    const items = Array.isArray(data) ? data : [data]
    if (items.length !== r.keys.length) throw new Error('Weather answer did not match')
    r.keys.forEach((key, i) => out.push({ key, data: { hourly: items[i].hourly } }))
  }
  return out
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
