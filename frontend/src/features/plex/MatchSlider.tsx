import { Bot, Check, ExternalLink, MapPin, TriangleAlert } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import {
  type Candidate,
  type CheckSummary,
  useFix,
  useIgnore,
  useManagerWrong,
  useSplit,
} from '../../api/plex'
import { Button, cx, useToast } from '../../design-system'
import { useT } from '../../i18n'
import { TrackSlider, type TrackStop } from '../review/TrackSlider'
import { managerName, type Verdict } from './Evidence'
import { titled, webLink } from './parts'

const MANAGER_COLOR = 'var(--warning)'
const PLEX_COLOR = 'var(--info)'
const NOTHING_COLOR = 'var(--muted)'

type Side = 'manager' | 'nothing' | 'plex'

/** Whether a check gets the decision line: an open wrong match or unidentified item (the Plex side
 * needs a mode that corrects), or a merged item the evidence weighed. */
export const decidable = (check: CheckSummary, canFix: boolean) =>
  check.state === 'open' &&
  (check.outcome === 'wrong_match' ||
    (check.outcome === 'unmatched' && canFix) ||
    (check.outcome === 'merged' && (Boolean(check.verdict) || check.can_split)))

/** The decision on a Plex problem, like a movie's library line (#43): "Do nothing" in the middle
 * (the pin), "Radarr/Sonarr is wrong" on the left, the titles Plex can take for Radarr's ids on the
 * right. The thumb starts on the side the evidence points to; each side shows how sure Triage is.
 * Without `candidates` (the list), the right side is Radarr's title, Plex's search picks the match. */
