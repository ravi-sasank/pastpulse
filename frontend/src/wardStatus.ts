import { CircleCheck, CircleDashed, History, TriangleAlert, Unplug } from 'lucide-react'
import { inRange, list } from './format'
import type { Card } from './types'

// How one patient is shown in the ward: a colour, an icon and a few words.
export function wardStatus(card: Card, memoryOn: boolean) {
  const out = { tone: 'danger', Icon: TriangleAlert, text: 'Out of range' }
  if (!memoryOn) return inRange(card) ? { tone: 'clear', Icon: CircleCheck, text: 'In range' } : out
  return {
    review: { tone: inRange(card) ? 'watch' : 'danger', Icon: History, text: `Review ${list([...new Set(card.alerts)])}` },
    clear: { tone: 'clear', Icon: CircleCheck, text: 'Nothing to review' },
    not_checked: { tone: 'plain', Icon: CircleDashed, text: 'Memory not read' },
    memory_unavailable: { tone: 'danger', Icon: Unplug, text: 'Memory unavailable' },
  }[card.status]
}
