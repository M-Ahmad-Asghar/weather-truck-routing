import type { Driver, Level } from '../api/schemas'

// Paul Tol colour-blind-safe palette. Always paired with a text label.
export const RISK_COLOR: Record<Level, string> = {
  LOW: '#4477AA',
  MODERATE: '#66CCEE',
  HIGH: '#EECC66',
  SEVERE: '#EE6677',
  NO_TRAVEL: '#AA3377',
  UNKNOWN: '#858B93',
}

export const RISK_LABEL: Record<Level, string> = {
  LOW: 'Low',
  MODERATE: 'Moderate',
  HIGH: 'High',
  SEVERE: 'Severe',
  NO_TRAVEL: 'No travel',
  UNKNOWN: 'Unknown',
}

/** Backend grid codes: 0..4 = LOW..NO_TRAVEL, -1 = UNKNOWN. */
export const CODE_LEVEL: Record<number, Level> = {
  [-1]: 'UNKNOWN',
  0: 'LOW',
  1: 'MODERATE',
  2: 'HIGH',
  3: 'SEVERE',
  4: 'NO_TRAVEL',
}

const CONDITION_LABEL: Record<Driver['condition'], string> = {
  WIND_SUSTAINED: 'wind',
  WIND_GUST: 'gust',
  RAIN: 'rain',
  SNOW: 'snow',
}

export function driverText(d: Driver): string {
  const value = d.unit === 'mph' ? Math.round(d.value).toString() : d.value.toFixed(2)
  const load = d.load_adjusted ? ' (load rule)' : ''
  return `${CONDITION_LABEL[d.condition]} ${value} ${d.unit}${load}`
}
