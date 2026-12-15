/** Truck position after `elapsed` seconds, from a line with a time at each vertex. */
export function positionAt(geometry, times, elapsed) {
  if (!geometry.length) return null
  if (elapsed <= times[0]) return geometry[0]
  const last = times.length - 1
  if (elapsed >= times[last]) return geometry[last]
  let lo = 0
  let hi = last
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (times[mid] <= elapsed) lo = mid
    else hi = mid
  }
  const span = times[hi] - times[lo]
  const f = span > 0 ? (elapsed - times[lo]) / span : 0
  return [
    geometry[lo][0] + (geometry[hi][0] - geometry[lo][0]) * f,
    geometry[lo][1] + (geometry[hi][1] - geometry[lo][1]) * f,
  ]
}

export function formatHours(h) {
  const hours = Math.floor(h)
  const mins = Math.round((h - hours) * 60)
  if (hours === 0) return `${mins} min`
  return mins ? `${hours} h ${mins} min` : `${hours} h`
}

const dtf = new Intl.DateTimeFormat(undefined, {
  weekday: 'short', hour: 'numeric', minute: '2-digit',
})

export function formatTime(iso) {
  return dtf.format(new Date(iso))
}

/** Value for <input type="datetime-local">, next full hour in local time. */
export function nextHourLocal(now = new Date()) {
  const d = new Date(now)
  d.setMinutes(0, 0, 0)
  d.setHours(d.getHours() + 1)
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:00`
}
