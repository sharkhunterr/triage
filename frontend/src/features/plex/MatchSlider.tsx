import { ArrowLeftRight, Bot, Check, ExternalLink, MapPin, Search } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import {
  type Candidate,
  type CheckSummary,
  useDefine,
  useFix,
  useIgnore,
  useManagerWrong,
  useReplaceInRadarr,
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
const WRONG_COLOR = 'var(--danger)'
const SEARCH_COLOR = 'var(--accent)'

export type Side = 'nothing' | 'origin' | 'manager' | 'plex' | 'search'

/** Whether a check gets the decision line: an open wrong match or unidentified item (the Plex side
 * needs a mode that corrects), or a merged item the evidence weighed. */
export const decidable = (check: CheckSummary, canFix: boolean) =>
  check.state === 'open' &&
  (check.outcome === 'wrong_match' ||
    (check.outcome === 'unmatched' && canFix) ||
    (check.outcome === 'merged' && (Boolean(check.verdict) || check.can_split)))

/** The decision on a Plex problem (#43): in the middle, where the line starts, the side that is
 * wrong (Radarr/Sonarr's title, or Plex's); toward the right, the title it should take, then
 * "Search…" (another title, from TMDB); on the left, "Do nothing". The thumb starts on the right
 * title when the evidence says which; over it, how sure Triage is.
 * Without `candidates` (the list), Plex's right title is Radarr's own, Plex's search picks it.
 * The evidence can be wrong: on a wrong match, the owner swaps which side is wrong. */
export function MatchSlider({
  check,
  verdict,
  confidence,
  canFix,
  candidates,
  aside,
  full = false,
  onChoose,
  onSearch,
  searched,
  plexTmdb,
}: {
  check: CheckSummary
  verdict: Verdict | null
  confidence?: number | null
  canFix: boolean
  candidates?: Candidate[]
  aside?: ReactNode
  full?: boolean // the check's page
  onChoose?: (side: Side, managerWrong: boolean) => void // the page's media sheet follows the line
  onSearch?: () => void // "Search…": the TMDB search (Define, #46)
  searched?: { tmdb_id: number; title: string; year?: number | null } | null // the title it picked
  plexTmdb?: number | null // Plex's title, to tell a searched title apart from the two there
}) {
  const t = useT()
  const toast = useToast()
  const manager = managerName(check.kind, t)
  const fix = useFix()
  const ignore = useIgnore()
  const putOnManager = useManagerWrong()
  const split = useSplit()
  const define = useDefine()
  const replace = useReplaceInRadarr()
  // Radarr can be corrected for real (#49): a movie, in a mode that corrects
  const replaceable = canFix && check.kind === 'movie'
  const [picked, setPicked] = useState<number | null>(null)
  const [flipped, setFlipped] = useState(false)

  const judged = check.outcome === 'wrong_match' || check.outcome === 'merged'
  const judgedManagerWrong = judged && verdict === 'manager_wrong' && check.merge_cause !== 'plex_merged'
  // the evidence can be wrong: on a wrong match, the owner says the other side is the wrong one
  const flippable = check.outcome === 'wrong_match' && Boolean(check.plex)
  const managerWrong = flippable && flipped ? !judgedManagerWrong : judgedManagerWrong
  const plexLink = webLink(check.plex_web_url)
  const plexTitle = titled(check.plex?.title, check.plex?.year)
  // how sure Triage is of its own side: not shown once the owner said the other side
  const percent = confidence != null && verdict && !flipped ? `${Math.round(confidence * 100)} %` : null
  // where the line starts: the side holding the wrong title
  const wrong = managerWrong
    ? `${manager} · ${titled(check.title, check.year)}`
    : check.outcome === 'unmatched'
      ? `${t('service.plex')} · ${t('plex.slider.unidentified')}`
      : `${t('service.plex')} · ${plexTitle}`
  // toward the right: the title the wrong side should take
  const targets: { side: Side; key: string; name: string; guid?: string }[] = managerWrong
    ? [{ side: 'manager', key: 'manager', name: `${t('service.plex')} · ${plexTitle}` }]
    : check.outcome === 'merged'
      ? check.can_split
        ? [{ side: 'plex', key: 'split', name: t('plex.slider.split') }]
        : []
      : candidates
        ? candidates.map((c) => ({
            side: 'plex' as Side,
            key: c.guid,
            name: titled(c.title, c.year),
            guid: c.guid,
          }))
        : [
            {
              side: 'plex',
              key: 'expected',
              name: `${manager} · ${titled(check.expected.title, check.expected.year)}`,
            },
          ]
  const sides: { side: Side; key: string; name: string; guid?: string }[] = [
    { side: 'nothing', key: 'nothing', name: t('plex.slider.nothing') },
    { side: 'origin', key: 'origin', name: wrong },
    ...targets,
    ...(onSearch
      ? [
          {
            side: 'search' as Side,
            key: 'search',
            name: searched ? titled(searched.title, searched.year) : t('plex.slider.search'),
          },
        ]
      : []),
  ]
  const origin = 1
  const suggested =
    targets.length > 0 && (verdict || check.outcome === 'unmatched' || flipped) ? origin + 1 : origin
  const index = Math.min(picked ?? suggested, sides.length - 1)
  const chosen = sides[index] ?? sides[origin]
  // the page's media sheet follows the line, from the first position on
  const chosenSide = chosen?.side
  useEffect(() => {
    if (chosenSide) onChoose?.(chosenSide, managerWrong)
  }, [chosenSide, managerWrong, onChoose])
  if (!chosen) return null
  // the AI sides with this target: it says the file is the title the target gives
  const aiAgrees = (side: Side) =>
    (side === 'manager' && check.ai_pick === 'plex') || (side === 'plex' && check.ai_pick === 'manager')

  const stops: TrackStop[] = sides.map((s) => ({
    key: s.key,
    name: s.name,
    color:
      s.side === 'origin'
        ? WRONG_COLOR
        : s.side === 'manager'
          ? MANAGER_COLOR
          : s.side === 'plex'
            ? PLEX_COLOR
            : s.side === 'search'
              ? SEARCH_COLOR
              : NOTHING_COLOR,
    above:
      s.side === 'origin' ? (
        <span className="text-danger">{t('plex.slider.wrong')}</span>
      ) : s.side === 'manager' || s.side === 'plex' ? (
        <>
          {aiAgrees(s.side) ? <Bot className="size-3" aria-label={t('plex.ai.sidesWith')} /> : null}
          {percent}
        </>
      ) : null,
  }))
  const stays = chosen.side === 'origin'
  const done = (message: string) => ({
    onSuccess: () => toast(message, 'success'),
    onError: (error: Error) => toast(error.message, 'danger'),
  })
  const confirm = () => {
    if (chosen.side === 'search') {
      if (!searched) onSearch?.()
      // one of the two titles already there: Plex takes Radarr's, or Radarr is the one wrong
      else if (searched.tmdb_id === check.expected.ids.tmdb)
        fix.mutate({ id: check.id }, done(t('plex.fixQueued')))
      else if (searched.tmdb_id === plexTmdb)
        replaceable
          ? replace.mutate({ id: check.id }, done(t('plex.replaceQueued')))
          : putOnManager.mutate(check.id, done(t('plex.putOnManager', { manager })))
      else
        define.mutate({ id: check.id, tmdbId: searched.tmdb_id }, done(t('plex.define.queued', { manager })))
    } else if (chosen.side === 'nothing') ignore.mutate(check.id, done(t('plex.leftAsIs')))
    else if (chosen.side === 'manager')
      replaceable
        ? replace.mutate({ id: check.id }, done(t('plex.replaceQueued')))
        : putOnManager.mutate(check.id, done(t('plex.putOnManager', { manager })))
    else if (chosen.key === 'split') split.mutate(check.id, done(t('plex.splitQueued')))
    else if (canFix) fix.mutate({ id: check.id, candidate: chosen.guid }, done(t('plex.fixQueued')))
  }
  const busy =
    fix.isPending ||
    ignore.isPending ||
    putOnManager.isPending ||
    split.isPending ||
    define.isPending ||
    replace.isPending
  const tone =
    chosen.side === 'manager'
      ? 'border-warning/50 bg-warning/15 text-warning hover:bg-warning/25'
      : chosen.side === 'plex'
        ? 'border-info/50 bg-info/15 text-info hover:bg-info/25'
        : chosen.side === 'search'
          ? 'border-accent/50 bg-accent/15 text-accent hover:bg-accent/25'
          : 'border-border'
  // the Plex side without a mode that corrects: the owner fixes it in Plex itself
  const openPlexInstead = chosen.side === 'plex' && chosen.key !== 'split' && !canFix

  return (
    <div className="flex w-full flex-col gap-2">
      <TrackSlider
        stops={stops}
        origin={origin}
        index={index}
        onPick={(i) => {
          setPicked(i)
          const side = sides[i]?.side
          if (side) onChoose?.(side, managerWrong)
        }}
        label={
          full
            ? t('plex.slider.label')
            : t('plex.slider.labelFor', { title: titled(check.title, check.year) })
        }
        valueText={chosen.name}
        badge={
          stays
            ? t('plex.slider.wrong')
            : chosen.side === 'nothing'
              ? t('plex.slider.nothingShort')
              : chosen.side === 'search'
                ? t('plex.slider.searchShort')
                : (percent ?? (chosen.side === 'manager' ? manager : t('service.plex')))
        }
      />
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1 basis-32">{aside}</div>
        <div className="ml-auto flex shrink-0 gap-2">
          {stays && flippable ? (
            <Button
              size="sm"
              variant="ghost"
              className="border border-border whitespace-nowrap"
              icon={<ArrowLeftRight className="size-4" aria-hidden />}
              onClick={() => {
                setFlipped((now) => !now)
                setPicked(null) // the thumb goes to the title the other side should take
              }}
            >
              {t('plex.slider.otherWrong', { name: managerWrong ? t('service.plex') : manager })}
            </Button>
          ) : stays ? (
            <p className="text-sm text-muted">{t('plex.slider.pick')}</p>
          ) : openPlexInstead ? (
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
                <ExternalLink className="size-4" aria-hidden /> {t('plex.slider.fixPlex')}
              </a>
            )
          ) : (
            <Button
              size="sm"
              variant="ghost"
              className={cx('border whitespace-nowrap', tone)}
              icon={
                chosen.side === 'nothing' ? (
                  <MapPin className="size-4" aria-hidden />
                ) : chosen.side === 'search' ? (
                  <Search className="size-4" aria-hidden />
                ) : (
                  <Check className="size-4" aria-hidden />
                )
              }
              loading={busy}
              onClick={confirm}
            >
              {chosen.side === 'nothing'
                ? t('plex.slider.leave')
                : chosen.side === 'search'
                  ? searched
                    ? t('plex.define.confirm', { title: titled(searched.title, searched.year) })
                    : t('plex.slider.search')
                  : chosen.side === 'manager'
                    ? t('plex.slider.toManager', { manager })
                    : chosen.key === 'split'
                      ? t('plex.slider.split')
                      : t('plex.slider.fixPlex')}
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}
