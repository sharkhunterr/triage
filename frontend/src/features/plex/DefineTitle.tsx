import { useQuery } from '@tanstack/react-query'
import { Search } from 'lucide-react'
import { useState } from 'react'
import { api, type Schemas } from '../../api/client'
import { Button, cx, Dialog, Input, Spinner } from '../../design-system'
import { useT } from '../../i18n'
import { titled } from './parts'

export type Hit = Schemas['TmdbHitOut']

/** "Search…" (#46): a TMDB search to pick the title the file really is. Picking only chooses it:
 * the page's media sheet then shows it next to the file's frames, and the decision line applies it. */
export function SearchTitle({
  guess,
  open,
  onOpenChange,
  onPick,
}: {
  guess: string
  open: boolean
  onOpenChange: (open: boolean) => void
  onPick: (hit: Hit) => void
}) {
  const t = useT()
  const [query, setQuery] = useState(guess)
  const [asked, setAsked] = useState(guess)
  const hits = useQuery({
    queryKey: ['title-search', asked],
    queryFn: () => api<Hit[]>(`/titles/search?q=${encodeURIComponent(asked)}`),
    enabled: open && asked.trim().length > 0,
    retry: false,
  })
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={t('plex.define.title')}
      description={t('plex.define.hint')}
      closeLabel={t('common.close')}
      wide
    >
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault()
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
      <div className="mt-3">
        {hits.isPending && asked ? (
          <Spinner label={t('common.loading')} />
        ) : hits.isError ? (
          <p className="text-sm text-danger">{hits.error.message}</p>
        ) : hits.data?.length === 0 ? (
          <p className="text-sm text-muted">{t('plex.define.none')}</p>
        ) : (
          <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4">
            {(hits.data ?? []).map((hit) => (
              <li key={hit.tmdb_id}>
                <button
                  type="button"
                  onClick={() => {
                    onPick(hit)
                    onOpenChange(false)
                  }}
                  className={cx('flex w-full flex-col gap-1 rounded-lg p-1 text-left hover:bg-surface-2')}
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
                  <span className="line-clamp-2 text-xs leading-tight font-medium">
                    {titled(hit.title, hit.year)}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Dialog>
  )
}
