import { CircleHelp, Clapperboard, FileVideo, Film, ShieldAlert, ShieldCheck } from 'lucide-react'
import { useState } from 'react'
import type { CheckDetail, CheckSide, CheckSides } from '../../api/plex'
import { Badge, cx, Spinner } from '../../design-system'
import { useT } from '../../i18n'
import { titled } from './parts'

type Verdict = 'manager_wrong' | 'plex_wrong' | 'unsure'

/** "1 h 48" or "12 min". */
export const minutes = (value?: number | null) => {
  if (!value) return null
  const hours = Math.floor(value / 60)
  const rest = Math.round(value % 60)
  return hours ? `${hours} h ${String(rest).padStart(2, '0')}` : `${rest} min`
}

const folderName = (folder: string) => folder.replace(/\/+$/, '').split('/').pop() ?? folder

/** A wrong match's verdict in a word, for the list and the sheet. */
export function VerdictBadge({ verdict, manager }: { verdict?: string | null; manager: string }) {
  const t = useT()
  if (verdict !== 'manager_wrong' && verdict !== 'plex_wrong') return null
  return (
    <Badge tone={verdict === 'manager_wrong' ? 'warning' : 'info'}>
      {t(`plex.verdictBadge.${verdict}`, { manager })}
    </Badge>
  )
}

function SidePoster({ url, title }: { url?: string | null; title: string }) {
  const [broken, setBroken] = useState(false)
  return url && !broken ? (
    <img
      src={url}
      alt={title}
      loading="lazy"
      onError={() => setBroken(true)}
      className="mx-auto aspect-[2/3] w-full max-w-44 rounded-lg bg-surface-2 object-cover shadow-sm"
    />
  ) : (
    <div
      className="mx-auto flex aspect-[2/3] w-full max-w-44 items-center justify-center rounded-lg bg-surface-2 text-muted"
      aria-hidden
    >
      <Film className="size-8" />
    </div>
  )
}

/** One side: the poster, the title, the official runtime, the file, the overview. */
function Side({
  label,
  side,
  state,
}: {
  label: string
  side: CheckSide | null | undefined
  state: 'wrong' | 'right' | 'neutral'
}) {
  const t = useT()
  const title = side?.title ?? '—'
  return (
    <section
      className={cx(
        'flex min-w-0 flex-col gap-2 rounded-card border p-3',
        state === 'wrong' && 'border-danger/50 bg-danger/5',
        state === 'right' && 'border-success/50 bg-success/5',
        state === 'neutral' && 'border-border bg-surface',
      )}
      aria-label={label}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold tracking-wide text-muted uppercase">{label}</span>
        {state === 'wrong' && <ShieldAlert className="size-4 text-danger" aria-label={t('plex.sideWrong')} />}
        {state === 'right' && (
          <ShieldCheck className="size-4 text-success" aria-label={t('plex.sideRight')} />
        )}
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

/** Why the evidence points at one side, each reason in a sentence. */
function Reasons({ sides, manager }: { sides: CheckSides; manager: string }) {
  const t = useT()
  const file = minutes(sides.file_s ? sides.file_s / 60 : null)
  const folder = folderName(sides.folder)
  return (
    <ul className="flex list-disc flex-col gap-1 pl-5 text-sm">
      {sides.reasons.map((reason) => (
        <li key={reason}>
          {t(`plex.reason.${reason}`, {
            manager,
            file: file ?? '—',
            folder,
            runtime: minutes(reason.endsWith('_plex') ? sides.plex?.runtime : sides.manager.runtime) ?? '—',
          })}
        </li>
      ))}
    </ul>
  )
}

const VERDICT_STYLE: Record<Verdict, string> = {
  manager_wrong: 'border-warning/50 bg-warning/10',
  plex_wrong: 'border-info/40 bg-info/10',
  unsure: 'border-border bg-surface-2',
}

/** Both sides side by side and, for a wrong match, which one the evidence says is wrong. */
export function Evidence({
  check,
  sides,
  loading,
}: {
  check: CheckDetail
  sides?: CheckSides
  loading: boolean
}) {
  const t = useT()
  const manager = t(check.kind === 'series' ? 'service.sonarr' : 'service.radarr')
  const verdict = (sides?.verdict ?? check.verdict ?? null) as Verdict | null
  const managerSide = sides?.manager ?? {
    title: check.expected.title,
    year: check.expected.year,
    ids: check.expected.ids,
    files: [],
  }
  const plexSide =
    sides?.plex ??
    (check.plex ? { title: check.plex.title, year: check.plex.year, ids: {}, files: [] } : null)
  const wrongMatch = check.outcome === 'wrong_match'
  const stateOf = (side: 'manager' | 'plex') => {
    if (!wrongMatch || !verdict || verdict === 'unsure') return 'neutral'
    const wrong = verdict === 'manager_wrong' ? 'manager' : 'plex'
    return side === wrong ? 'wrong' : 'right'
  }
  const file = minutes(sides?.file_s ? sides.file_s / 60 : null)
  return (
    <div className="flex flex-col gap-3">
      {wrongMatch && verdict && sides && (
        <section
          className={cx('flex flex-col gap-2 rounded-card border p-3', VERDICT_STYLE[verdict])}
          aria-labelledby="verdict"
        >
          <h3 id="verdict" className="flex items-center gap-2 font-semibold">
            {verdict === 'unsure' ? (
              <CircleHelp className="size-4 text-muted" aria-hidden />
            ) : (
              <ShieldAlert
                className={cx('size-4', verdict === 'manager_wrong' ? 'text-warning' : 'text-info')}
                aria-hidden
              />
            )}
            {t(`plex.verdict.${verdict}`, { manager })}
          </h3>
          {sides.reasons.length > 0 && <Reasons sides={sides} manager={manager} />}
          <p className="text-sm text-muted">{t(`plex.advice.${verdict}`, { manager })}</p>
        </section>
      )}
      <div className="grid grid-cols-2 gap-2 sm:gap-3">
        <Side label={manager} side={managerSide} state={stateOf('manager')} />
        <Side label={t('service.plex')} side={plexSide} state={stateOf('plex')} />
      </div>
      {loading && <Spinner label={t('plex.readingSides')} />}
      {file && (
        <p className="flex items-center gap-1.5 text-sm text-muted">
          <FileVideo className="size-4 shrink-0" aria-hidden />
          {t('plex.fileLength', { length: file })}
        </p>
      )}
      {sides && sides.unavailable.length > 0 && (
        <p className="rounded-lg bg-warning/10 p-2 text-sm text-warning">
          {t('plex.sidesUnavailable', { services: sides.unavailable.join(', ') })}
        </p>
      )}
    </div>
  )
}
