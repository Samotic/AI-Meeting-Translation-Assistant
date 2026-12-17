import { ClipboardList } from 'lucide-react'
import { CopyButton } from '../ui/CopyButton'

/**
 * Action items exactly as the summary states them. Owners and deadlines are
 * shown only when they are part of that text; nothing is added. The backend
 * stores no completion state, so there are no checkboxes.
 */
export function ActionItemList({ items }: { items: string[] }) {
  return (
    <section className="rounded-xl border border-teal/25 bg-teal/[0.04] p-4">
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
        <ClipboardList aria-hidden className="size-4 text-teal" /> Action items
        {items.length > 0 && <span className="rounded-md bg-teal/15 px-1.5 font-mono text-[11px] text-teal">{items.length}</span>}
        {items.length > 0 && (
          <span className="ml-auto">
            <CopyButton text={items.map((i) => `- ${i}`).join('\n')} label="Action items" />
          </span>
        )}
      </h3>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-muted italic">None stated.</p>
      ) : (
        <ol className="mt-2 space-y-2">
          {items.map((item, i) => (
            <li key={i} className="flex gap-3 text-sm leading-relaxed text-ink/90">
              <span aria-hidden className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-md border border-teal/30 font-mono text-[10px] text-teal">
                {i + 1}
              </span>
              {item}
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
