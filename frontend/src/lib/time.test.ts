import { describe, expect, it } from 'vitest'
import { formatDuration, toOffsetIso, utcToWallTime, wallTimeToUtc, zoneOffsetMinutes } from './time'

describe('zone conversions', () => {
  it('knows Denver is UTC-7 in winter and UTC-6 in summer', () => {
    expect(zoneOffsetMinutes('America/Denver', Date.UTC(2026, 11, 9, 12))).toBe(-420)
    expect(zoneOffsetMinutes('America/Denver', Date.UTC(2026, 6, 9, 12))).toBe(-360)
  })

  it('turns an origin wall time into the right UTC instant', () => {
    expect(new Date(wallTimeToUtc('2026-12-09T06:00', 'America/Denver')).toISOString()).toBe(
      '2026-12-09T13:00:00.000Z',
    )
    expect(new Date(wallTimeToUtc('2026-12-09T06:00', 'America/Chicago')).toISOString()).toBe(
      '2026-12-09T12:00:00.000Z',
    )
  })

  it('round-trips wall time and builds an offset ISO string', () => {
    const utc = Date.UTC(2026, 11, 9, 13, 0)
    expect(utcToWallTime(utc, 'America/Denver')).toBe('2026-12-09T06:00')
    expect(toOffsetIso(utc, 'America/Denver')).toBe('2026-12-09T06:00:00-07:00')
  })

  it('handles the spring-forward gap without throwing', () => {
    const utc = wallTimeToUtc('2026-03-08T02:30', 'America/Denver')
    expect(Number.isFinite(utc)).toBe(true)
  })
})

describe('formatDuration', () => {
  it('formats hours and minutes', () => {
    expect(formatDuration(8 * 3600 + 52 * 60)).toBe('8 h 52 min')
    expect(formatDuration(45 * 60)).toBe('45 min')
    expect(formatDuration(2 * 3600)).toBe('2 h')
  })
})
