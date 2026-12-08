// Time helpers. All instants are UTC ISO strings from the API; display uses the
// IANA zone of the place (origin for the form, each checkpoint for its ETA).

const partsCache = new Map<string, Intl.DateTimeFormat>()

function partsFormatter(timeZone: string): Intl.DateTimeFormat {
  let f = partsCache.get(timeZone)
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone,
      hourCycle: 'h23',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    })
    partsCache.set(timeZone, f)
  }
  return f
}

/** Offset of `timeZone` from UTC at instant `utcMs`, in minutes. */
export function zoneOffsetMinutes(timeZone: string, utcMs: number): number {
  const p = Object.fromEntries(
    partsFormatter(timeZone)
      .formatToParts(new Date(utcMs))
      .map((x) => [x.type, x.value]),
  )
  const asUtc = Date.UTC(+p.year!, +p.month! - 1, +p.day!, +p.hour!, +p.minute!, +p.second!)
  return Math.round((asUtc - Math.floor(utcMs / 1000) * 1000) / 60000)
}

/** "2026-12-09T06:00" wall time in `timeZone` -> UTC epoch ms (DST-aware). */
export function wallTimeToUtc(local: string, timeZone: string): number {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(local)
  if (!m) throw new Error(`bad local time: ${local}`)
  const guess = Date.UTC(+m[1]!, +m[2]! - 1, +m[3]!, +m[4]!, +m[5]!)
  let utc = guess - zoneOffsetMinutes(timeZone, guess) * 60000
  utc = guess - zoneOffsetMinutes(timeZone, utc) * 60000 // second pass settles DST edges
  return utc
}

/** UTC epoch ms -> "2026-12-09T06:00" wall time in `timeZone` (for datetime-local). */
export function utcToWallTime(utcMs: number, timeZone: string): string {
  const shifted = new Date(utcMs + zoneOffsetMinutes(timeZone, utcMs) * 60000)
  return shifted.toISOString().slice(0, 16)
}

/** ISO string with the zone's numeric offset, e.g. 2026-12-09T06:00:00-07:00. */
export function toOffsetIso(utcMs: number, timeZone: string): string {
  const off = zoneOffsetMinutes(timeZone, utcMs)
  const sign = off >= 0 ? '+' : '-'
  const abs = Math.abs(off)
  const hh = String(Math.floor(abs / 60)).padStart(2, '0')
  const mm = String(abs % 60).padStart(2, '0')
  return `${utcToWallTime(utcMs, timeZone)}:00${sign}${hh}:${mm}`
}

export function formatClock(iso: string | number, timeZone: string | null): string {
  return new Intl.DateTimeFormat('en-US', {
    timeZone: timeZone ?? 'UTC',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  }).format(new Date(iso))
}

export function formatDayClock(iso: string | number, timeZone: string | null): string {
  return new Intl.DateTimeFormat('en-US', {
    timeZone: timeZone ?? 'UTC',
    weekday: 'short',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  }).format(new Date(iso))
}

export function zoneAbbreviation(timeZone: string, utcMs: number): string {
  const part = new Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'short' })
    .formatToParts(new Date(utcMs))
    .find((p) => p.type === 'timeZoneName')
  return part?.value ?? timeZone
}

export function formatDuration(seconds: number): string {
  const total = Math.round(seconds / 60)
  const h = Math.floor(total / 60)
  const m = total % 60
  if (h === 0) return `${m} min`
  return m === 0 ? `${h} h` : `${h} h ${m} min`
}
