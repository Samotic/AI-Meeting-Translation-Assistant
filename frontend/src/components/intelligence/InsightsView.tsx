import { CalendarClock, CircleHelp, ClipboardList, Gavel, Lightbulb, Repeat2, ShieldCheck, Tags } from 'lucide-react'
import type { ReactNode } from 'react'
import { cx } from '../../lib/cx'
import type { ActionStatus, InsightAction, MeetingInsights } from '../../types/api'
import { CopyButton } from '../ui/CopyButton'
import { EvidenceChips } from './EvidenceChips'

const STATUS_LABEL: Record<ActionStatus, string> = {
  not_specified: 'Status not stated',
  planned: 'Planned',
  in_progress: 'In progress',
  done: 'Done',
  blocked: 'Blocked',
}

const STATUS_TONE: Record<ActionStatus, string> = {
  not_specified: 'border-line text-muted',
  planned: 'border-cyan/30 text-cyan',
  in_progress: 'border-warn/40 text-warn',
  done: 'border-success/40 text-success',
  blocked: 'border-danger/40 text-danger',
}

function Field({ label, value }: { label: string; value: string | null }) {
  return (
    <span dir="ltr" className="inline-flex items-baseline gap-1 text-xs">
      <span className="text-faint">{label}</span>
      {value ? <bdi className="font-medium text-ink">{value}</bdi> : <span className="text-muted italic">Not stated</span>}
    </span>
  )
}

function Card({ title, icon, count, children, copy, className }: { title: string; icon: ReactNode; count: number; children: ReactNode; copy?: string; className?: string }) {
  return (
    <section className={cx('rounded-xl border border-line/80 bg-surface/50 p-4', className)} aria-label={title}>
      <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
        {icon} {title}
        {count > 0 && <span className="rounded-md bg-card-hi px-1.5 font-mono text-[11px] text-muted">{count}</span>}
        {copy && count > 0 && (
          <span className="ml-auto">
            <CopyButton text={copy} label={title} />
          </span>
        )}
      </h3>
      {count === 0 ? <p className="mt-2 text-sm text-muted italic">None stated.</p> : <div className="mt-2.5">{children}</div>}
    </section>
  )
}

function actionText(a: InsightAction): string {
  return `- ${a.task} — owner: ${a.assignee ?? 'not stated'}; deadline: ${a.deadline ?? 'not stated'}; status: ${STATUS_LABEL[a.status].toLowerCase()}`
}

/**
 * Structured details extracted from the transcript. Every item links to the
 * transcript parts it is based on; an owner or deadline the transcript does
 * not state is shown as "Not stated", never guessed. Text direction follows
 * the summary language (Persian is right to left).
 */
