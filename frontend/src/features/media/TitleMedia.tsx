import { useQuery } from '@tanstack/react-query'
import {
  BookOpen,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Film,
  Images,
  UserRound,
  Users,
} from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { api, type Schemas } from '../../api/client'
import { Button, Card, Dialog, Spinner } from '../../design-system'
import { useT } from '../../i18n'

/** What a title looks like, the same on a movie's page and on a Plex problem's page (#44, #45):
 * frames from its file, TMDB stills, the cast with their photos, each a carousel; a tap on an image
 * opens it larger with the previous and the next. */

export type TitleSheet = Schemas['TitleSheet']
export type Frame = Schemas['FrameOut']

const TMDB = 'https://image.tmdb.org/t/p'

/** 1:02:30, or 12:05 under an hour. */
export const clock = (seconds: number) => {
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  const s = seconds % 60
  const two = (n: number) => String(n).padStart(2, '0')
  return h ? `${h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`
}

export const useTitleSheet = (tmdbId: number | null | undefined) =>
  useQuery({
    queryKey: ['title-sheet', tmdbId],
    queryFn: () => api<TitleSheet>(`/titles/movie/${tmdbId}`),
    enabled: Boolean(tmdbId),
    staleTime: 10 * 60_000,
  })

export const useMovieSheet = (radarrId: number) =>
  useQuery({
    queryKey: ['movie-media', radarrId],
    queryFn: () => api<TitleSheet>(`/movies/${radarrId}/media`),
    staleTime: 60_000,
  })

/** Frames are taken on the first visit (a few seconds), then read from Triage's disk. */
export const useFrames = (path: string, enabled = true) =>
  useQuery({
    queryKey: ['frames', path],
    queryFn: () => api<{ frames: Frame[] }>(path).then((r) => r.frames),
    enabled,
    retry: false,
    staleTime: 10 * 60_000,
  })

type Shot = { src: string; large: string; label: string; caption?: string }

/** A row of images that scrolls sideways, each opening larger in a viewer. */
function Carousel({ shots, wide = true }: { shots: Shot[]; wide?: boolean }) {
  const t = useT()
  const [open, setOpen] = useState<number | null>(null)
  const shown = open === null ? undefined : shots[open]
  return (
    <>
      <ul className="-mx-1 flex snap-x gap-2 overflow-x-auto px-1 pb-1">
        {shots.map((shot, i) => (
          <li key={shot.src} className="shrink-0 snap-start">
            <button
              type="button"
              onClick={() => setOpen(i)}
              aria-label={shot.label}
              className="group relative block overflow-hidden rounded-md ring-1 ring-border focus-visible:outline-2"
            >
              <img
                src={shot.src}
                alt=""
                loading="lazy"
                className={
                  wide
                    ? 'aspect-video w-44 bg-surface-2 object-cover sm:w-52'
                    : 'aspect-[2/3] w-24 bg-surface-2 object-cover'
                }
              />
              {shot.caption && (
                <span className="absolute right-1 bottom-1 rounded bg-black/70 px-1.5 py-0.5 text-[11px] text-white tabular-nums">
                  {shot.caption}
                </span>
              )}
            </button>
          </li>
        ))}
      </ul>
      <Dialog
        open={shown !== undefined}
        onOpenChange={(value) => !value && setOpen(null)}
        title={shown?.label ?? ''}
        closeLabel={t('common.close')}
        wide
      >
        {shown && open !== null && (
          <div className="flex flex-col gap-3">
            <img
              src={shown.large}
              alt=""
              className="max-h-[70dvh] w-full rounded-lg bg-surface-2 object-contain"
            />
            <div className="flex justify-between gap-2">
              <Button
                size="sm"
                variant="ghost"
                icon={<ChevronLeft className="size-4" aria-hidden />}
                disabled={open === 0}
                onClick={() => setOpen(open - 1)}
              >
                {t('media.previous')}
              </Button>
              <span className="self-center text-sm text-muted tabular-nums">
                {open + 1} / {shots.length}
              </span>
              <Button
                size="sm"
                variant="ghost"
                icon={<ChevronRight className="size-4" aria-hidden />}
                disabled={open === shots.length - 1}
                onClick={() => setOpen(open + 1)}
              >
                {t('media.next')}
              </Button>
            </div>
          </div>
        )}
      </Dialog>
    </>
  )
}

function Part({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        {icon} {title}
      </h3>
      {children}
    </section>
  )
}

/** Still images of the file: nothing at all when there are none (not downloaded, not in Plex). */
export function FileFrames({ path, enabled = true }: { path: string; enabled?: boolean }) {
  const t = useT()
  const frames = useFrames(path, enabled)
  if (!enabled || (frames.isSuccess && frames.data.length === 0)) return null
  return (
    <Part icon={<Film className="size-4" aria-hidden />} title={t('media.inFile')}>
      {frames.isPending ? (
        <Spinner label={t('media.taking')} />
      ) : frames.isError ? (
        <p className="text-sm text-muted">{t('media.framesFailed', { error: frames.error.message })}</p>
      ) : (
        <Carousel
          shots={frames.data.map((f) => ({
            src: f.url,
            large: f.url,
            label: t('media.frameAt', { time: clock(f.at_s) }),
            caption: clock(f.at_s),
          }))}
        />
      )}
    </Part>
  )
}

