import { AnimatePresence, motion } from 'motion/react'
import { LEVEL_COLORS, ROUTE_COLORS } from '../lib/risk'
import { formatHours, formatTime } from '../lib/time'

const BAR_LEVELS = ['Low', 'Moderate', 'High', 'Severe', 'No Travel', 'Unknown']

function RiskBar({ miles, total }) {
  return (
    <div className="risk-bar" aria-label="Miles by risk level">
      {BAR_LEVELS.map((lvl) =>
        miles[lvl] > 0 ? (
          <span
            key={lvl}
            title={`${lvl}: ${Math.round(miles[lvl])} mi`}
            style={{ width: `${(miles[lvl] / total) * 100}%`, background: LEVEL_COLORS[lvl] }}
          />
        ) : null,
      )}
    </div>
  )
}

function riskLine(m) {
  const parts = ['No Travel', 'Severe', 'High']
    .filter((l) => m[l] > 0)
    .map((l) => `${Math.round(m[l])} mi ${l}`)
  return parts.length ? parts.join(' · ') : 'No High or Severe miles'
}

export default function RouteList({ result, selectedId, onSelect }) {
  const { routes, recommendation } = result
  return (
    <div className="results">
      <motion.div
        className="recommendation"
        initial={{ opacity: 0, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        key={recommendation.route_id + result.departure}
      >
        <strong>Take Route {recommendation.route_id}.</strong> {recommendation.reason}
        {recommendation.warnings.map((w) => (
          <p className="warning" key={w}>{w}</p>
        ))}
      </motion.div>
      <AnimatePresence initial>
        {routes.map((r, i) => (
          <motion.button
            type="button"
            key={r.id + result.departure}
            className={`route-card${r.id === selectedId ? ' selected' : ''}`}
            onClick={() => onSelect(r.id)}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.05 * i, duration: 0.25 }}
            style={{ '--route': ROUTE_COLORS[r.id] }}
          >
            <div className="card-head">
              <span className="route-dot" />
              <strong>Route {r.id}</strong>
              <span className="muted ellipsis">{r.summary}</span>
              {r.recommended && <span className="badge">Recommended</span>}
            </div>
            <div className="stats">
              <span><b>{Math.round(r.distance_mi).toLocaleString()}</b> mi</span>
              <span><b>{formatHours(r.trip_hours)}</b> trip</span>
              <span>Arrive <b>{formatTime(r.arrival)}</b></span>
            </div>
            <RiskBar miles={r.risk.miles_by_level} total={r.distance_mi} />
            <div className="risk-text">
              <span>{riskLine(r.risk.miles_by_level)}</span>
              <span className="muted">
                Avg risk {r.risk.avg_risk == null ? 'n/a' : r.risk.avg_risk.toFixed(2)}
              </span>
            </div>
            {r.stops.length > 0 && (
              <div className="muted small">
                Includes {r.stops.length} rest stop{r.stops.length > 1 ? 's' : ''} ({formatHours(r.trip_hours - r.drive_hours)})
              </div>
            )}
          </motion.button>
        ))}
      </AnimatePresence>
    </div>
  )
}
