import { useEffect } from 'react'
import { LEVELS, LEVEL_COLORS } from '../lib/risk'
import { formatTime } from '../lib/time'

export default function TimeBar({ start, hours, hour, setHour, playing, setPlaying }) {
  useEffect(() => {
    if (!playing) return
    const id = setInterval(() => setHour((h) => (h + 1) % hours), 600)
    return () => clearInterval(id)
  }, [playing, hours, setHour])

  const at = new Date(new Date(start).getTime() + hour * 3600 * 1000).toISOString()
  return (
    <div className="timebar">
      <button
        type="button"
        className="play"
        onClick={() => setPlaying(!playing)}
        aria-label={playing ? 'Pause' : 'Play forecast'}
      >
        {playing ? '❚❚' : '▶'}
      </button>
      <input
        type="range" min="0" max={hours - 1} value={hour}
        onChange={(e) => { setPlaying(false); setHour(Number(e.target.value)) }}
        aria-label="Forecast hour"
      />
      <span className="time-label">
        +{hour} h · {formatTime(at)}
      </span>
      <div className="legend">
        {LEVELS.map((l) => (
          <span key={l}><i style={{ background: LEVEL_COLORS[l] }} />{l}</span>
        ))}
      </div>
    </div>
  )
}
