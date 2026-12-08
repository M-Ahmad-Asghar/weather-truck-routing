import { LEVELS } from '../../api/schemas'
import { RISK_COLOR, RISK_LABEL } from '../../lib/risk'

export function Legend() {
  return (
    <div className="legend" aria-label="Risk levels">
      {LEVELS.map((level) => (
        <span key={level} className="legend__item">
          <span
            className={`legend__swatch${level === 'UNKNOWN' ? ' cp__dot--hatched' : ''}`}
            style={{ background: RISK_COLOR[level] }}
            aria-hidden="true"
          />
          {RISK_LABEL[level]}
        </span>
      ))}
    </div>
  )
}
