import {
  ArrowLeft,
  Check,
  ChevronRight,
  Columns2,
  ExternalLink,
  EyeOff,
  FolderOpen,
  History,
  ImageOff,
  Merge,
  RefreshCw,
  Undo2,
  X,
} from 'lucide-react'
import { type ReactNode, useCallback, useState } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router'
import {
  type CheckDetail,
  type CheckSides,
  useCandidates,
  useCheckSides,
  useIgnore,
  usePlexCheck,
  useRecheck,
  useReplaceInRadarr,
  useUndoCorrection,
  useUndoReplacement,
} from '../../api/plex'
import { Badge, Button, Card, cx, ErrorState, Spinner, useToast } from '../../design-system'
import { useT } from '../../i18n'
import { backFrom, ConfidenceMeter, Poster, useFromHere } from '../decisions/parts'
import { MediaSheet, useTitleSheet } from '../media/TitleMedia'
import { type Hit, SearchTitle } from './DefineTitle'
import {
  ActionBadge,
  folderName,
  managerName,
  minutes,
  SideBySide,
  VERDICT_TEXT,
  type Verdict,
  verdictKey,
  verdictOf,
  Why,
} from './Evidence'
import { decidable, MatchSlider, type Side } from './MatchSlider'
import { CorrectionState, KindIcon, OutcomeBadge, titled, webLink } from './parts'

type Compared = { kind: string; manager: string | number; plex: string | number; equal: boolean }

const when = (value: string) => new Date(value).toLocaleString()

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-muted">{label}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </>
  )
}

