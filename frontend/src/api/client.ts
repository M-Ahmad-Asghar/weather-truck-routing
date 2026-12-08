import { z } from 'zod'
import { ApiError, Place, PlanResponse, type Plan, type PlanRequest } from './schemas'

const BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? ''

export class ApiFailure extends Error {
  readonly status: number
  readonly code: string
  readonly field?: string | null

  constructor(status: number, code: string, message: string, field?: string | null) {
    super(message)
    this.status = status
    this.code = code
    this.field = field
  }
}

async function request<T>(path: string, schema: z.ZodType<T>, init?: RequestInit): Promise<T> {
  let resp: Response
  try {
    resp = await fetch(`${BASE}/api${path}`, init)
  } catch {
    throw new ApiFailure(0, 'network', 'Could not reach the server. Check your connection.')
  }
  const body: unknown = await resp.json().catch(() => null)
  if (!resp.ok) {
    if (resp.status === 429) {
      throw new ApiFailure(429, 'rate_limited', 'Too many requests. Please wait a minute and try again.')
    }
    const parsed = ApiError.safeParse(body)
    if (parsed.success) {
      throw new ApiFailure(resp.status, parsed.data.code, parsed.data.message, parsed.data.field)
    }
    if (resp.status >= 500) {
      // no JSON error body: the API is down or a proxy/gateway answered instead
      throw new ApiFailure(resp.status, 'unavailable', 'The server is not responding. Try again in a moment.')
    }
    // Ninja's schema validation (422) returns {detail: [...]}
    throw new ApiFailure(resp.status, 'error', 'The request could not be completed.')
  }
  const parsed = schema.safeParse(body)
  if (!parsed.success) {
    console.error(parsed.error)
    throw new ApiFailure(500, 'bad_response', 'The server sent an unexpected response.')
  }
  return parsed.data
}

export function fetchPlan(body: PlanRequest, signal?: AbortSignal): Promise<Plan> {
  return request('/plan', PlanResponse, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
}

export function searchPlaces(q: string, signal?: AbortSignal): Promise<Place[]> {
  return request(`/geocode?q=${encodeURIComponent(q)}`, z.array(Place), { signal })
}

export function fetchTimezone(lat: number, lon: number): Promise<string> {
  return request(
    `/timezone?lat=${lat.toFixed(4)}&lon=${lon.toFixed(4)}`,
    z.object({ timezone: z.string() }),
  ).then((r) => r.timezone)
}
