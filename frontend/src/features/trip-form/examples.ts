import type { Place } from '../../api/schemas'

export interface ExampleTrip {
  origin: Place
  destination: Place
  why: string
}

export const EXAMPLE_TRIPS: ExampleTrip[] = [
  {
    origin: { label: 'Denver, CO', lat: 39.7392, lon: -104.9903 },
    destination: { label: 'Salt Lake City, UT', lat: 40.7608, lon: -111.891 },
    why: 'Wyoming wind on I-80',
  },
  {
    origin: { label: 'Chicago, IL', lat: 41.8781, lon: -87.6298 },
    destination: { label: 'Dallas, TX', lat: 32.7767, lon: -96.797 },
    why: 'About 950 mi',
  },
  {
    origin: { label: 'Reno, NV', lat: 39.5296, lon: -119.8138 },
    destination: { label: 'Sacramento, CA', lat: 38.5816, lon: -121.4944 },
    why: 'Sierra crossing',
  },
]
