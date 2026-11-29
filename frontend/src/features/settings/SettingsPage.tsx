import { Copy, KeyRound, Wand2 } from 'lucide-react'
import { type ReactNode, useEffect, useState } from 'react'
import { Link, Navigate, useLocation, useParams } from 'react-router'
import { useRootFolders } from '../../api/categories'
import {
  type SettingsPatch,
  useRegenerateWebhookSecret,
  useSaveSettings,
  useSettings,
} from '../../api/settings'
import {
  Badge,
  Button,
  Card,
  ErrorState,
  Field,
  Input,
  PageHeader,
  Select,
  Spinner,
  Switch,
  Textarea,
  useToast,
} from '../../design-system'
import { useT } from '../../i18n'
import { Preferences } from '../../shell/Preferences'
import { RefreshFolders } from '../categories/RefreshFolders'
import { ModeSwitch } from './ModeSwitch'
import { MatchCheckSection, PathMappingsSection, PlexSection, SonarrSection } from './PlexSettings'
import { ModelPicker, SecretInput, Section, TmdbLanguage, useModelChoices, useSection } from './parts'

const TABS = ['general', 'connections', 'sorting', 'plex', 'notifications'] as const
type Tab = (typeof TABS)[number]
const isTab = (value: string | undefined): value is Tab => TABS.includes(value as Tab)

