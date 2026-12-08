import { memo } from 'react'
import type { Checkpoint, Route } from '../../api/schemas'
import { formatMiles } from '../../lib/format'
import { RISK_COLOR, RISK_LABEL, driverText } from '../../lib/risk'
import { formatClock, formatDayClock, formatDuration } from '../../lib/time'
import { cpKey, type CpKey } from './cpKey'


interface Props {
  routes: Route[]
  recommendedId: string | null
  selectedId: string | null
  activeCp: CpKey | null
  onSelectRoute: (id: string) => void
  onFocusCp: (key: CpKey) => void
  onHoverCp: (key: CpKey | null) => void
}

function riskSummary(route: Route) {
  const m = route.metrics
  if (m.no_travel_mi > 0) {
    return (
      <span className="no-travel">Excluded: {formatMiles(m.no_travel_mi)} no-travel conditions</span>
    )
  }
  const parts: string[] = []
  if (m.severe_mi > 0) parts.push(`${formatMiles(m.severe_mi)} severe`)
  if (m.high_mi > 0) parts.push(`${formatMiles(m.high_mi)} high`)
  if (m.moderate_mi > 0) parts.push(`${formatMiles(m.moderate_mi)} moderate`)
  if (m.unknown_mi > 0) parts.push(`${formatMiles(m.unknown_mi)} no forecast`)
  if (parts.length === 0) return <span>Low risk the whole way</span>
  return <span className={m.severe_mi > 0 ? 'bad' : undefined}>{parts.join(' · ')}</span>
}

function cpRiskText(cp: Checkpoint): string {
  if (cp.level === 'UNKNOWN') {
    return cp.missing.length ? `No forecast for ${cp.missing.join(', ').toLowerCase()}` : 'No forecast'
  }
  if (cp.level !== 'LOW') {
    const top = cp.drivers.filter((d) => d.level === cp.level)
    if (top.length) return top.map(driverText).join(', ')
  }
  const w = cp.weather
  const parts: string[] = []
  if (w.wind_mph !== null || w.gust_mph !== null) {
    parts.push(`wind ${Math.round(w.wind_mph ?? 0)}, gust ${Math.round(w.gust_mph ?? 0)} mph`)
  }
  if (w.rain_in_hr) parts.push(`rain ${w.rain_in_hr.toFixed(2)} in/hr`)
  if (w.snow_in_hr) parts.push(`snow ${w.snow_in_hr.toFixed(2)} in/hr`)
  return parts.join(', ') || 'Calm'
}

const clock = (iso: string, tz: string | null) =>
  new Intl.DateTimeFormat('en-US', { timeZone: tz ?? 'UTC', hour: 'numeric', minute: '2-digit' }).format(
    new Date(iso),
  )

const CheckpointRow = memo(function CheckpointRow({
  cp,
  routeId,
  active,
  onFocusCp,
  onHoverCp,
}: {
  cp: Checkpoint
  routeId: string
  active: boolean
  onFocusCp: Props['onFocusCp']
  onHoverCp: Props['onHoverCp']
}) {
  const key = cpKey(routeId, cp.index)
  return (
    <li className={`cp${active ? ' cp--active' : ''}`} data-cp={key}>
      <span
        className={`cp__dot${cp.level === 'UNKNOWN' ? ' cp__dot--hatched' : ''}`}
        style={{ background: RISK_COLOR[cp.level] }}
        aria-hidden="true"
      />
      <button
        type="button"
        className="cp__btn"
        onClick={() => onFocusCp(key)}
        onMouseEnter={() => onHoverCp(key)}
        onMouseLeave={() => onHoverCp(null)}
        onFocus={() => onHoverCp(key)}
        onBlur={() => onHoverCp(null)}
      >
        <span>
          <span className="cp__mm">mi {Math.round(cp.mile)}</span>
          <br />
          <span className="cp__eta" title={formatClock(cp.eta_utc, cp.timezone)}>
            {clock(cp.eta_utc, cp.timezone)}
          </span>
        </span>
        <span>
          <span className="cp__where">{cp.road ?? 'Local roads'}</span>
          <br />
          <span className="cp__risk">
            <strong>{RISK_LABEL[cp.level]}</strong> · {cpRiskText(cp)}
          </span>
        </span>
      </button>
    </li>
  )
})

export function RouteList({
  routes,
  recommendedId,
  selectedId,
  activeCp,
  onSelectRoute,
  onFocusCp,
  onHoverCp,
}: Props) {
  return (
    <ul className="routes" aria-label="Route options">
      {routes.map((route) => {
        const selected = route.id === selectedId
        const destTz = route.checkpoints.at(-1)?.timezone ?? null
        return (
          <li key={route.id} className={`route${selected ? ' route--selected' : ''}`}>
            <button
              type="button"
              className="route__head"
              aria-expanded={selected}
              aria-controls={`route-${route.id}-body`}
              onClick={() => onSelectRoute(route.id)}
            >
              <span className="route__letter">{route.id}</span>
              <span>
                <span className="route__via">{route.via ? `via ${route.via}` : `Route ${route.id}`}</span>
                {route.id === recommendedId && <span className="route__flag">Recommended</span>}
              </span>
              <span className="route__time">{formatDuration(route.drive_s)}</span>
              <span className="route__summary" style={{ gridColumn: '2' }}>
                Arrive {formatDayClock(route.arrival_utc, destTz)}
              </span>
              <span className="route__miles">{formatMiles(route.distance_mi)}</span>
              <span className="route__summary">{riskSummary(route)}</span>
            </button>
            {selected && (
              <div className="route__body" id={`route-${route.id}-body`}>
                {route.non_truck_mi > 0.5 && (
                  <p className="cp__risk" style={{ margin: '0 0 6px' }}>
                    Includes {formatMiles(route.non_truck_mi)} where TomTom has no truck data.
                  </p>
                )}
                <p className="cp__risk" style={{ margin: '0 0 6px' }}>
                  {route.checkpoints.length} checkpoints · ETAs in local time at each point
                </p>
                <ol className="cp-list" aria-label={`Weather checkpoints on Route ${route.id}`}>
                  {route.checkpoints.map((cp) => (
                    <CheckpointRow
                      key={cp.index}
                      cp={cp}
                      routeId={route.id}
                      active={activeCp === cpKey(route.id, cp.index)}
                      onFocusCp={onFocusCp}
                      onHoverCp={onHoverCp}
                    />
                  ))}
                </ol>
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}