export function TmdbStills({ images }: { images: string[] }) {
  const t = useT()
  return (
    <Part icon={<Images className="size-4" aria-hidden />} title={t('media.tmdbStills')}>
      {images.length === 0 ? (
        <p className="text-sm text-muted">{t('media.noStills')}</p>
      ) : (
        <Carousel
          shots={images.map((path, i) => ({
            src: `${TMDB}/w300${path}`,
            large: `${TMDB}/w1280${path}`,
            label: t('media.still', { n: i + 1 }),
          }))}
        />
      )}
    </Part>
  )
}

export function CastStrip({ cast }: { cast: TitleSheet['cast'] }) {
  const t = useT()
  if (!cast?.length) return null
  return (
    <Part icon={<Users className="size-4" aria-hidden />} title={t('media.cast')}>
      <ul className="-mx-1 flex snap-x gap-3 overflow-x-auto px-1 pb-1">
        {cast.map((person) => (
          <li key={`${person.name}-${person.character}`} className="w-20 shrink-0 snap-start text-center">
            {person.photo_url ? (
              <img
                src={person.photo_url}
                alt=""
                loading="lazy"
                className="aspect-[2/3] w-20 rounded-md bg-surface-2 object-cover ring-1 ring-border"
              />
            ) : (
              <div className="grid aspect-[2/3] w-20 place-items-center rounded-md bg-surface-2 ring-1 ring-border">
                <UserRound className="size-6 text-muted" aria-hidden />
              </div>
            )}
            <p className="mt-1 line-clamp-2 text-xs font-medium leading-tight">{person.name}</p>
            {person.character && (
              <p className="line-clamp-2 text-[11px] leading-tight text-muted">{person.character}</p>
            )}
          </li>
        ))}
      </ul>
    </Part>
  )
}

/** What Wikipedia and Wikidata say of the title. */
function WikiPart({ wiki }: { wiki: TitleSheet['wiki'] }) {
  const t = useT()
  if (!wiki) return null
  return (
    <Part icon={<BookOpen className="size-4" aria-hidden />} title={t('media.wiki')}>
      {wiki.extract ? <p className="text-sm leading-relaxed">{wiki.extract}</p> : null}
      {wiki.types && wiki.types.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5">
          {wiki.types.map((type) => (
            <li key={type} className="rounded-full bg-surface-2 px-2.5 py-1 text-xs">
              {type}
            </li>
          ))}
        </ul>
      ) : null}
      {wiki.url ? (
        <a
          href={wiki.url}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
        >
          {t('sheet.wikipedia')} <ExternalLink className="size-3" aria-hidden />
        </a>
      ) : null}
    </Part>
  )
}

/** A title's whole TMDB sheet: poster, title, year, runtime, genres, overview, then ``between``
 * (the file's frames, to compare), the stills and the cast. */
function TitleSheetView({
  sheet,
  fallbackTitle,
  between,
}: {
  sheet: TitleSheet
  fallbackTitle?: string
  between?: ReactNode
}) {
  const t = useT()
  const facts = [
    sheet.year ? String(sheet.year) : null,
    sheet.runtime ? t('media.runtime', { minutes: sheet.runtime }) : null,
    ...(sheet.genres ?? []).slice(0, 3),
  ].filter(Boolean)
  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-3">
        {sheet.poster_url ? (
          <img
            src={sheet.poster_url}
            alt=""
            loading="lazy"
            className="h-32 w-[5.5rem] shrink-0 rounded-lg object-cover shadow-sm ring-1 ring-border"
          />
        ) : null}
        <div className="flex min-w-0 flex-col gap-1">
          <p className="font-semibold">{sheet.title ?? fallbackTitle}</p>
          {facts.length > 0 && <p className="text-xs text-muted">{facts.join(' · ')}</p>}
          {sheet.overview ? (
            <p className="text-sm leading-relaxed">{sheet.overview}</p>
          ) : (
            <p className="text-sm text-muted">{t('sheet.noOverview')}</p>
          )}
          {sheet.tmdb_id ? (
            <a
              href={`https://www.themoviedb.org/movie/${sheet.tmdb_id}`}
              target="_blank"
              rel="noreferrer"
              className="text-xs font-medium text-accent hover:underline"
            >
              TMDB
            </a>
          ) : null}
        </div>
      </div>
      {between}
      <TmdbStills images={sheet.images ?? []} />
      <CastStrip cast={sheet.cast} />
      <WikiPart wiki={sheet.wiki} />
    </div>
  )
}

/** The media sheet, one block for a movie's page and a Plex problem's page (#45): the title's
 * TMDB sheet with, right above its stills, the frames of the file to compare them with. ``above``:
 * what picks the title (the Plex page's two sides). */
export function MediaSheet({
  sheet,
  loading,
  fallbackTitle,
  framesPath,
  above,
  children,
}: {
  sheet?: TitleSheet
  loading?: boolean
  fallbackTitle?: string
  framesPath?: string
  above?: ReactNode
  children?: ReactNode
}) {
  const t = useT()
  const frames = framesPath ? <FileFrames path={framesPath} /> : null
  return (
    <Card className="flex flex-col gap-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold">
        <Film className="size-5" aria-hidden /> {t('media.title')}
      </h2>
      {above}
      {sheet ? (
        <TitleSheetView sheet={sheet} fallbackTitle={fallbackTitle} between={frames} />
      ) : loading ? (
        <Spinner label={t('common.loading')} />
      ) : (
        <>
          <p className="text-sm text-muted">{t('media.noSheet')}</p>
          {frames}
        </>
      )}
      {children}
    </Card>
  )
}
