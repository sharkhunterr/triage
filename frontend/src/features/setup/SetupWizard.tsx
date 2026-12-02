import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  ArrowLeftRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Eye,
  Inbox,
  KeyRound,
  MonitorPlay,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
  Zap,
} from 'lucide-react'
import { type FormEvent, type ReactNode, useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router'
import {
  type Category,
  useApplyPreset,
  useCategories,
  useRootFolders,
  useSaveCategory,
} from '../../api/categories'
import { api } from '../../api/client'
import { type PlexLibrary, usePlexLibraries, useStartMatchScan } from '../../api/plex'
import {
  type CorrectionMode,
  type PathMapping,
  type PlexLibraryCheck,
  type Check as ServiceCheck,
  type SettingsPatch,
  type SettingsView,
  useRegenerateWebhookSecret,
  useSaveSettings,
  useSettings,
} from '../../api/settings'
import {
  Badge,
  Button,
  Card,
  cx,
  ErrorState,
  Field,
  Input,
  Select,
  Spinner,
  Switch,
} from '../../design-system'
import { type Locale, useLocale, useT } from '../../i18n'
import { MatchWebhooks, PathPreview, useSettled } from '../settings/PlexSettings'
import {
  ModelPicker,
  SecretInput,
  TestButton,
  TmdbLanguage,
  useModelChoices,
  useSection,
} from '../settings/parts'

type Step =
  | 'welcome'
  | 'radarr'
  | 'intake'
  | 'categories'
  | 'tmdb'
  | 'ai'
  | 'plex'
  | 'sonarr'
  | 'paths'
  | 'matching'
  | 'seerr'
  | 'email'
  | 'finish'
type Group = 'sorting' | 'matching' | 'extras'

// the steps, by what they set up; the matching ones only when the owner wants that check
const GROUPS: { key: Group; steps: Step[] }[] = [
  { key: 'sorting', steps: ['radarr', 'intake', 'categories', 'tmdb', 'ai'] },
  { key: 'matching', steps: ['plex', 'sonarr', 'paths', 'matching'] },
  { key: 'extras', steps: ['seerr', 'email'] },
]
const OPTIONAL: Step[] = ['tmdb', 'ai', 'sonarr', 'paths', 'seerr', 'email']
const GROUP_ICON: Record<Group, ReactNode> = {
  sorting: <Inbox className="size-4" aria-hidden />,
  matching: <MonitorPlay className="size-4" aria-hidden />,
  extras: <Sparkles className="size-4" aria-hidden />,
}

const stepsFor = (matching: boolean): Step[] => [
  'welcome',
  ...GROUPS.filter((g) => matching || g.key !== 'matching').flatMap((g) => g.steps),
  'finish',
]
const groupOf = (step: Step) => GROUPS.find((g) => g.steps.includes(step))?.key

/**
 * The guided setup: shown after the owner account is created, reachable again from Settings.
 * Each step saves what it shows before moving on, so leaving half-way keeps what was done. Three
 * parts: the sorting (Radarr, the intake folder, the categories), the Plex match check (Plex,
 * Sonarr, the folder mappings, the corrections), and the extras (the request portal, email).
 */
export function SetupWizard() {
  const t = useT()
  const navigate = useNavigate()
  const settings = useSettings()
  const save = useSaveSettings()
  const [step, setStep] = useState<Step>('welcome')
  const [error, setError] = useState<string>()
  const [matching, setMatching] = useState<boolean | null>(null)
  const view = settings.data
  // the match check by default once Plex is set up, or on a first setup
  const wantsMatching = matching ?? (view ? view.match_check.enabled || !view.wizard_completed : true)
  const steps = stepsFor(wantsMatching)
  const index = Math.max(0, steps.indexOf(step))
  const goTo = (target: Step) => {
    setError(undefined)
    setStep(target)
    window.scrollTo?.({ top: 0 })
  }
  const go = (delta: number) => goTo(steps[Math.min(steps.length - 1, Math.max(0, index + delta))] as Step)
  const next = () => go(1)
  /** Saves the step's values, then moves on; an error stays on the step. */
  const saveAndNext = (patch: SettingsPatch) =>
    save.mutate(patch, { onSuccess: next, onError: (e) => setError(e.message) })
  const leave = () =>
    save.mutate(
      { wizard_completed: true },
      { onSuccess: () => navigate('/'), onError: (e) => setError(e.message) },
    )

  if (settings.isPending) return <Spinner label={t('common.loading')} />
  if (settings.isError || !view)
    return (
      <ErrorState
        title={t('common.error')}
        onRetry={() => settings.refetch()}
        retryLabel={t('common.retry')}
      />
    )
  const props = {
    view,
    saving: save.isPending,
    error,
    saveAndNext,
    next,
    back: () => go(-1),
    // skipping Plex leaves the whole match check aside
    skipGroup: () => goTo(steps[steps.indexOf('seerr')] ?? 'finish'),
  }
  const group = groupOf(step)

  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-2xl flex-col gap-4 p-4 sm:py-10">
      <header className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <img src="/favicon.svg" alt="" className="size-9" />
          <div>
            <h1 className="text-lg font-semibold">{t('wizard.title')}</h1>
            <p className="text-xs text-muted">
              {t('wizard.progress', { current: index + 1, total: steps.length })}
              {group ? ` · ${t(`wizard.group.${group}`)}` : ''}
            </p>
          </div>
        </div>
        <Button variant="ghost" size="sm" onClick={leave}>
          {view.wizard_completed ? t('wizard.close') : t('wizard.skipAll')}
        </Button>
      </header>
      <Stepper steps={steps} current={step} />
      {step === 'welcome' && <Welcome next={next} matching={wantsMatching} setMatching={setMatching} />}
      {step === 'radarr' && <RadarrStep {...props} />}
      {step === 'intake' && <IntakeStep {...props} />}
      {step === 'categories' && <CategoriesStep {...props} />}
      {step === 'tmdb' && <TmdbStep {...props} />}
      {step === 'ai' && <AiStep {...props} />}
      {step === 'plex' && <PlexStep {...props} />}
      {step === 'sonarr' && <SonarrStep {...props} />}
      {step === 'paths' && <PathsStep {...props} />}
      {step === 'matching' && <MatchingStep {...props} />}
      {step === 'seerr' && <SeerrStep {...props} />}
      {step === 'email' && <EmailStep {...props} />}
      {step === 'finish' && <FinishStep {...props} matching={wantsMatching} goTo={goTo} />}
    </main>
  )
}

