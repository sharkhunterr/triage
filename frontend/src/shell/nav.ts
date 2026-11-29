import {
  Activity,
  FileText,
  FolderSearch,
  History,
  Inbox,
  LayoutDashboard,
  ListTree,
  type LucideIcon,
  MonitorPlay,
  Settings,
  Shapes,
} from 'lucide-react'

export type BadgeKind = 'review' | 'check' | 'plex'
export type NavItem = {
  to: string
  key: string
  icon: LucideIcon
  badge?: BadgeKind
  end?: boolean
  /** Other addresses where this link counts as the current page. */
  also?: string[]
}
export type Space = {
  id: 'sorting' | 'plex' | 'activity'
  key: string
  short: string
  icon: LucideIcon
  to: string
  /** The addresses that belong to this space (its pages and what opens from them). */
  paths: string[]
  items: NavItem[]
  /** Its tabs show at every width (the sidebar has one link for the whole space), not only on a phone. */
  tabsAlways?: boolean
}

export const HOME: NavItem = {
  to: '/',
  key: 'nav.dashboard',
  icon: LayoutDashboard,
  end: true,
}

/** The two jobs of Triage, each with its own pages: sorting the movies, and the Plex checks. */
export const SPACES: Space[] = [
  {
    id: 'sorting',
    key: 'nav.space.sorting',
    short: 'nav.space.sortingShort',
    icon: Inbox,
    to: '/review',
    paths: ['/review', '/scans', '/categories'],
    items: [
      { to: '/review', key: 'nav.review', icon: Inbox, badge: 'review' },
      { to: '/scans', key: 'nav.scans', icon: FolderSearch, badge: 'check' },
      { to: '/categories', key: 'nav.categories', icon: Shapes },
    ],
  },
  {
    id: 'plex',
    key: 'nav.space.plex',
    short: 'nav.space.plexShort',
    icon: MonitorPlay,
    to: '/plex',
    paths: ['/plex'],
    items: [
      {
        to: '/plex',
        key: 'nav.plexMatches',
        icon: MonitorPlay,
        badge: 'plex',
        end: true,
      },
      { to: '/plex/naming', key: 'nav.plexNaming', icon: FileText },
    ],
  },
]

/** What Triage is doing and what it did: one link, two tabs. */
export const ACTIVITY: Space = {
  id: 'activity',
  key: 'nav.activity',
  short: 'nav.activity',
  icon: ListTree,
  to: '/activity',
  paths: ['/activity', '/history', '/decisions'],
  tabsAlways: true,
  items: [
    { to: '/activity', key: 'nav.activityNow', icon: ListTree },
    { to: '/history', key: 'nav.history', icon: History },
  ],
}

export const SYSTEM: NavItem[] = [
  { to: '/activity', key: 'nav.activity', icon: ListTree, also: ACTIVITY.paths },
  { to: '/status', key: 'nav.status', icon: Activity },
  { to: '/settings', key: 'nav.settings', icon: Settings },
]

export const under = (pathname: string, path: string) => pathname === path || pathname.startsWith(`${path}/`)

export const spaceOf = (pathname: string) =>
  [...SPACES, ACTIVITY].find((s) => s.paths.some((p) => under(pathname, p)))

/** "More" on a phone: what the bottom bar has no room for. */
export const MORE_PATHS = ['/more', '/status', '/settings']
export const inMore = (pathname: string) => MORE_PATHS.some((p) => under(pathname, p))
