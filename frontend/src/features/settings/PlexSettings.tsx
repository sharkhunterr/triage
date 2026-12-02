import { ArrowLeftRight, CheckCircle2, Copy, KeyRound, Plus, Trash2, XCircle } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import {
  type PlexLibrary,
  usePathPreview,
  usePlexLibraries,
  useRegenerateMatchWebhookSecret,
} from '../../api/plex'
import type {
  Check,
  CorrectionMode,
  PathMapping,
  PlexLibraryCheck,
  SettingsPatch,
  SettingsView,
} from '../../api/settings'
import { Badge, Button, Field, Input, Select, Spinner, Switch } from '../../design-system'
import { useT } from '../../i18n'
import { SecretInput, Section, useSection } from './parts'

type Props = { view: SettingsView; saving: boolean; persist: (patch: SettingsPatch) => void }

/** An address the browser can copy: a relative one gets this page's origin. */
const absolute = (url: string) => (url.startsWith('/') ? `${window.location.origin}${url}` : url)

function CopyButton({ value }: { value: string }) {
  const t = useT()
  return (
    <Button
      size="sm"
      variant="ghost"
      aria-label={t('settings.copy')}
      onClick={() => navigator.clipboard?.writeText(value)}
    >
      <Copy className="size-4" aria-hidden />
    </Button>
  )
}

/** Plex: the address, the token, and the libraries the match check reads. */
export function PlexSection({ view, saving, persist }: Props) {
  const t = useT()
  const plex = useSection(view, 'plex', ['url', 'token'])
  const saved = Boolean(view.plex.url && view.plex.token.set)
  const listed = usePlexLibraries(saved)
  const [tested, setTested] = useState<PlexLibraryCheck[] | null>(null)
  const [chosen, setChosen] = useState<string[]>(view.plex.libraries)
  useEffect(() => setChosen(view.plex.libraries), [view.plex.libraries])
  const libraries: (PlexLibraryCheck | PlexLibrary)[] = tested ?? listed.data ?? []
  const toggle = (id: string) =>
    setChosen((now) => (now.includes(id) ? now.filter((x) => x !== id) : [...now, id]))
  const onTested = (check: Check) => setTested(check.ok ? (check.libraries ?? []) : null)
  const patch = () => {
    const body = plex.patch(['token'])
    ;(body.plex as Record<string, unknown>).libraries = chosen.filter((id) =>
      libraries.some((lib) => lib.id === id),
    )
    return body
  }
  return (
    <Section
      title={t('settings.plex')}
      description={t('settings.plexHint')}
      service="plex"
      saving={saving}
      testPatch={() => plex.patch(['token'])}
      onTested={onTested}
      onSave={() => persist(libraries.length ? patch() : plex.patch(['token']))}
    >
      <Field label={t('settings.url')}>
        {(id) => (
          <Input
            id={id}
            type="url"
            placeholder="http://plex:32400"
            value={String(plex.values.url ?? '')}
            onChange={(e) => plex.set('url', e.target.value)}
          />
        )}
      </Field>
      <Field label={t('settings.plexToken')} hint={t('settings.plexTokenHint')}>
        {(id, desc) => (
          <SecretInput
            id={id}
            describedBy={desc}
            set={view.plex.token.set}
            value={String(plex.values.token ?? '')}
            onChange={(v) => plex.set('token', v)}
          />
        )}
      </Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t('settings.plexLibraries')}</legend>
        <p className="text-xs text-muted">{t('settings.plexLibrariesHint')}</p>
        {libraries.length === 0 ? (
          <p className="text-sm text-muted">{t('settings.plexLibrariesTestFirst')}</p>
        ) : (
          libraries.map((lib) => (
            <label key={lib.id} className="flex flex-wrap items-center gap-2 text-sm">
              <input type="checkbox" checked={chosen.includes(lib.id)} onChange={() => toggle(lib.id)} />
              <span className="font-medium">{lib.title}</span>
              <Badge tone={lib.type === 'show' ? 'info' : 'accent'}>
                {t(`settings.plexLibraryType.${lib.type === 'show' ? 'show' : 'movie'}`)}
              </Badge>
              <code className="text-xs text-muted">{lib.agent}</code>
            </label>
          ))
        )}
      </fieldset>
    </Section>
  )
}

