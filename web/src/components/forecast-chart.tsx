import { EvilComposedChart } from '@/components/evilcharts/charts/recharts-composed-chart'
import type { ChartConfig } from '@/components/evilcharts/ui/recharts-chart'
import type { Forecast } from '@/api/client'
import { formatTemp, formatWeekdayHour } from '@/lib/format'
import { Card, Skeleton } from './card'

const config = {
  temperatura: { label: 'Temperatura (°C)', colors: { light: ['#df5a2c'] } },
  chuva: { label: 'Chance de chuva (%)', colors: { light: ['#3a78cf'] } },
} satisfies ChartConfig

type Props = { items: Forecast[] | undefined; offset: number; loading: boolean; index: number }

export function ForecastChart({ items, offset, loading, index }: Props) {
  const data = (items ?? []).map((item) => ({
    quando: formatWeekdayHour(item.forecast_for, offset),
    temperatura: Math.round(item.temperature_c),
    chuva: Math.round(item.precipitation_probability * 100),
  }))
  const temperatures = data.map((row) => row.temperatura)
  const aside =
    temperatures.length > 0
      ? `de ${formatTemp(Math.min(...temperatures))} a ${formatTemp(Math.max(...temperatures))} nos próximos 5 dias`
      : undefined

  return (
    <Card title="Previsão a cada 3 horas" aside={aside} index={index}>
      {loading ? (
        <Skeleton className="h-64" />
      ) : data.length === 0 ? (
        <p className="py-10 text-center text-sm text-muted-foreground">Sem previsão coletada ainda.</p>
      ) : (
        <EvilComposedChart data={data} config={config} curveType="monotone" className="h-64 w-full">
          <EvilComposedChart.Grid />
          <EvilComposedChart.XAxis dataKey="quando" interval={7} />
          <EvilComposedChart.YAxis
            yAxisId="temp"
            width={36}
            tickLine={false}
            axisLine={false}
            domain={['dataMin - 2', 'dataMax + 2']}
            tickFormatter={(value: number) => `${Math.round(value)}°`}
          />
          <EvilComposedChart.YAxis yAxisId="chuva" orientation="right" hide domain={[0, 250]} />
          <EvilComposedChart.Tooltip />
          <EvilComposedChart.Legend />
          <EvilComposedChart.Bar dataKey="chuva" variant="gradient" radius={3} barProps={{ yAxisId: 'chuva' }} />
          <EvilComposedChart.Line dataKey="temperatura" lineProps={{ yAxisId: 'temp' }} />
        </EvilComposedChart>
      )}
    </Card>
  )
}
