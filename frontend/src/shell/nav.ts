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
}
export type Space = {
  id: 'sorting' | 'plex'
  key: string
  short: string
  icon: LucideIcon
  to: string
  /** The addresses that belong to this space (its pages and what opens from them). */
  paths: string[]
  items: NavItem[]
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
    paths: ['/review', '/scans', '/history', '/categories', '/decisions'],
    items: [
      { to: '/review', key: 'nav.review', icon: Inbox, badge: 'review' },
      { to: '/scans', key: 'nav.scans', icon: FolderSearch, badge: 'check' },
      { to: '/history', key: 'nav.history', icon: History },
      { to: '/categories', key: 'nav.categories', icon: Shapes },
    ],
  },
  {
    id: 'plex',
    key: 'nav.space.plex',
    short: 'nav.space.plex',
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

export const SYSTEM: NavItem[] = [
  { to: '/activity', key: 'nav.activity', icon: ListTree },
  { to: '/status', key: 'nav.status', icon: Activity },
  { to: '/settings', key: 'nav.settings', icon: Settings },
]

const under = (pathname: string, path: string) => pathname === path || pathname.startsWith(`${path}/`)

export const spaceOf = (pathname: string) => SPACES.find((s) => s.paths.some((p) => under(pathname, p)))

/** "More" on a phone: what the bottom bar has no room for. */
export const MORE_PATHS = ['/more', '/status', '/settings']
export const inMore = (pathname: string) => MORE_PATHS.some((p) => under(pathname, p))
