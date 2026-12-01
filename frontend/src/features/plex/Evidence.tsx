import { CircleCheck, CircleDot, Clapperboard, FileVideo, Film, Scale } from 'lucide-react'
import { useState } from 'react'
import type { CheckDetail, CheckSide, CheckSides, CheckSummary } from '../../api/plex'
import { Badge, Card, type Tone } from '../../design-system'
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
])
const NOT_WEIGHED = new Set(['folder_names_plex', 'folder_names_manager'])

function SidePoster({ url, title }: { url?: string | null; title: string }) {
  const [broken, setBroken] = useState(false)
  return url && !broken ? (
    <img
      src={url}
      alt={title}
      loading="lazy"
      onError={() => setBroken(true)}
      className="aspect-[2/3] w-full max-w-40 rounded-md bg-surface-2 object-cover"
    />
  ) : (
    <div
      className="flex aspect-[2/3] w-full max-w-40 items-center justify-center rounded-md bg-surface-2"
      aria-hidden
    >
      <Film className="size-6 text-muted" />
    </div>
  )
}

/** One side: who says it, the poster, the title, the runtime, the file, the overview. */
function Side({
  label,
  side,
  state,
}: {
  label: string
  side: CheckSide | null | undefined
  state: 'wrong' | 'right' | null
}) {
  const t = useT()
  const title = side?.title ?? '—'
  return (
    <section className="flex min-w-0 flex-col gap-2 rounded-card border border-border p-3" aria-label={label}>
      <div className="flex flex-wrap items-center justify-between gap-1">
        <span className="text-xs font-medium tracking-wide text-muted uppercase">{label}</span>
        {state === 'wrong' && <Badge tone="danger">{t('plex.sideWrong')}</Badge>}
        {state === 'right' && <Badge tone="success">{t('plex.sideRight')}</Badge>}
      </div>
      <SidePoster url={side?.poster_url} title={title} />
      <p className="leading-tight font-semibold">
        {side ? titled(side.title, side.year) : t('plex.noPlexItem')}
      </p>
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
      {side?.overview && <p className="line-clamp-6 text-sm leading-relaxed">{side.overview}</p>}
    </section>
  )
}

/** Both sides side by side, the wrong one and the right one marked. */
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
  const stateOf = (side: 'manager' | 'plex') => {
    if (!verdict) return null
    return side === (verdict === 'manager_wrong' ? 'manager' : 'plex') ? 'wrong' : 'right'
  }
  return (
    <div className="grid grid-cols-2 gap-2 sm:gap-3">
      <Side label={manager} side={managerSide} state={stateOf('manager')} />
      <Side label={t('service.plex')} side={plexSide} state={stateOf('plex')} />
    </div>
  )
}

/** Why the evidence points at one side: each reason in a sentence, and what to do about it. */
export function Why({ check, sides, verdict }: { check: CheckDetail; sides: CheckSides; verdict: Verdict }) {
  const t = useT()
  const manager = managerName(check.kind, t)
  const file = minutes(sides.file_s ? sides.file_s / 60 : null)
  const folder = folderName(sides.folder)
  const ofSide = (reason: string) => (reason.endsWith('_plex') ? sides.plex : sides.manager)
  return (
    <Card className="flex flex-col gap-3">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Scale className="size-5" aria-hidden /> {t('plex.why')}
      </h2>
      {sides.reasons.length > 0 ? (
        <ul className="flex flex-col gap-1.5 text-sm">
          {sides.reasons.map((reason) => {
            const supports =
              !NOT_WEIGHED.has(reason) && AGAINST_MANAGER.has(reason) === (verdict === 'manager_wrong')
            return (
              <li key={reason} className="flex items-start gap-2">
                {supports ? (
                  <CircleCheck className="mt-0.5 size-4 shrink-0 text-success" aria-hidden />
                ) : (
                  <CircleDot className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
                )}
                <span>
                  {t(`plex.reason.${reason}`, {
                    manager,
                    file: file ?? '—',
                    folder,
                    runtime: minutes(ofSide(reason)?.runtime) ?? '—',
                    year: ofSide(reason)?.year ?? '—',
                  })}
                </span>
              </li>
            )
          })}
        </ul>
      ) : (
        <p className="text-sm text-muted">{t('plex.noEvidence')}</p>
      )}
      <p className="text-sm">
        {t(`plex.advice.${verdictKey(check.outcome, verdict)}`, {
          manager,
          plex: titled(sides.plex?.title, sides.plex?.year),
        })}
      </p>
    </Card>
  )
}
