import { ArrowRight, CheckCircle2, Clock, MonitorPlay, ScanSearch, ShieldCheck, Wrench } from 'lucide-react'
import { useIntl } from 'react-intl'
import { Link } from 'react-router'
import { type PlexStats, type PlexSummary, usePlexStats, usePlexSummary } from '../../api/plex'
import { Badge, Card, cx, Spinner } from '../../design-system'
import { useT } from '../../i18n'
import { titled } from '../plex/parts'
import { DayBars, type DaySeries, Kpi, Section, ShareBar } from './parts'

type Day = PlexStats['days'][number]
type Correction = PlexStats['latest'][number]

// each kind of problem in its own colour, the worst the warmest
const OUTCOME_COLOR: Record<string, string> = {
  wrong_match: 'var(--danger)',
  unmatched: 'var(--warning)',
  merged: 'var(--info)',
  split: 'var(--accent)',
  request_mismatch: 'var(--muted)',
}
const STATE_TONE: Record<string, 'success' | 'danger' | 'neutral'> = {
  applied: 'success',
  undone: 'neutral',
  failed: 'danger',
  undo_failed: 'danger',
}

/** The open Plex problems, next to the movies to decide: one tap from the Plex tab (FR-015). */
export function MatchingHero() {
  const t = useT()
  const summary = usePlexSummary().data
  const stats = usePlexStats(Boolean(summary?.plex_configured)).data
  if (!summary?.plex_configured) return null
  const problems = summary.open_problems
  const split = (stats?.open_by_outcome ?? [])
    .slice(0, 3)
    .map((o) => t('dashboard.matching.splitItem', { label: t(`plex.outcome.${o.outcome}`), count: o.count }))
    .join(' · ')
  return (
    <Link to="/plex" className="rounded-card focus-visible:outline-2">
      <Card
        className={cx(
          'flex h-full items-center gap-4 transition-colors hover:bg-surface-2',
          problems > 0 ? 'border-danger/40 bg-danger/5' : 'border-success/30 bg-success/5',
        )}
      >
        <div className={cx('rounded-full p-3', problems > 0 ? 'bg-danger/15' : 'bg-success/15')}>
          <MonitorPlay className={cx('size-6', problems > 0 ? 'text-danger' : 'text-success')} aria-hidden />
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-medium text-muted">{t('dashboard.plexTitle')}</p>
          <p className="text-lg font-semibold">
            {problems > 0 ? t('dashboard.plexProblems', { count: problems }) : t('dashboard.plexNone')}
          </p>
          {problems > 0 && split ? <p className="text-sm text-muted">{split}</p> : null}
          <p className="text-xs text-muted">
            {summary.enabled
              ? t('dashboard.plexWaiting', { count: summary.waiting })
              : t('dashboard.plexOff')}
          </p>
        </div>
        <ArrowRight className="size-4 shrink-0 text-muted" aria-hidden />
      </Card>
    </Link>
  )
}

function Figures({ stats, summary }: { stats: PlexStats; summary: PlexSummary }) {
  const t = useT()
  const intl = useIntl()
  const share = stats.verifiable ? Math.round((stats.correct / stats.verifiable) * 100) : null
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <Kpi
        label={t('dashboard.matching.checked')}
        value={stats.checked}
        icon={<ScanSearch className="size-4 text-info" aria-hidden />}
        to="/plex/scans"
        hint={
          summary.last_check_at
            ? t('dashboard.matching.lastCheck', {
                at: intl.formatDate(summary.last_check_at, { dateStyle: 'medium', timeStyle: 'short' }),
              })
            : t('dashboard.matching.neverChecked')
        }
      />
      <Kpi
        label={t('dashboard.matching.correct')}
        value={share == null ? '—' : `${share} %`}
        icon={<ShieldCheck className="size-4 text-success" aria-hidden />}
        to="/plex"
        hint={t('dashboard.matching.correctHint', { correct: stats.correct, total: stats.verifiable })}
      />
      <Kpi
        label={t('dashboard.matching.corrected')}
        value={stats.corrected}
        icon={<Wrench className="size-4 text-accent" aria-hidden />}
        to="/history?type=matching"
        hint={
          stats.corrected_by_triage
            ? t('dashboard.matching.byTriage', { count: stats.corrected_by_triage })
            : t('dashboard.matching.last30', { count: stats.corrected_last_30_days })
        }
      />
      <Kpi
        label={t('dashboard.matching.waiting')}
        value={summary.waiting}
        icon={<Clock className="size-4 text-warning" aria-hidden />}
        to="/activity"
        hint={t('dashboard.matching.waitingHint')}
      />
    </div>
  )
}

