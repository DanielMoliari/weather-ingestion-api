import type { OverviewItem } from '@/api/client'
import { aqiLevel, formatTemp } from '@/lib/format'
import { cn } from '@/lib/utils'
import { WeatherIcon } from './weather-icon'

type Props = {
  items: OverviewItem[]
  selectedId: number | undefined
  onSelect: (id: number) => void
}

export function LocationList({ items, selectedId, onSelect }: Props) {
  return (
    <ul className="flex gap-1.5 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible lg:pb-0">
      {items.map(({ location, weather, air_quality }) => {
        const selected = location.id === selectedId
        const air = air_quality ? aqiLevel(air_quality.aqi) : null
        return (
          <li key={location.id} className="w-52 shrink-0 lg:w-auto">
            <button
              type="button"
              onClick={() => onSelect(location.id)}
              aria-current={selected ? 'true' : undefined}
              className={cn(
                'flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left transition-[background-color,transform] duration-150 ease-out active:scale-[0.98]',
                selected ? 'bg-card shadow-sm ring-1 ring-border' : 'hover:bg-card/60',
              )}
            >
              <WeatherIcon
                icon={weather?.condition_icon}
                label={weather?.condition_description ?? 'sem dados'}
                className="size-9 shrink-0"
              />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{location.name}</span>
                <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  {location.country}
                  {air && (
                    <>
                      <span
                        aria-hidden
                        className="size-1.5 rounded-full"
                        style={{ background: air.color }}
                      />
                      <span className="hidden sm:inline">ar {air.label.toLowerCase()}</span>
                    </>
                  )}
                </span>
              </span>
              <span className="num text-lg font-medium">
                {weather ? formatTemp(weather.temperature_c) : '–'}
              </span>
            </button>
          </li>
        )
      })}
    </ul>
  )
}
