import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { fetchTimezone } from '../../api/client'
import type { PlanRequest } from '../../api/schemas'
import { toOffsetIso, utcToWallTime, wallTimeToUtc, zoneAbbreviation } from '../../lib/time'
import type { TripDraft } from './draft'
import { PlaceInput } from './PlaceInput'

const BROWSER_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone
const INTERVALS = [10, 25, 50] as const
const WALL_TIME = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/

interface Props {
  draft: TripDraft
  onDraftChange: (d: TripDraft) => void
  onSubmit: (req: PlanRequest) => void
  pending: boolean
  serverField?: string | null
  serverMessage?: string | null
}

type Errors = Partial<Record<'origin' | 'destination' | 'departure' | 'load', string>>

export function TripForm({ draft, onDraftChange, onSubmit, pending, serverField, serverMessage }: Props) {
  const [errors, setErrors] = useState<Errors>({})
  const set = (patch: Partial<TripDraft>) => onDraftChange({ ...draft, ...patch })

  const tzQuery = useQuery({
    queryKey: ['tz', draft.origin?.lat.toFixed(2), draft.origin?.lon.toFixed(2)],
    queryFn: () => fetchTimezone(draft.origin!.lat, draft.origin!.lon),
    enabled: draft.origin !== null,
    staleTime: Infinity,
  })
  const timeZone = (draft.origin && tzQuery.data) || BROWSER_TZ

  // The draft stores the instant; the input shows it as wall time in the origin's zone, so
  // the moment stays the same when the zone becomes known (browser zone -> Denver, say).
  const departureLocal = draft.departureUtc === null ? '' : utcToWallTime(draft.departureUtc, timeZone)
  const zoneLabel = draft.departureUtc === null ? '' : zoneAbbreviation(timeZone, draft.departureUtc)

  // A client error stays only while its field is still wrong (an example trip fills both places).
  const allErrors: Errors = { ...errors }
  if (draft.origin) delete allErrors.origin
  if (draft.destination && allErrors.destination?.startsWith('Choose')) delete allErrors.destination
  if (serverField && serverMessage && serverField in { origin: 1, destination: 1, departure: 1, load_lb: 1 }) {
    const key = serverField === 'load_lb' ? 'load' : (serverField as keyof Errors)
    allErrors[key] ??= serverMessage
  }

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const next: Errors = {}
    if (!draft.origin) next.origin = 'Choose a starting place from the list.'
    if (!draft.destination) next.destination = 'Choose a destination from the list.'
    if (
      draft.origin &&
      draft.destination &&
      Math.abs(draft.origin.lat - draft.destination.lat) < 0.01 &&
      Math.abs(draft.origin.lon - draft.destination.lon) < 0.01
    ) {
      next.destination = 'Destination must differ from the start.'
    }
    const load = Number(draft.load.replace(/,/g, ''))
    if (draft.load.trim() === '' || !Number.isFinite(load) || load < 0 || load > 80_000) {
      next.load = 'Enter a payload between 0 and 80,000 lb.'
    }
    const utc = draft.departureUtc
    const now = Date.now()
    if (utc === null) next.departure = 'Enter a departure date and time.'
    else if (utc < now - 15 * 60_000) next.departure = 'Departure cannot be in the past.'
    else if (utc > now + 7 * 86_400_000) next.departure = 'Departure must be within 7 days.'
    setErrors(next)
    if (Object.keys(next).length > 0 || !draft.origin || !draft.destination || utc === null) return
    onSubmit({
      origin: draft.origin,
      destination: draft.destination,
      departure: toOffsetIso(utc, timeZone),
      load_lb: load,
      interval_mi: draft.interval,
    })
  }

  const clear = (k: keyof Errors) => errors[k] && setErrors({ ...errors, [k]: undefined })

  return (
    <form className="section" onSubmit={submit} noValidate aria-label="Trip">
      <div className="places">
        <span className="places__icon" aria-hidden="true">
          <span className="places__dot" />
        </span>
        <PlaceInput
          label="Start"
          placeholder="Start city or address"
          value={draft.origin}
          invalid={!!allErrors.origin}
          onChange={(origin) => {
            clear('origin')
            set({ origin })
          }}
        />
        <button
          type="button"
          className="places__swap"
          aria-label="Swap start and destination"
          title="Swap start and destination"
          onClick={() => set({ origin: draft.destination, destination: draft.origin })}
        >
          <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
            <path d="M5 2v11M2 10l3 3 3-3M11 14V3M8 6l3-3 3 3" fill="none" stroke="currentColor" strokeWidth="1.4" />
          </svg>
        </button>
        <span className="places__icon" aria-hidden="true">
          <svg width="14" height="16" viewBox="0 0 14 16">
            <path d="M7 15s5-5.1 5-8.6A5 5 0 0 0 2 6.4C2 9.9 7 15 7 15Z" fill="#202A30" />
            <circle cx="7" cy="6.5" r="1.8" fill="#fff" />
          </svg>
        </span>
        <PlaceInput
          label="Destination"
          placeholder="Destination city or address"
          value={draft.destination}
          invalid={!!allErrors.destination}
          onChange={(destination) => {
            clear('destination')
            set({ destination })
          }}
        />
      </div>
      {(allErrors.origin || allErrors.destination) && (
        <p className="field-error" role="alert">
          {allErrors.origin ?? allErrors.destination}
        </p>
      )}

      <div className="form-row">
        <div>
          <label className="field-label" htmlFor="departure">
            Departure{zoneLabel && ` (${zoneLabel}, at the start)`}
          </label>
          <input
            id="departure"
            className="input"
            type="datetime-local"
            value={departureLocal}
            aria-invalid={!!allErrors.departure || undefined}
            onChange={(e) => {
              clear('departure')
              const v = e.target.value
              set({ departureUtc: WALL_TIME.test(v) ? wallTimeToUtc(v, timeZone) : null })
            }}
          />
        </div>
        <div>
          <label className="field-label" htmlFor="load">
            Payload
          </label>
          <div className="field-suffix">
            <input
              id="load"
              className="input mono"
              inputMode="numeric"
              value={draft.load}
              aria-invalid={!!allErrors.load || undefined}
              onChange={(e) => {
                clear('load')
                set({ load: e.target.value })
              }}
            />
            <span className="field-suffix__unit">lb</span>
          </div>
        </div>
      </div>
      {(allErrors.departure || allErrors.load) && (
        <p className="field-error" role="alert">
          {allErrors.departure ?? allErrors.load}
        </p>
      )}

      <div className="interval-row">
        <div>
          <span className="field-label" id="interval-label">
            Check weather every
          </span>
          <div className="segmented" role="group" aria-labelledby="interval-label">
            {INTERVALS.map((mi) => (
              <button
                key={mi}
                type="button"
                aria-pressed={draft.interval === mi}
                onClick={() => set({ interval: mi })}
              >
                {mi} mi
              </button>
            ))}
          </div>
        </div>
      </div>

      <button type="submit" className="primary" disabled={pending}>
        {pending ? 'Planning…' : 'Plan routes'}
      </button>
    </form>
  )
}
