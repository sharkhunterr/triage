import { Lightbulb, Play, Square, Trash2, Wand2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { useRootFolders } from '../../api/categories'
import {
  type MatchScan,
  type NamingTip,
  useMatchScans,
  useNamingTips,
  usePlexSummary,
  useScanAction,
  useSonarrRootFolders,
  useStartMatchScan,
} from '../../api/plex'
import {
  Badge,
  Button,
  Card,
  cx,
  EmptyState,
  ErrorState,
  Field,
  PageHeader,
  Select,
  Spinner,
  useToast,
} from '../../design-system'
import { useT } from '../../i18n'

type Manager = 'radarr' | 'sonarr'
const PROBLEMS_FIRST = [
  'wrong_match',
  'unmatched',
  'merged',
  'split',
  'folder_not_found',
  'cannot_verify',
  'not_in_plex',
]

/** Radarr or Sonarr names its folders without the id Plex matches on: what to add, and where. */
function NamingTips({ tips }: { tips: NamingTip[] }) {
  const t = useT()
  if (tips.length === 0) return null
  return (
    <Card className="flex flex-col gap-2">
      <h2 className="flex items-center gap-2 font-semibold">
        <Lightbulb className="size-4 text-accent" aria-hidden /> {t('naming.title')}
      </h2>
      {tips.map((tip) => (
        <p key={tip.service} className="text-sm">
          {t(`naming.tip.${tip.service}`, { current: tip.detail || '—', hint: tip.hint })}
        </p>
      ))}
      <p className="text-xs text-muted">{t('naming.why')}</p>
    </Card>
  )
}

// problems in colour, the rest in the text colour (the tiles of a finished check)
const TILE_TEXT: Record<string, string> = {
  wrong_match: 'text-danger',
  unmatched: 'text-warning',
  merged: 'text-warning',
  split: 'text-warning',
  request_mismatch: 'text-danger',
}

function StartScan({ hint }: { hint: string }) {
  const t = useT()
  const toast = useToast()
  const [manager, setManager] = useState<Manager>('radarr')
  const radarr = useRootFolders()
  const sonarr = useSonarrRootFolders(manager === 'sonarr')
  const folders = (manager === 'radarr' ? radarr.data : sonarr.data)?.map((f) => f.path) ?? []
  // Triage's intake folder only holds the movies not sorted yet: the libraries come first
  const intake = new Set(
    manager === 'radarr' ? radarr.data?.filter((f) => f.is_intake).map((f) => f.path) : [],
  )
  const [folder, setFolder] = useState('')
  const start = useStartMatchScan()
  useEffect(() => {
    if (!folders.includes(folder)) setFolder(folders.find((f) => !intake.has(f)) ?? folders[0] ?? '')
  }, [folders, folder, intake])
  return (
    <Card className="flex flex-col gap-3">
      <div>
        <h2 className="text-lg font-semibold">{t('matchScan.startTitle')}</h2>
        <p className="text-sm text-muted">{t('matchScan.startHint')}</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-[auto_1fr_auto] sm:items-end">
        <Field label={t('matchScan.manager')}>
          {(id) => (
            <Select id={id} value={manager} onChange={(e) => setManager(e.target.value as Manager)}>
              <option value="radarr">{t('matchScan.movies')}</option>
              <option value="sonarr">{t('matchScan.series')}</option>
            </Select>
          )}
        </Field>
        <Field label={t('matchScan.folder')}>
          {(id) => (
            <Select
              id={id}
              value={folder}
              onChange={(e) => setFolder(e.target.value)}
              disabled={!folders.length}
            >
              {folders.map((path) => (
                <option key={path} value={path}>
                  {path}
                  {intake.has(path) ? ` — ${t('scans.intake')}` : ''}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Button
          variant="primary"
          icon={<Play className="size-4" aria-hidden />}
          disabled={!folder}
          loading={start.isPending}
          onClick={() =>
            start.mutate(
              { manager, root_folder_path: folder },
              {
                onSuccess: () => toast(t('matchScan.started'), 'success'),
                onError: (error) => toast(error.message, 'danger'),
              },
            )
          }
        >
          {t('matchScan.start')}
        </Button>
      </div>
      <p className="text-xs text-muted">{hint}</p>
    </Card>
  )
}

function ScanCard({ scan, canFix }: { scan: MatchScan; canFix: boolean }) {
  const t = useT()
  const toast = useToast()
  const act = useScanAction()
  const [confirming, setConfirming] = useState(false)
  const running = scan.state === 'running'
  const percent = scan.total ? Math.round((scan.done / scan.total) * 100) : 0
  const problems = PROBLEMS_FIRST.filter((o) => scan.counts[o])
  const run = (action: 'cancel' | 'fix-certain' | 'delete', done: string) =>
    act.mutate(
      { id: scan.id, action },
      {
        onSuccess: () => toast(t(done), 'success'),
        onError: (error) => toast(error.message, 'danger'),
      },
    )
  return (
    <li>
      <Card className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <code className="min-w-0 flex-1 truncate text-sm font-medium">{scan.root_folder_path}</code>
          <Badge tone={running ? 'info' : scan.state === 'cancelled' ? 'warning' : 'success'}>
            {t(`matchScan.state.${scan.state}`)}
          </Badge>
        </div>
        <div>
          <div
            className="h-2 overflow-hidden rounded-full bg-surface-2"
            role="progressbar"
            aria-label={t('matchScan.progress', { folder: scan.root_folder_path })}
            aria-valuemin={0}
            aria-valuemax={scan.total || 1}
            aria-valuenow={scan.done}
          >
            <div className="h-full bg-accent transition-all" style={{ width: `${percent}%` }} />
          </div>
          <p className="mt-1 text-xs text-muted">
            {t('matchScan.done', { done: scan.done, total: scan.total })} ·{' '}
            {t('matchScan.correct', { count: scan.counts.correct ?? 0 })}
          </p>
        </div>
        {problems.length > 0 ? (
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3" aria-label={t('matchScan.results')}>
            {problems.map((outcome) => (
              <li key={outcome} className="rounded-lg bg-surface-2 px-3 py-2">
                <span className={cx('block text-lg font-semibold tabular-nums', TILE_TEXT[outcome])}>
                  {scan.counts[outcome]}
                </span>
                <span className="block text-xs text-muted">{t(`plex.outcome.${outcome}`)}</span>
              </li>
            ))}
          </ul>
        ) : (
          !running &&
          (scan.total === 0 && scan.state === 'done' ? (
            <p className="text-sm text-muted">
              {t(scan.manager === 'sonarr' ? 'matchScan.emptyFolderSeries' : 'matchScan.emptyFolderMovies')}
            </p>
          ) : (
            <p className="text-sm text-success">{t('matchScan.noProblem')}</p>
          ))
        )}
        <div className="flex flex-wrap gap-2">
          {problems.length > 0 && (
            <Link
              to={`/plex?scan=${scan.id}`}
              className="inline-flex h-9 items-center rounded-lg bg-accent px-3 text-sm font-medium text-accent-contrast hover:opacity-90"
            >
              {t('matchScan.see')}
            </Link>
          )}
          {canFix && scan.fixable > 0 && (
            <Button
              size="sm"
              icon={<Wand2 className="size-4" aria-hidden />}
              loading={act.isPending}
              onClick={() => run('fix-certain', 'matchScan.fixQueued')}
            >
              {t('matchScan.fixCertain', { count: scan.fixable })}
            </Button>
          )}
          {running ? (
            <Button
              size="sm"
              variant="secondary"
              icon={<Square className="size-4" aria-hidden />}
              onClick={() => run('cancel', 'matchScan.cancelled')}
            >
              {t('matchScan.cancel')}
            </Button>
          ) : confirming ? (
            <Button size="sm" variant="danger" onClick={() => run('delete', 'matchScan.deleted')}>
              {t('matchScan.deleteConfirm')}
            </Button>
          ) : (
            <Button
              size="sm"
              variant="ghost"
              icon={<Trash2 className="size-4" aria-hidden />}
              onClick={() => setConfirming(true)}
            >
              {t('matchScan.delete')}
            </Button>
          )}
        </div>
      </Card>
    </li>
  )
}

/** Matching › Check: the whole library compared with Plex, on demand; nothing changes by itself. */
export function ScansPage() {
  const t = useT()
  const summary = usePlexSummary()
  const scans = useMatchScans()
  const tips = useNamingTips()
  const header = <PageHeader title={t('matchScan.title')} description={t('matchScan.subtitle')} />
  if (summary.data && !summary.data.plex_configured)
    return (
      <>
        {header}
        <EmptyState
          title={t('plex.connectTitle')}
          description={t('plex.connectText')}
          action={
            <Link to="/settings/connections" className="mt-2 text-sm text-accent underline">
              {t('plex.connectAction')}
            </Link>
          }
        />
      </>
    )
  const canFix = (summary.data?.correction_mode ?? 'report') !== 'report'
  return (
    <>
      {header}
      <div className="flex flex-col gap-4">
        <StartScan hint={canFix ? t('matchScan.safe') : t('matchScan.observation')} />
        {scans.isPending ? (
          <Spinner label={t('common.loading')} />
        ) : scans.isError ? (
          <ErrorState
            title={t('common.error')}
            onRetry={() => scans.refetch()}
            retryLabel={t('common.retry')}
          />
        ) : scans.data.length === 0 ? (
          <EmptyState title={t('matchScan.emptyTitle')} description={t('matchScan.emptyText')} />
        ) : (
          <ul className="flex flex-col gap-3" aria-label={t('matchScan.listLabel')}>
            {scans.data.map((scan) => (
              <ScanCard key={scan.id} scan={scan} canFix={canFix} />
            ))}
          </ul>
        )}
        <NamingTips tips={tips.data ?? []} />
      </div>
    </>
  )
}