/** The way through: a part per group, a dash per step, the current one marked; the names of the
 * parts from the tablet up. */
function Stepper({ steps, current }: { steps: Step[]; current: Step }) {
  const t = useT()
  const index = steps.indexOf(current)
  const groups = GROUPS.filter((g) => g.steps.some((s) => steps.includes(s)))
  const dash = (s: Step) => (
    <li key={s} className="flex-1">
      <span
        aria-current={s === current ? 'step' : undefined}
        title={t(`wizard.${s}.title`)}
        className={cx(
          'block h-1.5 rounded-full',
          steps.indexOf(s) < index
            ? 'bg-accent'
            : s === current
              ? 'bg-accent ring-2 ring-accent/30'
              : 'bg-border',
        )}
      >
        <span className="sr-only">{t(`wizard.${s}.title`)}</span>
      </span>
    </li>
  )
  return (
    <nav aria-label={t('wizard.steps')}>
      <ol className="flex items-end gap-3">
        <li className="w-4 shrink-0">
          <ol>{dash('welcome')}</ol>
        </li>
        {groups.map((g) => (
          <li key={g.key} style={{ flexGrow: g.steps.length }} className="min-w-0 basis-0">
            <p
              className={cx(
                'mb-1 hidden items-center gap-1.5 truncate text-xs font-medium sm:flex',
                groupOf(current) === g.key ? 'text-accent' : 'text-muted',
              )}
            >
              {GROUP_ICON[g.key]} {t(`wizard.group.${g.key}`)}
            </p>
            <ol className="flex gap-1">{g.steps.map(dash)}</ol>
          </li>
        ))}
        <li className="w-4 shrink-0">
          <ol>{dash('finish')}</ol>
        </li>
      </ol>
    </nav>
  )
}

type StepProps = {
  view: SettingsView
  saving: boolean
  error?: string
  saveAndNext: (patch: SettingsPatch) => void
  next: () => void
  back: () => void
  skipGroup: () => void
}

