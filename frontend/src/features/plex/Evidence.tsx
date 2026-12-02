import { Bot, CircleCheck, CircleDot, Clapperboard, FileVideo, Film, Inbox, Scale } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import type { CheckDetail, CheckRequestSide, CheckSide, CheckSides, CheckSummary } from '../../api/plex'
import { Badge, Card, cx, type Tone } from '../../design-system'
import { useT } from '../../i18n'
import { titled } from './parts'

export type Verdict = 'manager_wrong' | 'plex_wrong'

/** "1 h 48" or "12 min". */
export const minutes = (value?: number | null) => {
  if (!value) return null
  const hours = Math.floor(value / 60)
  const rest = Math.round(value % 60)
  return hours ? `${hours} h ${String(rest).padStart(2, '0')}` : `${rest} min`
}

export const folderName = (folder: string) => folder.replace(/\/+$/, '').split('/').pop() ?? folder

export const managerName = (kind: string, t: (key: string) => string) =>
  t(kind === 'series' ? 'service.sonarr' : 'service.radarr')

/** Which side is wrong: for a wrong match, Plex unless the evidence says Radarr/Sonarr; for two
 * titles merged into one Plex item, when the evidence was weighed (the ids differ). */
export const verdictOf = (
  check: Pick<CheckSummary, 'outcome' | 'verdict'>,
  sides?: CheckSides,
): Verdict | null => {
  const said = sides?.verdict ?? check.verdict
  if (check.outcome === 'wrong_match') return said === 'manager_wrong' ? 'manager_wrong' : 'plex_wrong'
  if (check.outcome === 'merged' && (said === 'manager_wrong' || said === 'plex_wrong')) return said
  return null
}

/** The texts of a verdict: a merged item's say what to do with the file, or with Plex's item. */
export const verdictKey = (outcome: string, verdict: Verdict) =>
  outcome === 'merged' ? `merged_${verdict}` : verdict

const ACTION_TONE: Record<Verdict, Tone> = { plex_wrong: 'info', manager_wrong: 'warning' }

/** What to do, in a word: fix it in Plex, or in Radarr/Sonarr. */
export function ActionBadge({
  verdict,
  manager,
  outcome,
}: {
  verdict: Verdict
  manager: string
  outcome: string
}) {
  const t = useT()
  return (
    <Badge tone={ACTION_TONE[verdict]}>{t(`plex.action.${verdictKey(outcome, verdict)}`, { manager })}</Badge>
  )
}

/** The verdict line of the header, coloured like the category line of a movie's decision. */
export const VERDICT_TEXT: Record<Verdict, string> = {
  plex_wrong: 'text-info',
  manager_wrong: 'text-warning',
}

// the reasons that count against Radarr/Sonarr; the folder's name is shown but does not weigh
// (Radarr/Sonarr name folders after their own title); every other one counts against Plex
const AGAINST_MANAGER = new Set([
  'runtime_far_manager',
  'runtime_fits_plex',
  'runtime_closer_plex',
  'file_year_plex',
  'file_names_plex',
  'tmdb_gone_manager',
  'ai_names_plex',
])
const NOT_WEIGHED = new Set(['folder_names_plex', 'folder_names_manager'])

function SidePoster({ url, title, className }: { url?: string | null; title: string; className?: string }) {
  const [broken, setBroken] = useState(false)
  const size = cx('aspect-[2/3] w-full max-w-40 rounded-md bg-surface-2', className)
  return url && !broken ? (
    <img
      src={url}
      alt={title}
      loading="lazy"
      onError={() => setBroken(true)}
      className={cx(size, 'object-cover')}
    />
  ) : (
    <div className={cx(size, 'flex items-center justify-center')} aria-hidden>
      <Film className="size-6 text-muted" />
    </div>
  )
}

/** One link of the chain: who says it, the poster, the title, the runtime, the file, the overview.
 * The request is laid out in a row on a phone (over the two others), in a column beside them. */