/** What is left to settle, by kind, each a tap from the Plex tab filtered on it. */
function OpenProblems({ stats }: { stats: PlexStats }) {
  const t = useT()
  const total = stats.open_by_outcome.reduce((sum, o) => sum + o.count, 0)
  return (
    <Card className="flex flex-col gap-3">
      <h3 className="font-semibold">{t('dashboard.matching.open')}</h3>
      {total === 0 ? (
        <p className="flex items-center gap-2 text-sm text-muted">
          <CheckCircle2 className="size-4 text-success" aria-hidden /> {t('dashboard.matching.openNone')}
        </p>
      ) : (
        <ul className="flex flex-col gap-3">
          {stats.open_by_outcome.map((o) => (
            <li key={o.outcome}>
              <ShareBar
                label={t(`plex.outcome.${o.outcome}`)}
                count={o.count}
                total={total}
                color={OUTCOME_COLOR[o.outcome] ?? 'var(--muted)'}
                to={o.outcome === 'request_mismatch' ? '/plex' : `/plex?outcome=${o.outcome}`}
              />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

/** The corrections of the last 30 days, a bar a day: in Plex, in Radarr. */
function CorrectionsMonth({ stats }: { stats: PlexStats }) {
  const t = useT()
  const series: DaySeries<Day>[] = [
    { key: 'plex', label: t('service.plex'), color: 'var(--info)', value: (day) => day.plex },
    { key: 'radarr', label: t('service.radarr'), color: 'var(--warning)', value: (day) => day.radarr },
  ]
  return (
    <Card className="flex flex-col gap-4 lg:col-span-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold">{t('dashboard.matching.month')}</h3>
        <p className="text-sm text-muted">
          {t('dashboard.matching.monthSummary', { count: stats.corrected_last_30_days })}
        </p>
      </div>
      <DayBars
        days={stats.days}
        series={series}
        label={t('dashboard.matching.month')}
        empty={t('dashboard.matching.monthEmpty')}
      />
    </Card>
  )
}

function CorrectionLine({ correction: c }: { correction: Correction }) {
  const t = useT()
  const intl = useIntl()
  return (
    <Link
      to={`/plex/checks/${c.check_id}`}
      className="flex items-center gap-3 rounded-lg px-2 py-2 hover:bg-surface-2 focus-visible:outline-2"
    >
      <span
        className={cx(
          'shrink-0 rounded-md px-1.5 py-0.5 text-xs font-medium',
          c.kind === 'plex' ? 'bg-info/15 text-info' : 'bg-warning/15 text-warning',
        )}
      >
        {t(c.kind === 'plex' ? 'service.plex' : 'service.radarr')}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">
          {titled(c.before_title, c.before_year)}
          {c.after_title ? ` → ${titled(c.after_title, c.after_year)}` : ''}
        </p>
        <p className="truncate text-xs text-muted">
          {t(`dashboard.matching.action.${c.action}`)} ·{' '}
          {c.actor === 'triage' ? t('plex.byTriage') : t('plex.byOwner')} ·{' '}
          {intl.formatDate(c.at, { day: 'numeric', month: 'short' })}
        </p>
      </div>
      <Badge tone={STATE_TONE[c.state] ?? 'neutral'}>{t(`plex.correction.${c.state}`)}</Badge>
    </Link>
  )
}

function LatestCorrections({ stats }: { stats: PlexStats }) {
  const t = useT()
  return (
    <Card className="flex flex-col gap-2 lg:col-span-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="font-semibold">{t('dashboard.matching.latest')}</h3>
        <Link to="/history?type=matching" className="text-xs font-medium text-accent hover:underline">
          {t('dashboard.seeHistory')}
        </Link>
      </div>
      {stats.latest.length === 0 ? (
        <p className="text-sm text-muted">{t('dashboard.matching.latestEmpty')}</p>
      ) : (
        <ul className="-mx-2 grid grid-cols-1 lg:grid-cols-2 lg:gap-x-4">
          {stats.latest.map((c) => (
            <li key={`${c.kind}-${c.check_id}-${c.at}`}>
              <CorrectionLine correction={c} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

/** The matching check's part of the dashboard (#41): how the library stands in Plex, what was
 * corrected and what is left — once Plex is connected. */
export function MatchingSection() {
  const t = useT()
  const summary = usePlexSummary().data
  const stats = usePlexStats(Boolean(summary?.plex_configured))
  if (!summary?.plex_configured) return null
  return (
    <Section
      id="dashboard-matching"
      title={t('dashboard.matching.title')}
      icon={<MonitorPlay className="size-5 text-muted" aria-hidden />}
    >
      {stats.data ? (
        <>
          <Figures stats={stats.data} summary={summary} />
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <CorrectionsMonth stats={stats.data} />
            <OpenProblems stats={stats.data} />
            <LatestCorrections stats={stats.data} />
          </div>
        </>
      ) : (
        <Spinner label={t('common.loading')} />
      )}
    </Section>
  )
}
