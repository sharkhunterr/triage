import { Film, Tv } from 'lucide-react'
import type { CheckSummary } from '../../api/plex'
import { Badge, type Tone } from '../../design-system'
import { useT } from '../../i18n'

const TONE: Record<string, Tone> = {
  wrong_match: 'danger',
  unmatched: 'warning',
  merged: 'warning',
  split: 'warning',
  request_mismatch: 'danger',
  folder_not_found: 'warning',
  cannot_verify: 'neutral',
  not_in_plex: 'info',
  waiting: 'info',
  correct: 'success',
}

export const outcomeTone = (outcome: string): Tone => TONE[outcome] ?? 'neutral'

/** What a check found, in a word — the request mismatch shown apart when Plex itself is right. */
export function OutcomeBadge({ check }: { check: Pick<CheckSummary, 'outcome' | 'request_mismatch'> }) {
  const t = useT()
  const key = check.outcome === 'correct' && check.request_mismatch ? 'request_mismatch' : check.outcome
  return <Badge tone={outcomeTone(key)}>{t(`plex.outcome.${key}`)}</Badge>
}

export function KindIcon({ kind, className = 'size-4' }: { kind: string; className?: string }) {
  const t = useT()
  const Icon = kind === 'series' ? Tv : Film
  return (
    <span title={t(`plex.kind.${kind}`)} className="inline-flex text-muted">
      <Icon className={className} aria-hidden />
      <span className="sr-only">{t(`plex.kind.${kind}`)}</span>
    </span>
  )
}

export const titled = (title?: string | null, year?: number | null) =>
  title ? (year ? `${title} (${year})` : title) : '—'

/** A link to Plex only when it is a web address (never a javascript: or file: URL). */
export const webLink = (url?: string | null) => (url && /^https?:\/\//i.test(url) ? url : null)

const CORRECTION_TONE: Record<string, Tone> = {
  applied: 'success',
  failed: 'danger',
  undone: 'neutral',
  undo_failed: 'danger',
}

/** A correction's state in a word: applied, failed, undone, undo failed. */
export function CorrectionState({ state }: { state: string }) {
  const t = useT()
  return <Badge tone={CORRECTION_TONE[state] ?? 'neutral'}>{t(`plex.correction.${state}`)}</Badge>
}
