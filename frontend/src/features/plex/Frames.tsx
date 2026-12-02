import { ChevronLeft, ChevronRight, Film } from 'lucide-react'
import { useState } from 'react'
import { type CheckDetail, useFrames } from '../../api/plex'
import { Button, Card, Dialog, Spinner } from '../../design-system'
import { useT } from '../../i18n'

const PROBLEMS = ['wrong_match', 'unmatched', 'merged', 'split']

/** 1:02:30, or 12:05 under an hour. */
export const clock = (seconds: number) => {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = seconds % 60
  const two = (n: number) => String(n).padStart(2, '0')
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`
}

/** What the file really shows (#44): still images spread over it, taken from Plex on the first
 * visit. One tap opens a frame larger, with the previous and the next. */
export function Frames({ check }: { check: CheckDetail }) {
  const t = useT()
  const wanted = PROBLEMS.includes(check.outcome) && check.plex_items.length === 1
  const frames = useFrames(check.id, wanted)
  const [open, setOpen] = useState<number | null>(null)
  if (!wanted || (frames.isSuccess && frames.data.length === 0)) return null
  const list = frames.data ?? []
  const shown = open === null ? undefined : list[open]
  return (
    <Card className="flex flex-col gap-3">
      <h2 className="flex items-center gap-2 font-semibold">
        <Film className="size-4" aria-hidden /> {t('plex.frames.title')}
      </h2>
      {frames.isPending ? (
        <Spinner label={t('plex.frames.taking')} />
      ) : frames.isError ? (
        <p className="text-sm text-muted">{t('plex.frames.failed', { error: frames.error.message })}</p>
      ) : (
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
          {list.map((frame, i) => (
            <li key={frame.url}>
              <button
                type="button"
                onClick={() => setOpen(i)}
                className="group relative block w-full overflow-hidden rounded-lg ring-1 ring-border focus-visible:outline-2"
                aria-label={t('plex.frames.at', { time: clock(frame.at_s) })}
              >
                <img
                  src={frame.url}
                  alt=""
                  loading="lazy"
                  className="aspect-video w-full bg-surface-2 object-cover transition-transform group-hover:scale-105"
                />
                <span className="absolute right-1 bottom-1 rounded bg-black/70 px-1.5 py-0.5 text-[11px] text-white tabular-nums">
                  {clock(frame.at_s)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <Dialog
        open={shown !== undefined}
        onOpenChange={(value) => !value && setOpen(null)}
        title={shown ? t('plex.frames.at', { time: clock(shown.at_s) }) : ''}
        closeLabel={t('common.close')}
        wide
      >
        {shown && open !== null && (
          <div className="flex flex-col gap-3">
            <img src={shown.url} alt="" className="w-full rounded-lg bg-surface-2" />
            <div className="flex justify-between gap-2">
              <Button
                size="sm"
                variant="ghost"
                icon={<ChevronLeft className="size-4" aria-hidden />}
                disabled={open === 0}
                onClick={() => setOpen(open - 1)}
              >
                {t('plex.frames.previous')}
              </Button>
              <span className="self-center text-sm text-muted tabular-nums">
                {open + 1} / {list.length}
              </span>
              <Button
                size="sm"
                variant="ghost"
                icon={<ChevronRight className="size-4" aria-hidden />}
                disabled={open === list.length - 1}
                onClick={() => setOpen(open + 1)}
              >
                {t('plex.frames.next')}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </Card>
  )
}
