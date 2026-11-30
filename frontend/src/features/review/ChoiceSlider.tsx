import { Ban, Bot, Check, MapPin } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { useCategories } from '../../api/categories'
import type { DecisionSummary } from '../../api/decisions'
import { Button, cx } from '../../design-system'
import { useT } from '../../i18n'
import { categoryColor, tint } from '../categories/colors'
import { useDecisionAction } from '../decisions/DecisionActions'
import { choiceConfidence } from '../decisions/parts'
import { TrackSlider, type TrackStop } from './TrackSlider'

type Stop = { id: number | null; key: string | null; name: string }

const trim = (path: string) => path.replace(/\/+$/, '')

/** Where a waiting movie goes, as a line of the libraries: the one it is in (a pin), the one chosen
 * (the thumb, with its confidence), the way between them in their colors. Slide or tap, then confirm;
 * back on its own library, the movie is left there. `correct`: a movie already moved — the line starts
 * where it is now, and another library corrects the move. `via`: where the choice is made (the lock). */
export function ChoiceSlider({
  decision,
  aside,
  correct = false,
  via,
}: {
  decision: DecisionSummary
  aside?: ReactNode
  correct?: boolean
  via?: 'sheet'
}) {
  const t = useT()
  const categories = useCategories()
  const action = useDecisionAction()

  const libraries: Stop[] = (categories.data ?? [])
    .filter((c) => c.root_folder_path)
    .map((c) => ({ id: c.id, key: c.key, name: c.name }))
  // moved: it is in its target; in place (or waiting): where it was found
  const folder =
    correct && decision.status !== 'in_place' ? decision.target_root_folder : decision.from_root_folder
  const here = folder ? trim(folder) : null
  const hereCategory = (categories.data ?? []).find(
    (c) => c.root_folder_path && here !== null && trim(c.root_folder_path) === here,
  )
  // a folder that is no category's library (the intake folder): its own stop, first
  const stops: Stop[] = hereCategory
    ? libraries
    : [{ id: null, key: null, name: here?.split('/').pop() || '—' }, ...libraries]
  const origin = hereCategory ? stops.findIndex((s) => s.id === hereCategory.id) : 0
  const proposed = correct ? hereCategory : (decision.target_category ?? decision.top_category)
  const suggested = stops.findIndex((s) => s.id === proposed?.id)
  const [picked, setPicked] = useState<number | null>(null)
  const index = picked ?? (suggested >= 0 ? suggested : origin)
  const chosen = stops[index]
  if (!categories.data || !chosen) return null

  const stays = index === origin
  const excluded = chosen.key !== null && decision.excluded.includes(chosen.key)
  const ai = decision.ai
  const aiPicked = Boolean(ai && !ai.error && chosen.key && ai.category === chosen.key)

  const confirm = () => {
    if (stays) {
      if (correct) return
      if (decision.status === 'proposed') action.mutate({ id: decision.id, action: 'dismiss' })
      else action.mutate({ id: decision.id, action: 'apply', body: { target: 'intake', via } })
    } else if (chosen.id !== null) {
      action.mutate({
        id: decision.id,
        action: correct ? 'correct' : 'apply',
        body: { category_id: chosen.id, via },
      })
    }
  }

  const percent = (stop: Stop) =>
    stop.key ? `${Math.round(choiceConfidence(decision, stop.key) * 100)} %` : null
  // how sure Triage is of each library, over its stop (the AI's pick marked, the excluded ones dimmed)
  const line: TrackStop[] = stops.map((stop) => {
    const isAi = Boolean(ai && !ai.error && stop.key && ai.category === stop.key)
    const out = stop.key !== null && decision.excluded.includes(stop.key)
    const text = out ? t('choice.excluded') : percent(stop)
    return {
      key: String(stop.id ?? 'here'),
      name: stop.name,
      color: categoryColor(stop.id),
      dim: out,
      above: text ? (
        <>
          {out ? <Ban className="size-3 text-muted" /> : isAi ? <Bot className="size-3" /> : null}
          <span className={out ? 'text-muted' : undefined}>{text}</span>
        </>
      ) : null,
    }
  })

  return (
    <div className="flex w-full flex-col gap-2">
      <TrackSlider
        stops={line}
        origin={origin}
        index={index}
        onPick={setPicked}
        label={t('choice.slider')}
        valueText={stays ? t('choice.stayIn', { name: chosen.name }) : chosen.name}
        badge={
          <>
            {excluded ? t('choice.excluded') : percent(chosen)}
            {aiPicked && ai && !stays ? (
              <>
                <Bot className="size-3" />
                {Math.round(Number(ai.confidence) * 100)} %
              </>
            ) : null}
          </>
        }
      />
      <div className={cx('flex items-center justify-between gap-2', correct && stays && !aside && 'hidden')}>
        <div className="min-w-0">{aside}</div>
        {correct && stays ? null : (
          <Button
            size="sm"
            variant="ghost"
            className={cx(
              'shrink-0 border whitespace-nowrap',
              stays ? 'border-border' : 'cat-fill hover:opacity-90',
            )}
            style={stays ? undefined : tint(chosen.id)}
            icon={
              stays ? <MapPin className="size-4" aria-hidden /> : <Check className="size-4" aria-hidden />
            }
            loading={action.isPending}
            onClick={confirm}
          >
            {stays
              ? t(
                  decision.scan_id != null
                    ? 'check.leave'
                    : decision.status === 'proposed'
                      ? 'decision.dismiss'
                      : 'decision.leave',
                )
              : t('choice.send', { name: chosen.name })}
          </Button>
        )}
      </div>
    </div>
  )
}
