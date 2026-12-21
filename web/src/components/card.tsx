import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

type Props = {
  title?: string
  aside?: ReactNode
  children: ReactNode
  className?: string
  index?: number
}

export function Card({ title, aside, children, className, index = 0 }: Props) {
  return (
    <section
      className={cn('rise rounded-2xl border bg-card p-5 shadow-[0_1px_0_rgb(0_0_0/0.03)]', className)}
      style={{ '--i': index } as React.CSSProperties}
    >
      {title && (
        <header className="mb-4 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
          <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
          {aside && <div className="text-xs text-muted-foreground">{aside}</div>}
        </header>
      )}
      {children}
    </section>
  )
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn('animate-pulse rounded-lg bg-muted', className)} />
}
