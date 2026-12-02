import {
  ArrowRight,
  ArrowRightLeft,
  CircleCheck,
  CircleHelp,
  CircleSlash,
  Clock,
  EyeOff,
  FolderX,
  Inbox,
  type LucideIcon,
  Merge,
  Settings as SettingsIcon,
  Split,
  X,
} from 'lucide-react'
import { useState } from 'react'
import { useIntl } from 'react-intl'
import { Link, Navigate, useSearchParams } from 'react-router'
import { type CheckSummary, OUTCOMES, useMatchScans, usePlexChecks, usePlexSummary } from '../../api/plex'
import { Card, cx, EmptyState, ErrorState, Field, PageHeader, Select, Spinner } from '../../design-system'
import { useT } from '../../i18n'
import { useFromHere } from '../decisions/parts'
import { Ring } from '../decisions/Timeline'
import { Pager, PER_PAGE } from '../review/ReviewPage'
import { managerName, VERDICT_TEXT, verdictKey, verdictOf } from './Evidence'
import { decidable, MatchSlider } from './MatchSlider'
import { KindIcon, titled } from './parts'

const PER_KEY = 'triage.plex.perPage'
type Kind = '' | 'movie' | 'series'

function storedPerPage(): number {
  try {
    const value = Number(localStorage.getItem(PER_KEY))
    return (PER_PAGE as readonly number[]).includes(value) ? value : 24
  } catch {
    return 24
  }
}

const OUTCOME_ICON: Record<string, [LucideIcon, string]> = {
  wrong_match: [ArrowRightLeft, 'text-danger'],
  unmatched: [CircleHelp, 'text-warning'],
  merged: [Merge, 'text-warning'],
  split: [Split, 'text-warning'],
  request_mismatch: [Inbox, 'text-danger'],
  folder_not_found: [FolderX, 'text-warning'],
  cannot_verify: [CircleSlash, 'text-muted'],
  not_in_plex: [Clock, 'text-info'],
  waiting: [Clock, 'text-info'],
  correct: [CircleCheck, 'text-success'],
}
const SIDE_CHIP = {
  plex_wrong: 'border-info/40 bg-info/10 text-info',
  manager_wrong: 'border-warning/40 bg-warning/10 text-warning',
}

/** A title as a chip, the app that shows it first: "Plex · Budapest (2018)". */
function TitleChip({ app, title, strong }: { app: string; title: string; strong?: string }) {
  return (
    <span
      className={cx(
        'inline-flex min-w-0 items-center gap-1 rounded-full border px-2 py-0.5',
        strong ? `font-medium ${strong}` : 'border-border text-muted',
      )}
    >
      <span className="shrink-0">{app}</span>
      <span aria-hidden>·</span>
      <span className="truncate">{title}</span>
    </span>
  )
}

/** One line of the list, like the sorting queue's (#43): the poster with what was found, the title,
 * the way from the wrong title to the right one, how sure Triage is; an open problem gets its
 * decision line under it. The line opens the check's page. */
