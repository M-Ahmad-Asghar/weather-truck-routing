import type { ExpressionSpecification } from 'maplibre-gl'
import type { Plan, Route } from '../../api/schemas'
import { RISK_COLOR } from '../../lib/risk'

// Grid cells carry 49 levels; flatten into h0..h48 so one paint expression switches hour.
export function cellsGeoJSON(plan: Plan): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: plan.grid.cells.features.map((f) => {
      const props: Record<string, number> = {}
      f.properties.levels.forEach((lv, h) => (props[`h${h}`] = lv))
      return { type: 'Feature', id: f.id, geometry: f.geometry, properties: props }
    }),
  }
}

// Translucent fills; Low is kept faint so the corridor reads as "fine" without drowning the map.
const CELL_FILL: Record<number, string> = {
  [-1]: 'rgba(133,139,147,0.30)',
  0: 'rgba(68,119,170,0.06)',
  1: 'rgba(102,204,238,0.38)',
  2: 'rgba(238,204,102,0.50)',
  3: 'rgba(238,102,119,0.50)',
  4: 'rgba(170,51,119,0.55)',
}

export function cellFillExpression(hour: number): ExpressionSpecification {
  return [
    'match',
    ['get', `h${hour}`],
    -1, CELL_FILL[-1]!,
    0, CELL_FILL[0]!,
    1, CELL_FILL[1]!,
    2, CELL_FILL[2]!,
    3, CELL_FILL[3]!,
    4, CELL_FILL[4]!,
    'rgba(0,0,0,0)',
  ]
}

export const LEVEL_COLOR_EXPRESSION: ExpressionSpecification = [
  'match',
  ['get', 'level'],
  'LOW', RISK_COLOR.LOW,
  'MODERATE', RISK_COLOR.MODERATE,
  'HIGH', RISK_COLOR.HIGH,
  'SEVERE', RISK_COLOR.SEVERE,
  'NO_TRAVEL', RISK_COLOR.NO_TRAVEL,
  RISK_COLOR.UNKNOWN,
]

export function routesGeoJSON(routes: Route[], selectedId: string | null): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: routes.map((r) => ({
      type: 'Feature',
      properties: { id: r.id, selected: r.id === selectedId ? 1 : 0 },
      geometry: { type: 'LineString', coordinates: r.geometry },
    })),
  }
}

export function checkpointsGeoJSON(routes: Route[]): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: routes.flatMap((r) =>
      r.checkpoints.map((cp) => ({
        type: 'Feature' as const,
        properties: { route: r.id, index: cp.index, level: cp.level },
        geometry: { type: 'Point' as const, coordinates: [cp.lon, cp.lat] },
      })),
    ),
  }
}

/** Where the truck is `ms` after epoch on this route, interpolated between checkpoint ETAs. */
export function positionAt(route: Route, ms: number): [number, number] | null {
  const cps = route.checkpoints
  const first = cps[0]
  const last = cps.at(-1)
  if (!first || !last) return null
  const t0 = Date.parse(first.eta_utc)
  if (ms < t0 || ms > Date.parse(last.eta_utc)) return null
  for (let i = 1; i < cps.length; i++) {
    const a = cps[i - 1]!
    const b = cps[i]!
    const ta = Date.parse(a.eta_utc)
    const tb = Date.parse(b.eta_utc)
    if (ms <= tb) {
      const f = tb === ta ? 0 : (ms - ta) / (tb - ta)
      return [a.lon + (b.lon - a.lon) * f, a.lat + (b.lat - a.lat) * f]
    }
  }
  return [last.lon, last.lat]
}

/**
 * Label position for a route: the point (from the middle 80% of the line) farthest from every
 * other route, so labels of routes that share a highway don't sit on each other's line.
 */
export function labelAnchor(route: Route, others: Route[]): [number, number] {
  const g = route.geometry
  const fallback = g[Math.floor(g.length / 2)] ?? [0, 0]
  if (others.length === 0 || g.length < 3) return fallback
  const otherPts = others.flatMap((o) => o.geometry.filter((_, i) => i % 3 === 0))
  const cosLat = Math.cos(((fallback[1] ?? 0) * Math.PI) / 180)
  let best = fallback
  let bestD = -1
  const step = Math.max(1, Math.floor(g.length / 60))
  for (let i = Math.floor(g.length * 0.1); i < g.length * 0.9; i += step) {
    const p = g[i]!
    let near = Infinity
    for (const q of otherPts) {
      const dx = (p[0] - q[0]) * cosLat
      const dy = p[1] - q[1]
      const d = dx * dx + dy * dy
      if (d < near) near = d
    }
    if (near > bestD) {
      bestD = near
      best = p
    }
  }
  return best
}
