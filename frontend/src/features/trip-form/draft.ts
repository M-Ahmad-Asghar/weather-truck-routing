import type { Place } from '../../api/schemas'

export interface TripDraft {
  origin: Place | null
  destination: Place | null
  /** Departure instant (UTC ms). Shown as wall time in the origin's zone, so it stays put when the zone changes. */
  departureUtc: number | null
  load: string
  interval: 10 | 25 | 50
}

const HOUR = 3_600_000

/** The top of the hour after next: a sensible "leave soon" default. */
export function defaultDepartureUtc(now: number): number {
  return Math.ceil(now / HOUR) * HOUR + HOUR
}