export function MatchSlider({
  check,
  verdict,
  confidence,
  canFix,
  candidates,
  aside,
  full = false,
}: {
  check: CheckSummary
  verdict: Verdict | null
  confidence?: number | null
  canFix: boolean
  candidates?: Candidate[]
  aside?: ReactNode
  full?: boolean // the check's page: the advice and the warning under the line
}) {
  const t = useT()
  const toast = useToast()
  const manager = managerName(check.kind, t)
  const fix = useFix()
  const ignore = useIgnore()
  const putOnManager = useManagerWrong()
  const split = useSplit()
  const [picked, setPicked] = useState<number | null>(null)

  const judged = check.outcome === 'wrong_match' || check.outcome === 'merged'
  const plexLink = webLink(check.plex_web_url)
  const managerLink = webLink(check.manager_web_url)
  // 0.5 is no evidence at all (Plex by default): no percentage then
  const sure = confidence != null && confidence > 0.5 ? confidence : null
  const percent = (side: 'manager' | 'plex') => {
    if (sure === null || !verdict) return null
    const value = (verdict === 'manager_wrong') === (side === 'manager') ? sure : 1 - sure
    return `${Math.round(value * 100)} %`
  }
  // the right side: the titles Plex's search found, else Radarr's own title (Plex picks the match)
  const targets: { key: string; name: string; guid?: string }[] =
    check.outcome === 'merged'
      ? check.can_split
        ? [{ key: 'split', name: t('plex.slider.split') }]
        : []
      : candidates
        ? candidates.map((c) => ({ key: c.guid, name: titled(c.title, c.year), guid: c.guid }))
        : [{ key: 'expected', name: titled(check.expected.title, check.expected.year) }]
  const sides: { side: Side; key: string; name: string; guid?: string }[] = [
    ...(judged && check.merge_cause !== 'plex_merged'
      ? [{ side: 'manager' as Side, key: 'manager', name: t('plex.slider.managerWrong', { manager }) }]
      : []),
    { side: 'nothing', key: 'nothing', name: t('plex.slider.nothing') },
    ...targets.map((target) => ({ side: 'plex' as Side, ...target })),
  ]
  const origin = sides.findIndex((s) => s.side === 'nothing')
  const suggested =
    verdict === 'manager_wrong' && judged
      ? 0
      : (verdict === 'plex_wrong' || check.outcome === 'unmatched') && targets.length > 0
        ? origin + 1
        : origin
  const index = Math.min(picked ?? suggested, sides.length - 1)
  const chosen = sides[index] ?? sides[origin]
  if (!chosen) return null

  const stops: TrackStop[] = sides.map((s) => ({
    key: s.key,
    name: s.name,
    color: s.side === 'manager' ? MANAGER_COLOR : s.side === 'plex' ? PLEX_COLOR : NOTHING_COLOR,
    above:
      s.side === 'nothing' ? null : (
        <>
          {check.ai_pick === (s.side === 'manager' ? 'plex' : 'manager') ? (
            <Bot className="size-3" aria-label={t('plex.ai.sidesWith')} />
          ) : null}
          {percent(s.side)}
        </>
      ),
  }))
  const stays = chosen.side === 'nothing'
  const done = (message: string) => ({
    onSuccess: () => toast(message, 'success'),
    onError: (error: Error) => toast(error.message, 'danger'),
  })
  const confirm = () => {
    if (chosen.side === 'nothing') ignore.mutate(check.id, done(t('plex.leftAsIs')))
    else if (chosen.side === 'manager')
      putOnManager.mutate(check.id, done(t('plex.putOnManager', { manager })))
    else if (chosen.key === 'split') split.mutate(check.id, done(t('plex.splitQueued')))
    else if (canFix) fix.mutate({ id: check.id, candidate: chosen.guid }, done(t('plex.fixQueued')))
  }
  const busy = fix.isPending || ignore.isPending || putOnManager.isPending || split.isPending
  const tone =
    chosen.side === 'manager'
      ? 'border-warning/50 bg-warning/15 text-warning hover:bg-warning/25'
      : chosen.side === 'plex'
        ? 'border-info/50 bg-info/15 text-info hover:bg-info/25'
        : 'border-border'
  // the Plex side without a mode that corrects: the owner fixes it in Plex itself
  const openPlexInstead = chosen.side === 'plex' && chosen.key !== 'split' && !canFix

  return (
    <div className="flex w-full flex-col gap-2">
      <TrackSlider
        stops={stops}
        origin={origin}
        index={index}
        onPick={setPicked}
        label={
          full
            ? t('plex.slider.label')
            : t('plex.slider.labelFor', { title: titled(check.title, check.year) })
        }
        valueText={chosen.name}
        badge={
          stays
            ? t('plex.slider.nothingShort')
            : (percent(chosen.side as 'manager' | 'plex') ??
              (chosen.side === 'manager' ? manager : t('service.plex')))
        }
      />
      {full && chosen.side === 'manager' && (
        <p className="text-sm text-muted">{t('plex.slider.managerHow', { manager })}</p>
      )}
      {full && chosen.side === 'plex' && verdict === 'manager_wrong' && (
        <p className="flex items-start gap-2 text-sm text-warning">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t('plex.fixAgainstEvidence', { manager })}
        </p>
      )}
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">{aside}</div>
        <div className="flex shrink-0 flex-wrap justify-end gap-2">
          {chosen.side === 'manager' && managerLink && (
            <a
              href={managerLink}
              target="_blank"
              rel="noreferrer noopener"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-sm font-medium hover:bg-surface-2"
            >
              <ExternalLink className="size-4" aria-hidden /> {t('plex.openIn', { app: manager })}
            </a>
          )}
          {openPlexInstead ? (
            plexLink && (
              <a
                href={plexLink}
                target="_blank"
                rel="noreferrer noopener"
                className={cx(
                  'inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-sm font-medium',
                  tone,
                )}
              >
                <ExternalLink className="size-4" aria-hidden /> {t('plex.openInPlex')}
              </a>
            )
          ) : (
            <Button
              size="sm"
              variant="ghost"
              className={cx('border whitespace-nowrap', tone)}
              icon={
                stays ? <MapPin className="size-4" aria-hidden /> : <Check className="size-4" aria-hidden />
              }
              loading={busy}
              onClick={confirm}
            >
              {chosen.side === 'nothing'
                ? t('plex.slider.leave')
                : chosen.side === 'manager'
                  ? t('plex.slider.toManager', { manager })
                  : chosen.key === 'split'
                    ? t('plex.slider.split')
                    : full
                      ? t('plex.slider.apply', { title: chosen.name })
                      : t('plex.slider.fixPlex')}
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}
