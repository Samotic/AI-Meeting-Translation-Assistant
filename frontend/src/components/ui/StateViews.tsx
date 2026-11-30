import { AlertTriangle, Inbox, Loader2, RotateCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { cx } from '../../lib/cx'
import { Button } from './Button'

export function Spinner({ className, label }: { className?: string; label?: string }) {
  return (
    <span role={label ? 'status' : undefined} className="inline-flex items-center gap-2">
      <Loader2 aria-hidden className={cx('size-4 animate-spin', className)} />
      {label && <span>{label}</span>}
    </span>
  )
}

export function LoadingState({ label = 'Loading…', rows = 3 }: { label?: string; rows?: number }) {
  return (
    <div role="status" aria-live="polite" className="space-y-3">
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-16 animate-pulse rounded-xl border border-line bg-card/60" />
      ))}
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
  icon,
}: {
  title: string
  description?: ReactNode
  action?: ReactNode
  icon?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center rounded-2xl border border-dashed border-line px-6 py-10 text-center">
      <div className="mb-3 grid size-12 place-items-center rounded-2xl bg-card text-muted">{icon ?? <Inbox aria-hidden className="size-6" />}</div>
      <h3 className="text-base font-semibold">{title}</h3>
      {description && <p className="mt-1 max-w-md text-sm text-muted">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function ErrorState({
  title = 'Something went wrong',
  message,
  onRetry,
  retrying,
}: {
  title?: string
  message: ReactNode
  onRetry?: () => void
  retrying?: boolean
}) {
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl border border-rose-500/30 bg-rose-500/[0.07] p-5 sm:flex-row sm:items-center">
      <AlertTriangle aria-hidden className="size-5 shrink-0 text-rose-400" />
      <div className="min-w-0 flex-1">
        <p className="font-medium text-rose-100">{title}</p>
        <p className="mt-0.5 text-sm text-rose-200/80">{message}</p>
      </div>
      {onRetry && (
        <Button size="sm" onClick={onRetry} disabled={retrying} icon={<RotateCw aria-hidden className={cx('size-4', retrying && 'animate-spin')} />}>
          Try again
        </Button>
      )}
    </div>
  )
}
