const BASE = import.meta.env.VITE_API_URL || ''

async function request(path, options) {
  const res = await fetch(`${BASE}${path}`, options)
  const data = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(errorText(data) || `Request failed (${res.status})`)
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

export function searchPlaces(q, signal) {
  return request(`/api/geocode/?q=${encodeURIComponent(q)}`, { signal }).then((d) => d.results)
}
