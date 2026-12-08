import { Suspense, lazy, useCallback, useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { ApiFailure, fetchPlan } from './api/client'
import type { Plan, PlanRequest } from './api/schemas'
import { AboutSheet } from './features/AboutSheet'
import { ForecastBar } from './features/forecast-bar/ForecastBar'
import { Legend } from './features/map/Legend'
import { Examples, Notes, PlanSkeleton } from './features/routes-panel/PanelExtras'
import { Recommendation } from './features/routes-panel/Recommendation'
import type { CpKey } from './features/routes-panel/cpKey'
import { RouteList } from './features/routes-panel/RouteList'
import { defaultDepartureUtc, type TripDraft } from './features/trip-form/draft'
import { TripForm } from './features/trip-form/TripForm'
import { formatLoad } from './lib/format'

const MapView = lazy(() => import('./features/map/MapView'))
const BROWSER_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone

export default function App() {
  const [draft, setDraft] = useState<TripDraft>(() => ({
    origin: null,
    destination: null,
    departureUtc: defaultDepartureUtc(Date.now()),
    load: '38000',
    interval: 25,
  }))
  const [plan, setPlan] = useState<Plan | null>(null)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [hour, setHour] = useState(0)
  const [hoverCp, setHoverCp] = useState<CpKey | null>(null)
  const [focusCp, setFocusCp] = useState<{ key: CpKey; n: number } | null>(null)
  const [aboutOpen, setAboutOpen] = useState(false)

  const mutation = useMutation({
    mutationFn: (req: PlanRequest) => fetchPlan(req),
    onSuccess: (data) => {
      setPlan(data)
      setSelectedId(data.recommendation.route_id ?? data.routes[0]?.id ?? null)
      setHour(0)
      setHoverCp(null)
      setFocusCp(null)
    },
  })
  const error = mutation.error instanceof ApiFailure ? mutation.error : null

  const focus = useCallback((key: CpKey) => {
    setFocusCp((prev) => ({ key, n: (prev?.n ?? 0) + 1 }))
  }, [])

  const selectRoute = useCallback((id: string) => {
    setSelectedId(id)
    setHoverCp(null)
    setFocusCp(null)
  }, [])
  const clearFocus = useCallback(() => setFocusCp(null), [])

  const pickFromMap = useCallback(
    (key: CpKey) => {
      focus(key)
      requestAnimationFrame(() =>
        document.querySelector(`[data-cp="${key}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }),
      )
    },
    [focus],
  )

  const originTz = plan?.routes[0]?.checkpoints[0]?.timezone ?? BROWSER_TZ
  const activeCp = hoverCp ?? focusCp?.key ?? null

  return (
    <div className="app">
      <header className="topbar">
        <span className="topbar__name">Weather Routing</span>
        <span className="topbar__trip">
          {plan &&
            `${plan.trip.origin.label} → ${plan.trip.destination.label} · ${formatLoad(plan.trip.load_lb)}`}
        </span>
        <nav className="topbar__links">
          <button type="button" className="link-button" onClick={() => setAboutOpen(true)}>
            How routes are scored
          </button>
          <a className="link-button" href={`${import.meta.env.VITE_API_BASE_URL ?? ''}/api/docs`} target="_blank" rel="noreferrer">
            API docs
          </a>
        </nav>
      </header>

      <aside className="panel" aria-label="Trip and routes">
        <TripForm
          draft={draft}
          onDraftChange={setDraft}
          onSubmit={(req) => mutation.mutate(req)}
          pending={mutation.isPending}
          serverField={error?.field}
          serverMessage={error?.message}
        />
        {error && !error.field && (
          <div className="section" style={{ paddingTop: 0 }}>
            <p className="form-error" role="alert">
              {error.message}
              {error.status !== 422 && (
                <button
                  type="button"
                  className="link-button"
                  onClick={() => mutation.variables && mutation.mutate(mutation.variables)}
                >
                  Try again
                </button>
              )}
            </p>
          </div>
        )}

        {mutation.isPending ? (
          <PlanSkeleton />
        ) : plan ? (
          <>
            <Recommendation plan={plan} />
            <RouteList
              routes={plan.routes}
              recommendedId={plan.recommendation.route_id}
              selectedId={selectedId}
              activeCp={activeCp}
              onSelectRoute={selectRoute}
              onFocusCp={focus}
              onHoverCp={setHoverCp}
            />
            <Notes plan={plan} />
          </>
        ) : (
          <Examples
            onPick={(t) => setDraft({ ...draft, origin: t.origin, destination: t.destination })}
          />
        )}
      </aside>

      <main className="map-area">
        <Suspense fallback={<div className="map" />}>
          <MapView
            plan={plan}
            selectedId={selectedId}
            hour={hour}
            activeCp={activeCp}
            focusCp={focusCp}
            onSelectRoute={selectRoute}
            onPickCp={pickFromMap}
            onPopupClosed={clearFocus}
          />
        </Suspense>
        <Legend />
        {!plan && !mutation.isPending && (
          <div className="map-empty">
            <p>Routes and forecast risk will appear here.</p>
          </div>
        )}
        <ForecastBar
          startUtc={plan?.grid.start_utc ?? null}
          timeZone={originTz}
          hour={hour}
          onHour={setHour}
          disabled={!plan}
        />
      </main>

      {aboutOpen && <AboutSheet onClose={() => setAboutOpen(false)} />}
    </div>
  )
}
