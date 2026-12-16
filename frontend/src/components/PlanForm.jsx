import { useState } from 'react'
import PlaceInput from './PlaceInput'
import { nextHourLocal } from '../lib/time'

const INTERVALS = [10, 25, 50]

export default function PlanForm({ onSubmit, loading }) {
  const [origin, setOrigin] = useState(null)
  const [destination, setDestination] = useState(null)
  const [departure, setDeparture] = useState(nextHourLocal())
  const [load, setLoad] = useState(40000)
  const [interval, setInterval] = useState(25)
  const [hos, setHos] = useState(true)

  const placeOk = (p) => p && p.label && !p.invalid
  const ready = placeOk(origin) && placeOk(destination) && departure && load !== ''
  // A place picked or checked already has coordinates; otherwise the server resolves the text.
  const asPlace = (p) => (p.lat != null ? { label: p.label, lat: p.lat, lon: p.lon } : p.label)

  function submit(e) {
    e.preventDefault()
    if (!ready || loading) return
    onSubmit({
      origin: asPlace(origin),
      destination: asPlace(destination),
      departure: new Date(departure).toISOString(),
      load_lb: Number(load),
      interval_mi: interval,
      hos,
    })
  }

  return (
    <form className="plan-form" onSubmit={submit}>
      <PlaceInput label="From" value={origin} onChange={setOrigin} placeholder="City or address" />
      <PlaceInput label="To" value={destination} onChange={setDestination} placeholder="City or address" />
      <div className="row">
        <label className="field">
          <span>Departure</span>
          <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} />
        </label>
        <label className="field">
          <span>Load (lb)</span>
          <input
            type="number" min="0" max="200000" step="1000" value={load}
            onChange={(e) => setLoad(e.target.value)}
          />
        </label>
      </div>
      <div className="row between">
        <div className="field">
          <span>Weather every</span>
          <div className="segmented">
            {INTERVALS.map((mi) => (
              <button
                type="button" key={mi}
                className={mi === interval ? 'on' : ''}
                onClick={() => setInterval(mi)}
              >
                {mi} mi
              </button>
            ))}
          </div>
        </div>
        <label className="check">
          <input type="checkbox" checked={hos} onChange={(e) => setHos(e.target.checked)} />
          Driver rest breaks
        </label>
      </div>
      <button className="primary" disabled={!ready || loading}>
        {loading ? 'Checking routes and weather…' : 'Plan trip'}
      </button>
    </form>
  )
}
