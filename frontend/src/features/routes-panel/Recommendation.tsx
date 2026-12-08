import type { Plan } from '../../api/schemas'

const STATE_TEXT: Record<Plan['recommendation']['state'], string> = {
  PREFERRED: 'Recommended',
  PROVISIONAL: 'Provisional: some forecasts are missing',
  NO_ELIGIBLE_ROUTE: 'No route is safe to drive',
  NO_ROUTES: 'No routes',
}

export function Recommendation({ plan }: { plan: Plan }) {
  const rec = plan.recommendation
  const route = plan.routes.find((r) => r.id === rec.route_id)
  const modifier =
    rec.state === 'PROVISIONAL'
      ? ' recommendation--provisional'
      : rec.state === 'NO_ELIGIBLE_ROUTE' || rec.state === 'NO_ROUTES'
        ? ' recommendation--none'
        : ''
  const title = route
    ? `Take Route ${route.id}${route.via ? ` via ${route.via}` : ''}`
    : rec.state === 'NO_ELIGIBLE_ROUTE'
      ? 'Delay the trip or reduce the load'
      : 'No route found'

  return (
    <section className="section" aria-labelledby="rec-title" aria-live="polite">
      <div className={`recommendation${modifier}`}>
        <p className="recommendation__state">{STATE_TEXT[rec.state]}</p>
        <h2 id="rec-title" className="recommendation__title">
          {title}
        </h2>
        <p className="recommendation__sentence">{rec.sentence}</p>
        {rec.reasons.length > 0 && (
          <details className="recommendation__details">
            <summary>Why this route</summary>
            <ul>
              {rec.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </section>
  )
}
