import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ListTree, LogOut, Moon, MoreHorizontal, Sun } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation } from 'react-router'
import { api, type Schemas } from '../api/client'
import { usePlexSummary } from '../api/plex'
import { cx } from '../design-system'
import { ActivityIndicator } from '../features/activity/ActivityIndicator'
import { type Locale, useLocale, useT } from '../i18n'
import { ACTIVITY, type BadgeKind, HOME, inMore, type NavItem, SPACES, SYSTEM, spaceOf, under } from './nav'
import { TabLinks } from './TabLinks'
import { useTheme } from './theme'

type Counts = Schemas['ReviewCount']
type CountKind = BadgeKind | 'sorting'

/** What waits for the owner: the review queue, and the gaps and doubts the checks left. */
function useWaitingCounts(): Record<CountKind, number> {
  const waiting = useQuery({
    queryKey: ['review-count'],
    queryFn: () => api<Counts>('/review/count'),
    refetchInterval: 30_000,
  }).data
  const plex = usePlexSummary().data
  const review = waiting?.review ?? 0
  const check = waiting?.check ?? 0
  return {
    review,
    check,
    sorting: review + check,
    plex: plex?.open_problems ?? 0,
  }
}

const BADGE_LABEL: Record<CountKind, string> = {
  review: 'nav.reviewCount',
  check: 'nav.checkCount',
  plex: 'nav.plexCount',
  sorting: 'nav.sortingCount',
}

/** How many wait behind a tab: the review queue, the checks' gaps and doubts, the Plex problems. */
function Badge({ kind, count, compact }: { kind: CountKind; count: number; compact?: boolean }) {
  const t = useT()
  if (!count) return null
  return (
    <span
      className={cx(
        'rounded-full bg-accent px-1.5 text-[10px] font-semibold text-accent-contrast',
        compact ? 'absolute top-1 right-[calc(50%-1.4rem)]' : 'ml-auto',
      )}
    >
      <span aria-hidden>{count}</span>
      <span className="sr-only">{t(BADGE_LABEL[kind], { count })}</span>
    </span>
  )
}

/** Language, theme and sign-out: at the foot of the sidebar, and on the "More" page on a phone. */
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

function SideLink({ item, counts }: { item: NavItem; counts: Record<CountKind, number> }) {
  const t = useT()
  const { pathname } = useLocation()
  const also = item.also?.some((path) => under(pathname, path)) ?? false
  return (
    <NavLink
      to={item.to}
      end={item.end}
      aria-current={also ? 'page' : undefined}
      className={({ isActive }) =>
        cx(
          'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
          isActive || also ? 'bg-accent/12 text-accent' : 'text-muted hover:bg-surface-2 hover:text-text',
        )
      }
    >
      <item.icon className="size-4" aria-hidden />
      <span>{t(item.key)}</span>
      {item.badge ? <Badge kind={item.badge} count={counts[item.badge]} /> : null}
    </NavLink>
  )
}

function Group({ id, title, children }: { id: string; title?: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      {title && (
        <p id={id} className="px-3 pt-4 pb-1 text-[11px] font-semibold tracking-wide text-muted uppercase">
          {title}
        </p>
      )}
      <ul aria-labelledby={title ? id : undefined} className="flex flex-col gap-0.5">
        {children}
      </ul>
    </div>
  )
}

/** One of the five tabs of the phone's bottom bar. */
function BarLink({
  to,
  label,
  icon: Icon,
  active,
  badge,
  count,
}: {
  to: string
  label: string
  icon: NavItem['icon']
  active: boolean
  badge?: CountKind
  count?: number
}) {
  return (
    <Link
      to={to}
      aria-current={active ? 'page' : undefined}
      className={cx(
        'relative flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-lg px-0.5 py-1.5 text-[10.5px] leading-tight font-medium transition-colors',
        active ? 'bg-accent/12 text-accent' : 'text-muted hover:bg-surface-2 hover:text-text',
      )}
    >
      <Icon className="size-5" aria-hidden />
      <span className="max-w-full truncate">{label}</span>
      {badge ? <Badge kind={badge} count={count ?? 0} compact /> : null}
    </Link>
  )
}

/** The pages of the current space as tabs above the page: on a phone, or at every width for a space
 * the sidebar shows as one link. */
function SpaceTabs({ counts }: { counts: Record<CountKind, number> }) {
  const t = useT()
  const space = spaceOf(useLocation().pathname)
  if (!space) return null
  return (
    <TabLinks
      className={cx('mb-4', !space.tabsAlways && 'lg:hidden')}
      label={t('nav.sectionNav', { name: t(space.key) })}
      items={space.items.map((item) => ({
        to: item.to,
        end: item.end,
        label: t(item.key),
        badge: item.badge ? <Badge kind={item.badge} count={counts[item.badge]} /> : undefined,
      }))}
    />
  )
}

export function Layout() {
  const t = useT()
  const counts = useWaitingCounts()
  const { pathname } = useLocation()
  const current = spaceOf(pathname)

  return (
    <div className="min-h-dvh lg:flex">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50">
        {t('nav.skip')}
      </a>
      <aside className="hidden w-60 shrink-0 flex-col border-r border-border bg-surface p-4 lg:flex">
        <div className="mb-4 flex items-center gap-2 px-2">
          <img src="/favicon.svg" alt="" className="size-7" />
          <span className="text-lg font-semibold">Triage</span>
        </div>
        <nav aria-label={t('nav.main')} className="flex flex-col">
          <Group id="nav-home">
            <li>
              <SideLink item={HOME} counts={counts} />
            </li>
          </Group>
          {SPACES.map((space) => (
            <Group key={space.id} id={`nav-${space.id}`} title={t(space.key)}>
              {space.items.map((item) => (
                <li key={item.to}>
                  <SideLink item={item} counts={counts} />
                </li>
              ))}
            </Group>
          ))}
          <Group id="nav-system" title={t('nav.system')}>
            {SYSTEM.map((item) => (
              <li key={item.to}>
                <SideLink item={item} counts={counts} />
              </li>
            ))}
          </Group>
        </nav>
        <div className="mt-3">
          <ActivityIndicator />
        </div>
        <div className="mt-auto border-t border-border pt-3">
          <Preferences />
        </div>
      </aside>

      <main id="main" className="mx-auto w-full min-w-0 max-w-5xl px-4 pt-4 pb-20 lg:px-8 lg:pt-8 lg:pb-8">
        <div className="mb-4 flex items-center gap-2 lg:hidden">
          <img src="/favicon.svg" alt="" className="size-6" />
          <span className="font-semibold">Triage</span>
        </div>
        <SpaceTabs counts={counts} />
        <Outlet />
      </main>

      <ActivityIndicator floating />
      <nav
        aria-label={t('nav.main')}
        className="fixed inset-x-0 bottom-0 z-30 flex gap-0.5 border-t border-border bg-surface px-1 pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        <BarLink to="/" label={t('nav.home')} icon={HOME.icon} active={pathname === '/'} />
        {SPACES.map((space) => {
          const badge: CountKind = space.id === 'sorting' ? 'sorting' : 'plex'
          return (
            <BarLink
              key={space.id}
              to={space.to}
              label={t(space.short)}
              icon={space.icon}
              active={current?.id === space.id}
              badge={badge}
              count={counts[badge]}
            />
          )
        })}
        <BarLink
          to="/activity"
          label={t('nav.activity')}
          icon={ListTree}
          active={current?.id === ACTIVITY.id}
        />
        <BarLink to="/more" label={t('nav.more')} icon={MoreHorizontal} active={inMore(pathname)} />
      </nav>
    </div>
  )
}
