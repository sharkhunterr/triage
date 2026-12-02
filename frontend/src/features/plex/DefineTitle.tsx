import { useQuery } from '@tanstack/react-query'
import { Search, Wand2 } from 'lucide-react'
import { useState } from 'react'
import { api, type Schemas } from '../../api/client'
import { type CheckDetail, useDefine } from '../../api/plex'
import { Button, cx, Dialog, Input, Spinner, useToast } from '../../design-system'
import { useT } from '../../i18n'
import { MediaSheet, useTitleSheet } from '../media/TitleMedia'
import { managerName } from './Evidence'
import { titled } from './parts'

type Hit = Schemas['TmdbHitOut']

/** "Define" (#46): neither Plex nor Radarr holds the right title. The owner searches TMDB, looks at
 * the title's media sheet next to the file's frames, and confirms: Plex takes it (checked,
 * undoable), Radarr is marked to fix there (Triage never writes to it). */
export function DefineTitle({ check, guess }: { check: CheckDetail; guess: string }) {
  const t = useT()
  const toast = useToast()
  const manager = managerName(check.kind, t)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState(guess)
  const [asked, setAsked] = useState(guess)
  const [picked, setPicked] = useState<Hit | null>(null)
  const define = useDefine()
  const hits = useQuery({
    queryKey: ['title-search', asked],
    queryFn: () => api<Hit[]>(`/titles/search?q=${encodeURIComponent(asked)}`),
    enabled: open && asked.trim().length > 0,
    retry: false,
  })
  const sheet = useTitleSheet(picked?.tmdb_id)
  return (
    <>
      <Button
        size="sm"
        variant="ghost"
        className="self-start border border-border"
        icon={<Wand2 className="size-4" aria-hidden />}
        onClick={() => setOpen(true)}
      >
        {t('plex.define.open')}
      </Button>
      <Dialog
        open={open}
        onOpenChange={setOpen}
        title={t('plex.define.title')}
        description={t('plex.define.hint', { manager })}
        closeLabel={t('common.close')}
        wide
      >
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            setPicked(null)
            setAsked(query)
          }}
        >
          <Input
            aria-label={t('plex.define.search')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="flex-1"
          />
          <Button type="submit" size="sm" icon={<Search className="size-4" aria-hidden />}>
            {t('plex.define.search')}
          </Button>
        </form>
        <div className="mt-3 flex flex-col gap-3">
          {hits.isPending && asked ? (
            <Spinner label={t('common.loading')} />
          ) : hits.isError ? (
            <p className="text-sm text-danger">{hits.error.message}</p>
          ) : hits.data?.length === 0 ? (
            <p className="text-sm text-muted">{t('plex.define.none')}</p>
          ) : (
            <ul className="-mx-1 flex snap-x gap-2 overflow-x-auto px-1 pb-1">
              {(hits.data ?? []).map((hit) => (
                <li key={hit.tmdb_id} className="w-24 shrink-0 snap-start">
                  <button
                    type="button"
                    aria-pressed={picked?.tmdb_id === hit.tmdb_id}
                    onClick={() => setPicked(hit)}
                    className={cx(
                      'flex w-full flex-col gap-1 rounded-lg p-1 text-left',
                      picked?.tmdb_id === hit.tmdb_id
                        ? 'bg-accent/15 ring-2 ring-accent'
                        : 'hover:bg-surface-2',
                    )}
                  >
                    {hit.poster_url ? (
                      <img
                        src={hit.poster_url}
                        alt=""
                        loading="lazy"
                        className="aspect-[2/3] w-full rounded-md object-cover"
                      />
                    ) : (
                      <div className="aspect-[2/3] w-full rounded-md bg-surface-2" />
                    )}
                    <span className="line-clamp-2 text-xs font-medium leading-tight">
                      {titled(hit.title, hit.year)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          {picked && (
            <>
              <MediaSheet
                sheet={sheet.data}
                loading={sheet.isPending}
                fallbackTitle={titled(picked.title, picked.year)}
                framesPath={`/plex/checks/${check.id}/frames`}
              />
              <Button
                icon={<Wand2 className="size-4" aria-hidden />}
                loading={define.isPending}
                onClick={() =>
                  define.mutate(
                    { id: check.id, tmdbId: picked.tmdb_id },
                    {
                      onSuccess: () => {
                        toast(t('plex.define.queued', { manager }), 'success')
                        setOpen(false)
                      },
                      onError: (error) => toast(error.message, 'danger'),
                    },
                  )
                }
              >
                {t('plex.define.confirm', { title: titled(picked.title, picked.year), manager })}
              </Button>
            </>
          )}
        </div>
      </Dialog>
    </>
  )
}