/** Sonarr: the series manager, read-only. */
export function SonarrSection({ view, saving, persist }: Props) {
  const t = useT()
  const sonarr = useSection(view, 'sonarr', ['url', 'api_key'])
  const [folders, setFolders] = useState<string[] | null>(null)
  return (
    <Section
      title={t('settings.sonarr')}
      description={t('settings.sonarrHint')}
      service="sonarr"
      saving={saving}
      testPatch={() => sonarr.patch(['api_key'])}
      onTested={(check) => setFolders(check.ok ? (check.root_folders ?? []) : null)}
      onSave={() => persist(sonarr.patch(['api_key']))}
    >
      <Field label={t('settings.url')}>
        {(id) => (
          <Input
            id={id}
            type="url"
            placeholder="http://sonarr:8989"
            value={String(sonarr.values.url ?? '')}
            onChange={(e) => sonarr.set('url', e.target.value)}
          />
        )}
      </Field>
      <Field label={t('settings.apiKey')} hint={t('settings.sonarrKeyHint')}>
        {(id, desc) => (
          <SecretInput
            id={id}
            describedBy={desc}
            set={view.sonarr.api_key.set}
            value={String(sonarr.values.api_key ?? '')}
            onChange={(v) => sonarr.set('api_key', v)}
          />
        )}
      </Field>
      {folders && (
        <div className="text-sm">
          <p className="font-medium">{t('settings.sonarrRootFolders')}</p>
          <ul className="mt-1 flex flex-wrap gap-2">
            {folders.map((path) => (
              <li key={path}>
                <code className="rounded bg-surface-2 px-1.5 py-0.5 text-xs">{path}</code>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Section>
  )
}

/** Waits until the owner stops typing before asking for a preview. */
export function useSettled<T>(value: T, ms = 500): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(timer)
  }, [value, ms])
  return settled
}

export function PathPreview({
  manager,
  mappings,
  ready,
}: {
  manager: 'radarr' | 'sonarr'
  mappings: PathMapping[]
  ready: boolean
}) {
  const t = useT()
  const preview = usePathPreview(manager, mappings, ready)
  const label = t(manager === 'radarr' ? 'settings.pathPreviewRadarr' : 'settings.pathPreviewSonarr')
  if (!ready) return null
  if (preview.isPending) return <Spinner label={t('common.loading')} />
  if (preview.isError)
    return (
      <p className="text-sm text-muted">
        {label} — {t('settings.pathPreviewUnavailable')}
      </p>
    )
  const data = preview.data
  if (!data.path)
    return (
      <p className="text-sm text-muted">
        {label} — {t('settings.pathPreviewNone')}
      </p>
    )
  return (
    <div className="rounded-lg border border-border p-3 text-sm">
      <p className="font-medium">{label}</p>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
        <dt className="text-muted">{t(manager === 'radarr' ? 'service.radarr' : 'service.sonarr')}</dt>
        <dd className="break-all">
          <code>{data.path}</code>
        </dd>
        <dt className="text-muted">{t('service.plex')}</dt>
        <dd className="break-all">
          <code>{data.plex_path}</code>
        </dd>
        <dt className="text-muted">{t('settings.pathPreviewBack')}</dt>
        <dd className="break-all">
          <code>{data.manager_path}</code>
        </dd>
      </dl>
      <p className="mt-2 text-xs text-muted">
        {data.mapping
          ? t('settings.pathPreviewMapping', {
              plex: data.mapping.plex_prefix,
              manager: data.mapping.manager_prefix,
            })
          : t('settings.pathPreviewNoMapping')}
      </p>
      <p
        className={`mt-1 flex items-center gap-1 text-sm ${data.plex_item ? 'text-success' : 'text-warning'}`}
      >
        {data.plex_item ? (
          <CheckCircle2 className="size-4" aria-hidden />
        ) : (
          <XCircle className="size-4" aria-hidden />
        )}
        {data.plex_item
          ? t('settings.pathPreviewFound', {
              title: data.plex_item.year
                ? `${data.plex_item.title} (${data.plex_item.year})`
                : data.plex_item.title,
            })
          : t('settings.pathPreviewNotFound')}
      </p>
    </div>
  )
}

/** Plex ↔ Radarr/Sonarr folder prefixes, with a live preview on one real folder of each. */
export function PathMappingsSection({ view, saving, persist }: Props) {
  const t = useT()
  const [rows, setRows] = useState<PathMapping[]>(view.path_mappings)
  useEffect(() => setRows(view.path_mappings), [view.path_mappings])
  const complete = useMemo(
    () => rows.filter((r) => r.plex_prefix.trim().startsWith('/') && r.manager_prefix.trim().startsWith('/')),
    [rows],
  )
  const settled = useSettled(complete)
  const plexReady = Boolean(view.plex.url && view.plex.token.set)
  const update = (index: number, field: keyof PathMapping, value: string) =>
    setRows((all) => all.map((row, i) => (i === index ? { ...row, [field]: value } : row)))
  return (
    <Section
      title={t('settings.pathMappings')}
      description={t('settings.pathMappingsHint')}
      saving={saving}
      onSave={() =>
        persist({ path_mappings: rows.filter((r) => r.plex_prefix.trim() || r.manager_prefix.trim()) })
      }
    >
      {rows.length === 0 && <p className="text-sm text-muted">{t('settings.pathMappingsNone')}</p>}
      <ul className="flex flex-col gap-3">
        {rows.map((row, index) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: rows have no identity of their own while edited
          <li key={index} className="grid items-end gap-2 sm:grid-cols-[1fr_auto_1fr_auto]">
            <Field label={t('settings.pathPlex')}>
              {(id) => (
                <Input
                  id={id}
                  placeholder="/data/movies"
                  value={row.plex_prefix}
                  onChange={(e) => update(index, 'plex_prefix', e.target.value)}
                />
              )}
            </Field>
            <ArrowLeftRight className="mb-3 hidden size-4 text-muted sm:block" aria-hidden />
            <Field label={t('settings.pathManager')}>
              {(id) => (
                <Input
                  id={id}
                  placeholder="/movies"
                  value={row.manager_prefix}
                  onChange={(e) => update(index, 'manager_prefix', e.target.value)}
                />
              )}
            </Field>
            <Button
              variant="ghost"
              aria-label={t('settings.pathRemove', { n: index + 1 })}
              onClick={() => setRows((all) => all.filter((_, i) => i !== index))}
            >
              <Trash2 className="size-4" aria-hidden />
            </Button>
          </li>
        ))}
      </ul>
      <div>
        <Button
          size="sm"
          icon={<Plus className="size-4" aria-hidden />}
          onClick={() => setRows((all) => [...all, { plex_prefix: '', manager_prefix: '' }])}
        >
          {t('settings.pathAdd')}
        </Button>
      </div>
      {plexReady ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <PathPreview
            manager="radarr"
            mappings={settled}
            ready={Boolean(view.radarr.url && view.radarr.api_key.set)}
          />
          <PathPreview
            manager="sonarr"
            mappings={settled}
            ready={Boolean(view.sonarr.url && view.sonarr.api_key.set)}
          />
        </div>
      ) : (
        <p className="text-sm text-muted">{t('settings.pathPreviewPlexFirst')}</p>
      )}
    </Section>
  )
}

