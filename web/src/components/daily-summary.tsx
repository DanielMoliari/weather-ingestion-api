import type { DailySummary } from '@/api/client'
import { condition } from '@/lib/conditions'
import { formatDay, formatNumber, formatTemp } from '@/lib/format'
import { Card, Skeleton } from './card'
import { WeatherIcon } from './weather-icon'

type Props = { days: DailySummary[] | undefined; loading: boolean; index: number }

export function DailySummaryCard({ days, loading, index }: Props) {
  const rows = [...(days ?? [])].reverse()
  const low = Math.min(...rows.map((day) => day.temperature_min_c))
  const high = Math.max(...rows.map((day) => day.temperature_max_c))
  const span = Math.max(high - low, 1)

  return (
    <Card title="O que já foi medido" aside="resumo por dia, no fuso da cidade" index={index}>
      {loading ? (
        <Skeleton className="h-40" />
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          As medições aparecem aqui a cada coleta (o worker roda a cada 10 minutos).
        </p>
      ) : (
        <div className="-mx-2 overflow-x-auto">
          <table className="w-full min-w-[34rem] text-sm">
            <thead className="text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-2 pb-2 font-medium">Dia</th>
                <th className="px-2 pb-2 font-medium">Condição</th>
                <th className="w-[38%] px-2 pb-2 font-medium">Mín. e máx.</th>
                <th className="px-2 pb-2 text-right font-medium">Umidade</th>
                <th className="px-2 pb-2 text-right font-medium">Chuva</th>
                <th className="px-2 pb-2 text-right font-medium">Leituras</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((day) => {
                const left = ((day.temperature_min_c - low) / span) * 100
                const width = ((day.temperature_max_c - day.temperature_min_c) / span) * 100
                const info = condition(day.predominant_condition)
                return (
                  <tr key={day.day} className="border-t">
                    <td className="px-2 py-2.5 font-medium whitespace-nowrap">{formatDay(day.day)}</td>
                    <td className="px-2 py-2.5">
                      <span className="flex items-center gap-1.5 whitespace-nowrap">
                        <WeatherIcon icon={info.icon} label="" className="size-6" />
                        {info.label}
                      </span>
                    </td>
                    <td className="px-2 py-2.5">
                      <span className="grid grid-cols-[2.5rem_1fr_2.5rem] items-center gap-2">
                        <span className="num text-right text-muted-foreground">
                          {formatTemp(day.temperature_min_c)}
                        </span>
                        <span className="relative h-1.5 rounded-full bg-muted">
                          <span
                            className="absolute inset-y-0 rounded-full bg-gradient-to-r from-[#e8a23d] to-temp"
                            style={{ left: `${left}%`, width: `${Math.max(width, 3)}%` }}
                          />
                        </span>
                        <span className="num">{formatTemp(day.temperature_max_c)}</span>
                      </span>
                    </td>
                    <td className="num px-2 py-2.5 text-right">{formatNumber(day.humidity_avg_pct)}%</td>
                    <td className="num px-2 py-2.5 text-right">
                      {day.rain_1h_max_mm ? `${formatNumber(day.rain_1h_max_mm)} mm/h` : '–'}
                    </td>
                    <td className="num px-2 py-2.5 text-right text-muted-foreground">{day.observations}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )
}
