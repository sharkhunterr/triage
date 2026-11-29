import { ChevronRight } from 'lucide-react'
import { Link } from 'react-router'
import { Card, PageHeader } from '../design-system'
import { useT } from '../i18n'
import { Preferences } from './Layout'
import { SYSTEM } from './nav'

/** On a phone: the pages and preferences the bottom bar has no room for. */
export function MorePage() {
  const t = useT()
  return (
    <>
      <PageHeader title={t('nav.more')} />
      <div className="flex flex-col gap-4">
        <Card className="p-1">
          <ul className="flex flex-col">
            {SYSTEM.filter((item) => item.to !== '/activity').map((item) => (
              <li key={item.to}>
                <Link
                  to={item.to}
                  className="flex min-h-12 items-center gap-3 rounded-lg px-3 text-sm font-medium hover:bg-surface-2"
                >
                  <item.icon className="size-5 text-muted" aria-hidden />
                  {t(item.key)}
                  <ChevronRight className="ml-auto size-4 text-muted" aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
        </Card>
        <Card className="p-1">
          <Preferences />
        </Card>
      </div>
    </>
  )
}