function CheckRow({ check, canFix }: { check: CheckSummary; canFix: boolean }) {
  const t = useT()
  const intl = useIntl()
  const here = useFromHere()
  const manager = managerName(check.kind, t)
  const verdict = verdictOf(check)
  const key = check.outcome === 'correct' && check.request_mismatch ? 'request_mismatch' : check.outcome
  const [Icon, tone] =
    check.state === 'ignored' ? [EyeOff, 'text-muted'] : (OUTCOME_ICON[key] ?? [CircleSlash, 'text-muted'])
  // the same name on both sides (a remake, a namesake): only the years tell them apart
  const sameName =
    Boolean(check.plex?.title) && check.plex?.title?.toLocaleLowerCase() === check.title.toLocaleLowerCase()
  const plexTitle = check.plex
    ? sameName && check.plex.year
      ? String(check.plex.year)
      : titled(check.plex.title, check.plex.year)
    : null
  const ours = sameName && check.year ? String(check.year) : titled(check.title, check.year)
  // the way the fix goes: Plex's title toward Radarr's, or Radarr's toward Plex's
  const way =
    plexTitle && verdict === 'manager_wrong' ? (
      <>
        <TitleChip app={manager} title={ours} />
        <ArrowRight className="size-3 shrink-0 text-muted" aria-hidden />
        <TitleChip app={t('service.plex')} title={plexTitle} strong={SIDE_CHIP.manager_wrong} />
      </>
    ) : plexTitle && (plexTitle !== ours || verdict) ? (
      <>
        <TitleChip app={t('service.plex')} title={plexTitle} />
        <ArrowRight className="size-3 shrink-0 text-muted" aria-hidden />
        <TitleChip app={manager} title={ours} strong={verdict ? SIDE_CHIP.plex_wrong : undefined} />
      </>
    ) : (
      <span className="truncate text-muted">{t(`plex.row.${key}`)}</span>
    )
  const ring =
    verdict && check.confidence != null && check.confidence > 0.5 ? (
      <Ring value={check.confidence} color={verdict === 'manager_wrong' ? 'var(--warning)' : 'var(--info)'} />
    ) : null
  const poster = (
    <div className="relative shrink-0">
      {check.poster_url ? (
        <img
          src={check.poster_url}
          alt=""
          loading="lazy"
          className="h-[4.5rem] w-12 rounded-lg object-cover shadow-sm ring-1 ring-border"
        />
      ) : (
        <div
          className="grid h-[4.5rem] w-12 place-items-center rounded-lg bg-surface-2 ring-1 ring-border"
          aria-hidden
        >
          <KindIcon kind={check.kind} />
        </div>
      )}
      <span
        className={`absolute -right-1.5 -bottom-1.5 grid size-6 place-items-center rounded-full bg-surface ring-2 ring-surface ${tone}`}
      >
        <Icon className="size-4" aria-hidden />
      </span>
    </div>
  )
  const when = (
    <>
      <time dateTime={check.checked_at} className="shrink-0 tabular-nums">
        {intl.formatDate(check.checked_at, { dateStyle: 'short' })}
      </time>
      <span aria-hidden>·</span>
      <span className="shrink-0">{t(`plex.trigger.${check.trigger}`)}</span>
    </>
  )
  const meta = (
    <p className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5 text-xs text-muted">
      <span className={`shrink-0 font-medium ${verdict ? VERDICT_TEXT[verdict] : tone}`}>
        {verdict
          ? t(`plex.action.${verdictKey(check.outcome, verdict)}`, { manager })
          : t(`plex.outcome.${key}`)}
      </span>
      <span aria-hidden>·</span>
      {when}
    </p>
  )
  const body = (
    <div className="flex min-w-0 flex-1 flex-col gap-1.5">
      <p className="flex min-w-0 items-start gap-1.5 leading-snug font-medium">
        <KindIcon kind={check.kind} className="mt-1 size-3.5 shrink-0" />
        <span className="line-clamp-2">
          {check.title}
          {check.year ? <span className="font-normal text-muted"> · {check.year}</span> : null}
        </span>
      </p>
      <div className="flex items-center gap-2">
        <p className="flex min-w-0 flex-1 items-center gap-1.5 text-xs">{way}</p>
        {ring}
      </div>
    </div>
  )
  if (decidable(check, canFix))
    return (
      <li className="flex flex-col gap-3 px-3 py-3 sm:px-4">
        <Link
          to={`/plex/checks/${check.id}`}
          state={here}
          className="-m-1.5 flex gap-3 rounded-lg p-1.5 transition-colors hover:bg-surface-2/60 focus-visible:outline-2"
        >
          {poster}
          {body}
        </Link>
        <div className="border-t border-border pt-3">
          <MatchSlider
            check={check}
            verdict={verdict}
            confidence={check.confidence}
            canFix={canFix}
            aside={<p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted">{when}</p>}
          />
        </div>
      </li>
    )
  return (
    <li>
      <Link
        to={`/plex/checks/${check.id}`}
        state={here}
        className="flex items-center gap-3 px-3 py-3 transition-colors hover:bg-surface-2/60 focus-visible:outline-2 focus-visible:-outline-offset-2 sm:px-4"
      >
        {poster}
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          {body}
          {meta}
        </div>
      </Link>
    </li>
  )
}

export function PlexPage() {
  const t = useT()
  const [params, setParams] = useSearchParams()
  const outcome = params.get('outcome') ?? ''
  const kind = (params.get('kind') ?? '') as Kind
  const state = params.get('state') === 'ignored' ? 'ignored' : 'open'
  const page = Math.max(1, Number(params.get('page')) || 1)
  const open = Number(params.get('check')) || null
  const scan = Number(params.get('scan')) || undefined
  const scans = useMatchScans()
  const scanFolder = scan ? scans.data?.find((s) => s.id === scan)?.root_folder_path : undefined
  const [perPage, setPerPage] = useState(storedPerPage)
  const summary = usePlexSummary()
  const checks = usePlexChecks(
    { outcome: outcome || undefined, kind: kind || undefined, state, scan },
    page,
    perPage,
  )

  const update = (changes: Record<string, string | null>, keepPage = false) => {
    setParams(
      (p) => {
        for (const [key, value] of Object.entries(changes)) {
          if (value) p.set(key, value)
          else p.delete(key)
        }
        if (!keepPage) p.delete('page')
        return p
      },
      { replace: true },
    )
  }
  const changePerPage = (value: number) => {
    setPerPage(value)
    try {
      localStorage.setItem(PER_KEY, String(value))
    } catch {
      // a private window: the choice lasts this visit
    }
    update({})
  }

  const header = <PageHeader title={t('plex.title')} description={t('plex.subtitle')} />
  if (open) return <Navigate to={`/plex/checks/${open}`} replace /> // links of earlier versions
  if (summary.isPending || (checks.isPending && !checks.data))
    return (
      <>
        {header}
        <Spinner label={t('common.loading')} />
      </>
    )
  if (summary.data && !summary.data.plex_configured)
    return (
      <>
        {header}
        <EmptyState
          title={t('plex.connectTitle')}
          description={t('plex.connectText')}
          action={
            <Link
              to="/settings/connections"
              className="mt-2 inline-flex h-10 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-accent-contrast"
            >
              <SettingsIcon className="size-4" aria-hidden /> {t('plex.connectAction')}
            </Link>
          }
        />
      </>
    )
  const data = checks.data
  if (!data)
    return (
      <>
        {header}
        <ErrorState
          title={t('common.error')}
          onRetry={() => checks.refetch()}
          retryLabel={t('common.retry')}
        />
      </>
    )
  const counts = data.counts_by_outcome
  const pages = Math.max(1, Math.ceil(data.total / data.size))
  const filtered = Boolean(outcome || kind || scan || state !== 'open')

  return (
    <>
      {header}
      <div className="flex flex-col gap-4">
        {summary.data && !summary.data.enabled && (
          <Card className="border-warning/40 bg-warning/5 text-sm">
            <p className="font-medium">{t('plex.offTitle')}</p>
            <p className="text-muted">
              {t('plex.offText')}{' '}
              <Link to="/settings/plex" className="text-accent underline">
                {t('plex.connectAction')}
              </Link>
            </p>
          </Card>
        )}
        {scan && (
          <p className="flex flex-wrap items-center gap-2 rounded-lg bg-info/10 p-2 text-sm">
            {t('plex.scanFilter', { folder: scanFolder ?? `#${scan}` })}
            <button
              type="button"
              onClick={() => update({ scan: null })}
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-accent hover:bg-surface-2"
            >
              <X className="size-3.5" aria-hidden /> {t('plex.scanFilterClear')}
            </button>
          </p>
        )}
        <p className="text-sm text-muted" aria-live="polite">
          {t('plex.counts', {
            correct: counts.correct ?? 0,
            problems: summary.data?.open_problems ?? 0,
            waiting: summary.data?.waiting ?? 0,
          })}
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <fieldset className="flex gap-1 rounded-lg bg-surface-2 p-1">
            <legend className="sr-only">{t('plex.filterKind')}</legend>
            {(['', 'movie', 'series'] as Kind[]).map((value) => (
              <button
                key={value || 'all'}
                type="button"
                aria-pressed={kind === value}
                onClick={() => update({ kind: value || null })}
                className={cx(
                  'h-9 rounded-md px-3 text-sm font-medium transition-colors',
                  kind === value ? 'bg-surface text-text shadow-sm' : 'text-muted hover:text-text',
                )}
              >
                {t(value ? `plex.kinds.${value}` : 'plex.kinds.all')}
              </button>
            ))}
          </fieldset>
          <Field label={t('plex.filterOutcome')}>
            {(id) => (
              <Select
                id={id}
                className="h-9 w-auto"
                value={outcome}
                onChange={(e) => update({ outcome: e.target.value || null })}
              >
                <option value="">{t('plex.allOutcomes')}</option>
                {OUTCOMES.map((value) => (
                  <option key={value} value={value}>
                    {t(`plex.outcome.${value}`)} ({counts[value] ?? 0})
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label={t('plex.filterState')}>
            {(id) => (
              <Select
                id={id}
                className="h-9 w-auto"
                value={state}
                onChange={(e) => update({ state: e.target.value === 'ignored' ? 'ignored' : null })}
              >
                <option value="open">{t('plex.state.open')}</option>
                <option value="ignored">{t('plex.state.ignored')}</option>
              </Select>
            )}
          </Field>
        </div>

        {data.items.length === 0 ? (
          filtered ? (
            <EmptyState title={t('plex.emptyFiltered')} description={t('plex.emptyFilteredText')} />
          ) : (
            <EmptyState
              title={t('plex.emptyTitle')}
              description={t('plex.emptyText', { count: counts.correct ?? 0 })}
            />
          )
        ) : (
          <>
            <ul
              aria-label={t('plex.listLabel')}
              aria-busy={checks.isFetching || undefined}
              className="mx-auto w-full max-w-3xl divide-y divide-border overflow-hidden rounded-card border border-border bg-surface"
            >
              {data.items.map((check) => (
                <CheckRow key={check.id} check={check} canFix={summary.data?.correction_mode !== 'report'} />
              ))}
            </ul>
            {data.total > Math.min(...PER_PAGE) && (
              <Pager
                page={data.page}
                pages={pages}
                perPage={data.size}
                total={data.total}
                onPage={(next) => update({ page: next > 1 ? String(next) : null }, true)}
                onPerPage={changePerPage}
              />
            )}
          </>
        )}
      </div>
    </>
  )
}
