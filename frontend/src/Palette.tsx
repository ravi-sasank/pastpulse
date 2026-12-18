import { useEffect, useMemo, useRef, useState } from 'react'
import { ClipboardList, FlaskConical, GitCompareArrows, House, Search, UserRound } from 'lucide-react'
import { wardStatus } from './wardStatus'
import type { Card } from './types'

export type Jump = { to: 'home' | 'handover' | 'tested' | 'compare' } | { patient: string }

interface Item { key: string; label: string; hint: string; tone: string; icon: React.ReactNode; go: Jump }

// A quick finder: type a patient name or a page, use the arrow keys, press Enter.
export default function Palette({ cards, onGo, onClose }: { cards: Card[]; onGo: (to: Jump) => void; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [text, setText] = useState('')
  const [at, setAt] = useState(0)
  useEffect(() => { ref.current!.showModal() }, [])

  const items = useMemo<Item[]>(() => {
    const pages: Item[] = [
      { key: 'home', label: 'Home', hint: 'Page', tone: 'plain', icon: <House size={18} />, go: { to: 'home' } },
      { key: 'compare', label: 'Compare two patients', hint: 'Page', tone: 'plain', icon: <GitCompareArrows size={18} />, go: { to: 'compare' } },
      { key: 'handover', label: 'Ward handover', hint: 'Page', tone: 'plain', icon: <ClipboardList size={18} />, go: { to: 'handover' } },
      { key: 'tested', label: 'How it was tested', hint: 'Page', tone: 'plain', icon: <FlaskConical size={18} />, go: { to: 'tested' } },
    ]
    const people: Item[] = cards.map((card) => {
      const status = wardStatus(card, true)
      return { key: card.id, label: `${card.name}, ${card.age}`, hint: status.text, tone: status.tone,
        icon: <UserRound size={18} />, go: { patient: card.id } }
    })
    const q = text.trim().toLowerCase()
    return [...people, ...pages].filter((item) => !q || item.label.toLowerCase().includes(q))
  }, [cards, text])

  const chosen = Math.min(at, Math.max(items.length - 1, 0))
  const pick = (item?: Item) => { if (item) onGo(item.go) }

  return (
    <dialog ref={ref} className="palette" aria-label="Search" onClose={onClose}
      onClick={(event) => { if (event.target === ref.current) onClose() }}
      onKeyDown={(event) => {
        if (event.key === 'ArrowDown') { event.preventDefault(); setAt((chosen + 1) % Math.max(items.length, 1)) }
        if (event.key === 'ArrowUp') { event.preventDefault(); setAt((chosen - 1 + items.length) % Math.max(items.length, 1)) }
        if (event.key === 'Enter') { event.preventDefault(); pick(items[chosen]) }
      }}>
      <label className="pal-field">
        <Search size={19} aria-hidden="true" />
        <input autoFocus value={text} onChange={(event) => { setText(event.target.value); setAt(0) }}
          placeholder="Find a patient or a page" aria-label="Find a patient or a page" role="combobox"
          aria-expanded="true" aria-controls="pal-list" aria-activedescendant={items[chosen] ? `pal-${items[chosen].key}` : undefined} />
        <kbd>Esc</kbd>
      </label>
      <ul id="pal-list" role="listbox">
        {items.map((item, index) => (
          <li key={item.key} id={`pal-${item.key}`} role="option" aria-selected={index === chosen}>
            <button type="button" className={index === chosen ? 'on' : ''} tabIndex={-1}
              onMouseMove={() => setAt(index)} onClick={() => pick(item)}>
              <span className="pal-icon">{item.icon}</span>
              <span className="pal-label">{item.label}</span>
              <span className={`state ${item.tone} pal-hint`}>{item.hint}</span>
            </button>
          </li>
        ))}
        {items.length === 0 && <li className="pal-empty">Nothing matches “{text}”.</li>}
      </ul>
    </dialog>
  )
}
