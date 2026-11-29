import { type ReactNode, useEffect, useRef } from 'react'
import { NavLink, useLocation } from 'react-router'
import { cx } from '../design-system'

export type TabLink = {
  to: string
  label: string
  badge?: ReactNode
  end?: boolean
}

/** A row of tabs that are links (each tab has its own address), scrolling sideways on a phone. */
export function TabLinks({
  label,
  items,
  className,
}: {
  label: string
  items: TabLink[]
  className?: string
}) {
  const ref = useRef<HTMLElement>(null)
  const { pathname } = useLocation()
  // on a phone the row scrolls: keep the current tab in view
  // biome-ignore lint/correctness/useExhaustiveDependencies: re-run when the page changes
  useEffect(() => {
    const current = ref.current?.querySelector<HTMLElement>('[aria-current="page"]')
    const row = ref.current
    if (current && row && row.scrollWidth > row.clientWidth) {
      const tab = current.getBoundingClientRect()
      const box = row.getBoundingClientRect()
      row.scrollLeft += tab.left - box.left - (box.width - tab.width) / 2
    }
  }, [pathname])
  return (
    <nav ref={ref} aria-label={label} className={cx('-mx-4 overflow-x-auto px-4 lg:mx-0 lg:px-0', className)}>
      <ul className="flex min-w-max gap-1 border-b border-border">
        {items.map((item) => (
          <li key={item.to}>
            <NavLink
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                cx(
                  '-mb-px flex min-h-11 items-center gap-2 border-b-2 px-3 text-sm font-medium whitespace-nowrap transition-colors',
                  isActive
                    ? 'border-accent text-accent'
                    : 'border-transparent text-muted hover:border-border hover:text-text',
                )
              }
            >
              {item.label}
              {item.badge}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
