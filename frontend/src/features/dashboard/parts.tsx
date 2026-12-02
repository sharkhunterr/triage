import type { ReactNode } from 'react'
import { useIntl } from 'react-intl'
import { Link } from 'react-router'
import { Card, cx } from '../../design-system'
import { useT } from '../../i18n'

/** A figure, one tap from the page it counts. */
export function Kpi({
  label,
  value,
  icon,
  to,
  hint,
  tone,
}: {
  label: string
  value: ReactNode
  icon: ReactNode
  to: string
  hint?: ReactNode
  tone?: 'danger'
}) {
  return (
    <Link to={to} className="rounded-card focus-visible:outline-2">
      <Card
        className={cx(
          'flex h-full flex-col gap-2 transition-colors hover:bg-surface-2',
          tone === 'danger' && 'border-danger/40 bg-danger/5',
        )}
      >
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs font-medium text-muted">{label}</p>
          {icon}
        </div>
        <p className="text-3xl font-semibold tabular-nums">{value}</p>
        {hint ? <p className="text-xs text-muted">{hint}</p> : null}
      </Card>
    </Link>
  )
}

/** A part of the dashboard: its title, then its cards. */
export function Section({
  id,
  title,
  icon,
  children,
}: {
  id: string
  title: string
  icon: ReactNode
  children: ReactNode
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="mt-2 flex items-center gap-2 text-lg font-semibold">
        {icon} {title}
      </h2>
      {children}
    </section>
  )
}

export type DaySeries<D> = { key: string; label: string; color: string; value: (day: D) => number }

/** The last days, a bar a day, each stacked from its series (bottom first), with the first and last
 * dates and the legend under it. Each day says its figures to screen readers and on hover. */
export function DayBars<D extends { day: string }>({
  days,
  series,
  label,
  empty,
}: {
  days: D[]
  series: DaySeries<D>[]
  label: string
  empty: string
}) {
  const t = useT()
  const intl = useIntl()
  const totals = days.map((day) => series.reduce((sum, s) => sum + s.value(day), 0))
  const peak = Math.max(1, ...totals)
  const date = (day: string) =>
    day ? intl.formatDate(`${day}T12:00:00Z`, { day: 'numeric', month: 'short', timeZone: 'UTC' }) : ''
  const tip = (day: D) =>
    [
      date(day.day),
      ...series.map((s) => t('dashboard.seriesValue', { label: s.label, count: s.value(day) })),
    ].join(' · ')
  if (totals.every((total) => total === 0))
    return <p className="py-8 text-center text-sm text-muted">{empty}</p>
  return (
    <>
      <ol className="flex h-36 items-end gap-[3px]" aria-label={label}>
        {days.map((day, index) => (
          <li
            key={day.day}
            className="group relative flex h-full flex-1 flex-col justify-end"
            title={tip(day)}
          >
            <span className="sr-only">{tip(day)}</span>
            {totals[index] ? (
              <span
                aria-hidden
                className="flex w-full flex-col-reverse overflow-hidden rounded-t-[3px] transition group-hover:brightness-110"
                style={{ height: `${((totals[index] ?? 0) / peak) * 100}%` }}
              >
                {series.map((s) => (
                  <span key={s.key} style={{ flexGrow: s.value(day), background: s.color }} />
                ))}
              </span>
            ) : (
              <span aria-hidden className="h-[2px] w-full rounded-full bg-border" />
            )}
          </li>
        ))}
      </ol>
      <div className="-mt-2 flex justify-between text-xs text-muted" aria-hidden>
        <span>{date(days[0]?.day ?? '')}</span>
        <span>{date(days[days.length - 1]?.day ?? '')}</span>
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        {series.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm" style={{ background: s.color }} aria-hidden /> {s.label}
          </li>
        ))}
      </ul>
    </>
  )
}

/** A share as a bar under its label and figure. */
export function ShareBar({
  label,
  count,
  total,
  color,
  to,
}: {
  label: string
  count: number
  total: number
  color: string
  to: string
}) {
  const share = total ? count / total : 0
  return (
    <Link to={to} className="group block focus-visible:outline-2">
      <div className="mb-1 flex items-baseline justify-between gap-2 text-sm">
        <span className="truncate font-medium group-hover:underline">{label}</span>
        <span className="tabular-nums text-muted">
          {count} · {Math.round(share * 100)} %
        </span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-surface-2">
        <div
          className="h-full rounded-full"
          style={{ width: `${Math.max(share * 100, count ? 2 : 0)}%`, background: color }}
        />
      </div>
    </Link>
  )
}
