import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type Location = components['schemas']['LocationOut']
export type Observation = components['schemas']['ObservationOut']
export type AirQuality = components['schemas']['AirQualityOut']
export type OverviewItem = components['schemas']['OverviewItem']
export type Forecast = components['schemas']['ForecastOut']
export type DailySummary = components['schemas']['DailySummaryOut']
export type LocationCreate = components['schemas']['LocationCreate']

export const api = createClient<paths>({ baseUrl: '' })

type Problem = { detail?: unknown; title?: unknown }

export class ApiError extends Error {}

export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.data !== undefined) return result.data
  const problem = (result.error ?? {}) as Problem
  const message =
    typeof problem.detail === 'string'
      ? problem.detail
      : typeof problem.title === 'string'
        ? problem.title
        : `Erro ${result.response.status}`
  throw new ApiError(message)
}
