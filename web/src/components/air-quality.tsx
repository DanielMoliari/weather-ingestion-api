import type { AirQuality } from '@/api/client'
import {
  AQI_LEVELS,
  aqiLevel,
  formatNumber,
  pollutantLevel,
  POLLUTANTS,
  relativeTime,
} from '@/lib/format'
import { Card } from './card'

export function AirQualityCard({ air, index }: { air: AirQuality | null | undefined; index: number }) {
  if (!air) {
    return (
      <Card title="Qualidade do ar" index={index}>
        <p className="text-sm text-muted-foreground">Ainda sem medição para esta cidade.</p>
      </Card>
    )
  }
  const level = aqiLevel(air.aqi)
  return (
    <Card title="Qualidade do ar" aside="índice OpenWeather, 1 a 5" index={index}>
      <div className="flex items-end gap-3">
        <span className="num text-5xl leading-none font-medium">{air.aqi}</span>
        <span className="pb-1 text-base font-medium" style={{ color: level.color }}>
          {level.label}
        </span>
      </div>
      <div className="mt-3 grid grid-cols-5 gap-1" aria-hidden>
        {AQI_LEVELS.map((item, position) => (
          <span
            key={item.label}
            className="h-1.5 rounded-full transition-opacity"
            style={{ background: item.color, opacity: position + 1 === air.aqi ? 1 : 0.22 }}
          />
        ))}
      </div>
      <ul className="mt-5 space-y-2.5">
        {POLLUTANTS.map(({ key, label, limits }) => {
          const value = air[key]
          const pollutant = pollutantLevel(limits, value)
          const top = limits[limits.length - 1] ?? 1
          const width = Math.min(value / top, 1) * 100
          return (
            <li key={key} className="grid grid-cols-[3.5rem_1fr_auto] items-center gap-3 text-xs">
              <span className="font-medium">{label}</span>
              <span className="h-1.5 overflow-hidden rounded-full bg-muted">
                <span
                  className="block h-full origin-left rounded-full"
                  style={{ width: `${Math.max(width, 2)}%`, background: aqiLevel(pollutant).color }}
                />
              </span>
              <span className="w-24 text-right text-muted-foreground">
                <span className="num text-foreground">{formatNumber(value)}</span> µg/m³
              </span>
            </li>
          )
        })}
      </ul>
      <p className="mt-5 border-t pt-3 text-xs leading-relaxed text-muted-foreground">
        Cada barra vai até a faixa “muito ruim” do poluente na escala da OpenWeather. Medido{' '}
        {relativeTime(air.observed_at)}.
      </p>
    </Card>
  )
}