const MODES: CorrectionMode[] = ['report', 'fix_on_click', 'fix_auto']

/** The Plex match check: on/off, the correction mode, the waiting window, the webhooks. */
export function MatchCheckSection({ view, saving, persist }: Props) {
  const t = useT()
  const check = useSection(view, 'match_check', [
    'enabled',
    'correction_mode',
    'wait_window_min',
    'frames',
    'poster_mode',
  ])
  const mode = String(check.values.correction_mode ?? 'fix_on_click')
  return (
    <Section
      title={t('settings.matchCheck')}
      description={t('settings.matchCheckHint')}
      saving={saving}
      onSave={() => persist(check.patch())}
    >
      <Switch
        label={t('settings.matchCheckEnabled')}
        description={t('settings.matchCheckEnabledHint')}
        checked={check.values.enabled === true}
        onCheckedChange={(enabled) => check.set('enabled', enabled)}
      />
      <Field label={t('settings.correctionMode')} hint={t(`settings.correctionMode.${mode}Hint`)}>
        {(id, desc) => (
          <Select
            id={id}
            aria-describedby={desc}
            value={mode}
            onChange={(e) => check.set('correction_mode', e.target.value)}
          >
            {MODES.map((value) => (
              <option key={value} value={value}>
                {t(`settings.correctionMode.${value}`)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label={t('settings.waitWindow')} hint={t('settings.waitWindowHint')}>
        {(id, desc) => (
          <Input
            id={id}
            aria-describedby={desc}
            type="number"
            min={10}
            max={1440}
            value={Number(check.values.wait_window_min ?? 120)}
            onChange={(e) => check.set('wait_window_min', Number(e.target.value))}
          />
        )}
      </Field>
      <Field
        label={t('settings.posterMode')}
        hint={t(`settings.posterMode.${String(check.values.poster_mode ?? 'report')}Hint`)}
      >
        {(id, desc) => (
          <Select
            id={id}
            aria-describedby={desc}
            value={String(check.values.poster_mode ?? 'report')}
            onChange={(e) => check.set('poster_mode', e.target.value)}
          >
            {(['report', 'fix'] as const).map((value) => (
              <option key={value} value={value}>
                {t(`settings.posterMode.${value}`)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field label={t('settings.frames')} hint={t('settings.framesHint')}>
        {(id, desc) => (
          <Input
            id={id}
            aria-describedby={desc}
            type="number"
            min={0}
            max={30}
            value={Number(check.values.frames ?? 10)}
            onChange={(e) => check.set('frames', Number(e.target.value))}
          />
        )}
      </Field>
      <MatchWebhooks view={view} />
    </Section>
  )
}

/** The addresses Radarr and Sonarr call on each import, and the secret they carry. */
export function MatchWebhooks({ view }: { view: SettingsView }) {
  const t = useT()
  const webhook = useRegenerateMatchWebhookSecret()
  const urls = webhook.data
    ? { radarr: webhook.data.radarr_url, sonarr: webhook.data.sonarr_url }
    : view.match_webhook_urls
  return (
    <div className="rounded-lg border border-border p-3 text-sm">
      <p className="font-medium">{t('settings.matchWebhooks')}</p>
      <p className="mt-1 text-xs text-muted">{t('settings.matchWebhooksHint')}</p>
      {(['radarr', 'sonarr'] as const).map((app) => (
        <div key={app} className="mt-2">
          <p className="text-xs font-medium text-muted">{t(`service.${app}`)}</p>
          <p className="flex items-center gap-2 break-all">
            <code className="text-xs">{absolute(urls[app])}</code>
            <CopyButton value={absolute(urls[app])} />
          </p>
        </div>
      ))}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          icon={<KeyRound className="size-4" aria-hidden />}
          loading={webhook.isPending}
          onClick={() => webhook.mutate()}
        >
          {view.match_check.webhook_secret.set
            ? t('settings.webhookRegenerate')
            : t('settings.webhookGenerate')}
        </Button>
        <p className="text-xs text-muted">
          {webhook.data ? t('settings.matchWebhookOnce') : t('settings.matchWebhookSecretHint')}
        </p>
      </div>
    </div>
  )
}
