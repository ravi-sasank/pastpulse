import { useEffect, useState } from 'react'
import { motion } from 'motion/react'
import { api } from './api'
import { capital, list, showDate } from './format'
import { wardStatus } from './wardStatus'
import type { Card, PatientView } from './types'

function Column({ view, card }: { view: PatientView | null; card: Card }) {
  const memory = wardStatus(card, true)
  const range = wardStatus(card, false)
  if (!view) return <div className="cmp-col"><p className="empty">Opening {card.name}…</p></div>
  const p = view.patient
  const events = view.alerts.flatMap((alert) => (alert.past_event ? [alert.past_event] : []))
  return (
    <motion.div className={`cmp-col ${memory.tone}`} key={p.id}
      initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
      <h3>{p.name}<span>{p.age}, {p.sex}</span></h3>
      <p className="cmp-summary">{p.summary}</p>
      <dl>
        <dt>Now taking or given</dt><dd>{list(p.exposures) || 'Nothing recorded'}</dd>
        <dt>Ranges alone</dt><dd className={`state ${range.tone}`}><range.Icon size={16} aria-hidden="true" />{range.text}</dd>
        <dt>With memory</dt>
        <dd className={`state ${memory.tone}`}><memory.Icon size={16} aria-hidden="true" />{memory.text}</dd>
        <dt>Found in the past</dt>
        <dd>
          {events.length > 0
            ? events.map((event, i) => <span className="cmp-event" key={i}>{capital(event.what_happened)}, {showDate(event.date)}</span>)
            : card.status === 'not_checked' ? 'Memory not read yet. Open this patient and read memory.'
            : 'Nothing in the records that matters now.'}
        </dd>
      </dl>
    </motion.div>
  )
}

// Two patients side by side. When both were read and the answers differ, it says why.
export default function Compare({ cards }: { cards: Card[] }) {
  // What the doctor chose. Until then the pair that shows the point best, once the patients have loaded.
  const pick = (name: string, fallback: number) => (cards.find((c) => c.id === name) ?? cards[fallback])?.id ?? ''
  const [chosenLeft, setLeft] = useState('')
  const [chosenRight, setRight] = useState('')
  const left = chosenLeft || pick('venkat', 0)
  const right = chosenRight || pick('prakash', 1)
  const [views, setViews] = useState<Record<string, PatientView>>({})

  useEffect(() => {
    let alive = true
    for (const id of [left, right]) {
      if (id) api.patient(id).then((view) => { if (alive) setViews((now) => ({ ...now, [id]: view })) }).catch(() => undefined)
    }
    return () => { alive = false }
  }, [left, right, cards])

  const a = cards.find((c) => c.id === left)
  const b = cards.find((c) => c.id === right)
  if (cards.length === 0) return <p className="empty">Opening the ward…</p>
  if (cards.length < 2 || !a || !b) return <p className="empty">Add at least two patients to compare them.</p>

  const shared = views[left] && views[right]
    ? views[left].patient.exposures.filter((x) => views[right].patient.exposures.some((y) => y.toLowerCase() === x.toLowerCase())) : []
  const read = (c: Card) => c.status === 'review' || c.status === 'clear'
  const differ = read(a) && read(b) && a.status !== b.status

  return (
    <article className="page compare-page">
      <header className="page-head">
        <div>
          <h2>Compare two patients</h2>
          <p className="soft">The same numbers can mean different things for different people.</p>
        </div>
      </header>

      <div className="cmp-pick">
        {[[left, setLeft, 'First patient'], [right, setRight, 'Second patient']].map(([value, set, label]) => (
          <label key={label as string}>{label as string}
            <select value={value as string} onChange={(e) => (set as (v: string) => void)(e.target.value)}>
              {cards.map((c) => <option key={c.id} value={c.id}>{c.name}, {c.age}</option>)}
            </select>
          </label>
        ))}
      </div>

      {differ && shared.length > 0 && (
        <p className="cmp-verdict">
          Both have {list(shared)} in common. Only {a.status === 'review' ? a.name : b.name}’s own past makes it a
          warning. A range check cannot tell them apart. Memory can.
        </p>
      )}
      {left === right && <p className="soft">Choose two different patients.</p>}

      <div className="cmp-grid">
        <Column view={views[left] ?? null} card={a} />
        <Column view={views[right] ?? null} card={b} />
      </div>
    </article>
  )
}