function Facts({ check }: { check: CheckDetail }) {
  const t = useT()
  const compared = (check.facts.compared as Compared[] | undefined) ?? []
  const manager = t(check.kind === 'series' ? 'service.sonarr' : 'service.radarr')
  const outage = check.facts.outage as { service: string; message: string } | undefined
  const others = (check.facts.other_folders as string[] | undefined) ?? []
  return (
    <details className="group rounded-card border border-border bg-surface">
      <summary className="flex cursor-pointer list-none items-center gap-2 rounded-card px-4 py-3 font-semibold hover:bg-surface-2 [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 text-muted transition-transform group-open:rotate-90" aria-hidden />
        {t('plex.facts')}
      </summary>
      <div className="flex flex-col gap-2 border-t border-border p-4">
        {compared.length > 0 && (
          <table className="w-full text-left text-sm">
            <caption className="sr-only">{t('plex.idsCompared')}</caption>
            <thead className="text-xs text-muted">
              <tr>
                <th scope="col" className="py-1 font-medium">
                  {t('plex.idKind')}
                </th>
                <th scope="col" className="py-1 font-medium">
                  {manager}
                </th>
                <th scope="col" className="py-1 font-medium">
                  {t('service.plex')}
                </th>
                <th scope="col" className="py-1 font-medium">
                  <span className="sr-only">{t('plex.same')}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {compared.map((row) => (
                <tr key={row.kind} className="border-t border-border">
                  <th scope="row" className="py-1 font-medium uppercase">
                    {row.kind}
                  </th>
                  <td className="py-1 break-all">{row.manager}</td>
                  <td className="py-1 break-all">{row.plex}</td>
                  <td className="py-1">
                    {row.equal ? (
                      <Check className="size-4 text-success" aria-label={t('plex.same')} />
                    ) : (
                      <X className="size-4 text-danger" aria-label={t('plex.different')} />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
          <Row label={t('plex.managerFolder', { manager })}>
            <code className="text-xs">{check.manager_folder || '—'}</code>
          </Row>
          <Row label={t('plex.plexFolder')}>
            <code className="text-xs">{check.plex_folder || '—'}</code>
          </Row>
          <Row label={t('plex.mapping')}>
            {check.mapping ? (
              <code className="text-xs">
                {check.mapping.plex_prefix} ↔ {check.mapping.manager_prefix}
              </code>
            ) : (
              t('plex.noMapping')
            )}
          </Row>
          {check.request && (
            <Row label={t('plex.request')}>
              {t('plex.requestBy', {
                title: check.request.title ?? `TMDB ${check.request.tmdb_id}`,
                who: check.request.requested_by ?? '—',
              })}
            </Row>
          )}
          {check.plex_items.length > 1 &&
            check.plex_items.map((item) => (
              <Row key={item.rating_key} label={t('plex.plexItem')}>
                {titled(item.title, item.year)}
              </Row>
            ))}
          {others.length > 0 && (
            <Row label={t('plex.otherFolders')}>
              {others.map((folder) => (
                <code key={folder} className="block text-xs">
                  {folder}
                </code>
              ))}
            </Row>
          )}
          <Row label={t('plex.checkedAt')}>
            {when(check.checked_at)} · {t(`plex.trigger.${check.trigger}`)}
          </Row>
        </dl>
        {outage && (
          <p className="rounded-lg bg-warning/10 p-2 text-sm text-warning">
            {t('plex.outage', { service: outage.service, message: outage.message })}
          </p>
        )}
      </div>
    </details>
  )
}

/** "Your decision" (#43): the line from the wrong side toward the title it should take, Search…
 * (another title from TMDB, #46) and Do nothing. */
function Decision({
  check,
  verdict,
  confidence,
  canFix,
  onChoose,
  plexTmdb,
  searched,
  onSearched,
}: {
  check: CheckDetail
  verdict: Verdict | null
  confidence?: number | null
  canFix: boolean
  onChoose: (side: Side, managerWrong: boolean) => void
  plexTmdb?: number | null
  searched: Hit | null
  onSearched: (hit: Hit) => void
}) {
  const t = useT()
  const [params, setParams] = useSearchParams()
  const [searching, setSearching] = useState(params.get('search') === '1')
  const searchable = canFix && check.outcome !== 'merged'
  const found = useCandidates(check.id, searchable)
  const canSearch = check.actions.includes('define')
  const openSearch = (open: boolean) => {
    setSearching(open)
    if (!open && params.has('search')) setParams({}, { replace: true })
  }
  return (
    <Card className="flex flex-col gap-3">
      <h2 className="font-semibold">{t('plex.decisionTitle')}</h2>
      {searchable && found.isPending ? (
        <Spinner label={t('plex.searching')} />
      ) : (
        <>
          {searchable && found.isError && <p className="text-sm text-danger">{t('plex.searchFailed')}</p>}
          <MatchSlider
            check={check}
            verdict={verdict}
            confidence={confidence}
            canFix={canFix}
            candidates={searchable ? (found.data ?? []) : undefined}
            full
            onChoose={onChoose}
            onSearch={canSearch ? () => openSearch(true) : undefined}
            searched={searched}
            plexTmdb={plexTmdb}
            aside={
              canSearch && searched ? (
                <button
                  type="button"
                  className="text-sm text-accent hover:underline"
                  onClick={() => openSearch(true)}
                >
                  {t('plex.define.again')}
                </button>
              ) : undefined
            }
          />
          {canSearch && (
            <SearchTitle guess={check.title} open={searching} onOpenChange={openSearch} onPick={onSearched} />
          )}
        </>
      )}
    </Card>
  )
}

/** What Triage changed in Plex for this item, with the undo of an applied correction. */
function Corrections({ check }: { check: CheckDetail }) {
  const t = useT()
  const toast = useToast()
  const undo = useUndoCorrection()
  const unreplace = useUndoReplacement()
  const replacements = check.replacements ?? []
  if (check.corrections.length === 0 && replacements.length === 0) return null
  return (
    <Card className="flex flex-col gap-3">
      <h2 id="corrections" className="flex items-center gap-2 text-lg font-semibold">
        <History className="size-5" aria-hidden /> {t('plex.corrections')}
      </h2>
      <ul className="flex flex-col gap-2">
        {check.corrections.map((c) => (
          <li
            key={c.id}
            className="flex flex-wrap items-center gap-2 rounded-lg border border-border p-2 text-sm"
          >
            <CorrectionState state={c.state} />
            <span className="min-w-0 flex-1">
              {c.action === 'split' ? (
                t('plex.splitChange', { before: titled(c.previous_title, c.previous_year) })
              ) : c.action === 'poster' ? (
                t('plex.posterChange', { title: titled(c.previous_title, c.previous_year) })
              ) : (
                <>
                  {titled(c.previous_title, c.previous_year)} →{' '}
                  {c.new_title ? titled(c.new_title, c.new_year) : '—'}
                </>
              )}
              <span className="block text-xs text-muted">
                {t(c.actor === 'triage' ? 'plex.byTriage' : 'plex.byOwner')} · {when(c.created_at)}
                {c.error ? ` · ${t(`plex.fixError.${c.error}`)}` : ''}
              </span>
            </span>
            {c.state === 'applied' && (
              <Button
                size="sm"
                variant="secondary"
                icon={<Undo2 className="size-4" aria-hidden />}
                loading={undo.isPending}
                onClick={() =>
                  undo.mutate(c.id, {
                    onSuccess: () => toast(t('plex.undoQueued'), 'success'),
                    onError: (error) => toast(error.message, 'danger'),
                  })
                }
              >
                {t('plex.undo')}
              </Button>
            )}
          </li>
        ))}
        {replacements.map((r) => (
          <li
            key={`radarr-${r.id}`}
            className="flex flex-wrap items-center gap-2 rounded-lg border border-border p-2 text-sm"
          >
            <CorrectionState state={r.state} />
            <span className="min-w-0 flex-1">
              {t('plex.replaceChange', {
                before: titled(r.old_title, r.old_year),
                after: r.new_title ? titled(r.new_title, r.new_year) : '—',
              })}
              <span className="block text-xs text-muted">
                {t('plex.byOwner')} · {when(r.created_at)}
                {r.error ? ` · ${t(`plex.replaceError.${r.error}`)}` : ''}
              </span>
            </span>
            {r.state === 'applied' && (
              <Button
                size="sm"
                variant="secondary"
                icon={<Undo2 className="size-4" aria-hidden />}
                loading={unreplace.isPending}
                onClick={() =>
                  unreplace.mutate(r.id, {
                    onSuccess: () => toast(t('plex.undoQueued'), 'success'),
                    onError: (error) => toast(error.message, 'danger'),
                  })
                }
              >
                {t('plex.undo')}
              </Button>
            )}
          </li>
        ))}
      </ul>
    </Card>
  )
}

/** Radarr's mistake, put aside: replaced in Radarr by Plex's title (#49). */
function ReplaceButton({ check }: { check: CheckDetail }) {
  const t = useT()
  const toast = useToast()
  const replace = useReplaceInRadarr()
  return (
    <Button
      size="sm"
      variant="ghost"
      className="border border-warning/50 bg-warning/15 text-warning hover:bg-warning/25"
      loading={replace.isPending}
      onClick={() =>
        replace.mutate(
          { id: check.id },
          {
            onSuccess: () => toast(t('plex.replaceQueued'), 'success'),
            onError: (error) => toast(error.message, 'danger'),
          },
        )
      }
    >
      {t('plex.slider.toManager', { manager: managerName(check.kind, t) })}
    </Button>
  )
}

/** The header, like a movie's sheet: poster, title, badges, the verdict in one coloured line, then
 * how sure Triage is, the file, and what Seerr says. */
function Header({
  check,
  sides,
  verdict,
  confidence,
}: {
  check: CheckDetail
  sides?: CheckSides
  verdict: Verdict | null
  confidence?: number | null
}) {
  const t = useT()
  const manager = managerName(check.kind, t)
  const file = minutes(sides?.file_s ? sides.file_s / 60 : null)
  const titlesAgree = check.outcome === 'cannot_verify' && check.facts.reason === 'titles_agree'
  const plex = titled(check.plex?.title, check.plex?.year)
  const seerr = check.facts.seerr as { status: string; plex_linked: boolean } | null | undefined
  const by = check.request?.requested_by
  return (
    <Card className="flex flex-col gap-4">
      <div className="flex gap-4">
        <Poster url={sides?.manager.poster_url ?? check.poster_url} title={check.title} size="lg" />
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <h1 className="text-xl leading-tight font-semibold sm:text-2xl">
            {check.title}
            {check.year ? <span className="font-normal text-muted"> ({check.year})</span> : null}
          </h1>
          <div className="flex flex-wrap items-center gap-1.5">
            <KindIcon kind={check.kind} />
            {verdict ? (
              <ActionBadge verdict={verdict} manager={manager} outcome={check.outcome} />
            ) : (
              <OutcomeBadge check={check} />
            )}
            {check.state !== 'open' && <Badge>{t(`plex.state.${check.state}`)}</Badge>}
          </div>
          {verdict ? (
            <p className={`text-lg leading-snug font-semibold ${VERDICT_TEXT[verdict]}`}>
              {t(`plex.verdict.${verdictKey(check.outcome, verdict)}`, { manager, plex })}
            </p>
          ) : (
            <p className="text-sm text-muted">
              {t(titlesAgree ? 'plex.explain.cannot_verify_titles' : `plex.explain.${check.outcome}`, {
                plex,
              })}
            </p>
          )}
          {check.request_mismatch && (
            <p className="text-sm text-danger">{t('plex.explain.request_mismatch', { manager })}</p>
          )}
          {check.owner_verdict === 'manager_wrong' && (
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-sm text-warning">{t('plex.ownerSaidManager', { manager })}</p>
              {check.actions.includes('replace') && <ReplaceButton check={check} />}
            </div>
          )}
          {(check.facts.artwork as { shows?: string } | undefined)?.shows === 'manager' && (
            <p className="flex items-start gap-1.5 text-sm text-warning">
              <ImageOff className="mt-0.5 size-4 shrink-0" aria-hidden />
              {(check.facts.artwork as { fixed?: boolean }).fixed
                ? t('plex.poster.fixed')
                : t('plex.poster.other', { title: titled(check.title, check.year), manager })}
            </p>
          )}
        </div>
      </div>
      <div className="grid gap-4 border-t border-border pt-4 sm:grid-cols-3">
        {verdict && confidence != null && (
          <div>
            <p className="mb-1 text-xs font-medium tracking-wide text-muted uppercase">
              {t('decision.confidence')}
            </p>
            <ConfidenceMeter value={confidence} wide />
          </div>
        )}
        <div className="min-w-0">
          <p className="mb-1 text-xs font-medium tracking-wide text-muted uppercase">{t('plex.theFile')}</p>
          <p className="text-sm">{file ? t('plex.fileRuns', { length: file }) : '—'}</p>
          <p className="truncate font-mono text-xs text-muted" title={check.manager_folder}>
            {folderName(check.manager_folder) || '—'}
          </p>
        </div>
        {(seerr || by) && (
          <div className="min-w-0">
            <p className="mb-1 text-xs font-medium tracking-wide text-muted uppercase">
              {t('service.seerr')}
            </p>
            {by && <p className="truncate text-sm">{t('plex.seerr.requestedBy', { who: by })}</p>}
            {seerr && (
              <p className={seerr.plex_linked ? 'text-xs text-muted' : 'text-xs text-warning'}>
                {t(seerr.plex_linked ? 'plex.seerr.linked' : 'plex.seerr.unlinked')}
              </p>
            )}
          </div>
        )}
      </div>
    </Card>
  )
}

/** A merged item (#43): what else Plex put in it, whose it is, and what settles it — a leftover copy
 * to delete, the file of another title to fix in Radarr/Sonarr, two titles to split in Plex, or the
 * other folder's own check. */
function MergeAdvice({ check }: { check: CheckDetail }) {
  const t = useT()
  const here = useFromHere()
  const manager = managerName(check.kind, t)
  const cause = check.merge_cause
  if (check.outcome !== 'merged' || !cause) return null
  const first = check.merged_with[0]
  const other = first?.title ? titled(first.title, first.year) : folderName(first?.folder ?? '')
  return (
    <Card className="flex flex-col gap-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Merge className="size-5" aria-hidden /> {t('plex.merge.title')}
      </h2>
      <p className="text-sm">
        {t(`plex.merge.${cause}`, {
          manager,
          other,
          folder: folderName(first?.folder ?? ''),
          plex: titled(check.plex?.title, check.plex?.year),
        })}
      </p>
      <ul className="flex flex-col gap-1.5 text-sm">
        {check.merged_with.map((m) => (
          <li key={m.folder} className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <FolderOpen className="size-4 shrink-0 text-muted" aria-hidden />
            <code className="min-w-0 break-all text-xs">{folderName(m.folder)}</code>
            <span className="text-xs text-muted">
              {m.title ? `${manager} · ${titled(m.title, m.year)}` : t('plex.merge.noOwner', { manager })}
            </span>
            {m.check_id != null && (
              <Link
                to={`/plex/checks/${m.check_id}`}
                state={here}
                className="text-xs font-medium text-accent hover:underline"
              >
                {t('plex.merge.open', { title: titled(m.title, m.year) })}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </Card>
  )
}

/** The page's tools, by the back link like a movie's "Analyze": check again, open in Plex or in
 * Radarr/Sonarr, and dismiss what the decision line does not cover. */
function Tools({ check, decides }: { check: CheckDetail; decides: boolean }) {
  const t = useT()
  const toast = useToast()
  const recheck = useRecheck()
  const ignore = useIgnore()
  const allowed = new Set(check.actions)
  const plexLink = webLink(check.plex_web_url)
  const managerLink = webLink(check.manager_web_url)
  const link =
    'inline-flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-sm font-medium hover:bg-surface-2'
  return (
    <div className="flex flex-wrap justify-end gap-2">
      {plexLink && (
        <a href={plexLink} target="_blank" rel="noreferrer noopener" className={link}>
          <ExternalLink className="size-4" aria-hidden /> {t('service.plex')}
        </a>
      )}
      {managerLink && (
        <a href={managerLink} target="_blank" rel="noreferrer noopener" className={link}>
          <ExternalLink className="size-4" aria-hidden /> {managerName(check.kind, t)}
        </a>
      )}
      {allowed.has('ignore') && !decides && (
        <Button
          size="sm"
          variant="ghost"
          icon={<EyeOff className="size-4" aria-hidden />}
          loading={ignore.isPending}
          onClick={() =>
            ignore.mutate(check.id, {
              onSuccess: () => toast(t('plex.ignored'), 'success'),
              onError: (error) => toast(error.message, 'danger'),
            })
          }
        >
          {t('plex.ignore')}
        </Button>
      )}
      <Button
        size="sm"
        icon={<RefreshCw className="size-4" aria-hidden />}
        loading={recheck.isPending}
        onClick={() =>
          recheck.mutate(check.id, {
            onSuccess: () => toast(t('plex.recheckQueued'), 'success'),
            onError: (error) => toast(error.message, 'danger'),
          })
        }
      >
        {t('plex.recheck')}
      </Button>
    </div>
  )
}

/** One check, explained on its own page: the header, both sides, why, what to do, the facts. */
export function PlexCheckPage() {
  const t = useT()
  const id = Number(useParams().id)
  const location = useLocation()
  const detail = usePlexCheck(id)
  const sides = useCheckSides(id)
  const back = backFrom(location.state ?? { from: '/plex' })
  if (detail.isPending) return <Spinner label={t('common.loading')} />
  if (detail.isError || !detail.data)
    return (
      <ErrorState
        title={t('plex.notFound')}
        onRetry={() => detail.refetch()}
        retryLabel={t('common.retry')}
      />
    )
  const check = detail.data
  const verdict = verdictOf(check, sides.data)
  const confidence = sides.data?.confidence ?? check.confidence
  const canFix = check.actions.includes('fix')
  const decides = decidable(check, canFix)
  return (
    <CheckView
      check={check}
      sides={sides}
      verdict={verdict}
      confidence={confidence}
      canFix={canFix}
      decides={decides}
      back={back}
    />
  )
}

function CheckView({
  check,
  sides,
  verdict,
  confidence,
  canFix,
  decides,
  back,
}: {
  check: CheckDetail
  sides: ReturnType<typeof useCheckSides>
  verdict: Verdict | null
  confidence?: number | null
  canFix: boolean
  decides: boolean
  back: ReturnType<typeof backFrom>
}) {
  const t = useT()
  // the media sheet shows the title the line points at: the wrong side's own on the middle, the
  // title it would take on the right, the searched one on Search…
  const judged = check.outcome === 'wrong_match' || check.outcome === 'merged'
  const managerWrong = judged && verdict === 'manager_wrong' && check.merge_cause !== 'plex_merged'
  const [view, setView] = useState<View>(managerWrong ? 'plex' : 'manager')
  const [searched, setSearched] = useState<Hit | null>(null)
  const choose = useCallback(
    (side: Side, wrongIsManager: boolean) => {
      if (side === 'origin') setView(wrongIsManager ? 'manager' : 'plex')
      else if (side === 'manager') setView('plex')
      else if (side === 'plex') setView('manager')
      else if (side === 'search') setView((now) => (searched ? 'searched' : now))
    },
    [searched],
  )
  const pickSearched = (hit: Hit) => {
    setSearched(hit)
    setView('searched')
  }
  const plexTmdb =
    (check.plex_items[0] as { ids?: { tmdb?: number | null } } | undefined)?.ids?.tmdb ??
    sides.data?.plex?.ids.tmdb ??
    null
  return (
    <article className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link to={back.to} className="inline-flex items-center gap-1 text-sm text-muted hover:text-text">
          <ArrowLeft className="size-4" aria-hidden /> {t(back.label)}
        </Link>
        <Tools check={check} decides={decides} />
      </div>
      <Header check={check} sides={sides.data} verdict={verdict} confidence={confidence} />
      <MergeAdvice check={check} />
      {decides && (
        <Decision
          check={check}
          verdict={verdict}
          confidence={confidence}
          canFix={canFix}
          onChoose={choose}
          plexTmdb={plexTmdb}
          searched={searched}
          onSearched={pickSearched}
        />
      )}
      <CheckMedia
        check={check}
        sides={sides.data}
        view={view}
        onPick={setView}
        plexTmdb={plexTmdb}
        searched={searched}
      />
      {verdict && sides.data && <Why check={check} sides={sides.data} verdict={verdict} />}
      <Card className="flex flex-col gap-3">
        <h2 className="flex items-center gap-2 text-lg font-semibold">
          <Columns2 className="size-5" aria-hidden /> {t('plex.sideBySide')}
        </h2>
        <SideBySide check={check} sides={sides.data} verdict={verdict} />
        {sides.isPending && <Spinner label={t('plex.readingSides')} />}
        {sides.data && sides.data.unavailable.length > 0 && (
          <p className="text-sm text-warning">
            {t('plex.sidesUnavailable', { services: sides.data.unavailable.join(', ') })}
          </p>
        )}
      </Card>
      <Corrections check={check} />
      <Facts check={check} />
    </article>
  )
}

type View = 'manager' | 'plex' | 'searched'

/** The media sheet (#45), the same block as a movie's: the TMDB sheet of the title the line points
 * at (or the one picked here), with the frames of the file right above its stills. */
function CheckMedia({
  check,
  sides,
  view,
  onPick,
  plexTmdb,
  searched,
}: {
  check: CheckDetail
  sides?: CheckSides
  view: View
  onPick: (view: View) => void
  plexTmdb: number | null
  searched: Hit | null
}) {
  const t = useT()
  const movie = check.kind === 'movie'
  const ids: Record<View, number | null> = {
    manager: check.expected.ids.tmdb ?? null,
    plex: plexTmdb,
    searched: searched?.tmdb_id ?? null,
  }
  const titles: Record<View, string> = {
    manager: titled(check.expected.title, check.expected.year),
    plex: titled(check.plex?.title ?? sides?.plex?.title, check.plex?.year ?? sides?.plex?.year),
    searched: searched ? titled(searched.title, searched.year) : '',
  }
  const app: Record<View, string> = {
    manager: managerName(check.kind, t),
    plex: t('service.plex'),
    searched: t('plex.define.found'),
  }
  const views = (['manager', 'plex', 'searched'] as const).filter(
    (v) =>
      ids[v] &&
      (v !== 'plex' || ids.plex !== ids.manager) &&
      (v !== 'searched' || ![ids.manager, ids.plex].includes(ids.searched)),
  )
  const pick: View = ids[view] ? view : (views[0] ?? 'manager')
  const sheet = useTitleSheet(movie ? ids[pick] : null)
  const framed = check.plex_items.length === 1
  const tone: Record<View, string> = {
    manager: 'border-info/50 bg-info/15 font-medium text-info',
    plex: 'border-warning/50 bg-warning/15 font-medium text-warning',
    searched: 'border-accent/50 bg-accent/15 font-medium text-accent',
  }
  return (
    <MediaSheet
      sheet={sheet.data}
      loading={movie && Boolean(ids[pick]) && sheet.isPending}
      fallbackTitle={titles[pick]}
      framesPath={framed ? `/plex/checks/${check.id}/frames` : undefined}
      above={
        movie && views.length > 1 ? (
          <fieldset className="flex flex-wrap gap-2">
            <legend className="sr-only">{t('media.whichTitle')}</legend>
            {views.map((side) => (
              <button
                key={side}
                type="button"
                aria-pressed={pick === side}
                onClick={() => onPick(side)}
                className={cx(
                  'min-w-0 rounded-full border px-3 py-1 text-sm',
                  pick === side ? tone[side] : 'border-border text-muted hover:bg-surface-2',
                )}
              >
                <span className="font-medium">{app[side]}</span> ·{' '}
                <span className="truncate">{titles[side]}</span>
              </button>
            ))}
          </fieldset>
        ) : null
      }
    />
  )
}
