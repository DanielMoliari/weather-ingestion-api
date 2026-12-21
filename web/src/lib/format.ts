import type { LocationCreate } from '@/api/client'

const MINUTE = 60_000
const HOUR = 60 * MINUTE

function shifted(value: string | Date, offsetSeconds: number): Date {
  const date = typeof value === 'string' ? new Date(value) : value
  return new Date(date.getTime() + offsetSeconds * 1000)
}

const timeFormat = new Intl.DateTimeFormat('pt-BR', {
  hour: '2-digit',
  minute: '2-digit',
  timeZone: 'UTC',
})
const weekdayFormat = new Intl.DateTimeFormat('pt-BR', { weekday: 'short', timeZone: 'UTC' })
const dayFormat = new Intl.DateTimeFormat('pt-BR', {
  weekday: 'short',
  day: '2-digit',
  month: '2-digit',
  timeZone: 'UTC',
})

const clean = (text: string) => text.replace('.', '')

export function formatTime(value: string | Date, offsetSeconds: number): string {
  return timeFormat.format(shifted(value, offsetSeconds))
}

export function formatWeekdayHour(value: string, offsetSeconds: number): string {
  const local = shifted(value, offsetSeconds)
  return `${clean(weekdayFormat.format(local))} ${local.getUTCHours()}h`
}

export function formatDay(isoDate: string): string {
  return clean(dayFormat.format(new Date(`${isoDate}T00:00:00Z`)))
}

export function relativeTime(value: string, now: Date = new Date()): string {
  const elapsed = now.getTime() - new Date(value).getTime()
  if (elapsed < MINUTE) return 'agora'
  if (elapsed < HOUR) return `há ${Math.floor(elapsed / MINUTE)} min`
  if (elapsed < 24 * HOUR) return `há ${Math.floor(elapsed / HOUR)} h`
  return `há ${Math.floor(elapsed / (24 * HOUR))} d`
}

const decimal = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 1 })

export function formatNumber(value: number): string {
  return decimal.format(value)
}

export function formatTemp(value: number): string {
  return `${Math.round(value)}°`
}

const DIRECTIONS = ['N', 'NE', 'L', 'SE', 'S', 'SO', 'O', 'NO'] as const

export function windDirection(degrees: number): string {
  const index = Math.round((((degrees % 360) + 360) % 360) / 45) % DIRECTIONS.length
  return DIRECTIONS[index] ?? 'N'
}

export const AQI_LEVELS = [
  { label: 'Boa', color: '#4f9d69' },
  { label: 'Razoável', color: '#a3b545' },
  { label: 'Moderada', color: '#e3a33a' },
  { label: 'Ruim', color: '#d9622b' },
  { label: 'Muito ruim', color: '#9c3f8f' },
] as const

export function aqiLevel(aqi: number) {
  const index = Math.min(Math.max(Math.round(aqi), 1), 5) - 1
  return AQI_LEVELS[index] ?? AQI_LEVELS[0]
}

export const POLLUTANTS = [
  { key: 'pm2_5', label: 'PM2,5', limits: [10, 25, 50, 75] },
  { key: 'pm10', label: 'PM10', limits: [20, 50, 100, 200] },
  { key: 'o3', label: 'O₃', limits: [60, 100, 140, 180] },
  { key: 'no2', label: 'NO₂', limits: [40, 70, 150, 200] },
  { key: 'so2', label: 'SO₂', limits: [20, 80, 250, 350] },
  { key: 'co', label: 'CO', limits: [4400, 9400, 12400, 15400] },
] as const

export type PollutantKey = (typeof POLLUTANTS)[number]['key']

export function pollutantLevel(limits: readonly number[], value: number): number {
  const index = limits.findIndex((limit) => value < limit)
  return index === -1 ? 5 : index + 1
}

export type SkyPhase = 'night' | 'dawn' | 'day' | 'dusk'

export function skyPhase(
  now: Date,
  sunrise: string | null | undefined,
  sunset: string | null | undefined,
): SkyPhase {
  if (!sunrise || !sunset) return 'day'
  const time = now.getTime()
  const rise = new Date(sunrise).getTime()
  const set = new Date(sunset).getTime()
  const day = 24 * HOUR
  const nearest = (anchor: number) => {
    const delta = (((time - anchor) % day) + day) % day
    return Math.min(delta, day - delta)
  }
  if (nearest(rise) <= 45 * MINUTE) return 'dawn'
  if (nearest(set) <= 45 * MINUTE) return 'dusk'
  const sinceRise = (((time - rise) % day) + day) % day
  const daylight = (((set - rise) % day) + day) % day
  return sinceRise < daylight ? 'day' : 'night'
}

const COORDINATES = /^\s*(-?\d{1,2}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*$/

export function parseLocationInput(text: string): LocationCreate | null {
  const match = COORDINATES.exec(text)
  if (match) {
    const latitude = Number(match[1])
    const longitude = Number(match[2])
    if (Math.abs(latitude) <= 90 && Math.abs(longitude) <= 180) return { latitude, longitude }
    return null
  }
  const city = text.trim()
  return city.length >= 2 ? { city } : null
}

export function iconUrl(icon: string | undefined, animated: boolean): string {
  const name = icon && /^\d{2}[dn]$/.test(icon) ? icon : 'na'
  return `/meteocons/${animated ? 'anim' : 'static'}/${name}.svg`
}
