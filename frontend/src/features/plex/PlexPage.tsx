import { ExternalLink, Settings as SettingsIcon, X } from 'lucide-react'
import { useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router'
import { type CheckSummary, OUTCOMES, useMatchScans, usePlexChecks, usePlexSummary } from '../../api/plex'
import { Card, cx, EmptyState, ErrorState, Field, PageHeader, Select, Spinner } from '../../design-system'
import { useT } from '../../i18n'
import { Poster, useFromHere } from '../decisions/parts'
import { Pager, PER_PAGE } from '../review/ReviewPage'
import { ActionBadge, managerName, verdictOf } from './Evidence'
import { KindIcon, OutcomeBadge, titled, webLink } from './parts'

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

/** One line of the list, like the sorting queue: the poster, the item, what Plex shows, what to do.
 * The line opens the check's page. */
function CheckRow({ check }: { check: CheckSummary }) {
  const t = useT()
  const here = useFromHere()
  const date = new Date(check.checked_at).toLocaleDateString()
  const plexLink = webLink(check.plex_web_url)
  const verdict = verdictOf(check)
  return (
    <li className="flex items-stretch">
      <Link
        to={`/plex/checks/${check.id}`}
        state={here}
        className="flex min-w-0 flex-1 items-center gap-3 px-3 py-2.5 hover:bg-surface-2 focus-visible:outline-2"
      >
        <Poster url={check.poster_url} title={check.title} size="sm" />
        <span className="min-w-0 flex-1">
          <span className="flex min-w-0 items-center gap-1.5">
            <KindIcon kind={check.kind} className="size-3.5 shrink-0" />
            <span className="truncate font-medium">{titled(check.title, check.year)}</span>
          </span>
          <span className="block truncate text-xs text-muted">
            {check.plex
              ? t('plex.rowPlex', { plex: titled(check.plex.title, check.plex.year) })
              : t(`plex.row.${check.outcome}`)}
          </span>
        </span>
        <span className="flex shrink-0 flex-col items-end gap-1">
          {verdict ? (
            <ActionBadge verdict={verdict} manager={managerName(check.kind, t)} outcome={check.outcome} />
          ) : (
            <OutcomeBadge check={check} />
          )}
          <span className="text-xs text-muted">{date}</span>
        </span>
      </Link>
      {plexLink && (
        <a
          href={plexLink}
          target="_blank"
          rel="noreferrer noopener"
          aria-label={t('plex.openInPlexFor', { title: check.title })}
          className="flex w-11 shrink-0 items-center justify-center border-l border-border text-muted hover:bg-surface-2 hover:text-text"
        >
          <ExternalLink className="size-4" aria-hidden />
        </a>
      )}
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
              className="divide-y divide-border overflow-hidden rounded-card border border-border bg-surface"
            >
              {data.items.map((check) => (
                <CheckRow key={check.id} check={check} />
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
