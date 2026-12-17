import { Check, Copy } from 'lucide-react'
import { useEffect, useState } from 'react'
import { cx } from '../../lib/cx'

/** Copies `text`; shows a check for a moment. Disabled when there is nothing to copy. */
export function CopyButton({ text, label, className, showText = false }: { text: string; label: string; className?: string; showText?: boolean }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const t = setTimeout(() => setCopied(false), 1500)
    return () => clearTimeout(t)
  }, [copied])
  return (
    <button
      type="button"
      disabled={!text}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setCopied(true)
        } catch {
          /* clipboard blocked; nothing to do */
        }
      }}
      className={cx('inline-flex items-center gap-1.5 rounded-lg p-1.5 text-xs text-muted hover:bg-white/5 hover:text-ink disabled:opacity-40', className)}
      aria-label={copied ? `${label} copied` : `Copy ${label.toLowerCase()}`}
      title={copied ? 'Copied' : 'Copy'}
    >
      {copied ? <Check aria-hidden className="size-4 text-success" /> : <Copy aria-hidden className="size-4" />}
      {showText && <span>{copied ? 'Copied' : 'Copy'}</span>}
    </button>
  )
}
