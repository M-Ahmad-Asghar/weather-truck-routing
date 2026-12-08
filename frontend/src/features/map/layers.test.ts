import { describe, expect, it } from 'vitest'
import type { Route } from '../../api/schemas'
import { cellFillExpression, positionAt } from './layers'

const cp = (index: number, lon: number, eta: string) => ({
  index,
  mile: index * 25,
  span_mi: 25,
  lat: 40,
  lon,
  eta_utc: eta,
  timezone: 'America/Denver',
  road: 'I-80',
  level: 'LOW' as const,
  known_floor: null,
  missing: [],
  drivers: [],
  weather: { wind_mph: 5, gust_mph: 8, rain_in_hr: 0, snow_in_hr: 0 },
  forecast_hour_utc: eta,
})

const route = {
  checkpoints: [
    cp(0, -105, '2026-12-09T13:00:00Z'),
    cp(1, -104, '2026-12-09T14:00:00Z'),
    cp(2, -103, '2026-12-09T16:00:00Z'),
  ],
} as unknown as Route

describe('positionAt', () => {
  it('interpolates between checkpoint ETAs', () => {
    expect(positionAt(route, Date.parse('2026-12-09T13:30:00Z'))).toEqual([-104.5, 40])
    expect(positionAt(route, Date.parse('2026-12-09T15:00:00Z'))).toEqual([-103.5, 40])
  })

  it('is null before departure and after arrival', () => {
    expect(positionAt(route, Date.parse('2026-12-09T12:59:00Z'))).toBeNull()
    expect(positionAt(route, Date.parse('2026-12-09T16:01:00Z'))).toBeNull()
  })
})

describe('cellFillExpression', () => {
  it('reads the property for the requested hour and maps every level code', () => {
    const expr = cellFillExpression(17)
    expect(expr[1]).toEqual(['get', 'h17'])
    const codes = expr.filter((_, i) => i >= 2 && i % 2 === 0 && i < expr.length - 1)
    expect(codes).toEqual([-1, 0, 1, 2, 3, 4])
  })
})
