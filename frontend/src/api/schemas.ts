import { z } from 'zod'

// Mirrors backend/routing_app/schemas.py. Responses are parsed, so a contract drift
// fails loudly at the boundary instead of rendering wrong numbers.

export const LEVELS = ['LOW', 'MODERATE', 'HIGH', 'SEVERE', 'NO_TRAVEL', 'UNKNOWN'] as const
export const Level = z.enum(LEVELS)
export type Level = z.infer<typeof Level>

export const Place = z.object({ label: z.string(), lat: z.number(), lon: z.number() })
export type Place = z.infer<typeof Place>

const Driver = z.object({
  condition: z.enum(['WIND_SUSTAINED', 'WIND_GUST', 'RAIN', 'SNOW']),
  value: z.number(),
  unit: z.string(),
  level: Level,
  load_adjusted: z.boolean(),
})
export type Driver = z.infer<typeof Driver>

const Checkpoint = z.object({
  index: z.number(),
  mile: z.number(),
  span_mi: z.number(),
  lat: z.number(),
  lon: z.number(),
  eta_utc: z.string(),
  timezone: z.string().nullable(),
  road: z.string().nullable(),
  level: Level,
  known_floor: Level.nullable(),
  missing: z.array(z.string()),
  drivers: z.array(Driver),
  weather: z.object({
    wind_mph: z.number().nullable(),
    gust_mph: z.number().nullable(),
    rain_in_hr: z.number().nullable(),
    snow_in_hr: z.number().nullable(),
  }),
  forecast_hour_utc: z.string().nullable(),
})
export type Checkpoint = z.infer<typeof Checkpoint>

const Metrics = z.object({
  low_mi: z.number(),
  moderate_mi: z.number(),
  high_mi: z.number(),
  severe_mi: z.number(),
  no_travel_mi: z.number(),
  unknown_mi: z.number(),
  avg_index: z.number().nullable(),
  coverage: z.number(),
  eligible: z.boolean(),
  complete: z.boolean(),
})
export type Metrics = z.infer<typeof Metrics>

const Route = z.object({
  id: z.string(),
  via: z.string().nullable(),
  distance_mi: z.number(),
  drive_s: z.number(),
  traffic_delay_s: z.number(),
  arrival_utc: z.string(),
  non_truck_mi: z.number(),
  geometry: z.array(z.tuple([z.number(), z.number()])),
  metrics: Metrics,
  checkpoints: z.array(Checkpoint),
})
export type Route = z.infer<typeof Route>

const CellFeature = z.object({
  type: z.literal('Feature'),
  id: z.number(),
  geometry: z.object({
    type: z.literal('Polygon'),
    coordinates: z.array(z.array(z.tuple([z.number(), z.number()]))),
  }),
  properties: z.object({ id: z.number(), levels: z.array(z.number()) }),
})
export type CellFeature = z.infer<typeof CellFeature>

export const RecommendationState = z.enum([
  'PREFERRED',
  'PROVISIONAL',
  'NO_ELIGIBLE_ROUTE',
  'NO_ROUTES',
])

export const PlanResponse = z.object({
  trip: z.object({
    origin: Place,
    destination: Place,
    departure_utc: z.string(),
    load_lb: z.number(),
    interval_mi: z.number(),
  }),
  recommendation: z.object({
    state: RecommendationState,
    route_id: z.string().nullable(),
    sentence: z.string(),
    reasons: z.array(z.string()),
    ranking: z.array(z.string()),
  }),
  routes: z.array(Route),
  grid: z.object({
    cell_mi: z.number(),
    start_utc: z.string(),
    hours: z.number(),
    level_codes: z.record(z.string(), z.string()),
    cells: z.object({ type: z.literal('FeatureCollection'), features: z.array(CellFeature) }),
  }),
  meta: z.object({
    generated_utc: z.string(),
    timings_ms: z.record(z.string(), z.number()),
    weather_calls: z.record(z.string(), z.number()),
    forecast_coverage: z.number(),
    warnings: z.array(z.string()),
    attribution: z.array(z.string()),
    notes: z.array(z.string()),
  }),
})
export type Plan = z.infer<typeof PlanResponse>

export const ApiError = z.object({
  code: z.string(),
  message: z.string(),
  field: z.string().nullable().optional(),
})
export type ApiError = z.infer<typeof ApiError>

export interface PlanRequest {
  origin: Place
  destination: Place
  departure: string // ISO 8601 with offset
  load_lb: number
  interval_mi: 10 | 25 | 50
}