function Side({
  label,
  side,
  state,
  wide = false,
  badge,
  children,
}: {
  label: string
  side: CheckSide | null | undefined
  state?: 'wrong' | 'right' | null
  wide?: boolean
  badge?: ReactNode
  children?: ReactNode
}) {
  const t = useT()
  const title = side?.title ?? '—'
  return (
    <section
      className={cx(
        'flex min-w-0 flex-col gap-2 rounded-card border border-border p-3',
        wide && 'col-span-2 sm:col-span-1',
      )}
      aria-label={label}
    >
      <div className="flex flex-wrap items-center justify-between gap-1">
        <span className="text-xs font-medium tracking-wide text-muted uppercase">{label}</span>
        {state === 'wrong' && <Badge tone="danger">{t('plex.sideWrong')}</Badge>}
        {state === 'right' && <Badge tone="success">{t('plex.sideRight')}</Badge>}
        {badge}
      </div>
      <div
        className={cx(
          'flex min-w-0 flex-col gap-2',
          wide && 'max-sm:flex-row max-sm:items-start max-sm:gap-3',
        )}
      >
        <SidePoster
          url={side?.poster_url}
          title={title}
          className={wide ? 'max-sm:w-20 max-sm:shrink-0' : undefined}
        />
        <div className="flex min-w-0 flex-col gap-2">
          <p className="leading-tight font-semibold">
            {side ? titled(side.title, side.year) : t('plex.noPlexItem')}
          </p>
          {children}
          {side?.runtime ? (
            <p className="flex items-center gap-1.5 text-xs text-muted">
              <Clapperboard className="size-3.5 shrink-0" aria-hidden />
              {t('plex.officialRuntime', { runtime: minutes(side.runtime) })}
            </p>
          ) : null}
          {side?.files?.map((file) => (
            <p key={file} className="flex min-w-0 items-start gap-1.5 text-xs text-muted">
              <FileVideo className="mt-0.5 size-3.5 shrink-0" aria-hidden />
              <span className="break-all">{file}</span>
            </p>
          ))}
          {side?.overview && (
            <p
              className={cx(
                'text-sm leading-relaxed',
                wide ? 'line-clamp-3 sm:line-clamp-6' : 'line-clamp-6',
              )}
            >
              {side.overview}
            </p>
          )}
        </div>
      </div>
    </section>
  )
}

/** The first link: what was asked for in the request portal, who asked and when, and whether
 * Radarr holds that very title. Series requests are not read. */
function RequestSide({
  check,
  request,
  manager,
  managerTmdb,
}: {
  check: CheckDetail
  request: CheckRequestSide | null
  manager: string
  managerTmdb?: number | null
}) {
  const t = useT()
  const label = t('plex.requestSide')
  if (!request)
    return (
      <section
        className="col-span-2 flex min-w-0 flex-col gap-2 rounded-card border border-dashed border-border p-3 sm:col-span-1"
        aria-label={label}
      >
        <span className="text-xs font-medium tracking-wide text-muted uppercase">{label}</span>
        <p className="flex items-start gap-2 text-sm text-muted">
          <Inbox className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t(check.kind === 'series' ? 'plex.noRequestSeries' : 'plex.noRequest')}
        </p>
      </section>
    )
  const same = !managerTmdb || request.ids.tmdb === managerTmdb
  const at = request.requested_at ? new Date(request.requested_at).toLocaleDateString() : null
  return (
    <Side
      label={label}
      side={request}
      wide
      badge={
        <Badge tone={same ? 'success' : 'danger'}>
          {t(same ? 'plex.requestSame' : 'plex.requestDiffers', { manager })}
        </Badge>
      }
    >
      {(request.requested_by || at) && (
        <p className="text-xs text-muted">
          {request.requested_by && at
            ? t('plex.requestedByOn', { who: request.requested_by, date: at })
            : request.requested_by
              ? t('plex.seerr.requestedBy', { who: request.requested_by })
              : t('plex.requestedOn', { date: at })}
        </p>
      )}
    </Side>
  )
}

/** The whole chain side by side: the request, Radarr/Sonarr's title, Plex's; the wrong side and the
 * right one marked. */
export function SideBySide({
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
  const managerSide = sides?.manager ?? {
    title: check.expected.title,
    year: check.expected.year,
    poster_url: check.poster_url,
    ids: check.expected.ids,
    files: [],
  }
  const plexSide =
    sides?.plex ??
    (check.plex ? { title: check.plex.title, year: check.plex.year, ids: {}, files: [] } : null)
  const requestSide: CheckRequestSide | null = sides
    ? (sides.request ?? null)
    : check.request
      ? {
          title: check.request.title ?? `TMDB ${check.request.tmdb_id}`,
          ids: { tmdb: check.request.tmdb_id },
          files: [],
          requested_by: check.request.requested_by,
          requested_at: check.request.requested_at,
        }
      : null
  const stateOf = (side: 'manager' | 'plex') => {
    if (!verdict) return null
    return side === (verdict === 'manager_wrong' ? 'manager' : 'plex') ? 'wrong' : 'right'
  }
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 sm:gap-3">
      <RequestSide check={check} request={requestSide} manager={manager} managerTmdb={managerSide.ids.tmdb} />
      <Side label={manager} side={managerSide} state={stateOf('manager')} />
      <Side label={t('service.plex')} side={plexSide} state={stateOf('plex')} />
    </div>
  )
}

// how much each piece of evidence weighs (the backend's match_judge.WEIGHTS): the rest weigh 1
const WEIGHT: Record<string, number> = {
  tmdb_gone_manager: 3,
  tmdb_gone_plex: 3,
  runtime_far_manager: 2,
  runtime_far_plex: 2,
  file_year_plex: 2,
  file_year_manager: 2,
  file_names_plex: 2,
  file_names_manager: 2,
}

/** Why the evidence points at one side, like a movie's scores (#43): one bar per side, as long as
 * the weight of what speaks against it, each piece of evidence a chip (its sentence in its tooltip);
 * the folder's name apart, shown but not weighed. */
