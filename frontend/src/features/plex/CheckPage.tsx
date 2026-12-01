import {
  ArrowLeft,
  Check,
  ChevronRight,
  Columns2,
  ExternalLink,
  EyeOff,
  History,
  MapPin,
  RefreshCw,
  TriangleAlert,
  Undo2,
  Wand2,
  X,
} from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { Link, useLocation, useParams } from 'react-router'
import {
  type CheckDetail,
  type CheckSides,
  useCandidates,
  useCheckSides,
  useFix,
  useIgnore,
  usePlexCheck,
  useRecheck,
  useUndoCorrection,
} from '../../api/plex'
import { Button, Card, ErrorState, Spinner, useToast } from '../../design-system'
import { useT } from '../../i18n'
import { backFrom, Poster } from '../decisions/parts'
import { TrackSlider, type TrackStop } from '../review/TrackSlider'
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

/** "Your decision", like a movie's: a line of the titles Plex can show — the one it shows now (the
 * pin) and those Plex's Fix Match finds for the Radarr/Sonarr ids. The thumb starts where the
 * evidence points; slide or tap, then confirm. Staying on the pin leaves Plex as it is. */
function Decision({ check, verdict }: { check: CheckDetail; verdict: Verdict | null }) {
  const t = useT()
  const toast = useToast()
  const manager = managerName(check.kind, t)
  const found = useCandidates(check.id, true)
  const fix = useFix()
  const ignore = useIgnore()
  const [picked, setPicked] = useState<number | null>(null)
  const candidates = found.data ?? []
  const stops: TrackStop[] = [
    {
      key: 'now',
      name: titled(check.plex?.title, check.plex?.year),
      color: 'var(--muted)',
      above: t('plex.slider.now'),
    },
    ...candidates.map((c) => ({
      key: c.guid,
      name: titled(c.title, c.year),
      color: 'var(--accent)',
      above: t('plex.slider.byIds', { manager }),
    })),
  ]
  const suggested = verdict === 'plex_wrong' && candidates.length > 0 ? 1 : 0
  const index = Math.min(picked ?? suggested, stops.length - 1)
  const stays = index === 0
  const chosen = candidates[index - 1]
  const confirm = () =>
    stays
      ? ignore.mutate(check.id, {
          onSuccess: () => toast(t('plex.leftAsIs'), 'success'),
          onError: (error) => toast(error.message, 'danger'),
        })
      : fix.mutate(
          { id: check.id, candidate: chosen?.guid },
          {
            onSuccess: () => toast(t('plex.fixQueued'), 'success'),
            onError: (error) => toast(error.message, 'danger'),
          },
        )
  return (
    <Card className="flex flex-col gap-3">
      <div>
        <h2 className="font-semibold">{t('plex.decisionTitle')}</h2>
        <p className="text-sm text-muted">{t('plex.decisionHint')}</p>
      </div>
      {found.isPending ? (
        <Spinner label={t('plex.searching')} />
      ) : (
        <>
          {found.isError && <p className="text-sm text-danger">{t('plex.searchFailed')}</p>}
          {!found.isError && candidates.length === 0 && (
            <p className="text-sm text-muted">{t('plex.fixError.no_candidate')}</p>
          )}
          <TrackSlider
            stops={stops}
            origin={0}
            index={index}
            onPick={setPicked}
            label={t('plex.slider.label')}
            valueText={stays ? t('plex.slider.stay') : (stops[index]?.name ?? '')}
            badge={stays ? t('plex.slider.now') : t('plex.slider.byIds', { manager })}
          />
          {!stays && verdict === 'manager_wrong' && (
            <p className="flex items-start gap-2 text-sm text-warning">
              <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
              {t('plex.fixAgainstEvidence', { manager })}
            </p>
          )}
          <div className="flex items-center justify-between gap-2">
            <p className="min-w-0 text-xs text-muted">{t('plex.fixSafe')}</p>
            <Button
              size="sm"
              variant={stays ? 'secondary' : 'primary'}
              className="shrink-0 whitespace-nowrap"
              icon={
                stays ? <MapPin className="size-4" aria-hidden /> : <Check className="size-4" aria-hidden />
              }
              loading={fix.isPending || ignore.isPending}
              disabled={check.state !== 'open' && stays}
              onClick={confirm}
            >
              {stays ? t('plex.slider.leave') : t('plex.slider.apply', { title: stops[index]?.name ?? '' })}
            </Button>
          </div>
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
  if (check.corrections.length === 0) return null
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
              {titled(c.previous_title, c.previous_year)} →{' '}
              {c.new_title ? titled(c.new_title, c.new_year) : '—'}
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
      </ul>
    </Card>
  )
}

/** What Seerr says (#40): who asked for it, and whether its Plex link exists — none when Plex holds
 * no item with the Radarr/Sonarr id. */
function SeerrFact({ check }: { check: CheckDetail }) {
  const t = useT()
  const seerr = check.facts.seerr as { status: string; plex_linked: boolean } | null | undefined
  const by = check.request?.requested_by
  if (!seerr && !check.request) return null
  return (
    <div className="min-w-0">
      <p className="mb-1 text-xs font-medium tracking-wide text-muted uppercase">{t('service.seerr')}</p>
      {by && <p className="truncate text-sm">{t('plex.seerr.requestedBy', { who: by })}</p>}
      {seerr && (
        <p className={seerr.plex_linked ? 'text-sm' : 'text-sm text-warning'}>
          {t(seerr.plex_linked ? 'plex.seerr.linked' : 'plex.seerr.unlinked')}
        </p>
      )}
    </div>
  )
}

/** The header, like a movie's decision: poster, title, badges, and what to do in one line. */
function Header({
  check,
  sides,
  verdict,
}: {
  check: CheckDetail
  sides?: CheckSides
  verdict: Verdict | null
}) {
  const t = useT()
  const manager = managerName(check.kind, t)
  const file = minutes(sides?.file_s ? sides.file_s / 60 : null)
  const titlesAgree = check.outcome === 'cannot_verify' && check.facts.reason === 'titles_agree'
  const explain = t(titlesAgree ? 'plex.explain.cannot_verify_titles' : `plex.explain.${check.outcome}`, {
    plex: titled(check.plex?.title, check.plex?.year),
  })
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
            {check.state !== 'open' && (
              <span className="text-xs text-muted">{t(`plex.state.${check.state}`)}</span>
            )}
          </div>
          <p className="text-sm text-muted">{explain}</p>
          {verdict && (
            <p className={`text-lg font-semibold ${VERDICT_TEXT[verdict]}`}>
              {t(`plex.verdict.${verdictKey(check.outcome, verdict)}`, {
                manager,
                plex: titled(check.plex?.title, check.plex?.year),
              })}
            </p>
          )}
          {check.request_mismatch && (
            <p className="text-sm text-danger">{t('plex.explain.request_mismatch', { manager })}</p>
          )}
        </div>
      </div>
      <div className="grid gap-4 border-t border-border pt-4 sm:grid-cols-3">
        <div>
          <p className="mb-1 text-xs font-medium tracking-wide text-muted uppercase">{t('plex.theFile')}</p>
          <p className="text-sm">{file ? t('plex.fileRuns', { length: file }) : '—'}</p>
        </div>
        <div className="min-w-0">
          <p className="mb-1 text-xs font-medium tracking-wide text-muted uppercase">{t('plex.theFolder')}</p>
          <p className="truncate font-mono text-sm" title={check.manager_folder}>
            {folderName(check.manager_folder) || '—'}
          </p>
        </div>
        <SeerrFact check={check} />
      </div>
    </Card>
  )
}

/** What the owner can do: fix in Plex (when the mode allows), check again, dismiss, open in Plex. */
function Actions({ check }: { check: CheckDetail }) {
  const t = useT()
  const toast = useToast()
  const recheck = useRecheck()
  const ignore = useIgnore()
  const allowed = new Set(check.actions)
  const plexLink = webLink(check.plex_web_url)
  return (
    <Card className="flex flex-col gap-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Wand2 className="size-5" aria-hidden />{' '}
        {t(allowed.has('fix') ? 'plex.moreActions' : 'plex.whatToDo')}
      </h2>
      <div className="flex flex-wrap gap-2">
        {allowed.has('open_in_plex') && plexLink && (
          <a
            href={plexLink}
            target="_blank"
            rel="noreferrer noopener"
            className={
              allowed.has('fix')
                ? 'inline-flex h-11 items-center gap-2 rounded-lg border border-border bg-surface px-4 text-sm font-medium hover:bg-surface-2'
                : 'inline-flex h-11 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-accent-contrast hover:opacity-90'
            }
          >
            <ExternalLink className="size-4" aria-hidden /> {t('plex.openInPlex')}
          </a>
        )}
        {allowed.has('recheck') && (
          <Button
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
        )}
        {allowed.has('ignore') && !allowed.has('fix') && (
          <Button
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
      </div>
    </Card>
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
  return (
    <article className="flex flex-col gap-4">
      <Link
        to={back.to}
        className="inline-flex items-center gap-1 self-start text-sm text-muted hover:text-text"
      >
        <ArrowLeft className="size-4" aria-hidden /> {t(back.label)}
      </Link>
      <Header check={check} sides={sides.data} verdict={verdict} />
      {check.actions.includes('fix') && <Decision check={check} verdict={verdict} />}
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
      <Actions check={check} />
      <Corrections check={check} />
      <Facts check={check} />
    </article>
  )
}
