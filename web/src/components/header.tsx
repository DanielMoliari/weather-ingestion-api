import { Loader2, RefreshCw } from 'lucide-react'
import type { Location, Observation } from '@/api/client'
import { useIngestNow } from '@/api/queries'
import { formatTime, relativeTime } from '@/lib/format'

const RESULT: Record<string, string> = {
  succeeded: 'Coleta concluída',
  partial: 'Coleta parcial: veja em /api/v1/ingestions',
  failed: 'A coleta falhou: veja em /api/v1/ingestions',
}

type Props = { location: Location; weather: Observation | null | undefined; now: Date }

export function LocationHeader({ location, weather, now }: Props) {
  const ingest = useIngestNow(location.id)
  const offset = location.timezone_offset_seconds
  const state = location.state === location.name ? null : location.state
  const place = [state, location.country].filter(Boolean).join(' · ')

  return (
    <header className="rise flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <p className="text-sm text-muted-foreground">{place}</p>
        <h1 className="truncate text-3xl font-semibold tracking-tight sm:text-4xl">{location.name}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {offset !== null && offset !== undefined && (
            <>
              <span className="num text-foreground">{formatTime(now, offset)}</span> no horário local ·{' '}
            </>
          )}
          {weather ? `coletado ${relativeTime(weather.fetched_at, now)}` : 'ainda sem coleta'}
        </p>
      </div>
      <div className="flex flex-col items-end gap-1">
        <button
          type="button"
          onClick={() => ingest.mutate()}
          disabled={ingest.isPending}
          className="inline-flex h-9 items-center gap-2 rounded-xl border bg-card px-3.5 text-sm font-medium shadow-sm transition-[transform,background-color] duration-150 ease-out hover:bg-muted active:scale-[0.97] disabled:opacity-60"
        >
          {ingest.isPending ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}
          Coletar agora
        </button>
        <p role="status" className="min-h-4 text-xs text-muted-foreground">
          {ingest.isError && <span className="text-destructive">{ingest.error.message}</span>}
          {ingest.isSuccess && RESULT[ingest.data.status]}
        </p>
      </div>
    </header>
  )
}