export function Why({ check, sides, verdict }: { check: CheckDetail; sides: CheckSides; verdict: Verdict }) {
  const t = useT()
  const manager = managerName(check.kind, t)
  const file = minutes(sides.file_s ? sides.file_s / 60 : null)
  const folder = folderName(sides.folder)
  const ofSide = (reason: string) => (reason.endsWith('_plex') ? sides.plex : sides.manager)
  const values = (reason: string) => ({
    manager,
    file: file ?? '—',
    folder,
    runtime: minutes(ofSide(reason)?.runtime) ?? '—',
    year: ofSide(reason)?.year ?? '—',
  })
  const weighed = sides.reasons.filter((r) => !NOT_WEIGHED.has(r))
  const rows = (['manager_wrong', 'plex_wrong'] as Verdict[]).map((side) => {
    const own = weighed.filter((r) => AGAINST_MANAGER.has(r) === (side === 'manager_wrong'))
    return { side, own, points: own.reduce((sum, r) => sum + (WEIGHT[r] ?? 1), 0) }
  })
  const max = Math.max(1, ...rows.map((r) => r.points))
  const folders = sides.reasons.filter((r) => NOT_WEIGHED.has(r))
  return (
    <Card className="flex flex-col gap-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Scale className="size-5" aria-hidden /> {t('plex.why')}
      </h2>
      <ul className="flex flex-col gap-3">
        {rows.map(({ side, own, points }) => (
          <li key={side}>
            <div className="flex items-baseline justify-between gap-2 text-sm">
              <span
                className={cx('flex items-center gap-2 font-medium', side === verdict && VERDICT_TEXT[side])}
              >
                {side === verdict ? (
                  <CircleCheck className="size-4" aria-hidden />
                ) : (
                  <CircleDot className="size-4 text-muted" aria-hidden />
                )}
                {t(`plex.wrongSide.${side}`, { manager })}
              </span>
              <span className="text-muted tabular-nums">{t('why.points', { count: points })}</span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-surface-2">
              <div
                className="h-full rounded-full"
                style={{
                  width: `${(points / max) * 100}%`,
                  background: side === 'manager_wrong' ? 'var(--warning)' : 'var(--info)',
                }}
              />
            </div>
            {own.length > 0 && (
              <ul className="mt-2 flex flex-wrap gap-1.5">
                {own.map((reason) => (
                  <li key={reason}>
                    <span
                      title={t(`plex.reason.${reason}`, values(reason))}
                      className={cx(
                        'inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs',
                        side === 'manager_wrong'
                          ? 'border-warning/40 bg-warning/10 text-warning'
                          : 'border-info/40 bg-info/10 text-info',
                      )}
                    >
                      +{WEIGHT[reason] ?? 1} · {t(`plex.chip.${reason}`, values(reason))}
                      <span className="sr-only">{t(`plex.reason.${reason}`, values(reason))}</span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {weighed.length === 0 && <p className="text-sm text-muted">{t('plex.noEvidence')}</p>}
      <AiOpinion check={check} manager={manager} />
      {folders.length > 0 && (
        <p className="text-xs text-muted">
          {folders.map((r) => t(`plex.reason.${r}`, values(r))).join(' ')} {t('plex.folderNotWeighed')}
        </p>
      )}
    </Card>
  )
}

type AiFact = {
  pick?: 'manager' | 'plex' | 'unsure'
  confidence?: number
  reasoning?: string
  model?: string
  error?: string
}

/** What the AI said of the file (#43), like a movie's AI opinion: which title it thinks the file is,
 * how sure, and why. One piece of evidence among the others. */
function AiOpinion({ check, manager }: { check: CheckDetail; manager: string }) {
  const t = useT()
  const ai = check.facts.ai as AiFact | undefined
  const title =
    ai?.pick === 'plex'
      ? titled(check.plex?.title, check.plex?.year)
      : titled(check.expected.title, check.expected.year)
  return (
    <section
      className={cx('rounded-lg border p-3', ai && !ai.error ? 'border-info/40 bg-info/5' : 'border-border')}
    >
      <h3 className="mb-1 flex items-center gap-2 font-semibold">
        <Bot className="size-4" aria-hidden /> {t('decision.ai')}
      </h3>
      {!ai ? (
        <p className="text-sm text-muted">{t('plex.ai.notAsked')}</p>
      ) : ai.error ? (
        <p className="text-sm text-warning">{t('decision.aiError', { error: ai.error })}</p>
      ) : (
        <>
          <p className="text-sm">
            {ai.pick === 'unsure'
              ? t('plex.ai.unsure')
              : t(ai.pick === 'plex' ? 'plex.ai.saysPlex' : 'plex.ai.saysManager', {
                  manager,
                  title,
                  confidence: `${Math.round((ai.confidence ?? 0) * 100)} %`,
                })}
          </p>
          {ai.reasoning ? (
            <blockquote className="mt-2 border-l-2 border-info pl-3 text-sm italic">
              {ai.reasoning}
            </blockquote>
          ) : null}
          <p className="mt-1 text-xs text-muted">
            {t('plex.ai.hint')} {ai.model ? `· ${ai.model}` : ''}
          </p>
        </>
      )}
    </section>
  )
}
