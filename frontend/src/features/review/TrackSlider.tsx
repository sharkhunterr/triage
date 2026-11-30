import { ChevronLeft, ChevronRight, MapPin } from 'lucide-react'
import { type KeyboardEvent, type PointerEvent, type ReactNode, useRef } from 'react'
import { cx } from '../../design-system'

/** One stop of the line: its name under it, its colour, a short text over it (a confidence…). */
export type TrackStop = { key: string; name: string; color: string; above?: ReactNode; dim?: boolean }

/** Triage's choice line: the stop where things are now (a pin), the one chosen (the thumb, with a
 * badge over it), the way between them in their colours. Slide, tap a stop or its name, or use the
 * arrow keys. Shared by the sorting (libraries) and the matching (titles Plex can show). */
export function TrackSlider({
  stops,
  origin,
  index,
  onPick,
  label,
  valueText,
  badge,
}: {
  stops: TrackStop[]
  origin: number
  index: number
  onPick: (index: number) => void
  label: string
  valueText: string
  badge: ReactNode // what the chosen stop's badge says
}) {
  const track = useRef<HTMLDivElement>(null)
  const last = Math.max(1, stops.length - 1)
  const at = (i: number) => (stops.length === 1 ? 50 : (i / last) * 100)
  const stays = index === origin
  const from = stops[origin]?.color
  const to = stops[index]?.color

  const nearest = (clientX: number) => {
    const box = track.current?.getBoundingClientRect()
    if (!box || box.width === 0) return index
    const ratio = Math.min(1, Math.max(0, (clientX - box.left) / box.width))
    return Math.round(ratio * last)
  }
  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId)
    onPick(nearest(event.clientX))
  }
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (event.currentTarget.hasPointerCapture(event.pointerId)) onPick(nearest(event.clientX))
  }
  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const moves: Record<string, number> = {
      ArrowRight: index + 1,
      ArrowUp: index + 1,
      ArrowLeft: index - 1,
      ArrowDown: index - 1,
      Home: 0,
      End: stops.length - 1,
    }
    if (!(event.key in moves)) return
    event.preventDefault()
    onPick(Math.min(stops.length - 1, Math.max(0, moves[event.key] ?? index)))
  }

  const left = Math.min(at(origin), at(index))
  const width = Math.abs(at(index) - at(origin))
  const forward = index >= origin
  // a text over or under a stop, centred on it; at the ends, kept inside the row's padding
  const anchor = (i: number) => ({
    left: `${at(i)}%`,
    transform:
      stops.length > 1 && i === 0
        ? 'translateX(max(-50%, -1.75rem))'
        : stops.length > 1 && i === last
          ? 'translateX(min(-50%, calc(1.75rem - 100%)))'
          : 'translateX(-50%)',
  })

  return (
    <div className="px-7">
      {/* over each stop its short text; the chosen one in a badge */}
      <div className="relative mb-1 h-5" aria-hidden>
        {stops.map((stop, i) =>
          i === index ? (
            <span
              key={stop.key}
              className="absolute top-0 inline-flex h-5 items-center gap-1 rounded-full px-2 text-[11px] font-semibold whitespace-nowrap text-surface tabular-nums shadow-sm transition-[left] duration-200"
              style={{ ...anchor(i), background: to }}
            >
              {stays ? <MapPin className="size-3" /> : null}
              {badge}
            </span>
          ) : stop.above ? (
            <span
              key={stop.key}
              className="absolute top-0 inline-flex h-5 items-center gap-0.5 text-[11px] font-medium whitespace-nowrap tabular-nums"
              style={{ ...anchor(i), color: stop.dim ? undefined : stop.color }}
            >
              {stop.above}
            </span>
          ) : null,
        )}
      </div>
      <div
        ref={track}
        role="slider"
        tabIndex={0}
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={stops.length - 1}
        aria-valuenow={index}
        aria-valuetext={valueText}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onKeyDown={onKeyDown}
        className="relative h-6 cursor-pointer touch-none rounded-full outline-offset-8 select-none focus-visible:outline-2"
      >
        <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-surface-2" />
        {/* the way from where it is to where it goes, a light running along it toward the thumb */}
        <div
          className="absolute top-1/2 h-1.5 -translate-y-1/2 overflow-hidden rounded-full transition-all duration-200"
          style={{
            left: `${left}%`,
            width: `${width}%`,
            background: `linear-gradient(to ${forward ? 'right' : 'left'}, ${from}, ${to})`,
          }}
        >
          {stays ? null : (
            <span
              className={cx(
                'absolute inset-y-0 left-0 w-2/5 motion-reduce:hidden',
                forward ? 'flow-forward' : 'flow-backward',
              )}
              style={{
                background:
                  'linear-gradient(90deg, transparent, color-mix(in srgb, var(--surface) 75%, transparent), transparent)',
              }}
            />
          )}
        </div>
        {stops.map((stop, i) => (
          <span
            key={stop.key}
            aria-hidden
            className={cx(
              'absolute top-1/2 -translate-x-1/2 -translate-y-1/2 rounded-full',
              i === origin ? 'grid size-5 place-items-center border-2 bg-surface' : 'size-2.5',
              stop.dim && 'opacity-40',
            )}
            style={
              i === origin
                ? { left: `${at(i)}%`, borderColor: stop.color }
                : { left: `${at(i)}%`, background: stop.color }
            }
          >
            {i === origin ? <MapPin className="size-3" style={{ color: stop.color }} /> : null}
          </span>
        ))}
        {/* the thumb, pointing the way (a pin when it stays) */}
        <span
          aria-hidden
          className="absolute top-1/2 grid size-7 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full border-[3px] border-surface text-surface shadow-md ring-1 ring-border transition-[left] duration-200"
          style={{ left: `${at(index)}%`, background: to }}
        >
          {stays ? (
            <MapPin className="size-3.5" strokeWidth={2.5} />
          ) : forward ? (
            <ChevronRight className="size-4" strokeWidth={3} />
          ) : (
            <ChevronLeft className="size-4" strokeWidth={3} />
          )}
        </span>
      </div>
      {/* the names, under their stops: each in a column as wide as the gap between two stops (the
          ends reach into the row's padding), on two lines when long — never on its neighbour */}
      <div
        className="mt-1.5 grid gap-x-1"
        style={{
          gridTemplateColumns:
            stops.length > 2
              ? `0.5fr repeat(${stops.length - 2}, 1fr) 0.5fr`
              : stops.length === 2
                ? '1fr 1fr'
                : '1fr',
        }}
        aria-hidden
      >
        {stops.map((stop, i) => (
          <button
            key={stop.key}
            type="button"
            tabIndex={-1}
            onClick={() => onPick(i)}
            className={cx(
              'line-clamp-2 min-w-0 self-start text-[11px] leading-4 break-words hyphens-auto',
              stops.length > 1 && i === 0
                ? '-ml-7 text-left'
                : stops.length > 1 && i === last
                  ? '-mr-7 text-right'
                  : 'text-center',
              i === index ? 'font-semibold' : 'text-muted',
            )}
            style={{ color: i === index ? to : undefined }}
          >
            {stop.name}
          </button>
        ))}
      </div>
    </div>
  )
}
