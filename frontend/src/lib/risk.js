export const LEVELS = ['Low', 'Moderate', 'High', 'Severe', 'No Travel']

export const LEVEL_COLORS = {
  Low: '#2f9e64',
  Moderate: '#d9a400',
  High: '#ee7d1a',
  Severe: '#d63a3a',
  'No Travel': '#6f2dbd',
  Unknown: '#9aa1a9',
}

export const ROUTE_COLORS = { A: '#2563eb', B: '#0f766e', C: '#9333ea' }

// Heat colour stops for a 0..4 risk score.
const STOPS = [
  [0, [47, 158, 100]],
  [1, [217, 164, 0]],
  [2, [238, 125, 26]],
  [3, [214, 58, 58]],
  [4, [111, 45, 189]],
]

export function scoreColor(score) {
  const s = Math.max(0, Math.min(4, score))
  for (let i = 0; i < STOPS.length - 1; i++) {
    const [a, ca] = STOPS[i]
    const [b, cb] = STOPS[i + 1]
    if (s <= b) {
      const f = (s - a) / (b - a)
      return ca.map((c, k) => Math.round(c + (cb[k] - c) * f))
    }
  }
  return STOPS[STOPS.length - 1][1]
}
