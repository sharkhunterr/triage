import { EmptyState, PageHeader } from '../../design-system'
import { useT } from '../../i18n'

/** The naming gaps: folder formats without the ids Plex matches on (user story 6, next). */
export function NamingPage() {
  const t = useT()
  return (
    <>
      <PageHeader title={t('naming.title')} description={t('naming.subtitle')} />
      <EmptyState title={t('naming.emptyTitle')} description={t('naming.emptyHint')} />
    </>
  )
}
