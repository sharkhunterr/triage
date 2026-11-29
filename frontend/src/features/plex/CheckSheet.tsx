import { Check, ExternalLink, EyeOff, RefreshCw, Undo2, Wand2, X } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import {
  type CheckDetail,
  useCandidates,
  useFix,
  useIgnore,
  usePlexCheck,
  useRecheck,
  useUndoCorrection,
} from '../../api/plex'
import { Button, cx, Dialog, ErrorState, Spinner, useToast } from '../../design-system'
import { useT } from '../../i18n'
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

/** The two sides: what Radarr/Sonarr hold, and what Plex shows for the same folder. */
function Sides({ check }: { check: CheckDetail }) {
  const t = useT()
  const manager = t(check.kind === 'series' ? 'service.sonarr' : 'service.radarr')
  const ids = (value: { tmdb?: number | null; imdb?: string | null; tvdb?: number | null }) =>
    [
      value.tmdb && `TMDB ${value.tmdb}`,
      value.imdb && `IMDb ${value.imdb}`,
      value.tvdb && `TVDB ${value.tvdb}`,
    ]
      .filter(Boolean)
      .join(' · ') || '—'
  const plex = check.plex_items[0]
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      <section className="rounded-lg border border-border p-3" aria-labelledby="expected">
        <h3 id="expected" className="text-xs font-medium text-muted">
          {t('plex.expected', { manager })}
        </h3>
        <p className="mt-1 font-semibold">{titled(check.expected.title, check.expected.year)}</p>
        <p className="mt-1 text-xs text-muted">{ids(check.expected.ids)}</p>
      </section>
      <section
        className={cx(
          'rounded-lg border p-3',
          check.problem ? 'border-danger/40 bg-danger/5' : 'border-border',
        )}
        aria-labelledby="plex-shows"
      >
        <h3 id="plex-shows" className="text-xs font-medium text-muted">
          {t('plex.plexShows')}
        </h3>
        {plex ? (
          <>
            <p className="mt-1 font-semibold">{titled(plex.title, plex.year)}</p>
            <p className="mt-1 text-xs text-muted">{ids(plex.ids)}</p>
            {check.plex_items.length > 1 && (
              <p className="mt-1 text-xs">{t('plex.moreItems', { count: check.plex_items.length - 1 })}</p>
            )}
          </>
        ) : (
          <p className="mt-1 text-sm text-muted">{t('plex.noPlexItem')}</p>
        )}
      </section>
    </div>
  )
}

function Facts({ check }: { check: CheckDetail }) {
  const t = useT()
  const compared = (check.facts.compared as Compared[] | undefined) ?? []
  const manager = t(check.kind === 'series' ? 'service.sonarr' : 'service.radarr')
  const outage = check.facts.outage as { service: string; message: string } | undefined
  const others = (check.facts.other_folders as string[] | undefined) ?? []
  return (
    <section aria-labelledby="facts" className="flex flex-col gap-2">
      <h3 id="facts" className="font-semibold">
        {t('plex.facts')}
      </h3>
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
    </section>
  )
}

/** "Fix in Plex": the title Plex's Fix Match finds for the expected ids; a choice when several. */
function FixPanel({ check }: { check: CheckDetail }) {
  const t = useT()
  const toast = useToast()
  const found = useCandidates(check.id, true)
  const fix = useFix()
  const [chosen, setChosen] = useState<string | null>(null)
  const list = found.data ?? []
  const apply = (candidate?: string) =>
    fix.mutate(
      { id: check.id, candidate },
      {
        onSuccess: () => toast(t('plex.fixQueued'), 'success'),
        onError: (error) => toast(error.message, 'danger'),
      },
    )
  return (
    <section aria-labelledby="fix" className="flex flex-col gap-2 rounded-lg border border-accent/40 p-3">
      <h3 id="fix" className="font-semibold">
        {t('plex.fixTitle')}
      </h3>
      {found.isPending ? (
        <Spinner label={t('plex.searching')} />
      ) : found.isError ? (
        <p className="text-sm text-danger">{t('plex.searchFailed')}</p>
      ) : list.length === 0 ? (
        <p className="text-sm text-muted">{t('plex.fixError.no_candidate')}</p>
      ) : list.length === 1 && list[0] ? (
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-sm">{t('plex.fixTo', { title: titled(list[0].title, list[0].year) })}</p>
          <Button
            icon={<Wand2 className="size-4" aria-hidden />}
            loading={fix.isPending}
            onClick={() => apply()}
          >
            {t('plex.fix')}
          </Button>
        </div>
      ) : (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm">{t('plex.fixChoose')}</legend>
          {list.map((candidate) => (
            <label key={candidate.guid} className="flex items-center gap-2 text-sm">
              <input
                type="radio"
                name="candidate"
                checked={chosen === candidate.guid}
                onChange={() => setChosen(candidate.guid)}
              />
              {titled(candidate.title, candidate.year)}
            </label>
          ))}
          <div>
            <Button
              icon={<Wand2 className="size-4" aria-hidden />}
              disabled={!chosen}
              loading={fix.isPending}
              onClick={() => chosen && apply(chosen)}
            >
              {t('plex.fix')}
            </Button>
          </div>
        </fieldset>
      )}
      <p className="text-xs text-muted">{t('plex.fixSafe')}</p>
    </section>
  )
}