function Panel({
  step,
  children,
  footer,
  onSubmit,
}: {
  step: Step
  children: ReactNode
  footer: ReactNode
  onSubmit?: () => void
}) {
  const t = useT()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    onSubmit?.()
  }
  return (
    <Card className="p-5">
      <form onSubmit={submit} className="flex flex-col gap-4">
        <div>
          <h2 className="flex flex-wrap items-center gap-2 text-xl font-semibold">
            {t(`wizard.${step}.title`)}
            {OPTIONAL.includes(step) && <Badge>{t('wizard.optional')}</Badge>}
          </h2>
          <p className="mt-1 text-sm text-muted">{t(`wizard.${step}.text`)}</p>
        </div>
        {children}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-4">
          {footer}
        </div>
      </form>
    </Card>
  )
}

function Footer({
  back,
  skip,
  saving,
  error,
  disabled,
  submitLabel,
  skipLabel,
}: {
  back?: () => void
  skip?: () => void
  skipLabel?: string
  saving: boolean
  error?: string
  disabled?: boolean
  submitLabel?: string
}) {
  const t = useT()
  return (
    <>
      {back ? (
        <Button variant="ghost" icon={<ChevronLeft className="size-4" aria-hidden />} onClick={back}>
          {t('wizard.back')}
        </Button>
      ) : (
        <span />
      )}
      <div className="flex flex-wrap items-center justify-end gap-2">
        {error && (
          <p role="alert" className="w-full text-right text-sm text-danger">
            {error}
          </p>
        )}
        {skip && (
          <Button variant="ghost" onClick={skip}>
            {skipLabel ?? t('wizard.skip')}
          </Button>
        )}
        <Button type="submit" variant="primary" loading={saving} disabled={disabled}>
          {submitLabel ?? t('wizard.continue')}
          <ChevronRight className="size-4" aria-hidden />
        </Button>
      </div>
    </>
  )
}

// ------------------------------------------------------------------ steps

function Welcome({
  next,
  matching,
  setMatching,
}: {
  next: () => void
  matching: boolean
  setMatching: (on: boolean) => void
}) {
  const t = useT()
  const { locale, setLocale } = useLocale()
  const choose = (value: Locale) => {
    setLocale(value)
    // the server uses it for preset names and emails
    api('/auth/me/locale', { method: 'PUT', body: { locale: value } }).catch(() => {})
  }
  return (
    <Panel step="welcome" onSubmit={next} footer={<Footer saving={false} submitLabel={t('wizard.start')} />}>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t('wizard.welcome.language')}</legend>
        <div className="flex gap-2">
          {(['en', 'fr'] as const).map((value) => (
            <Button
              key={value}
              variant={locale === value ? 'primary' : 'secondary'}
              aria-pressed={locale === value}
              onClick={() => choose(value)}
            >
              {value === 'en' ? 'English' : 'Français'}
            </Button>
          ))}
        </div>
      </fieldset>
      <div className="flex flex-col gap-2">
        <p className="text-sm font-medium">{t('wizard.welcome.what')}</p>
        <div className="flex items-start gap-3 rounded-xl border border-accent bg-accent/5 p-3">
          <Inbox className="mt-0.5 size-5 shrink-0 text-accent" aria-hidden />
          <div>
            <p className="font-medium">{t('wizard.group.sorting')}</p>
            <p className="text-sm text-muted">{t('wizard.welcome.sorting')}</p>
          </div>
        </div>
        <div
          className={cx(
            'flex items-start gap-3 rounded-xl border p-3',
            matching ? 'border-accent bg-accent/5' : 'border-border',
          )}
        >
          <MonitorPlay
            className={cx('mt-0.5 size-5 shrink-0', matching ? 'text-accent' : 'text-muted')}
            aria-hidden
          />
          <div className="min-w-0 flex-1">
            <Switch
              label={t('wizard.group.matching')}
              description={t('wizard.welcome.matching')}
              checked={matching}
              onCheckedChange={setMatching}
            />
          </div>
        </div>
      </div>
      <p className="text-xs text-muted">{t('wizard.welcome.later')}</p>
    </Panel>
  )
}

