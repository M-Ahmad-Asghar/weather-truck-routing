import { useEffect, useState } from 'react'

const HOURS = 48
const dayHour = (ms: number, tz: string) =>
  new Intl.DateTimeFormat('en-US', { timeZone: tz, weekday: 'short', hour: 'numeric', hourCycle: 'h23', minute: '2-digit', timeZoneName: 'short' }).format(ms)
const tickLabel = (ms: number, tz: string) =>
  new Intl.DateTimeFormat('en-US', { timeZone: tz, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(ms)

interface Props {
  startUtc: string | null
  timeZone: string
  hour: number
  onHour: (h: number) => void
  disabled?: boolean
}

export function ForecastBar({ startUtc, timeZone, hour, onHour, disabled }: Props) {
  const [playing, setPlaying] = useState(false)
  const isPlaying = playing && !disabled
  const start = startUtc ? Date.parse(startUtc) : 0

  useEffect(() => {
    if (!isPlaying) return
    const t = setInterval(() => {
      onHour(hour >= HOURS ? 0 : hour + 1)
    }, 550)
    return () => clearInterval(t)
  }, [isPlaying, hour, onHour])

  const label = disabled ? '' : dayHour(start + hour * 3_600_000, timeZone)
  const ticks = Array.from({ length: HOURS / 6 + 1 }, (_, i) => i * 6)

  return (
    <div className="forecast" role="group" aria-label="Forecast time">
      <button
        type="button"
        className="forecast__play"
        aria-label={isPlaying ? 'Pause forecast animation' : 'Play forecast animation'}
        onClick={() => {
          if (!isPlaying && hour >= HOURS) onHour(0)
          setPlaying(!isPlaying)
        }}
        disabled={disabled}
      >
        {isPlaying ? (
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <rect x="2" y="1" width="3" height="10" fill="currentColor" />
            <rect x="7" y="1" width="3" height="10" fill="currentColor" />
          </svg>
        ) : (
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <path d="M3 1.5v9l7.5-4.5z" fill="currentColor" />
          </svg>
        )}
      </button>
      <div className="forecast__track">
        <input
          className="forecast__range"
          type="range"
          min={0}
          max={HOURS}
          step={1}
          value={hour}
          disabled={disabled}
          aria-label="Forecast hour after departure"
          aria-valuetext={`${label}, ${hour} hours after departure`}
          onChange={(e) => {
            setPlaying(false)
            onHour(Number(e.target.value))
          }}
          onKeyDown={(e) => {
            if (e.key === 'PageUp' || e.key === 'PageDown') {
              e.preventDefault()
              setPlaying(false)
              const next = hour + (e.key === 'PageUp' ? 6 : -6)
              onHour(Math.max(0, Math.min(HOURS, next)))
            }
          }}
        />
        <div className="forecast__ticks" aria-hidden="true">
          {!disabled && ticks.map((h) => (
            <span key={h} className="forecast__tick" style={{ left: `${(h / HOURS) * 100}%` }}>
              {tickLabel(start + h * 3_600_000, timeZone)}
            </span>
          ))}
        </div>
      </div>
      <div className="forecast__label" aria-live="off">
        {disabled ? (
          <span>Forecast for the next 48 h</span>
        ) : (
          <>
            <strong>{label}</strong>
            <span className="mono">T+{hour} h · weather on the map</span>
          </>
        )}
      </div>
    </div>
  )
}