/** What Triage changed in Plex for this item, with the undo of an applied correction. */
function Corrections({ check }: { check: CheckDetail }) {
  const t = useT()
  const toast = useToast()
  const undo = useUndoCorrection()
  if (check.corrections.length === 0) return null
  return (
    <section aria-labelledby="corrections" className="flex flex-col gap-2">
      <h3 id="corrections" className="font-semibold">
        {t('plex.corrections')}
      </h3>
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
    </section>
  )
}

/** One check, explained: expected against what Plex shows, the facts behind, and what to do. */
export function CheckSheet({ id, onClose }: { id: number | null; onClose: () => void }) {
  const t = useT()
  const toast = useToast()
  const detail = usePlexCheck(id)
  const recheck = useRecheck()
  const ignore = useIgnore()
  const check = detail.data
  const allowed = new Set(check?.actions ?? [])
  const plexLink = webLink(check?.plex_web_url)
  const explain = check
    ? t(`plex.explain.${check.outcome}`, { plex: titled(check.plex?.title, check.plex?.year) })
    : ''
  return (
    <Dialog
      open={id !== null}
      onOpenChange={(open) => (open ? undefined : onClose())}
      title={check ? titled(check.title, check.year) : t('plex.title')}
      closeLabel={t('common.close')}
    >
      {detail.isPending ? (
        <Spinner label={t('common.loading')} />
      ) : detail.isError || !check ? (
        <ErrorState
          title={t('common.error')}
          onRetry={() => detail.refetch()}
          retryLabel={t('common.retry')}
        />
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <KindIcon kind={check.kind} />
            <OutcomeBadge check={check} />
            {check.state !== 'open' && (
              <span className="text-xs text-muted">{t(`plex.state.${check.state}`)}</span>
            )}
          </div>
          <p className="text-sm">{explain}</p>
          {check.request_mismatch && (
            <p className="rounded-lg bg-danger/10 p-2 text-sm text-danger">
              {t('plex.explain.request_mismatch', {
                manager: t(check.kind === 'series' ? 'service.sonarr' : 'service.radarr'),
              })}
            </p>
          )}
          <Sides check={check} />
          {allowed.has('fix') && <FixPanel check={check} />}
          <Corrections check={check} />
          <Facts check={check} />
          <div className="flex flex-wrap gap-2">
            {allowed.has('open_in_plex') && plexLink && (
              <a
                href={plexLink}
                target="_blank"
                rel="noreferrer noopener"
                className="inline-flex h-11 items-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-accent-contrast hover:opacity-90"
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
            {allowed.has('ignore') && (
              <Button
                variant="ghost"
                icon={<EyeOff className="size-4" aria-hidden />}
                loading={ignore.isPending}
                onClick={() =>
                  ignore.mutate(check.id, {
                    onSuccess: () => {
                      toast(t('plex.ignored'), 'success')
                      onClose()
                    },
                    onError: (error) => toast(error.message, 'danger'),
                  })
                }
              >
                {t('plex.ignore')}
              </Button>
            )}
          </div>
        </div>
      )}
    </Dialog>
  )
}
