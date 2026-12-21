import { BookOpenText, CloudSun, Database, TriangleAlert } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import { useDaily, useForecast, useHealth, useOverview } from '@/api/queries'
import { AddLocation } from '@/components/add-location'
import { AirQualityCard } from '@/components/air-quality'
import { Card, Skeleton } from '@/components/card'
import { CurrentConditions } from '@/components/current-conditions'
import { DailySummaryCard } from '@/components/daily-summary'
import { LocationHeader } from '@/components/header'
import { LocationList } from '@/components/location-list'
import { WeatherIcon } from '@/components/weather-icon'

const ForecastChart = lazy(() =>
  import('@/components/forecast-chart').then((module) => ({ default: module.ForecastChart })),
)

function useNow(intervalMs = 30_000) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), intervalMs)
    return () => window.clearInterval(timer)
  }, [intervalMs])
  return now
}

function useSelectedId() {
  const read = () => {
    const value = Number(new URLSearchParams(window.location.search).get('cidade'))
    return Number.isInteger(value) && value > 0 ? value : undefined
  }
  const [selected, setSelected] = useState(read)
  const select = (id: number) => {
    const url = new URL(window.location.href)
    url.searchParams.set('cidade', String(id))
    window.history.replaceState(null, '', url)
    setSelected(id)
  }
  return [selected, select] as const
}

function ModeBadge() {
  const health = useHealth()
  if (!health.data) return null
  const live = health.data.openweather_mode === 'live'
  return (
    <span
      className="flex items-center gap-2 rounded-xl border bg-card px-3 py-2 text-xs text-muted-foreground"
    >
      <span className={`size-1.5 shrink-0 rounded-full ${live ? 'bg-[#4f9d69]' : 'bg-[#e3a33a]'}`} aria-hidden />
      {live ? (
        <span>
          <span className="font-medium text-foreground">OpenWeather ao vivo</span>
        </span>
      ) : (
        <span>
          <span className="font-medium text-foreground">Modo simulado</span>: sem chave da OpenWeather,
          respostas no formato real
        </span>
      )}
    </span>
  )
}

export default function App() {
  const now = useNow()
  const overview = useOverview()
  const [selectedId, select] = useSelectedId()
  const items = overview.data ?? []
  const current = items.find((item) => item.location.id === selectedId) ?? items[0]
  const locationId = current?.location.id
  const forecast = useForecast(locationId)
  const daily = useDaily(locationId)

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[19rem_minmax(0,1fr)]">
      <aside className="flex flex-col gap-5 border-b p-4 sm:p-5 lg:sticky lg:top-0 lg:h-dvh lg:overflow-y-auto lg:border-r lg:border-b-0">
        <div className="space-y-3">
          <a href="/" className="flex items-center gap-2.5">
            <span className="grid size-9 place-items-center rounded-xl bg-primary text-primary-foreground">
              <CloudSun className="size-5" aria-hidden />
            </span>
            <span className="leading-tight">
              <span className="block text-sm font-semibold">Painel do clima</span>
              <span className="block text-xs text-muted-foreground">OpenWeather, PostgreSQL e FastAPI</span>
            </span>
          </a>
          <ModeBadge />
        </div>
        <AddLocation onCreated={select} />
        <div className="min-h-0">
          <p className="mb-2 px-1 text-xs font-medium text-muted-foreground">
            Cidades{items.length > 0 && ` (${items.length})`}
          </p>
          {overview.isPending ? (
            <div className="space-y-2">
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
              <Skeleton className="h-12" />
            </div>
          ) : (
            <LocationList items={items} selectedId={locationId} onSelect={select} />
          )}
        </div>
        <nav className="mt-auto hidden gap-1 text-sm text-muted-foreground lg:flex lg:flex-col">
          <a className="flex items-center gap-2 rounded-lg px-1 py-1 hover:text-foreground" href="/docs">
            <BookOpenText className="size-4" aria-hidden /> API no Swagger
          </a>
          <a className="flex items-center gap-2 rounded-lg px-1 py-1 hover:text-foreground" href="/redoc">
            <Database className="size-4" aria-hidden /> Referência (ReDoc)
          </a>
        </nav>
      </aside>

      <main className="mx-auto w-full max-w-6xl space-y-4 p-4 sm:p-6 lg:p-8">
        {overview.isError ? (
          <Card>
            <div className="flex items-start gap-3">
              <TriangleAlert className="mt-0.5 size-5 text-destructive" aria-hidden />
              <div>
                <p className="font-medium">Não consegui falar com a API.</p>
                <p className="mt-1 text-sm text-muted-foreground">{overview.error.message}</p>
                <button
                  type="button"
                  onClick={() => void overview.refetch()}
                  className="mt-3 rounded-lg border bg-card px-3 py-1.5 text-sm hover:bg-muted"
                >
                  Tentar de novo
                </button>
              </div>
            </div>
          </Card>
        ) : overview.isPending ? (
          <div className="space-y-4">
            <Skeleton className="h-16 w-64" />
            <Skeleton className="h-72" />
            <Skeleton className="h-72" />
          </div>
        ) : !current ? (
          <section className="rise mx-auto flex max-w-md flex-col items-center pt-[12vh] text-center">
            <WeatherIcon icon="02d" label="" animated className="size-40" />
            <h1 className="mt-2 text-2xl font-semibold tracking-tight">Nenhuma cidade ainda</h1>
            <p className="mt-2 text-sm text-muted-foreground">
              Cadastre uma cidade: a API busca na OpenWeather o tempo agora, a previsão de 5 dias e a
              qualidade do ar, e o worker volta a coletar a cada 10 minutos.
            </p>
            <AddLocation onCreated={select} autoFocus className="mt-6 w-full text-left" />
          </section>
        ) : (
          <div key={current.location.id} className="space-y-4">
            <LocationHeader location={current.location} weather={current.weather} now={now} />
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)]">
              {current.weather ? (
                <CurrentConditions location={current.location} weather={current.weather} now={now} />
              ) : (
                <Card index={0}>
                  <p className="text-sm text-muted-foreground">
                    Ainda sem observação. Use “Coletar agora” ou espere o próximo ciclo do worker.
                  </p>
                </Card>
              )}
              <AirQualityCard air={current.air_quality} index={1} />
            </div>
            <Suspense fallback={<Skeleton className="h-[22rem] rounded-2xl" />}>
              <ForecastChart
                items={forecast.data}
                offset={current.location.timezone_offset_seconds ?? 0}
                loading={forecast.isPending}
                index={2}
              />
            </Suspense>
            <DailySummaryCard days={daily.data?.days} loading={daily.isPending} index={3} />
          </div>
        )}
      </main>
    </div>
  )
}
