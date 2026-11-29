import { useMutation, useQueryClient } from '@tanstack/react-query'
import { LogOut, Moon, Sun } from 'lucide-react'
import { api } from '../api/client'
import { type Locale, useLocale, useT } from '../i18n'
import { useTheme } from './theme'

/** Language, theme and sign-out: at the foot of the sidebar, and in Settings › General. */
export function Preferences() {
  const t = useT()
  const { locale, setLocale } = useLocale()
  const { theme, setTheme } = useTheme()
  const queryClient = useQueryClient()
  const logout = useMutation({
    mutationFn: () => api('/auth/logout', { method: 'POST' }),
    onSettled: () => queryClient.invalidateQueries(),
  })
  const dark = theme === 'dark' || (theme === 'system' && document.documentElement.dataset.theme === 'dark')
  const row = 'flex min-h-11 items-center gap-2 rounded-lg px-3 text-sm text-muted hover:bg-surface-2'
  return (
    <div className="flex flex-col gap-1">
      <label className="flex min-h-11 items-center justify-between gap-2 px-3 text-sm text-muted">
        {t('nav.language')}
        <select
          value={locale}
          onChange={(e) => setLocale(e.target.value as Locale)}
          className="rounded-md border border-border bg-surface px-2 py-1 text-text"
        >
          <option value="en">English</option>
          <option value="fr">Français</option>
        </select>
      </label>
      <button type="button" onClick={() => setTheme(dark ? 'light' : 'dark')} className={row}>
        {dark ? <Sun className="size-4" aria-hidden /> : <Moon className="size-4" aria-hidden />}
        {dark ? t('nav.lightTheme') : t('nav.darkTheme')}
      </button>
      <button type="button" onClick={() => logout.mutate()} className={row}>
        <LogOut className="size-4" aria-hidden />
        {t('nav.logout')}
      </button>
    </div>
  )
}
