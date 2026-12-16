import { useRef, useState } from 'react'
import MapView from './components/MapView'
import PlanForm from './components/PlanForm'
import RouteList from './components/RouteList'
import TimeBar from './components/TimeBar'
import { planTrip } from './lib/api'

export default function App() {
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selectedId, setSelectedId] = useState(null)
  const [hour, setHour] = useState(0)
  const [playing, setPlaying] = useState(false)
  const pending = useRef(null)

  async function plan(body) {
    if (pending.current) return // one plan at a time: ignore double clicks

    const ctrl = new AbortController()
    pending.current = ctrl
    setLoading(true)
    setError('')
    try {
      const data = await planTrip(body, ctrl.signal)
      setResult(data)
      setSelectedId(data.recommendation.route_id)
      setHour(0)
      setPlaying(false)
    } catch (e) {
      if (e.name !== 'AbortError') setError(e.message)
    } finally {
      if (pending.current === ctrl) { pending.current = null; setLoading(false) }
    }
  }

  return (
    <div className="app">
      <aside className="panel">
        <header>
          <h1>Truck weather routing</h1>
          <p className="muted">Three routes, checked against the forecast at the hour you'll be there.</p>
        </header>
        <PlanForm onSubmit={plan} loading={loading} />
        {error && <p className="error">{error}</p>}
        {result && <p className="muted">{result.origin.label} → {result.destination.label}</p>}
        {result && <RouteList result={result} selectedId={selectedId} onSelect={setSelectedId} />}
      </aside>
      <main className="map-wrap">
        <MapView result={result} selectedId={selectedId} onSelect={setSelectedId} hour={hour} />
        {result && (
          <TimeBar
            start={result.heatmap.start}
            hours={result.heatmap.hours}
            hour={hour}
            setHour={setHour}
            playing={playing}
            setPlaying={setPlaying}
          />
        )}
      </main>
    </div>
  )
}