function RadarrStep({ view, saving, error, saveAndNext, back }: StepProps) {
  const t = useT()
  const radarr = useSection(view, 'radarr', ['url', 'api_key'])
  const patch = () => radarr.patch(['api_key'])
  const ready = Boolean(radarr.values.url) && (Boolean(radarr.values.api_key) || view.radarr.api_key.set)
  return (
    <Panel
      step="radarr"
      onSubmit={() => saveAndNext(patch())}
      footer={<Footer back={back} saving={saving} error={error} disabled={!ready} />}
    >
      <Field label={t('settings.url')}>
        {(id) => (
          <Input
            id={id}
            type="url"
            required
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
      <TestButton service="radarr" patch={patch} />
    </Panel>
  )
}

function IntakeStep({ view, saving, error, saveAndNext, back }: StepProps) {
  const t = useT()
  const folders = useRootFolders()
  const [intake, setIntake] = useState<string[]>(view.radarr.intake_root_folders)
  const toggle = (path: string) =>
    setIntake((current) => (current.includes(path) ? current.filter((p) => p !== path) : [...current, path]))
  return (
    <Panel
      step="intake"
      onSubmit={() => saveAndNext({ radarr: { intake_root_folders: intake } })}
      footer={<Footer back={back} saving={saving} error={error} disabled={intake.length === 0} />}
    >
      {folders.isPending && <Spinner label={t('common.loading')} />}
      {folders.isError && (
        <p role="alert" className="text-sm text-danger">
          {t('wizard.intake.unreachable')}
        </p>
      )}
      <fieldset className="flex flex-col gap-2">
        <legend className="sr-only">{t('settings.intake')}</legend>
        {folders.data?.map((folder) => (
          <label
            key={folder.path}
            className={cx(
              'flex items-center gap-3 rounded-lg border p-3 text-sm',
              intake.includes(folder.path) ? 'border-accent bg-accent/5' : 'border-border',
            )}
          >
            <input
              type="checkbox"
              checked={intake.includes(folder.path)}
              onChange={() => toggle(folder.path)}
            />
            <code className="break-all">{folder.path}</code>
            {!folder.accessible && <Badge tone="warning">{t('categories.inaccessible')}</Badge>}
          </label>
        ))}
      </fieldset>
    </Panel>
  )
}

function CategoriesStep({ view, error, next, back }: StepProps) {
  const t = useT()
  const categories = useCategories()
  const folders = useRootFolders()
  const preset = useApplyPreset()
  const saveCategory = useSaveCategory()
  const [libraries, setLibraries] = useState<Record<number, string>>({})
  const [failure, setFailure] = useState<string>()
  useEffect(() => {
    setLibraries((current) => {
      const next = { ...current }
      for (const c of categories.data ?? []) if (!(c.id in next)) next[c.id] = c.root_folder_path ?? ''
      return next
    })
  }, [categories.data])
  const targets = (folders.data ?? []).filter((f) => !view.radarr.intake_root_folders.includes(f.path))
  const list = categories.data ?? []
  const missing = list.some((c) => !libraries[c.id])

  const submit = async () => {
    setFailure(undefined)
    try {
      for (const c of list) {
        const path = libraries[c.id] || null
        if (path !== c.root_folder_path) await saveCategory.mutateAsync({ id: c.id, body: asInput(c, path) })
      }
      next()
    } catch (e) {
      setFailure((e as Error).message)
    }
  }

  return (
    <Panel
      step="categories"
      onSubmit={submit}
      footer={
        <Footer
          back={back}
          saving={saveCategory.isPending}
          error={failure ?? error}
          disabled={list.length === 0 || missing}
        />
      }
    >
      {categories.isPending && <Spinner label={t('common.loading')} />}
      {categories.data && list.length === 0 && (
        <div className="flex flex-col items-start gap-2 rounded-lg border border-dashed border-border p-4">
          <p className="font-medium">{t('wizard.categories.presetTitle')}</p>
          <p className="text-sm text-muted">{t('wizard.categories.presetText')}</p>
          <Button
            variant="primary"
            loading={preset.isPending}
            onClick={() => preset.mutate('movies-animation')}
          >
            {t('categories.applyPreset')}
          </Button>
        </div>
      )}
      {list.length > 0 && (
        <ul className="flex flex-col gap-3">
          {list.map((c) => (
            <li key={c.id} className="rounded-lg border border-border p-3">
              <Field label={t('wizard.categories.libraryFor', { name: c.name })}>
                {(id) => (
                  <Select
                    id={id}
                    value={libraries[c.id] ?? ''}
                    onChange={(e) => setLibraries((l) => ({ ...l, [c.id]: e.target.value }))}
                  >
                    <option value="">—</option>
                    {targets.map((f) => (
                      <option key={f.path} value={f.path}>
                        {f.path}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
              <p className="mt-1 text-xs text-muted">
                {c.is_fallback ? `${t('categories.fallbackBadge')} · ` : ''}
                {t('categories.ruleCount', { count: c.rules.length })}
              </p>
            </li>
          ))}
        </ul>
      )}
      {list.length > 0 && <p className="text-xs text-muted">{t('wizard.categories.later')}</p>}
    </Panel>
  )
}

function asInput(c: Category, root_folder_path: string | null) {
  return {
    name: c.name,
    description: c.description,
    is_fallback: c.is_fallback,
    root_folder_path,
    rules: c.rules.map(({ field, operator, value, weight, decisive, excludes }) => ({
      field,
      operator,
      value,
      weight,
      decisive,
      excludes,
    })),
  }
}

function TmdbStep({ view, saving, error, saveAndNext, next, back }: StepProps) {
  const t = useT()
  const tmdb = useSection(view, 'tmdb', ['api_key', 'language'])
  const patch = () => tmdb.patch(['api_key'])
  return (
    <Panel
      step="tmdb"
      onSubmit={() => saveAndNext(patch())}
      footer={<Footer back={back} skip={next} saving={saving} error={error} />}
    >
      <Field label={t('settings.apiKey')} hint={t('wizard.tmdb.hint')}>
        {(id, desc) => (
          <SecretInput
            id={id}
            describedBy={desc}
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
      <TestButton service="tmdb" patch={patch} />
    </Panel>
  )
}

function AiStep({ view, saving, error, saveAndNext, next, back }: StepProps) {
  const t = useT()
  const ollama = useSection(view, 'ollama', ['url', 'model', 'ask'])
  const modelChoices = useModelChoices(view.ollama.url, String(ollama.values.url ?? ''))
  return (
    <Panel
      step="ai"
      onSubmit={() => saveAndNext(ollama.patch())}
      footer={<Footer back={back} skip={next} saving={saving} error={error} />}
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
      <Field label={t('settings.model')} hint={t('wizard.ai.modelHint')}>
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
      <TestButton service="ollama" patch={() => ollama.patch()} onResult={modelChoices.onTested} />
    </Panel>
  )
}

function EmailStep({ view, saving, error, saveAndNext, next, back }: StepProps) {
  const t = useT()
  const smtp = useSection(view, 'smtp', [
    'host',
    'port',
    'security',
    'username',
    'password',
    'sender',
    'recipient',
  ])
  const [baseUrl, setBaseUrl] = useState(view.base_url || window.location.origin)
  const patch = () => smtp.patch(['password'])
  const text = (field: string, label: string, type = 'text', placeholder?: string) => (
    <Field label={label}>
      {(id) => (
        <Input
          id={id}
          type={type}
          autoComplete="off"
          placeholder={placeholder}
          value={String(smtp.values[field] ?? '')}
          onChange={(e) => smtp.set(field, type === 'number' ? Number(e.target.value) : e.target.value)}
        />
      )}
    </Field>
  )
  return (
    <Panel
      step="email"
      onSubmit={() => saveAndNext({ ...patch(), base_url: baseUrl })}
      footer={<Footer back={back} skip={next} saving={saving} error={error} />}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {text('host', t('settings.smtpHost'), 'text', 'smtp.example.org')}
        {text('port', t('settings.smtpPort'), 'number')}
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
        {text('username', t('settings.smtpUser'))}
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
        {text('sender', t('settings.smtpFrom'), 'email')}
        {text('recipient', t('settings.smtpTo'), 'email')}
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
      </div>
      <TestButton service="smtp" patch={patch} />
    </Panel>
  )
}

function PlexStep({ view, saving, error, saveAndNext, back, skipGroup }: StepProps) {
  const t = useT()
  const plex = useSection(view, 'plex', ['url', 'token'])
  const listed = usePlexLibraries(Boolean(view.plex.url && view.plex.token.set))
  const [tested, setTested] = useState<PlexLibraryCheck[] | null>(null)
  const [chosen, setChosen] = useState<string[] | null>(
    view.plex.libraries.length ? view.plex.libraries : null,
  )
  const libraries: (PlexLibraryCheck | PlexLibrary)[] = tested ?? listed.data ?? []
  // every movie and series library until the owner picks
  const picked = chosen ?? libraries.map((lib) => lib.id)
  const toggle = (id: string) =>
    setChosen(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id])
  const ready = Boolean(plex.values.url) && (Boolean(plex.values.token) || view.plex.token.set)
  const patch = () => {
    const body = plex.patch(['token'])
    if (libraries.length)
      (body.plex as Record<string, unknown>).libraries = picked.filter((id) =>
        libraries.some((l) => l.id === id),
      )
    return body
  }
  return (
    <Panel
      step="plex"
      onSubmit={() => saveAndNext(patch())}
      footer={
        <Footer
          back={back}
          skip={skipGroup}
          skipLabel={t('wizard.plex.skip')}
          saving={saving}
          error={error}
          disabled={!ready}
        />
      }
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
      <TestButton
        service="plex"
        patch={() => plex.patch(['token'])}
        onResult={(check: ServiceCheck) => setTested(check.ok ? (check.libraries ?? []) : null)}
      />
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t('settings.plexLibraries')}</legend>
        {libraries.length === 0 ? (
          <p className="text-sm text-muted">{t('settings.plexLibrariesTestFirst')}</p>
        ) : (
          libraries.map((lib) => (
            <label
              key={lib.id}
              className={cx(
                'flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm',
                picked.includes(lib.id) ? 'border-accent bg-accent/5' : 'border-border',
              )}
            >
              <input type="checkbox" checked={picked.includes(lib.id)} onChange={() => toggle(lib.id)} />
              <span className="font-medium">{lib.title}</span>
              <Badge tone={lib.type === 'show' ? 'info' : 'accent'}>
                {t(`settings.plexLibraryType.${lib.type === 'show' ? 'show' : 'movie'}`)}
              </Badge>
            </label>
          ))
        )}
      </fieldset>
    </Panel>
  )
}

function SonarrStep({ view, saving, error, saveAndNext, next, back }: StepProps) {
  const t = useT()
  const sonarr = useSection(view, 'sonarr', ['url', 'api_key'])
  const patch = () => sonarr.patch(['api_key'])
  return (
    <Panel
      step="sonarr"
      onSubmit={() => saveAndNext(patch())}
      footer={<Footer back={back} skip={next} saving={saving} error={error} />}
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
      <TestButton service="sonarr" patch={patch} />
    </Panel>
  )
}

function PathsStep({ view, saving, error, saveAndNext, next, back }: StepProps) {
  const t = useT()
  const [rows, setRows] = useState<PathMapping[]>(view.path_mappings)
  const complete = useMemo(
    () => rows.filter((r) => r.plex_prefix.trim().startsWith('/') && r.manager_prefix.trim().startsWith('/')),
    [rows],
  )
  const settled = useSettled(complete)
  const update = (index: number, field: keyof PathMapping, value: string) =>
    setRows((all) => all.map((row, i) => (i === index ? { ...row, [field]: value } : row)))
  const plexReady = Boolean(view.plex.url && view.plex.token.set)
  return (
    <Panel
      step="paths"
      onSubmit={() =>
        saveAndNext({ path_mappings: rows.filter((r) => r.plex_prefix.trim() || r.manager_prefix.trim()) })
      }
      footer={<Footer back={back} skip={next} saving={saving} error={error} />}
    >
      {/* first what Plex finds with what is set now: often nothing to add */}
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
    </Panel>
  )
}

const CORRECTION_MODES: CorrectionMode[] = ['report', 'fix_on_click', 'fix_auto']

function MatchingStep({ view, saving, error, saveAndNext, back }: StepProps) {
  const t = useT()
  const check = useSection(view, 'match_check', ['correction_mode', 'poster_mode'])
  const mode = String(check.values.correction_mode ?? 'fix_on_click')
  return (
    <Panel
      step="matching"
      onSubmit={() =>
        saveAndNext({
          match_check: {
            enabled: true,
            correction_mode: mode as CorrectionMode,
            poster_mode: String(check.values.poster_mode ?? 'report') as 'report' | 'fix',
          },
        })
      }
      footer={<Footer back={back} saving={saving} error={error} />}
    >
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t('settings.correctionMode')}</legend>
        {CORRECTION_MODES.map((value) => (
          <label
            key={value}
            className={cx(
              'flex cursor-pointer flex-col gap-1 rounded-xl border p-3',
              mode === value ? 'border-accent bg-accent/10' : 'border-border',
            )}
          >
            <span className="flex items-center gap-2 font-medium">
              <input
                type="radio"
                name="correction-mode"
                checked={mode === value}
                onChange={() => check.set('correction_mode', value)}
              />
              {t(`settings.correctionMode.${value}`)}
            </span>
            <span className="text-xs text-muted">{t(`settings.correctionMode.${value}Hint`)}</span>
          </label>
        ))}
      </fieldset>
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
      <MatchWebhooks view={view} />
      <p className="text-xs text-muted">{t('wizard.matching.later')}</p>
    </Panel>
  )
}

function SeerrStep({ view, saving, error, saveAndNext, next, back }: StepProps) {
  const t = useT()
  const seerr = useSection(view, 'seerr', ['url', 'api_key'])
  const webhook = useRegenerateWebhookSecret()
  const patch = () => seerr.patch(['api_key'])
  return (
    <Panel
      step="seerr"
      onSubmit={() => saveAndNext(patch())}
      footer={<Footer back={back} skip={next} saving={saving} error={error} />}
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
      <TestButton service="seerr" patch={patch} />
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
            {view.seerr.webhook_secret.set ? t('settings.webhookRegenerate') : t('settings.webhookGenerate')}
          </Button>
          {webhook.data && (
            <p className="text-xs">
              {t('settings.webhookSecretOnce')} <code className="break-all">{webhook.data.secret}</code>
            </p>
          )}
        </div>
      </div>
    </Panel>
  )
}

function FinishStep({
  view,
  error,
  back,
  matching,
  goTo,
}: StepProps & { matching: boolean; goTo: (step: Step) => void }) {
  const t = useT()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const categories = useCategories()
  const folders = useRootFolders()
  const startMatchScan = useStartMatchScan()
  const [mode, setMode] = useState(view.sorting.mode)
  const [scan, setScan] = useState(true)
  const intake = view.radarr.intake_root_folders[0]
  const plexReady = Boolean(view.plex.url && view.plex.token.set)
  const canMatch = matching && plexReady && view.match_check.enabled
  // the library to check against Plex: the first category's, else the first non-intake folder
  const libraries = (folders.data ?? [])
    .map((f) => f.path)
    .filter((p) => !view.radarr.intake_root_folders.includes(p))
  const firstLibrary = (categories.data ?? [])
    .map((c) => c.root_folder_path)
    .find((p): p is string => Boolean(p))
  const [matchFolder, setMatchFolder] = useState<string>()
  const matchPath = matchFolder ?? firstLibrary ?? libraries[0]
  const [checkPlex, setCheckPlex] = useState(true)
  const finish = useMutation({
    mutationFn: async () => {
      const body: SettingsPatch = { wizard_completed: true, sorting: { mode } }
      if (!matching && view.match_check.enabled) body.match_check = { enabled: false }
      await api('/settings', { method: 'PATCH', body })
      const sorting = scan && intake
      if (sorting) await api('/scans', { method: 'POST', body: { root_folder_path: intake } })
      const plex = canMatch && checkPlex && matchPath
      if (plex) await startMatchScan.mutateAsync({ manager: 'radarr', root_folder_path: matchPath })
      return sorting ? (plex ? '/' : '/scans') : plex ? '/plex/scans' : '/'
    },
    onSuccess: async (to) => {
      await queryClient.invalidateQueries()
      navigate(to)
    },
  })
  const withLibrary = (categories.data ?? []).filter((c) => c.root_folder_path).length
  const summary: { group: Group; items: [Step, string, boolean, string?][] }[] = [
    {
      group: 'sorting',
      items: [
        ['radarr', t('service.radarr'), Boolean(view.radarr.url && view.radarr.api_key.set)],
        ['intake', t('settings.intake'), Boolean(intake), view.radarr.intake_root_folders.join(', ')],
        [
          'categories',
          t('wizard.categories.title'),
          withLibrary > 0,
          t('wizard.finish.categories', { count: withLibrary }),
        ],
        ['tmdb', t('service.tmdb'), view.tmdb.api_key.set],
        [
          'ai',
          t('service.ollama'),
          Boolean(view.ollama.url && view.ollama.model),
          view.ollama.model || undefined,
        ],
      ],
    },
    ...(matching
      ? [
          {
            group: 'matching' as Group,
            items: [
              [
                'plex',
                t('service.plex'),
                plexReady,
                view.plex.libraries.length
                  ? t('wizard.finish.plexLibraries', { count: view.plex.libraries.length })
                  : undefined,
              ],
              ['sonarr', t('service.sonarr'), Boolean(view.sonarr.url && view.sonarr.api_key.set)],
              [
                'paths',
                t('wizard.paths.title'),
                true,
                view.path_mappings.length
                  ? t('wizard.finish.mappings', { count: view.path_mappings.length })
                  : t('wizard.finish.samePaths'),
              ],
              [
                'matching',
                t('wizard.matching.title'),
                view.match_check.enabled,
                t(`settings.correctionMode.${view.match_check.correction_mode}`),
              ],
            ] as [Step, string, boolean, string?][],
          },
        ]
      : []),
    {
      group: 'extras',
      items: [
        ['seerr', t('service.seerr'), Boolean(view.seerr.url && view.seerr.api_key.set)],
        ['email', t('service.smtp'), Boolean(view.smtp.host && view.smtp.recipient)],
      ],
    },
  ]
  const option = (value: 'preview' | 'automatic', icon: ReactNode) => (
    <label
      className={cx(
        'flex flex-1 cursor-pointer flex-col gap-1 rounded-xl border p-3',
        mode === value ? 'border-accent bg-accent/10' : 'border-border',
      )}
    >
      <span className="flex items-center gap-2 font-medium">
        <input type="radio" name="mode" checked={mode === value} onChange={() => setMode(value)} />
        {icon} {t(`mode.${value}`)}
      </span>
      <span className="text-xs text-muted">{t(`mode.${value}Hint`)}</span>
    </label>
  )
  return (
    <Panel
      step="finish"
      onSubmit={() => finish.mutate()}
      footer={
        <Footer
          back={back}
          saving={finish.isPending}
          error={finish.error?.message ?? error}
          submitLabel={t('wizard.finish.submit')}
        />
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        {summary.map(({ group, items }) => (
          <section
            key={group}
            aria-labelledby={`finish-${group}`}
            className={cx('rounded-xl border border-border p-3', group === 'sorting' && 'sm:row-span-2')}
          >
            <h3 id={`finish-${group}`} className="mb-2 flex items-center gap-2 text-sm font-semibold">
              {GROUP_ICON[group]} {t(`wizard.group.${group}`)}
            </h3>
            <ul className="flex flex-col gap-1">
              {items.map(([target, label, done, detail]) => (
                <li key={target} className="flex items-center gap-2 text-sm">
                  {done ? (
                    <Check className="size-4 shrink-0 text-success" aria-hidden />
                  ) : (
                    <span className="size-4 shrink-0 text-center text-muted" aria-hidden>
                      –
                    </span>
                  )}
                  <span className="min-w-0 flex-1">
                    <span className={cx(!done && 'text-muted')}>{label}</span>
                    <span className="sr-only">
                      {' '}
                      {done ? t('wizard.finish.done') : t('wizard.finish.notSet')}
                    </span>
                    {done && detail ? (
                      <span className="block truncate text-xs text-muted">{detail}</span>
                    ) : null}
                  </span>
                  <Button
                    size="sm"
                    variant="ghost"
                    aria-label={t('wizard.finish.edit', { step: label })}
                    onClick={() => goTo(target)}
                  >
                    <Pencil className="size-3.5" aria-hidden />
                  </Button>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t('mode.title')}</legend>
        <div className="flex flex-col gap-2 sm:flex-row">
          {option('preview', <Eye className="size-4" aria-hidden />)}
          {option('automatic', <Zap className="size-4" aria-hidden />)}
        </div>
      </fieldset>
      {intake && (
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-1"
            checked={scan}
            onChange={(e) => setScan(e.target.checked)}
          />
          <span>
            {t('wizard.finish.scan', { folder: intake })}
            <span className="block text-xs text-muted">{t('wizard.finish.scanHint')}</span>
          </span>
        </label>
      )}
      {canMatch && matchPath && (
        <div className="flex flex-col gap-2">
          <label className="flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              className="mt-1"
              checked={checkPlex}
              onChange={(e) => setCheckPlex(e.target.checked)}
            />
            <span>
              {t('wizard.finish.matchScan')}
              <span className="block text-xs text-muted">{t('wizard.finish.matchScanHint')}</span>
            </span>
          </label>
          {checkPlex && libraries.length > 1 && (
            <div className="pl-6">
              <Field label={t('wizard.finish.matchFolder')}>
                {(id) => (
                  <Select id={id} value={matchPath} onChange={(e) => setMatchFolder(e.target.value)}>
                    {libraries.map((path) => (
                      <option key={path} value={path}>
                        {path}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>
            </div>
          )}
        </div>
      )}
    </Panel>
  )
}
