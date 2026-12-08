import { useEffect, useLayoutEffect, useRef } from 'react'
import * as maplibregl from 'maplibre-gl'
import type { GeoJSONSource, Map as MLMap } from 'maplibre-gl'
// Vite pre-bundles maplibre, which breaks its relative worker URL; point it at the real file.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url'
import 'maplibre-gl/dist/maplibre-gl.css'
import type { Plan, Route } from '../../api/schemas'
import { RISK_COLOR, RISK_LABEL, driverText } from '../../lib/risk'
import { formatDayClock, formatDuration } from '../../lib/time'
import { cpKey, type CpKey } from '../routes-panel/cpKey'
import {
  LEVEL_COLOR_EXPRESSION,
  cellFillExpression,
  cellsGeoJSON,
  checkpointsGeoJSON,
  labelAnchor,
  positionAt,
  routesGeoJSON,
} from './layers'

maplibregl.setWorkerUrl(workerUrl)

const STYLE = 'https://tiles.openfreemap.org/styles/positron'
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] }
const US_BOUNDS: [number, number, number, number] = [-125, 24, -66, 50]

interface Props {
  plan: Plan | null
  selectedId: string | null
  hour: number
  activeCp: CpKey | null
  focusCp: { key: CpKey; n: number } | null
  onSelectRoute: (id: string) => void
  onPickCp: (key: CpKey) => void
  onPopupClosed: () => void
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`)
}

function popupHtml(route: Route, index: number): string {
  const cp = route.checkpoints.find((c) => c.index === index)
  if (!cp) return ''
  const w = cp.weather
  const fmt = (v: number | null, unit: string, digits = 0) =>
    v === null ? '—' : `${v.toFixed(digits)} ${unit}`
  const drivers = cp.drivers.filter((d) => d.level === cp.level && cp.level !== 'LOW')
  return `
    <div class="popup">
      <div class="popup__title">${escapeHtml(cp.road ?? 'Local roads')} · Route ${route.id}</div>
      <div class="popup__meta">mi ${Math.round(cp.mile)} · ETA ${escapeHtml(formatDayClock(cp.eta_utc, cp.timezone))}</div>
      <div class="popup__level"><span class="legend__swatch" style="background:${RISK_COLOR[cp.level]}"></span>${RISK_LABEL[cp.level]}${
        drivers.length ? ` · ${escapeHtml(drivers.map(driverText).join(', '))}` : ''
      }</div>
      <div class="popup__values">Wind ${fmt(w.wind_mph, 'mph')}, gust ${fmt(w.gust_mph, 'mph')}<br/>Rain ${fmt(w.rain_in_hr, 'in/hr', 2)}, snow ${fmt(w.snow_in_hr, 'in/hr', 2)}</div>
    </div>`
}

export default function MapView({ plan, selectedId, hour, activeCp, focusCp, onSelectRoute, onPickCp, onPopupClosed }: Props) {
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<MLMap | null>(null)
  const readyRef = useRef(false)
  const pendingRef = useRef<((map: MLMap) => void)[]>([])
  const popupRef = useRef<maplibregl.Popup | null>(null)
  const labelsRef = useRef<maplibregl.Marker[]>([])
  const truckRef = useRef<maplibregl.Marker | null>(null)
  // Map event handlers are bound once; they read the newest callbacks through this ref.
  const latest = useRef({ onSelectRoute, onPickCp, onPopupClosed })
  useLayoutEffect(() => {
    latest.current = { onSelectRoute, onPickCp, onPopupClosed }
  })

  // ---- create the map once
  useEffect(() => {
    const map = new maplibregl.Map({
      container: container.current!,
      style: STYLE,
      bounds: US_BOUNDS,
      fitBoundsOptions: { padding: 20 },
      attributionControl: { compact: true },
      dragRotate: false,
      pitchWithRotate: false,
    })
    map.touchZoomRotate.disableRotation()
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'bottom-right')
    mapRef.current = map
    popupRef.current = new maplibregl.Popup({ closeButton: true, maxWidth: '280px', offset: 10 })
    popupRef.current.on('close', () => latest.current.onPopupClosed())

    map.on('load', () => {
      const firstSymbol = map.getStyle().layers.find((l: { type: string }) => l.type === 'symbol')?.id
      map.addSource('cells', { type: 'geojson', data: EMPTY })
      map.addSource('routes', { type: 'geojson', data: EMPTY })
      map.addSource('checkpoints', { type: 'geojson', data: EMPTY })
      map.addSource('active', { type: 'geojson', data: EMPTY })

      map.addLayer(
        { id: 'cells', type: 'fill', source: 'cells', paint: { 'fill-color': cellFillExpression(0) } },
        firstSymbol,
      )
      map.addLayer({
        id: 'routes-casing',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['get', 'selected'] },
        paint: {
          'line-color': '#ffffff',
          'line-width': ['case', ['==', ['get', 'selected'], 1], 9, 7],
        },
      })
      map.addLayer({
        id: 'routes-line',
        type: 'line',
        source: 'routes',
        layout: { 'line-join': 'round', 'line-cap': 'round', 'line-sort-key': ['get', 'selected'] },
        paint: {
          'line-color': ['case', ['==', ['get', 'selected'], 1], '#315F7D', '#9AA3A8'],
          'line-width': ['case', ['==', ['get', 'selected'], 1], 5, 4],
        },
      })
      map.addLayer({
        id: 'checkpoints',
        type: 'circle',
        source: 'checkpoints',
        filter: ['==', ['get', 'route'], ''],
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 3.5, 8, 6],
          'circle-color': LEVEL_COLOR_EXPRESSION,
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.5,
        },
      })
      map.addLayer({
        id: 'active',
        type: 'circle',
        source: 'active',
        paint: {
          'circle-radius': 10,
          'circle-color': 'rgba(0,0,0,0)',
          'circle-stroke-color': '#202A30',
          'circle-stroke-width': 2,
        },
      })

      map.on('click', 'routes-line', (e) => {
        const id = e.features?.[0]?.properties?.id as string | undefined
        if (id) latest.current.onSelectRoute(id)
      })
      map.on('click', 'checkpoints', (e) => {
        const p = e.features?.[0]?.properties
        if (p) latest.current.onPickCp(cpKey(p.route as string, p.index as number))
      })
      for (const layer of ['routes-line', 'checkpoints']) {
        map.on('mouseenter', layer, () => (map.getCanvas().style.cursor = 'pointer'))
        map.on('mouseleave', layer, () => (map.getCanvas().style.cursor = ''))
      }
      readyRef.current = true
      pendingRef.current.splice(0).forEach((fn) => fn(map))
    })

    return () => {
      readyRef.current = false
      map.remove()
      mapRef.current = null
    }
  }, [])

  // Run `fn` now if the style is ready, else once it is.
  const whenReady = (fn: (map: MLMap) => void) => {
    const map = mapRef.current
    if (!map) return
    if (readyRef.current) fn(map)
    else pendingRef.current.push(fn)
  }

  // ---- new plan: data + fit
  useEffect(() => {
    whenReady((map) => {
      popupRef.current?.remove()
      labelsRef.current.forEach((m) => m.remove())
      labelsRef.current = []
      ;(map.getSource('cells') as GeoJSONSource).setData(plan ? cellsGeoJSON(plan) : EMPTY)
      ;(map.getSource('checkpoints') as GeoJSONSource).setData(
        plan ? checkpointsGeoJSON(plan.routes) : EMPTY,
      )
      if (!plan || plan.routes.length === 0) {
        ;(map.getSource('routes') as GeoJSONSource).setData(EMPTY)
        return
      }
      const bounds = new maplibregl.LngLatBounds()
      plan.routes.forEach((r) => r.geometry.forEach((c) => bounds.extend(c)))
      map.fitBounds(bounds, { padding: { top: 70, bottom: 100, left: 60, right: 60 }, duration: 600 })

      labelsRef.current = plan.routes.map((r) => {
        const el = document.createElement('button')
        el.type = 'button'
        el.className = 'route-label'
        el.dataset.route = r.id
        el.textContent = `${r.id} · ${formatDuration(r.drive_s)}`
        el.setAttribute('aria-label', `Select Route ${r.id}`)
        el.addEventListener('click', (ev) => {
          ev.stopPropagation()
          latest.current.onSelectRoute(r.id)
        })
        return new maplibregl.Marker({ element: el }).setLngLat(labelAnchor(r, plan.routes.filter((o) => o.id !== r.id))).addTo(map)
      })
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plan])

  // ---- selection
  useEffect(() => {
    whenReady((map) => {
      if (!plan) return
      ;(map.getSource('routes') as GeoJSONSource).setData(routesGeoJSON(plan.routes, selectedId))
      map.setFilter('checkpoints', ['==', ['get', 'route'], selectedId ?? ''])
      labelsRef.current.forEach((m) => {
        const el = m.getElement()
        const on = el.dataset.route === selectedId
        el.classList.toggle('route-label--selected', on)
        el.style.zIndex = on ? '2' : '1'
      })
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plan, selectedId])

  // ---- forecast hour: one paint property, no data upload
  useEffect(() => {
    whenReady((map) => map.setPaintProperty('cells', 'fill-color', cellFillExpression(hour)))
  }, [hour])

  // ---- truck position at the slider hour (selected route)
  useEffect(() => {
    whenReady((map) => {
      const route = plan?.routes.find((r) => r.id === selectedId)
      const pos = route && plan ? positionAt(route, Date.parse(plan.grid.start_utc) + hour * 3_600_000) : null
      if (!pos) {
        truckRef.current?.remove()
        truckRef.current = null
        return
      }
      if (!truckRef.current) {
        const el = document.createElement('div')
        el.className = 'truck-marker'
        el.title = 'Truck position at this forecast hour'
        truckRef.current = new maplibregl.Marker({ element: el })
      }
      truckRef.current.setLngLat(pos).addTo(map)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [plan, selectedId, hour])

  // ---- hovered / active checkpoint ring
  useEffect(() => {
    whenReady((map) => {
      const [rid, idx] = activeCp ? [activeCp.split(':')[0], Number(activeCp.split(':')[1])] : []
      const cp = plan?.routes.find((r) => r.id === rid)?.checkpoints.find((c) => c.index === idx)
      ;(map.getSource('active') as GeoJSONSource).setData(
        cp
          ? { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: [cp.lon, cp.lat] } }
          : EMPTY,
      )
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeCp, plan])

  // ---- focus (click in list or on map): open popup, pan if off screen
  useEffect(() => {
    if (!focusCp) {
      if (popupRef.current?.isOpen()) popupRef.current.remove()
      return
    }
    whenReady((map) => {
      const [rid, idxStr] = focusCp.key.split(':')
      const route = plan?.routes.find((r) => r.id === rid)
      const cp = route?.checkpoints.find((c) => c.index === Number(idxStr))
      if (!route || !cp) return
      const ll: [number, number] = [cp.lon, cp.lat]
      if (!map.getBounds().contains(ll)) map.easeTo({ center: ll, duration: 400 })
      popupRef.current!.setLngLat(ll).setHTML(popupHtml(route, cp.index)).addTo(map)
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focusCp])

  return <div ref={container} className="map" role="region" aria-label="Route map" />
}
