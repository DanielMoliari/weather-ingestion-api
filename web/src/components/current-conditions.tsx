import { Droplets, Eye, Gauge, Sunrise, Sunset, Wind } from 'lucide-react'
import type { Location, Observation } from '@/api/client'
import { formatNumber, formatTemp, formatTime, skyPhase, windDirection, type SkyPhase } from '@/lib/format'
import { cn } from '@/lib/utils'
import { WeatherIcon } from './weather-icon'

const SKY: Record<SkyPhase, { background: string; label: string }> = {
  dawn: { background: 'linear-gradient(160deg, #e3916a 0%, #a77aa6 45%, #5b78bf 100%)', label: 'amanhecer' },
  day: { background: 'linear-gradient(160deg, #2c76d2 0%, #4b92e2 55%, #77b0ec 100%)', label: 'dia' },
  dusk: { background: 'linear-gradient(160deg, #ee8a5b 0%, #b1678f 50%, #4a4f96 100%)', label: 'entardecer' },
  night: { background: 'linear-gradient(160deg, #0f1a33 0%, #1d2d55 60%, #34487a 100%)', label: 'noite' },
}

type Props = { location: Location; weather: Observation; now: Date }

export function CurrentConditions({ location, weather, now }: Props) {
  const offset = location.timezone_offset_seconds ?? 0
  const phase = skyPhase(now, weather.sunrise_at, weather.sunset_at)
  const sky = SKY[phase]
  const metrics = [
    { icon: Droplets, label: 'Umidade', value: `${weather.humidity_pct}%` },
    {
      icon: Wind,
      label: 'Vento',
      value: `${formatNumber(weather.wind_speed_ms * 3.6)} km/h ${windDirection(weather.wind_direction_deg)}`,
    },
    { icon: Gauge, label: 'Pressão', value: `${weather.pressure_hpa} hPa` },
    {
      icon: Eye,
      label: 'Visibilidade',
      value: weather.visibility_m === null || weather.visibility_m === undefined ? '–' : `${formatNumber(weather.visibility_m / 1000)} km`,
    },
    { icon: Sunrise, label: 'Nascer do sol', value: weather.sunrise_at ? formatTime(weather.sunrise_at, offset) : '–' },
    { icon: Sunset, label: 'Pôr do sol', value: weather.sunset_at ? formatTime(weather.sunset_at, offset) : '–' },
  ]

  return (
    <section
      className={cn(
        'rise relative overflow-hidden rounded-2xl p-6 text-white shadow-[0_12px_32px_-18px_rgb(20_40_90/0.55)]',
      )}
      style={{ background: sky.background }}
      aria-label={`Agora em ${location.name}`}
    >
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_80%_at_85%_0%,rgb(255_255_255/0.28),transparent_60%)]"
      />
      <div className="relative flex items-start justify-between gap-4">
        <div>
          <p className="text-xs font-medium tracking-wide text-white/75 uppercase">
            Agora · {sky.label}
          </p>
          <p className="num mt-2 text-7xl leading-none font-medium sm:text-8xl">
            {formatTemp(weather.temperature_c)}
          </p>
          <p className="mt-3 text-lg font-medium first-letter:uppercase">
            {weather.condition_description}
          </p>
          <p className="mt-1 text-sm text-white/80">
            Sensação <span className="num">{formatTemp(weather.feels_like_c)}</span> · mín.{' '}
            <span className="num">{formatTemp(weather.temp_min_c)}</span> · máx.{' '}
            <span className="num">{formatTemp(weather.temp_max_c)}</span>
          </p>
        </div>
        <WeatherIcon
          icon={weather.condition_icon}
          label={weather.condition_description}
          animated
          className="-mt-3 -mr-3 size-32 drop-shadow-[0_8px_16px_rgb(0_0_0/0.18)] sm:size-40"
        />
      </div>
      <dl className="relative mt-6 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-white/20 pt-4 sm:grid-cols-3">
        {metrics.map(({ icon: Icon, label, value }) => (
          <div key={label} className="flex items-center gap-2.5">
            <Icon className="size-4 shrink-0 text-white/70" aria-hidden />
            <div className="min-w-0">
              <dt className="text-[11px] text-white/70">{label}</dt>
              <dd className="num truncate text-sm">{value}</dd>
            </div>
          </div>
        ))}
      </dl>
    </section>
  )
}