export function SettingsPage() {
  const t = useT()
  const params = useParams()
  const { hash } = useLocation()
  const toast = useToast()
  const settings = useSettings()
  const save = useSaveSettings()
  const view = settings.data
  const radarr = useSection(view, 'radarr', ['url', 'api_key'])
  const intake = useSection(view, 'radarr', ['intake_root_folders'])
  const tmdb = useSection(view, 'tmdb', ['api_key', 'language'])
  const ollama = useSection(view, 'ollama', ['url', 'model', 'timeout_s', 'ask', 'thinking', 'instructions'])
  const seerr = useSection(view, 'seerr', ['url', 'api_key'])
  const smtp = useSection(view, 'smtp', [
    'host',
    'port',
    'security',
    'username',
    'password',
    'sender',
    'recipient',
  ])
  const sorting = useSection(view, 'sorting', [
    'threshold',
    'margin',
    'ai_weight',
    'poll_interval_s',
    'link_validity_days',
  ])
  const folders = useRootFolders()
  const modelChoices = useModelChoices(view?.ollama.url ?? '', String(ollama.values.url ?? ''))
  const webhook = useRegenerateWebhookSecret()
  const [baseUrl, setBaseUrl] = useState('')
  useEffect(() => setBaseUrl(view?.base_url ?? ''), [view?.base_url])

  const persist = (patch: SettingsPatch) =>
    save.mutate(patch, {
      onSuccess: () => toast(t('common.saved'), 'success'),
      onError: (error) => toast(error.message, 'danger'),
    })

  // Triage's default instructions are shown until the owner writes their own; saved unchanged, they
  // stay "the default" (empty), so a better default in a later version still reaches them.
  const defaultInstructions = view?.ai_instructions_default ?? ''
  const instructions = String(ollama.values.instructions || defaultInstructions)
  const aiPatch = () => {
    const patch = ollama.patch()
    const ai = patch.ollama as Record<string, unknown>
    if (String(ai.instructions ?? '').trim() === defaultInstructions.trim()) ai.instructions = ''
    return patch
  }

  // the Plex links of before the tabs (#plex-match-check), and unknown tabs
  if (hash === '#plex-match-check') return <Navigate to="/settings/plex" replace />
  if (!isTab(params.tab)) return <Navigate to="/settings/general" replace />
  const tab: Tab = params.tab

  if (settings.isPending) return <Spinner label={t('common.loading')} />
  if (settings.isError || !view)
    return (
      <ErrorState
        title={t('common.error')}
        onRetry={() => settings.refetch()}
        retryLabel={t('common.retry')}
      />
    )

  const intakeFolders = (intake.values.intake_root_folders as string[] | undefined) ?? []
  const toggleIntake = (path: string) =>
    intake.set(
      'intake_root_folders',
      intakeFolders.includes(path) ? intakeFolders.filter((p) => p !== path) : [...intakeFolders, path],
    )

  const panels: Record<Tab, ReactNode> = {
    general: (
      <div className="flex flex-col gap-4">
        <ModeSwitch mode={view.sorting.mode} />
        <Section
          title={t('settings.general')}
          description={t('settings.generalHint')}
          saving={save.isPending}
          onSave={() => persist({ base_url: baseUrl })}
        >
          <Field label={t('settings.baseUrl')} hint={t('settings.baseUrlHint')}>
            {(id, desc) => (
              <Input
                id={id}
                type="url"
                aria-describedby={desc}
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
              />
            )}
          </Field>
        </Section>
        <Card className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold">{t('wizard.reopen')}</h2>
            <p className="text-sm text-muted">{t('wizard.reopenHint')}</p>
          </div>
          <Link
            to="/setup"
            className="inline-flex h-11 items-center gap-2 rounded-lg border border-border px-4 text-sm font-medium hover:bg-surface-2"
          >
            <Wand2 className="size-4" aria-hidden />
            {t('wizard.title')}
          </Link>
        </Card>
        <Card className="flex flex-col gap-2">
          <div>
            <h2 className="text-lg font-semibold">{t('settings.display')}</h2>
            <p className="text-sm text-muted">{t('settings.displayHint')}</p>
          </div>
          <Preferences />
        </Card>
      </div>
    ),
    connections: (
      <div className="flex flex-col gap-4">
        <Section
          title={t('settings.radarr')}
          description={t('settings.radarrHint')}
          service="radarr"
          saving={save.isPending}
          testPatch={() => radarr.patch(['api_key'])}
          onSave={() => persist(radarr.patch(['api_key']))}
        >
          <Field label={t('settings.url')}>
            {(id) => (
              <Input
                id={id}
                type="url"
                placeholder="http://radarr:7878"
                value={String(radarr.values.url ?? '')}
                onChange={(e) => radarr.set('url', e.target.value)}
              />
            )}
          </Field>
          <Field label={t('settings.apiKey')} hint={t('settings.radarrKeyHint')}>
            {(id, desc) => (
              <SecretInput
                id={id}
                describedBy={desc}
                set={view.radarr.api_key.set}
                value={String(radarr.values.api_key ?? '')}
                onChange={(v) => radarr.set('api_key', v)}
              />
            )}
          </Field>
        </Section>
        <SonarrSection view={view} saving={save.isPending} persist={persist} />
        <PlexSection view={view} saving={save.isPending} persist={persist} />
        <Section
          title={t('settings.tmdb')}
          description={t('settings.tmdbHint')}
          service="tmdb"
          saving={save.isPending}
          testPatch={() => tmdb.patch(['api_key'])}
          onSave={() => persist(tmdb.patch(['api_key']))}
        >
          <Field label={t('settings.apiKey')}>
            {(id) => (
              <SecretInput
                id={id}
                set={view.tmdb.api_key.set}
                value={String(tmdb.values.api_key ?? '')}
                onChange={(v) => tmdb.set('api_key', v)}
              />
            )}
          </Field>
          <TmdbLanguage
            value={String(tmdb.values.language ?? 'en-US')}
            onChange={(v) => tmdb.set('language', v)}
          />
        </Section>
        <Section
          title={t('settings.seerr')}
          description={t('settings.seerrHint')}
          service="seerr"
          saving={save.isPending}
          testPatch={() => seerr.patch(['api_key'])}
          onSave={() => persist(seerr.patch(['api_key']))}
        >
          <Field label={t('settings.url')}>
            {(id) => (
              <Input
                id={id}
                type="url"
                placeholder="http://jellyseerr:5055"
                value={String(seerr.values.url ?? '')}
                onChange={(e) => seerr.set('url', e.target.value)}
              />
            )}
          </Field>
          <Field label={t('settings.apiKey')}>
            {(id) => (
              <SecretInput
                id={id}
                set={view.seerr.api_key.set}
                value={String(seerr.values.api_key ?? '')}
                onChange={(v) => seerr.set('api_key', v)}
              />
            )}
          </Field>
          <div className="rounded-lg border border-border p-3 text-sm">
            <p className="font-medium">{t('settings.webhook')}</p>
            <p className="mt-1 text-xs text-muted">{t('settings.webhookHint')}</p>
            <p className="mt-2 flex items-center gap-2 break-all">
              <code>{view.webhook_url}</code>
              <Button
                size="sm"
                variant="ghost"
                aria-label={t('settings.copy')}
                onClick={() => navigator.clipboard?.writeText(view.webhook_url)}
              >
                <Copy className="size-4" aria-hidden />
              </Button>
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                icon={<KeyRound className="size-4" aria-hidden />}
                loading={webhook.isPending}
                onClick={() => webhook.mutate()}
              >
                {view.seerr.webhook_secret.set
                  ? t('settings.webhookRegenerate')
                  : t('settings.webhookGenerate')}
              </Button>
              {webhook.data && (
                <p className="text-xs">
                  {t('settings.webhookSecretOnce')} <code className="break-all">{webhook.data.secret}</code>
                </p>
              )}
            </div>
          </div>
        </Section>
        <Card className="flex flex-col gap-3">
          <div>
            <h2 className="text-lg font-semibold">{t('settings.wiki')}</h2>
            <p className="text-sm text-muted">{t('settings.wikiHint')}</p>
          </div>
          <Switch
            label={t('settings.wikiEnabled')}
            checked={view.wiki?.enabled ?? false}
            onCheckedChange={(enabled) => persist({ wiki: { enabled } })}
          />
        </Card>
      </div>
    ),
    sorting: (
      <div className="flex flex-col gap-4">
        <Section
          title={t('settings.intakeSection')}
          description={t('settings.intakeHint')}
          saving={save.isPending}
          onSave={() => persist(intake.patch())}
        >
          <fieldset className="flex flex-col gap-2">
            <legend className="sr-only">{t('settings.intake')}</legend>
            {folders.isError && <p className="text-sm text-warning">{t('settings.saveRadarrFirst')}</p>}
            {folders.data?.map((folder) => (
              <label key={folder.path} className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={intakeFolders.includes(folder.path)}
                  onChange={() => toggleIntake(folder.path)}
                />
                <code>{folder.path}</code>
                {!folder.accessible && <Badge tone="warning">{t('categories.inaccessible')}</Badge>}
              </label>
            ))}
            <div>
              <RefreshFolders />
            </div>
          </fieldset>
        </Section>
        <Section
          title={t('settings.sorting')}
          description={t('settings.sortingHint')}
          saving={save.isPending}
          onSave={() => persist(sorting.patch())}
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t('settings.threshold')} hint={t('settings.thresholdHint')}>
              {(id, desc) => (
                <Input
                  id={id}
                  type="number"
                  min={50}
                  max={100}
                  aria-describedby={desc}
                  value={Math.round(Number(sorting.values.threshold ?? 0.8) * 100)}
                  onChange={(e) => sorting.set('threshold', Number(e.target.value) / 100)}
                />
              )}
            </Field>
            <Field label={t('settings.margin')} hint={t('settings.marginHint')}>
              {(id, desc) => (
                <Input
                  id={id}
                  type="number"
                  min={0}
                  max={100}
                  aria-describedby={desc}
                  value={Number(sorting.values.margin ?? 20)}
                  onChange={(e) => sorting.set('margin', Number(e.target.value))}
                />
              )}
            </Field>
            <Field label={t('settings.aiWeight')} hint={t('settings.aiWeightHint')}>
              {(id, desc) => (
                <Input
                  id={id}
                  type="number"
                  min={0}
                  max={100}
                  aria-describedby={desc}
                  value={Number(sorting.values.ai_weight ?? 60)}
                  onChange={(e) => sorting.set('ai_weight', Number(e.target.value))}
                />
              )}
            </Field>
            <Field label={t('settings.interval')} hint={t('settings.intervalHint')}>
              {(id, desc) => (
                <Input
                  id={id}
                  type="number"
                  min={1}
                  max={1440}
                  aria-describedby={desc}
                  value={Math.round(Number(sorting.values.poll_interval_s ?? 300) / 60)}
                  onChange={(e) => sorting.set('poll_interval_s', Number(e.target.value) * 60)}
                />
              )}
            </Field>
          </div>
        </Section>
        <Section
          title={t('settings.ai')}
          description={t('settings.aiHint')}
          service="ollama"
          saving={save.isPending}
          testPatch={() => ollama.patch()}
          onTested={modelChoices.onTested}
          onSave={() => persist(aiPatch())}
        >
          <Field label={t('settings.url')} hint={t('settings.aiUrlHint')}>
            {(id, desc) => (
              <Input
                id={id}
                type="url"
                aria-describedby={desc}
                placeholder="http://ollama:11434"
                value={String(ollama.values.url ?? '')}
                onChange={(e) => ollama.set('url', e.target.value)}
              />
            )}
          </Field>
          <Field label={t('settings.model')}>
            {(id, desc) => (
              <ModelPicker
                id={id}
                desc={desc}
                value={String(ollama.values.model ?? '')}
                models={modelChoices.models}
                onChange={(model) => ollama.set('model', model)}
              />
            )}
          </Field>
          <Field
            label={t('settings.aiAsk')}
            hint={t(`settings.aiAsk.${String(ollama.values.ask ?? 'when_unsure')}Hint`)}
          >
            {(id, desc) => (
              <Select
                id={id}
                aria-describedby={desc}
                value={String(ollama.values.ask ?? 'when_unsure')}
                onChange={(e) => ollama.set('ask', e.target.value)}
              >
                {['when_unsure', 'always', 'never'].map((mode) => (
                  <option key={mode} value={mode}>
                    {t(`settings.aiAsk.${mode}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Switch
            label={t('settings.aiThinking')}
            description={t('settings.aiThinkingHint')}
            checked={ollama.values.thinking === true}
            onCheckedChange={(thinking) => ollama.set('thinking', thinking)}
          />
          <Field
            label={t('settings.aiInstructions')}
            hint={t('settings.aiInstructionsHint', { language: '{language}' })}
          >
            {(id, desc) => (
              <Textarea
                id={id}
                aria-describedby={desc}
                rows={14}
                className="font-mono text-xs"
                value={instructions}
                onChange={(e) => ollama.set('instructions', e.target.value)}
              />
            )}
          </Field>
          <div>
            <Button
              type="button"
              variant="secondary"
              disabled={instructions.trim() === defaultInstructions.trim()}
              onClick={() => ollama.set('instructions', '')}
            >
              {t('settings.aiInstructionsReset')}
            </Button>
          </div>
          <Field label={t('settings.aiTimeout')} hint={t('settings.aiTimeoutHint')}>
            {(id, desc) => (
              <Input
                id={id}
                aria-describedby={desc}
                type="number"
                min={5}
                max={600}
                value={Number(ollama.values.timeout_s ?? 180)}
                onChange={(e) => ollama.set('timeout_s', Number(e.target.value))}
              />
            )}
          </Field>
        </Section>
      </div>
    ),
    plex: (
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{t('settings.plexGroupHint')}</p>
        <PathMappingsSection view={view} saving={save.isPending} persist={persist} />
        <MatchCheckSection view={view} saving={save.isPending} persist={persist} />
      </div>
    ),
    notifications: (
      <div className="flex flex-col gap-4">
        <Section
          title={t('settings.email')}
          description={t('settings.emailHint')}
          service="smtp"
          saving={save.isPending}
          testPatch={() => smtp.patch(['password'])}
          onSave={() =>
            persist({
              ...smtp.patch(['password']),
              sorting: {
                link_validity_days: Number(sorting.values.link_validity_days ?? 7),
              },
            })
          }
        >
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t('settings.smtpHost')}>
              {(id) => (
                <Input
                  id={id}
                  placeholder="smtp.example.org"
                  value={String(smtp.values.host ?? '')}
                  onChange={(e) => smtp.set('host', e.target.value)}
                />
              )}
            </Field>
            <Field label={t('settings.smtpPort')}>
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  value={Number(smtp.values.port ?? 587)}
                  onChange={(e) => smtp.set('port', Number(e.target.value))}
                />
              )}
            </Field>
            <Field label={t('settings.smtpSecurity')}>
              {(id) => (
                <Select
                  id={id}
                  value={String(smtp.values.security ?? 'starttls')}
                  onChange={(e) => smtp.set('security', e.target.value)}
                >
                  <option value="starttls">STARTTLS</option>
                  <option value="ssl">SSL/TLS</option>
                  <option value="none">{t('settings.smtpNone')}</option>
                </Select>
              )}
            </Field>
            <Field label={t('settings.smtpUser')}>
              {(id) => (
                <Input
                  id={id}
                  autoComplete="off"
                  value={String(smtp.values.username ?? '')}
                  onChange={(e) => smtp.set('username', e.target.value)}
                />
              )}
            </Field>
            <Field label={t('settings.smtpPassword')}>
              {(id) => (
                <SecretInput
                  id={id}
                  set={view.smtp.password.set}
                  value={String(smtp.values.password ?? '')}
                  onChange={(v) => smtp.set('password', v)}
                />
              )}
            </Field>
            <Field label={t('settings.smtpFrom')}>
              {(id) => (
                <Input
                  id={id}
                  type="email"
                  value={String(smtp.values.sender ?? '')}
                  onChange={(e) => smtp.set('sender', e.target.value)}
                />
              )}
            </Field>
            <Field label={t('settings.smtpTo')}>
              {(id) => (
                <Input
                  id={id}
                  type="email"
                  value={String(smtp.values.recipient ?? '')}
                  onChange={(e) => smtp.set('recipient', e.target.value)}
                />
              )}
            </Field>
            <Field label={t('settings.linkValidity')}>
              {(id) => (
                <Input
                  id={id}
                  type="number"
                  min={1}
                  max={30}
                  value={Number(sorting.values.link_validity_days ?? 7)}
                  onChange={(e) => sorting.set('link_validity_days', Number(e.target.value))}
                />
              )}
            </Field>
          </div>
        </Section>
      </div>
    ),
  }

  return (
    <>
      <PageHeader title={t('settings.title')} description={t('settings.subtitle')} />
      <div id="settings-panel">{panels[tab]}</div>
    </>
  )
}
