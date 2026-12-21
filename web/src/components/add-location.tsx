import { Loader2, Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useCreateLocation } from '@/api/queries'
import { parseLocationInput } from '@/lib/format'
import { cn } from '@/lib/utils'

type Props = { onCreated: (id: number) => void; autoFocus?: boolean; className?: string }

export function AddLocation({ onCreated, autoFocus, className }: Props) {
  const [text, setText] = useState('')
  const create = useCreateLocation((id) => {
    setText('')
    onCreated(id)
  })
  const parsed = parseLocationInput(text)

  function submit(event: FormEvent) {
    event.preventDefault()
    if (parsed && !create.isPending) create.mutate(parsed)
  }

  return (
    <form onSubmit={submit} className={cn('space-y-1.5', className)}>
      <label htmlFor="nova-cidade" className="sr-only">
        Cidade ou coordenadas
      </label>
      <div className="flex items-center gap-1.5 rounded-xl border bg-card p-1 pl-3 focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/20">
        <input
          id="nova-cidade"
          value={text}
          onChange={(event) => {
            setText(event.target.value)
            create.reset()
          }}
          placeholder="Curitiba,BR ou -23.55, -46.63"
          autoComplete="off"
          autoFocus={autoFocus}
          className="h-8 min-w-0 flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground/70"
        />
        <button
          type="submit"
          disabled={!parsed || create.isPending}
          aria-label="Adicionar cidade"
          className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground transition-[transform,opacity] duration-150 ease-out active:scale-[0.97] disabled:opacity-35"
        >
          {create.isPending ? <Loader2 className="size-4 animate-spin" /> : <Plus className="size-4" />}
        </button>
      </div>
      <p role="status" className="min-h-4 px-1 text-xs text-muted-foreground">
        {create.isError ? (
          <span className="text-destructive">{create.error.message}</span>
        ) : create.isPending ? (
          'Buscando na OpenWeather…'
        ) : (
          'Nome da cidade com o país, ou latitude e longitude'
        )}
      </p>
    </form>
  )
}