export function InsightsView({ insights, dir }: { insights: MeetingInsights; dir: 'rtl' | 'ltr' | 'auto' }) {
  const i = insights
  const dates = [
    ...i.action_items.filter((a) => a.deadline).map((a) => ({ when: a.deadline as string, what: a.task, sources: a.sources })),
    ...i.important_dates.map((d) => ({ when: d.date, what: d.description, sources: d.sources })),
  ]
  return (
    <div className="space-y-4" dir={dir}>
      {i.topics.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5" aria-label="Key topics">
          <Tags aria-hidden className="size-4 text-cyan" />
          {i.topics.map((t, n) => (
            <span key={n} className="inline-flex items-center gap-1.5 rounded-full border border-cyan/25 bg-cyan/[0.05] py-0.5 ps-2.5 pe-1 text-xs text-ink/90">
              {t.description}
              <EvidenceChips sources={t.sources.slice(0, 1)} label={t.description} />
            </span>
          ))}
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Decisions" icon={<Gavel aria-hidden className="size-4 text-teal" />} count={i.decisions.length} copy={i.decisions.map((d) => `- ${d.description}`).join('\n')}>
          <ul className="space-y-2.5">
            {i.decisions.map((d, n) => (
              <li key={n} className="text-sm leading-relaxed text-ink/90">
                <p>{d.description}</p>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Field label="Decided by" value={d.decided_by} />
                  <EvidenceChips sources={d.sources} label={d.description} />
                </p>
              </li>
            ))}
          </ul>
          {i.suggestions.length > 0 && (
            <div className="mt-3 border-t border-line/60 pt-3">
              <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                <Lightbulb aria-hidden className="size-3.5 text-warn" /> Proposed, not agreed
              </p>
              <ul className="mt-1.5 space-y-1.5">
                {i.suggestions.map((s, n) => (
                  <li key={n} className="text-sm text-ink/80">
                    {s.description} <EvidenceChips sources={s.sources} label={s.description} />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>

        <Card
          title="Action items"
          icon={<ClipboardList aria-hidden className="size-4 text-teal" />}
          count={i.action_items.length}
          copy={i.action_items.map(actionText).join('\n')}
          className="border-teal/25 bg-teal/[0.04]"
        >
          <ol className="space-y-3">
            {i.action_items.map((a, n) => (
              <li key={n} className="flex gap-3 text-sm leading-relaxed text-ink/90">
                <span aria-hidden className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-md border border-teal/30 font-mono text-[10px] text-teal">
                  {n + 1}
                </span>
                <div className="min-w-0 flex-1">
                  <p>{a.task}</p>
                  <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                    <Field label="Owner" value={a.assignee} />
                    <Field label="Deadline" value={a.deadline} />
                    <span className={cx('rounded-md border px-1.5 py-px text-[10.5px] font-medium', STATUS_TONE[a.status])}>{STATUS_LABEL[a.status]}</span>
                    <EvidenceChips sources={a.sources} label={a.task} />
                  </p>
                </div>
              </li>
            ))}
          </ol>
        </Card>

        <Card title="Deadlines and dates" icon={<CalendarClock aria-hidden className="size-4 text-teal" />} count={dates.length}>
          <ul className="space-y-2">
            {dates.map((d, n) => (
              <li key={n} className="flex flex-wrap items-baseline gap-x-2 text-sm text-ink/90">
                <span className="font-semibold text-ink">{d.when}</span>
                <span className="text-muted">·</span>
                <span>{d.what}</span>
                <EvidenceChips sources={d.sources} label={d.what} />
              </li>
            ))}
          </ul>
        </Card>

        <Card title="Unresolved questions" icon={<CircleHelp aria-hidden className="size-4 text-teal" />} count={i.open_questions.length} copy={i.open_questions.map((q) => `- ${q.question}`).join('\n')}>
          <ul className="space-y-2">
            {i.open_questions.map((q, n) => (
              <li key={n} className="text-sm text-ink/90">
                {q.question} <EvidenceChips sources={q.sources} label={q.question} />
              </li>
            ))}
          </ul>
          {i.follow_ups.length > 0 && (
            <div className="mt-3 border-t border-line/60 pt-3">
              <p className="flex items-center gap-1.5 text-xs font-medium text-muted">
                <Repeat2 aria-hidden className="size-3.5" /> To follow up
              </p>
              <ul className="mt-1.5 space-y-1.5">
                {i.follow_ups.map((f, n) => (
                  <li key={n} className="text-sm text-ink/80">
                    {f.description} <EvidenceChips sources={f.sources} label={f.description} />
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      </div>

      <p className="flex items-start gap-2 text-xs text-muted" dir="ltr">
        <ShieldCheck aria-hidden className="mt-0.5 size-3.5 shrink-0 text-teal" />
        <span>
          Each item cites the transcript parts it comes from; click a time to see it. Items whose words are not in the cited parts were removed
          {i.removed > 0 ? ` (${i.removed} this time)` : ''}, and names or dates not found there are shown as “Not stated”. This check matches words; it
          cannot prove an item is right.
        </span>
      </p>
    </div>
  )
}
