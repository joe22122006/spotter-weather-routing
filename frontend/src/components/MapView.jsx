import { useEffect, useMemo, useRef } from 'react'
import L from 'leaflet'
import { CircleMarker, MapContainer, Marker, Polyline, TileLayer, Tooltip, useMap } from 'react-leaflet'
import { RiskHeatLayer } from '../lib/heatLayer'
import { LEVEL_COLORS, ROUTE_COLORS } from '../lib/risk'
import { formatHours, formatTime, positionAt } from '../lib/time'

const US_CENTER = [39.5, -98.35]

function HeatLayer({ heatmap, hour }) {
  const map = useMap()
  const layer = useRef(null)
  useEffect(() => {
    if (!heatmap) return
    layer.current = new RiskHeatLayer(heatmap.points, heatmap.cell_deg).addTo(map)
    return () => { layer.current.remove(); layer.current = null }
  }, [heatmap, map])
  useEffect(() => {
    if (layer.current) layer.current.setValues(heatmap.scores.map((row) => row[hour]))
  }, [heatmap, hour])
  return null
}

function FitToResult({ result }) {
  const map = useMap()
  useEffect(() => {
    if (!result) return
    const pts = result.routes.flatMap((r) => r.geometry)
    map.fitBounds(L.latLngBounds(pts), { padding: [30, 30] })
  }, [result, map])
  return null
}

const pin = (text, cls) => L.divIcon({ className: `pin ${cls}`, html: text, iconSize: [22, 22] })
const truckIcons = Object.fromEntries(
  Object.entries(ROUTE_COLORS).map(([id, color]) => [
    id,
    L.divIcon({ className: 'truck', html: `<span style="background:${color}">${id}</span>`, iconSize: [24, 24] }),
  ]),
)

function CheckpointTip({ cp }) {
  const w = cp.weather
  return (
    <Tooltip>
      <div className="tip">
        <b style={{ color: LEVEL_COLORS[cp.level_name] }}>{cp.level_name}</b>
        {cp.driver && <span className="muted"> ({cp.driver})</span>}
        <div>Mile {cp.mile} · ETA {formatTime(cp.eta)}</div>
        {w ? (
          <div className="muted">
            Wind {w.wind_mph} mph (gust {w.gust_mph}) · Rain {w.rain_in_hr} in/h · Snow {w.snow_in_hr} in/h · {w.temp_f}°F
          </div>
        ) : (
          <div className="muted">No forecast for this time</div>
        )}
      </div>
    </Tooltip>
  )
}

export default function MapView({ result, selectedId, onSelect, hour }) {
  const ordered = useMemo(() => {
    if (!result) return []
    return [...result.routes].sort((a, b) => (a.id === selectedId) - (b.id === selectedId))
  }, [result, selectedId])

  const elapsed = result
    ? (new Date(result.heatmap.start).getTime() - new Date(result.departure).getTime()) / 1000 + hour * 3600
    : 0

  return (
    <MapContainer center={US_CENTER} zoom={4} preferCanvas className="map" zoomControl={false}>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={18}
      />
      {result && (
        <>
          <FitToResult result={result} />
          <HeatLayer heatmap={result.heatmap} hour={hour} />
          {ordered.map((r) => {
            const sel = r.id === selectedId
            return (
              <Polyline
                key={r.id}
                positions={r.geometry}
                pathOptions={{ color: ROUTE_COLORS[r.id], weight: sel ? 6 : 4, opacity: sel ? 0.95 : 0.45 }}
                eventHandlers={{ click: () => onSelect(r.id) }}
              >
                <Tooltip sticky>
                  <b>Route {r.id}</b>{r.recommended ? ' · Recommended' : ''}<br />
                  {Math.round(r.distance_mi)} mi · {formatHours(r.trip_hours)} · arrive {formatTime(r.arrival)}<br />
                  {Math.round(r.risk.miles_by_level.Severe)} mi Severe · {Math.round(r.risk.miles_by_level.High)} mi High
                </Tooltip>
              </Polyline>
            )
          })}
          {ordered.map((r) =>
            r.checkpoints.map((cp) => (
              <CircleMarker
                key={`${r.id}-${cp.mile}`}
                center={[cp.lat, cp.lon]}
                radius={r.id === selectedId ? 5 : 3}
                pathOptions={{
                  color: '#fff', weight: 1, fillOpacity: r.id === selectedId ? 1 : 0.6,
                  fillColor: LEVEL_COLORS[cp.level_name],
                }}
                eventHandlers={{ click: () => onSelect(r.id) }}
              >
                <CheckpointTip cp={cp} />
              </CircleMarker>
            )),
          )}
          {result.routes.find((r) => r.id === selectedId)?.stops.map((s) => (
            <Marker key={`stop-${s.mile}`} position={[s.lat, s.lon]} icon={pin(s.kind === 'rest' ? 'Z' : 'P', 'stop')}>
              <Tooltip>{s.kind === 'rest' ? '10 h rest' : '30 min break'} · {formatTime(s.start)}</Tooltip>
            </Marker>
          ))}
          <Marker position={[result.origin.lat, result.origin.lon]} icon={pin('S', 'start')}>
            <Tooltip>{result.origin.label}</Tooltip>
          </Marker>
          <Marker position={[result.destination.lat, result.destination.lon]} icon={pin('E', 'end')}>
            <Tooltip>{result.destination.label}</Tooltip>
          </Marker>
          {result.routes.map((r) => {
            const pos = positionAt(r.geometry, r.geometry_times, elapsed)
            return pos && (
              <Marker key={`truck-${r.id}`} position={pos} icon={truckIcons[r.id]} zIndexOffset={1000}>
                <Tooltip>Route {r.id} truck at this hour</Tooltip>
              </Marker>
            )
          })}
        </>
      )}
    </MapContainer>
  )
}
