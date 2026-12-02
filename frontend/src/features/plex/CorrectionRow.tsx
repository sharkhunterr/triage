import { Undo2 } from 'lucide-react'
import { Link } from 'react-router'
import { type CorrectionRow as Row, useUndoCorrection } from '../../api/plex'
import { Button, useToast } from '../../design-system'
import { useT } from '../../i18n'
import { CorrectionState, KindIcon, titled } from './parts'

/** A Plex correction in the history: the item, Plex before → after, who, when, and its undo. */
export function CorrectionRow({ correction: c }: { correction: Row }) {
  const t = useT()
  const toast = useToast()
  const undo = useUndoCorrection()
  const time = new Date(c.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
  return (
    <div className="flex flex-wrap items-center gap-3 px-3 py-3">
      <KindIcon kind={c.kind} className="size-4 shrink-0" />
      <div className="min-w-0 flex-1">
        <Link
          to={`/plex/checks/${c.check_id}`}
          state={{ from: '/history?type=matching' }}
          className="font-medium hover:underline"
        >
          {titled(c.title, c.year)}
        </Link>
        <p className="text-xs text-muted">
          {c.action === 'split'
            ? t('plex.splitChange', { before: titled(c.previous_title, c.previous_year) })
            : c.action === 'poster'
              ? t('plex.posterChange', { title: titled(c.previous_title, c.previous_year) })
              : t('history.plexChange', {
                  before: titled(c.previous_title, c.previous_year),
                  after: c.new_title ? titled(c.new_title, c.new_year) : '—',
                })}
        </p>
        <p className="text-xs text-muted">
          {t(c.actor === 'triage' ? 'plex.byTriage' : 'plex.byOwner')} · {time}
          {c.error ? ` · ${t(`plex.fixError.${c.error}`)}` : ''}
        </p>
      </div>
      <CorrectionState state={c.state} />
      {c.state === 'applied' && (
        <Button
          size="sm"
          variant="secondary"
          icon={<Undo2 className="size-4" aria-hidden />}
          loading={undo.isPending}
          onClick={() =>
            undo.mutate(c.id, {
              onSuccess: () => toast(t('plex.undoQueued'), 'success'),
              onError: (error) => toast(error.message, 'danger'),
            })
          }
        >
          {t('plex.undo')}
        </Button>
      )}
    </div>
  )
}
