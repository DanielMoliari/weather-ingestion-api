import { useReducedMotion } from '@/lib/use-reduced-motion'
import { iconUrl } from '@/lib/format'
import { cn } from '@/lib/utils'

type Props = { icon: string | undefined; label: string; animated?: boolean; className?: string }

export function WeatherIcon({ icon, label, animated = false, className }: Props) {
  const reduced = useReducedMotion()
  return (
    <img
      src={iconUrl(icon, animated && !reduced)}
      alt={label}
      draggable={false}
      className={cn('pointer-events-none select-none', className)}
    />
  )
}
