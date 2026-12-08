import { useEffect, useState } from 'react'
import type { Plan } from '../../api/schemas'
import { EXAMPLE_TRIPS, type ExampleTrip } from '../trip-form/examples'

export function Examples({ onPick }: { onPick: (t: ExampleTrip) => void }) {
  return (
    <section className="section examples" aria-labelledby="examples-title">
      <h2 id="examples-title">Compare truck routes by forecast weather</h2>
      <p>
        Enter a trip to get up to three truck routes, each checked for wind, rain and snow at the
        hour the truck reaches every checkpoint.
      </p>
      {EXAMPLE_TRIPS.map((t) => (
        <button key={t.origin.label} type="button" className="example" onClick={() => onPick(t)}>
          <span className="example__route">
            {t.origin.label} → {t.destination.label}
          </span>
          <span className="example__why">{t.why}</span>
        </button>
      ))}
    </section>
  )
}

const STAGES = ['Finding truck routes…', 'Checking forecasts along each route…', 'Scoring the routes…']

/** Mounted while a plan is in flight; the text steps through the backend's stages. */
export function PlanSkeleton() {
  const [elapsedS, setElapsedS] = useState(0)
  useEffect(() => {
    const start = performance.now()
    const t = setInterval(() => setElapsedS((performance.now() - start) / 1000), 250)
    return () => clearInterval(t)
  }, [])
  const stage = STAGES[Math.min(Math.floor(elapsedS / 2.5), STAGES.length - 1)]
  return (
    <div aria-busy="true">
      <p className="section" role="status" style={{ margin: 0, color: 'var(--text-2)' }}>
        {stage}
      </p>
      {[0, 1, 2].map((i) => (
        <div key={i} className="skeleton">
          <div className="skeleton__line" style={{ width: '55%' }} />
          <div className="skeleton__line" style={{ width: '80%' }} />
        </div>
      ))}
    </div>
  )
}

export function Notes({ plan }: { plan: Plan }) {
  const { meta } = plan
  const calls = meta.weather_calls
  return (
    <footer className="notes">
      {meta.warnings.map((w) => (
        <p key={w} className="warning">
          {w}
        </p>
      ))}
      {meta.notes.map((n) => (
        <p key={n}>{n}</p>
      ))}
      <p>
        Forecast coverage {Math.round(meta.forecast_coverage * 100)}% · {calls.unique ?? 0} forecast
        points{calls.from_cache ? `, ${calls.from_cache} cached` : ''}
      </p>
      <p>{meta.attribution.join(' · ')}</p>
    </footer>
  )
}
